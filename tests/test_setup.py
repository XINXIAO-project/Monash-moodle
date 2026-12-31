"""接进 Claude、选课、同步锁、设置、录像默认不下载、没登录时退回 iCal。"""
import json
import time

from woban import claude_setup, features, jobs, paths


def test_desktop_config_keeps_other_servers_and_backs_up(tmp_path):
    cfg = tmp_path / "claude_desktop_config.json"
    cfg.write_text(json.dumps({"mcpServers": {"other": {"command": "x"}}, "globalShortcut": "Alt+Space"}), encoding="utf-8")
    backup = claude_setup.write_desktop_config(cfg, ["/bin/monash", "mcp"])
    data = json.loads(cfg.read_text(encoding="utf-8"))
    assert data["mcpServers"]["monash"] == {"command": "/bin/monash", "args": ["mcp"]}
    assert data["mcpServers"]["other"] == {"command": "x"} and data["globalShortcut"] == "Alt+Space"
    assert json.loads(backup.read_text(encoding="utf-8"))["mcpServers"] == {"other": {"command": "x"}}
    assert claude_setup.remove_from_desktop_config(cfg)
    assert "monash" not in json.loads(cfg.read_text(encoding="utf-8"))["mcpServers"]


def test_desktop_config_created_when_missing(tmp_path):
    cfg = tmp_path / "Claude" / "claude_desktop_config.json"
    assert claude_setup.write_desktop_config(cfg, ["monash", "mcp"]) is None
    assert json.loads(cfg.read_text(encoding="utf-8"))["mcpServers"]["monash"]["command"] == "monash"


def test_current_courses_picks_this_semester():
    """真实数据的样子：开课日期乱填、下学期的课提前挂出来、分类里才有学期。"""
    now = time.mktime((2026, 9, 26, 12, 0, 0, 0, 0, -1))
    day = 86400
    courses = [
        {"id": 1, "fullname": "FIT3199 Industry Work Experience - Summer MUM 2026", "startdate": now + 23 * day},
        {"id": 2, "fullname": "FIT3162 - FIT3164 PROJECT 2 - MUM S2", "coursecategory": "S2 2026", "startdate": now - 60 * day},
        {"id": 3, "fullname": "FIT2102 Programming paradigms - S2 2026", "startdate": now - 140 * day, "enddate": now + 180 * day},
        {"id": 4, "fullname": "FIT2109 Computer science workshop - S2 2026", "startdate": now - 205 * day, "enddate": now + 180 * day},
        {"id": 5, "fullname": "MUM School of IT - General Student Hub", "startdate": now - 200 * day},
        {"id": 6, "fullname": "FIT3155 Advanced data structures - MUM S1 2026", "startdate": now - 237 * day},
    ]
    assert [c["id"] for c in jobs.current_courses(courses, now)] == [2, 3, 4]


def test_current_courses_without_term_labels_falls_back_to_dates():
    now = time.time()
    courses = [
        {"id": 1, "fullname": "FIT2102 Programming paradigms", "startdate": now - 60 * 86400, "enddate": now + 60 * 86400},
        {"id": 2, "fullname": "FIT1045 Intro", "startdate": now - 500 * 86400, "enddate": now - 300 * 86400},
    ]
    assert [c["id"] for c in jobs.current_courses(courses, now)] == [1]


def test_sync_lock_is_exclusive_and_a_leftover_file_does_not_block(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "LOCK_FILE", tmp_path / "sync.lock")
    (tmp_path / "sync.lock").write_text("4242")        # 上次崩了留下的
    assert jobs._lock() and not jobs._lock()
    jobs._unlock()
    jobs._unlock()                                     # 没拿着锁时什么也不做
    assert jobs._lock()
    jobs._unlock()


def test_sync_lock_is_released_when_the_process_is_killed(tmp_path, monkeypatch):
    import os
    import subprocess
    import sys
    monkeypatch.setattr(jobs, "LOCK_FILE", tmp_path / "sync.lock")
    code = ("import time; from woban import jobs; print(jobs._lock(), flush=True); time.sleep(120)")
    proc = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True,
                            env={**os.environ, "WOBAN_HOME": str(tmp_path)})
    try:
        assert proc.stdout.readline().strip() == "True"
        assert not jobs._lock()                        # 活着的时候别人拿不到
    finally:
        proc.kill()                                    # AI 软件一关，MCP 进程就是这样没的
        proc.wait(10)
        proc.stdout.close()
    end = time.monotonic() + 10                        # Windows 收回锁可能要一小会儿
    while not (got := jobs._lock()) and time.monotonic() < end:
        time.sleep(0.05)
    assert got
    jobs._unlock()


def test_settings_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "HOME", tmp_path)
    monkeypatch.setattr(paths, "SETTINGS_FILE", tmp_path / "settings.json")
    assert paths.load_settings()["download_videos"] is False
    paths.save_settings({"download_videos": True})
    assert paths.load_settings() == {**paths.DEFAULTS, "download_videos": True}


def test_fractional_environment_settings_and_invalid_numbers(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "SETTINGS_FILE", tmp_path / "settings.json")
    paths.save_settings({"auto_sync_hours": 2, "tz_offset": 10})
    monkeypatch.setenv("WOBAN_TZ_OFFSET", "9.5")
    monkeypatch.setenv("WOBAN_AUTO_SYNC_HOURS", "0.5")
    monkeypatch.setenv("WOBAN_MAX_FILE_MB", "0.25")
    assert paths.page_timezone().utcoffset(None).total_seconds() == 9.5 * 3600
    assert features.parse_page_time("6 September 2026, 11:55 PM") == 1788710100 - 5400
    assert paths.load_settings()["auto_sync_hours"] == 0.5
    assert paths.load_settings()["max_file_mb"] == 0.25
    monkeypatch.setenv("WOBAN_TZ_OFFSET", "24")
    monkeypatch.setenv("WOBAN_AUTO_SYNC_HOURS", "inf")
    assert paths.load_settings()["tz_offset"] == 10
    assert paths.load_settings()["auto_sync_hours"] == 2


def test_non_object_or_bom_settings_can_be_saved(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    monkeypatch.setattr(paths, "SETTINGS_FILE", path)
    for broken in ("[]", "null", "3"):
        path.write_text(broken, encoding="utf-8")
        paths.save_settings({"use_ed": False})
        assert paths.load_settings()["use_ed"] is False
    path.write_text('{"use_ed": false}', encoding="utf-8-sig")
    assert paths.load_settings()["use_ed"] is False
    paths.save_settings({"auto_sync_hours": 0.5})
    assert paths.load_settings()["use_ed"] is False


def test_videos_become_links_unless_enabled(tmp_path, monkeypatch):
    from woban import moodlelib, syncer
    monkeypatch.setattr(syncer, "FILES_DIR", tmp_path)
    monkeypatch.setattr(syncer, "load_settings", lambda: {"download_videos": False})
    con = moodlelib.db_connect(tmp_path / "m.db")
    s = syncer.CourseSync(client=None, con=con, course={"id": 7, "fullname": "FIT2102 X - S2 2026"})
    s.fetch_file("https://learning.monash.edu/pluginfile.php/1/mod_resource/content/3/Week%201.mp4",
                 "Week 01", {"id": 5, "name": "Lecture recording"}, "Week 1")
    assert s.stats.downloaded == 0 and s.stats.links == 1
    assert con.execute("SELECT title FROM links").fetchone()["title"] == "🎬 Lecture recording"


def test_due_without_login_uses_ical(monkeypatch):
    now = int(time.time())
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(now + 3 * 86400))
    ical = ("BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:123@learning.monash.edu\r\nSUMMARY:A2 is due\r\n"
            f"DTSTART:{stamp}\r\nCATEGORIES:FIT2102_S2_2026\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")
    monkeypatch.setattr(features, "load_calendar_url", lambda: "https://x/export_execute.php?authtoken=1")
    monkeypatch.setattr(features, "fetch_ical", lambda url: ical)
    items = features.due(None, 14)
    assert [(i["name"], i["course"], i["source"]) for i in items] == [("A2", "FIT2102", "ical")]
    other = {"id": None, "shortname": "FIT2109", "fullname": "FIT2109"}
    assert features.due(None, 14, other) == []


def test_setup_can_skip_ed(monkeypatch):
    from woban import cli
    saved = {}
    monkeypatch.setattr(cli, "save_settings", saved.update)
    cli._skip_ed()
    assert saved == {"use_ed": False}
    assert cli.build_parser().parse_args(["setup", "--no-ed"]).no_ed


def test_desktop_config_with_bom_is_read(tmp_path):
    # Windows 上用记事本或 PowerShell 5 保存过的配置开头带 BOM
    cfg = tmp_path / "claude_desktop_config.json"
    cfg.write_bytes(b"\xef\xbb\xbf" + json.dumps({"mcpServers": {"other": {"command": "x"}}}).encode())
    claude_setup.write_desktop_config(cfg, ["monash", "mcp"])
    data = json.loads(cfg.read_text(encoding="utf-8"))
    assert set(data["mcpServers"]) == {"other", "monash"}
    assert claude_setup.remove_from_desktop_config(cfg)


def test_broken_desktop_config_prints_snippet_instead_of_crashing(tmp_path, monkeypatch):
    cfg = tmp_path / "claude_desktop_config.json"
    cfg.write_text('{"mcpServers": {,}', encoding="utf-8")
    monkeypatch.setattr(claude_setup, "desktop_config_path", lambda: cfg)
    monkeypatch.setattr(claude_setup, "desktop_running", lambda: False)
    monkeypatch.setattr(claude_setup, "open_desktop", lambda: None)
    logs = []
    assert claude_setup.install_desktop(log=logs.append) is False
    assert cfg.read_text(encoding="utf-8") == '{"mcpServers": {,}'
    assert '"monash"' in "\n".join(logs)
