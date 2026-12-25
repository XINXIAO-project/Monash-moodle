"""数据放在哪：location.json 指针、第一次 setup 选位置、monash move 整体搬家。都在临时目录里。"""
import json

import pytest

from woban import cli, location as LOC, paths


def test_resolve_home_order(tmp_path):
    default, pointer = tmp_path / "default", tmp_path / "default" / "location.json"
    assert paths.resolve_home({}, pointer, default) == default
    pointer.parent.mkdir()
    pointer.write_text(json.dumps({"home": str(tmp_path / "D")}))
    assert paths.resolve_home({}, pointer, default) == tmp_path / "D"
    assert paths.resolve_home({"WOBAN_HOME": str(tmp_path / "env")}, pointer, default) == tmp_path / "env"
    for bad in ("not json", json.dumps({"home": "relative/path"}), json.dumps(["x"])):
        pointer.write_text(bad)
        assert paths.resolve_home({}, pointer, default) == default


def _home(tmp_path):
    default = tmp_path / "AppData" / "woban"
    (default / "data").mkdir(parents=True)
    (default / "data" / "moodle.db").write_bytes(b"db")
    (default / "files" / "FIT1043").mkdir(parents=True)
    (default / "files" / "FIT1043" / "a.pdf").write_bytes(b"%PDF")
    (default / "settings.json").write_text(json.dumps({"files_dir": str(default / "files"), "use_ed": True}))
    return default


def test_move_to_another_drive_and_point_there(tmp_path):
    default = _home(tmp_path)
    pointer = default / "location.json"
    target = tmp_path / "D" / "Woban"
    d = LOC.move(default, target, location_file=pointer, default=default, log=lambda *_: None)
    assert d["entries"] == 3
    assert (target / "files" / "FIT1043" / "a.pdf").read_bytes() == b"%PDF"
    assert sorted(p.name for p in default.iterdir()) == ["location.json"]     # C 盘只剩指针
    assert paths.resolve_home({}, pointer, default) == target.resolve()
    # 自定义的课件目录在旧数据目录里，跟着改
    assert json.loads((target / "settings.json").read_text())["files_dir"] == str(target.resolve() / "files")


def test_move_back_to_default_removes_the_pointer(tmp_path):
    default = _home(tmp_path)
    pointer = default / "location.json"
    target = tmp_path / "D" / "Woban"
    LOC.move(default, target, location_file=pointer, default=default, log=lambda *_: None)
    LOC.move(target, default, location_file=pointer, default=default, log=lambda *_: None)
    assert not pointer.exists() and (default / "data" / "moodle.db").exists()
    assert not target.exists()                       # 搬空的旧位置删掉


@pytest.mark.parametrize("make_target, err", [
    (lambda h, t: h / "inner", "里面"),
    (lambda h, t: t, "已经有"),
    (lambda h, t: h, "已经在"),
])
def test_move_refuses_unsafe_targets(tmp_path, make_target, err):
    default = _home(tmp_path)
    taken = tmp_path / "taken"
    (taken / "data").mkdir(parents=True)
    with pytest.raises(LOC.MoveError, match=err):
        LOC.move(default, make_target(default, taken), location_file=default / "location.json", default=default)
    assert (default / "data" / "moodle.db").exists()       # 什么都没动


def test_move_needs_an_absolute_path(tmp_path):
    default = _home(tmp_path)
    with pytest.raises(LOC.MoveError, match="完整路径"):
        LOC.move(default, "relative", location_file=default / "location.json", default=default)


def test_recommends_another_drive_when_c_is_nearly_full():
    low = LOC.LOW_SPACE - 1
    cands = [{"path": "C", "free": low, "default": True}, {"path": "D", "free": 50 * 2 ** 30, "default": False},
             {"path": "E", "free": 80 * 2 ** 30, "default": False}]
    assert LOC.recommended(cands) == 2
    cands[0]["free"] = LOC.LOW_SPACE
    assert LOC.recommended(cands) == 0
    assert LOC.recommended(cands[:1]) == 0


def test_ask_accepts_a_number_a_path_or_enter(tmp_path, monkeypatch):
    other = tmp_path / "D" / "Woban"
    monkeypatch.setattr(LOC, "candidates", lambda: [
        {"path": paths.DEFAULT_HOME, "free": 1, "default": True}, {"path": other, "free": 99 * 2 ** 30, "default": False}])
    quiet = lambda *_: None  # noqa: E731
    assert LOC.ask(lambda _: "", quiet) == other                        # 回车 = 推荐（C 盘快满了）
    assert LOC.ask(lambda _: "1", quiet) is None                        # 选默认位置
    answers = iter(["relative/dir", str(tmp_path / "E")])
    assert LOC.ask(lambda _: next(answers), quiet) == tmp_path / "E"    # 相对路径会再问一次


@pytest.mark.parametrize("is_default", [True, False])
def test_cli_move_holds_the_sync_lock_and_cleans_it_up(monkeypatch, tmp_path, is_default):
    from argparse import Namespace
    from woban import jobs
    home = _home(tmp_path)
    default = home if is_default else tmp_path / "default"
    monkeypatch.delenv("WOBAN_HOME", raising=False)
    monkeypatch.setattr(paths, "DEFAULT_HOME", default)
    monkeypatch.setattr(paths, "LOCATION_FILE", default / "location.json")
    monkeypatch.setattr(cli, "HOME", home)
    monkeypatch.setattr(jobs, "LOCK_FILE", home / "sync.lock")
    real, target = LOC.move, tmp_path / "D" / "Woban"

    def move(*args, **kw):
        assert not jobs._lock()                      # 搬的时候后台同步插不进来
        return real(*args, **kw)
    monkeypatch.setattr(LOC, "move", move)
    assert cli.cmd_move(Namespace(target=str(target), yes=True)) == 0
    assert (target / "data" / "moodle.db").read_bytes() == b"db" and not (target / "sync.lock").exists()
    if is_default:
        assert [p.name for p in home.iterdir()] == ["location.json"]
    else:
        assert not home.exists()                     # 搬空的旧位置删掉
    assert jobs._held is None


def test_cli_move_refuses_when_home_comes_from_the_environment(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("WOBAN_HOME", str(tmp_path / "home"))
    assert cli.main(["move", str(tmp_path / "D"), "--yes"]) == 1
    assert "WOBAN_HOME" in capsys.readouterr().err


def test_search_results_still_open_after_a_move(tmp_path, pages, monkeypatch):
    from woban import content_index as CI
    from woban.moodlelib import db_connect
    default = tmp_path / "AppData" / "woban"
    pointer, target = default / "location.json", tmp_path / "D" / "Woban"
    note = default / "files" / "FIT1043 Data" / "week1.md"
    note.parent.mkdir(parents=True)
    note.write_text("gradient descent " * 20)
    (default / "data" / "ed-files" / "FIT1043").mkdir(parents=True)
    (default / "data" / "ed-files" / "FIT1043" / "lab.md").write_text("gradient lab")

    def use(home):
        monkeypatch.setattr(CI, "FILES_DIR", home / "files")
        monkeypatch.setattr(CI, "ED_FILES_DIR", home / "data" / "ed-files")
        monkeypatch.setattr(CI, "_removed", set)
        monkeypatch.setattr(CI, "_ed_labels", dict)
        return db_connect(home / "data" / "moodle.db")

    con = use(default)
    CI.index(con)
    before = {h["path"] for h in CI.search(con, "gradient")}
    con.close()
    outside = str(tmp_path / "AppData" / "woban-old" / "x.pdf")          # 名字相近的别的目录不能动
    (default / "status.json").write_text(json.dumps({"index": {"failures": [
        {"path": str(note), "reason": "x"}, {"path": outside, "reason": "x"}]}}))
    assert before == {"FIT1043 Data/week1.md", "ed:FIT1043/lab.md"}

    for src, dst in ((default, target), (target, default)):              # 搬过去再搬回来
        d = LOC.move(src, dst, location_file=pointer, default=default, log=lambda *_: None)
        home = paths.resolve_home({}, pointer, default)
        con = use(home)
        hits = CI.search(con, "gradient")
        assert d["search_ready"] and {h["path"] for h in hits} == before
        assert all(CI.resolve_readable(h["path"]).is_file() for h in hits)
        stats = CI.index(con)                                            # 不用重新抽文字
        assert (stats["indexed"], stats["unchanged"], stats["removed"]) == (0, 2, 0)
        con.close()
        failed = json.loads((home / "status.json").read_text(encoding="utf-8"))["index"]["failures"]
        assert [f["path"] for f in failed] == [str(home / "files" / "FIT1043 Data" / "week1.md"), outside]


def test_a_broken_index_does_not_fail_the_move(tmp_path):
    default = _home(tmp_path)                                             # 里面的 moodle.db 不是数据库
    d = LOC.move(default, tmp_path / "D", location_file=default / "location.json", default=default, log=lambda *_: None)
    assert d["search_ready"] is False and (tmp_path / "D" / "data" / "moodle.db").read_bytes() == b"db"
