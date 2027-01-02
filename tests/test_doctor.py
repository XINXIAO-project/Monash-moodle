"""monash doctor：每项独立、给出修法、不泄露凭据、一项崩了不影响别的。"""
import json
import time
from pathlib import Path

import pytest

from woban import claude_setup, doctor, jobs
from woban.moodlelib import MoodleAuthError


def test_scrub_hides_credentials():
    line = "GET https://x/calendar/export_execute.php?userid=1&authtoken=abc123def failed; Bearer tok.en; MoodleSession=zzz"
    out = doctor.scrub(line)
    assert "abc123def" not in out and "tok.en" not in out and "zzz" not in out
    assert "authtoken=…" in out


def test_moodle_logged_out_says_how_to_fix(monkeypatch):
    class Dead:
        def time_remaining(self):
            raise MoodleAuthError("还没登录 Moodle")
    monkeypatch.setattr(doctor, "MoodleClient", Dead)
    r = doctor.check_moodle()
    assert r["status"] == doctor.FAIL and r["fix"] == "monash login"


def test_ed_without_token(monkeypatch):
    monkeypatch.setattr(jobs, "have_ed_token", lambda: False)
    r = doctor.check_ed()
    assert r["status"] == doctor.FAIL and r["fix"] == "monash login ed"


def test_claude_desktop_config_states(tmp_path, monkeypatch):
    cfg = tmp_path / "claude_desktop_config.json"
    monkeypatch.setattr(claude_setup, "desktop_config_path", lambda: cfg)
    assert doctor.check_claude_desktop()["status"] == doctor.WARN            # 还没有配置文件：不用 Claude 的人很多，不算错
    cfg.write_text(json.dumps({"mcpServers": {"other": {"command": "x"}}}), encoding="utf-8")
    assert "没接入" in doctor.check_claude_desktop()["detail"]
    cfg.write_text(json.dumps({"mcpServers": {"monash": {"command": str(tmp_path / "gone"), "args": ["mcp"]}}}),
                   encoding="utf-8")
    assert "找不到" in doctor.check_claude_desktop()["detail"]              # 重装后路径变了
    (tmp_path / "monash").write_text("", encoding="utf-8")
    cfg.write_text(json.dumps({"mcpServers": {"monash": {"command": str(tmp_path / "monash"), "args": ["mcp"]}}}),
                   encoding="utf-8")
    assert doctor.check_claude_desktop()["status"] == doctor.OK
    monkeypatch.setattr(claude_setup, "desktop_config_path", lambda: None)
    assert doctor.check_claude_desktop()["status"] == doctor.WARN            # 没装 Desktop 不算错


def test_the_report_names_nobody(monkeypatch):
    """报告会被贴到公开的 Issues 里：学生的名字和电脑的用户名都不能在里面。"""
    monkeypatch.setattr(jobs, "have_ed_token", lambda: True)
    monkeypatch.setattr(doctor.edlib, "EdClient", lambda: type("Ed", (), {"me": lambda self: {"user": {"name": "Sample Student", "email": "s@example.edu"}}})())
    files = Path.home() / "Anban" / "files"
    monkeypatch.setattr(doctor, "CHECKS", [doctor.check_ed, lambda: doctor._check("设置", doctor.OK, f"课件在 {files} " + json.dumps({"files_dir": str(files)}))])
    said = doctor.render(doctor.run())
    assert "Ed 令牌：有效" in said and "Sample" not in said and "example.edu" not in said
    assert str(Path.home()) not in said and json.dumps(str(Path.home()))[1:-1] not in said and said.count("~") == 2


@pytest.mark.parametrize("address", [
    "sample.user@example.edu", "sample.user%40example.edu", "sample.user.o'neil@example.edu", "sample.user.o’neil%40example.edu",
])
def test_the_report_hides_mail_in_the_course_folder(monkeypatch, address):
    """云盘的文件夹名可能是邮箱。课件路径和改过的设置里各有一份。"""
    folder = f"D:/Cloud/{address}/FIT0000"
    monkeypatch.setenv("WOBAN_FILES_DIR", folder)
    monkeypatch.setattr(doctor, "FILES_DIR", Path(folder))
    monkeypatch.setattr(doctor, "CHECKS", [doctor.check_settings])
    shown = doctor.render(doctor.run())
    assert "sample.user" not in shown and "example.edu" not in shown
    assert "files_dir" in shown and shown.count("FIT0000") == 2


def test_json_and_mcp_hide_private_paths_in_details_and_fixes(tmp_path, monkeypatch, capsys):
    """JSON 和本地 MCP 直接用检查结果，没有经过 render。修法里也有路径。"""
    from woban import cli, mcp_server

    home = tmp_path / "demo-user"
    folder = home / "sample.user@example.edu"
    folder.mkdir(parents=True)
    log = folder / "mcp.log"
    log.write_text("Error: offline\n", encoding="utf-8")
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.setattr(doctor, "FILES_DIR", folder / "FIT0000")
    monkeypatch.setattr(doctor, "LOG_FILE", log)
    monkeypatch.setattr(doctor, "CHECKS", [doctor.check_settings, doctor.check_mcp_log])

    cli.cmd_doctor(cli.build_parser().parse_args(["doctor", "--json"]))
    for report in (json.loads(capsys.readouterr().out), mcp_server.t_status({"full": True})):
        settings, errors = report["checks"]
        assert "FIT0000" in settings["detail"] and "mcp.log" in errors["fix"]
        assert errors["status"] == doctor.WARN and "offline" in errors["detail"]
        for text in (settings["detail"], errors["fix"]):
            assert "~" in text and "demo-user" not in text and "sample.user" not in text and "example.edu" not in text


def test_the_pet_counts_as_staying_signed_in(monkeypatch):
    from woban import keepalive_service as K, pet
    monkeypatch.setattr(K, "supported", lambda: True)
    monkeypatch.setattr(K, "status", lambda: {"installed": False})
    monkeypatch.setattr(doctor, "is_default_profile", lambda: True)
    for on, status in ((True, doctor.OK), (False, doctor.WARN)):
        monkeypatch.setattr(pet, "running", lambda on=on: on)
        assert doctor.check_keepalive()["status"] == status


def test_mcp_log_surfaces_recent_errors_scrubbed(tmp_path, monkeypatch):
    log = tmp_path / "mcp.log"
    monkeypatch.setattr(doctor, "LOG_FILE", log)
    assert doctor.check_mcp_log()["status"] == doctor.OK                     # 还没有日志
    log.write_text("2026-09-27 10:00:00  MCP 启动（0.1.0）\n"
                   "2026-09-27 10:05:00  同步出错：\n"
                   "  Traceback (most recent call last):\n"
                   "2026-09-27 10:06:00  续期失败：authtoken=secret123 timed out\n", encoding="utf-8")
    r = doctor.check_mcp_log()
    assert r["status"] == doctor.WARN and "2026-09-27 10:00" in r["detail"]
    assert "续期失败" in r["detail"] and "secret123" not in r["detail"]


def test_one_crashing_check_does_not_break_the_report(monkeypatch):
    def boom():
        raise RuntimeError("kaput")
    boom.__name__ = "check_boom"
    monkeypatch.setattr(doctor, "CHECKS", [boom, doctor.check_settings])
    report = doctor.run()
    assert [c["status"] for c in report["checks"]] == [doctor.WARN, doctor.OK]
    assert "kaput" in report["checks"][0]["detail"] and report["ok"]
    assert "需要别人帮忙" in doctor.render(report)


def test_skip_lets_mcp_avoid_slow_checks(monkeypatch):
    monkeypatch.setattr(doctor, "CHECKS", [doctor.check_settings, doctor.check_claude_code])
    assert [c["name"] for c in doctor.run(skip=("check_claude_code",))["checks"]] == ["设置"]


def test_sync_check_falls_back_to_the_moodle_db(tmp_path, monkeypatch):
    # 服务器上课件是自己的脚本同步的，只在库里记 last_sync，不写 status.json
    from woban import jobs, moodlelib
    monkeypatch.setattr(jobs, "STATUS_FILE", tmp_path / "status.json")
    monkeypatch.setattr(jobs, "DATA_DIR", tmp_path)
    monkeypatch.setattr(jobs, "db_connect", lambda: moodlelib.db_connect(tmp_path / "moodle.db"))
    assert jobs.last_sync_at() is None and doctor.check_sync()["detail"] == "还没同步过"
    con = moodlelib.db_connect(tmp_path / "moodle.db")
    moodlelib.set_state(con, "last_sync", {"at": moodlelib.now_iso(), "new_files": 0})
    con.close()
    r = doctor.check_sync()
    assert r["status"] == doctor.OK and "0 小时前" in r["detail"]


@pytest.mark.parametrize("home, said", [
    (r"C:\Users\Zhang San", (r'File "C:\Users\Zhang San\AppData\x.py"', 'read file "C:/Users/Zhang San/AppData/tk.tcl"', r"c:\users\zhang san\x", '"C:\\\\Users\\\\Zhang San\\\\x"',
                            "file:///C:/Users/Zhang%20San/x.db", r"C:\Users\ZHANGS~1\AppData\Local\Temp\x.tmp",
                            "?path=C%3A%5CUsers%5CZhang%20San%5Cx.pdf", "?path=c%3a%2fusers%2fzhang+san%2fx.pdf&page=2")),
    ("/Users/zhang", ("open '/Users/zhang/Library/x'", "file:///Users/zhang/x.db", "/Users/zhang")),
    ("/home/zhang", ("cp: /home/zhang/x: denied", r"\\wsl$\Ubuntu\home\zhang\x", "?next=%2Fhome%2Fzhang%2Fx")),
    (r"D:\me", (r"C:\Users\Li Zhang\file.pdf", r"'C:\Users\Li Zhang' is in use", r"C:\Users\Li  Zhang\file.pdf", r"C:\Users\One Two Three Four Zhang\file.pdf",
               r"C:\Users\Sean O'Zhang\file.pdf", r"folder=C:\Users\Li Zhang", r"\\server\home\Li Zhang", "/home/li zhang\nnext line", "?path=C%3A%5CUsers%5CLi%20Zhang%5Cfile.pdf", r"C:\Users\zhang is not a folder", r"\\server\home\zhang\x.docx"))])
def test_the_report_never_shows_whose_computer_it_is(monkeypatch, home, said):
    """Tcl 报错时路径用正斜杠，数据库的地址是网址，Windows 还有短名字：哪种写法里都有用户名。这份东西会贴到公开的 Issues 里。"""
    monkeypatch.setattr(doctor.Path, "home", lambda: home)
    for text in said:
        shown = doctor.without_home(doctor.scrub(text))
        assert "zhang" not in shown.lower() and "~" in shown, shown


def test_another_home_can_start_with_my_username(monkeypatch):
    """本机叫 Li，别人的目录叫 Li Zhang。先缩写 Li 的话，报告和错误日志里就剩下了姓。"""
    monkeypatch.setattr(Path, "home", lambda: r"C:\Users\Li")
    for text in (r"C:\Users\Li Zhang\file.pdf", r"folder=C:\Users\Li  Zhang", "file:///C:/Users/Li%20Zhang/file.pdf",
                 "?path=C%3A%5CUsers%5CLi%20Zhang%5Cfile.pdf", "?path=c%3a%2fusers%2fli+zhang%2ffile.pdf"):
        shown = doctor.without_home(doctor.scrub(text))
        assert "zhang" not in shown.lower() and "~" in shown


def test_shortening_a_home_keeps_the_filename_and_covers_nested_homes(monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: "/home/students/zhang")
    assert doctor.without_home("open /home/students/zhang/notes.pdf") == "open ~/notes.pdf"
    monkeypatch.setattr(Path, "home", lambda: r"C:\Users\Li")
    assert doctor.without_home("?path=C%3A%5CUsers%5CLi%5Cnotes.pdf&page=2") == "?path=~%5Cnotes.pdf&page=2"
    assert doctor.without_home("?path=c%3a%2fusers%2fli+zhang%2fnotes.pdf") == "?path=~%2fnotes.pdf"


def test_the_report_still_hides_standard_homes_if_home_is_unknown(monkeypatch):
    def missing():
        raise RuntimeError("Could not determine home directory")

    monkeypatch.setattr(Path, "home", missing)
    monkeypatch.setattr(doctor, "FILES_DIR", Path(r"C:\Users\Other Person\FIT0000"))
    monkeypatch.setattr(doctor, "CHECKS", [doctor.check_settings])
    detail = doctor.run()["checks"][0]["detail"]
    assert "Other" not in detail and "Person" not in detail and r"~\FIT0000" in detail


def test_only_folders_of_people_are_shortened(monkeypatch):
    for text in ("https://learning.monash.edu/home/course", "D:/Monash/files/FIT2102/Week 1.pdf", "woban[gmail] @ git+https://github.com/XINXIAO-project/Monash-moodle@v1.0.6"):
        for home in ("/", "/home/zhang", r"C:\Users\zhang"):
            monkeypatch.setattr(doctor.Path, "home", lambda home=home: home)
            assert doctor.without_home(doctor.scrub(text)) == text
    monkeypatch.setattr(doctor.Path, "home", lambda: r"C:\Users\li")
    assert doctor.without_home(r"C:\Users\lisa\x") == r"~\x"
    assert doctor.without_home(r"open C:\Users\lisa\x failed") == r"open ~\x failed"                       # 别的话照样留着
    for said in ("403: zhang.san0001@example.edu is not allowed", "/authorize?login_hint=zhang.san0001%40example.edu&state=1"):
        assert "zhang" not in doctor.scrub(said) and "example" not in doctor.scrub(said)


def test_a_very_long_word_does_not_keep_the_pet_waiting(monkeypatch):
    """出错的经过里可能夹着很长一段数据。桌宠自己停下来遮这些，时间要是按长度的平方涨，它就卡住几十秒。"""
    monkeypatch.setattr(doctor.Path, "home", lambda: "/Users/zhang")
    began = time.perf_counter()
    for piece in ("a", "Ab9_", "a.", "/", "\\", "%5C", "%40", "a%40b.", "/home/", "/home/a b "):
        long = piece * (9_000 // len(piece))
        shown = doctor.without_home(doctor.scrub(f"{long} {long}zhang@example.edu {long}/Users/zhang/x"))
        assert "zhang" not in shown and shown.endswith("~/x")
    assert time.perf_counter() - began < 5
