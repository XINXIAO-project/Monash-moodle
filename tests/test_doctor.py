"""monash doctor：每项独立、给出修法、不泄露凭据、一项崩了不影响别的。"""
import json
from pathlib import Path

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
    files = Path.home() / "Woban" / "files"
    monkeypatch.setattr(doctor, "CHECKS", [doctor.check_ed, lambda: doctor._check("设置", doctor.OK, f"课件在 {files} " + json.dumps({"files_dir": str(files)}))])
    said = doctor.render(doctor.run())
    assert "Ed 令牌：有效" in said and "Sample" not in said and "example.edu" not in said
    assert str(Path.home()) not in said and json.dumps(str(Path.home()))[1:-1] not in said and said.count("~") == 2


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
