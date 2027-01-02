"""出错的经过要留得下来：桌宠没有终端，用户只会说“点了没反应”。"""
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from woban import desk, desk_pages, errors, pet, update_check


@pytest.fixture(autouse=True)
def log(tmp_path, monkeypatch):
    monkeypatch.setattr(errors, "LOG", tmp_path / "data" / "errors.log")
    monkeypatch.setattr(errors, "_seen", set())
    for hook in ("excepthook",):
        monkeypatch.setattr(sys, hook, getattr(sys, hook))
        monkeypatch.setattr(threading, hook, getattr(threading, hook))
    return errors.LOG


def fail(words="it broke"):
    raise ValueError(words)


def noted(words="it broke"):
    try:
        fail(words)
    except ValueError as e:
        errors.note(type(e), e, e.__traceback__)


def test_an_error_is_noted_once_and_without_tokens(log):
    for _ in range(3):
        noted(f"GET {Path.home() / 'x'}?sesskey=abc123&token=s3cret failed")
    text = log.read_text(encoding="utf-8")
    assert text.count(errors.MARK) == 1 and "in fail" in text and "Anban" in text
    assert "abc123" not in text and "s3cret" not in text
    assert str(Path.home()) not in text and "~" in text                  # 打不开时会请用户把这个文件贴到公开的 Issues 里
    assert "in fail" in errors.recent()


def test_what_an_older_version_noted_is_cleaned_when_shown(log):
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text('== 1\nread file "C:/Users/zhang/tk.tcl" for zhang@example.edu\n', encoding="utf-8")
    assert "zhang" not in errors.recent() and "tk.tcl" in errors.recent()


def test_the_record_stays_small_and_recent_shows_the_newest(log, monkeypatch):
    log.parent.mkdir()
    log.write_bytes(b"== old\n" + b"x\n" * errors.LIMIT)
    noted("the newest")
    assert log.stat().st_size < errors.LIMIT and "the newest" in errors.recent(1) and "old" not in errors.recent()
    log.write_text("".join(f"== {i}\nwhat {i}\n\n" for i in range(5)), encoding="utf-8")
    assert errors.recent(2) == "== 3\nwhat 3\n\n== 4\nwhat 4"
    log.unlink()
    assert errors.recent() == ""
    monkeypatch.setattr(errors, "LOG", log.parent)                       # 写不进去也不能再出错
    noted("nowhere")


def test_nothing_is_lost_in_the_background(log):
    errors.catch()
    thread = threading.Thread(target=fail, args=("in a thread",))
    thread.start()
    thread.join()
    assert "in a thread" in log.read_text(encoding="utf-8")
    before = log.read_text(encoding="utf-8")
    sys.excepthook(KeyboardInterrupt, KeyboardInterrupt(), None)
    assert log.read_text(encoding="utf-8") == before


def test_a_pet_that_cannot_open_says_so(log, monkeypatch, tmp_path):
    """双击图标以后什么都没有，是最难帮的一种。"""
    told = []
    monkeypatch.setattr(pet, "problem", lambda: None)
    monkeypatch.setattr(pet, "Pet", lambda: fail("no window"))
    monkeypatch.setattr(errors, "tell", told.append)
    monkeypatch.setattr(pet, "HOME", tmp_path)
    for name in ("LOCK_FILE", "STOP_FILE", "SHOW_FILE"):                 # 不留在大家共用的测试目录里，别的测试会以为桌宠开过
        monkeypatch.setattr(pet, name, tmp_path / name)
    monkeypatch.chdir(tmp_path)
    assert pet.main([]) == 1
    assert told and told[0] in errors.WORDS and "no window" in log.read_text(encoding="utf-8")


def test_the_message_names_the_file(log, monkeypatch):
    shown = []
    if sys.platform == "win32":
        monkeypatch.setattr("ctypes.windll", type("W", (), {"user32": type("U", (), {"MessageBoxW": staticmethod(lambda *a: shown.append(a[1]))})}))
    else:
        monkeypatch.setattr(errors.subprocess, "run", lambda cmd, **k: shown.append(cmd[-1]))
    for lang in ("zh", "en"):
        errors.tell(lang)
    assert len(shown) == 2 and all(str(log) in words for words in shown)


def test_the_report_and_the_pages_carry_it(log, monkeypatch):
    from woban import doctor
    monkeypatch.setattr(doctor, "run", lambda: {"checks": []})
    d = desk.Desk({}, lang="zh")
    assert "最近出的错" not in d.get("/report", {}).body
    noted("for the report")
    page = d.get("/report", {}).body
    assert "for the report" in page and 'data-copy="report"' in page and '<pre id="report">' in page and "[data-copy]" in desk_pages.SCRIPT
    assert update_check.ISSUES in page


def test_a_background_process_can_print_any_character():
    """后台进程的输出没人看，但英文 Windows 的编码里没有中文，打印一句就会停下。"""
    env = {**os.environ, "PYTHONIOENCODING": "ascii", "PYTHONPATH": os.pathsep.join(filter(None, sys.path))}
    done = subprocess.run([sys.executable, "-c", "from woban import errors; errors.catch(); print('正在同步 ✓')"], env=env, capture_output=True)
    assert done.returncode == 0 and done.stdout.strip() == b"???? ?", done.stderr


def test_answers_of_other_programs_never_fail_to_decode():
    """text=True 用的是系统自己的编码。中文 Windows 上，别的程序回一个“✓”就读不出来，得到的是 None，后台还会多记一条出错。"""
    import ast
    risky = []
    for path in sorted((Path(__file__).parents[1] / "src" / "woban").glob("*.py")):
        for call in (n for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))) if isinstance(n, ast.Call)):
            given = {k.arg: k.value for k in call.keywords}
            if {"text", "encoding", "universal_newlines"} & given.keys() and "capture_output" in given and "errors" not in given:
                risky.append(f"{path.name}:{call.lineno}")
    assert risky == []
