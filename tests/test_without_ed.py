"""有的课不用 Ed：设了 use_ed=false 以后，同步、待办、体检、AI 里都不再提 Ed，别的功能照常。"""
from woban import doctor, help_menu, jobs, todo
from woban import mcp_server as M
from woban.moodlelib import MoodleAuthError


def rpc(method, params=None):
    return M.handle({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})


def test_ed_tools_and_help_are_hidden_only_when_ed_is_off(monkeypatch):
    monkeypatch.setattr(M, "load_settings", lambda: {})
    names = {t["name"] for t in rpc("tools/list")["result"]["tools"]}
    assert set(M.ED_TOOLS) <= names and "不用 Ed" not in rpc("initialize")["result"]["instructions"]
    monkeypatch.setattr(M, "load_settings", lambda: {"use_ed": False})
    names = {t["name"] for t in rpc("tools/list")["result"]["tools"]}
    assert not set(M.ED_TOOLS) & names and "get_study_todo" in names and "search_content" in names
    assert "不用 Ed" in rpc("initialize")["result"]["instructions"]
    assert "error" in rpc("tools/call", {"name": "list_ed_updates", "arguments": {}})
    assert "Ed 论坛" in help_menu.render(settings={}) and "Ed 论坛" not in help_menu.render(settings={"use_ed": False})


def test_sync_and_todo_do_not_nag_about_ed(monkeypatch):
    def no_moodle(log):
        raise MoodleAuthError("not logged in")
    monkeypatch.setattr(jobs, "have_ed_token", lambda: False)
    monkeypatch.setattr(jobs, "sync_moodle", no_moodle)
    monkeypatch.setattr(jobs, "load_settings", lambda: {"use_ed": True, "web_notes": False})
    assert "ed" in jobs.sync_all(log=lambda *a: None)["errors"]
    monkeypatch.setattr(jobs, "load_settings", lambda: {"use_ed": False, "web_notes": False})
    assert "ed" not in jobs.sync_all(log=lambda *a: None)["errors"]

    monkeypatch.setattr(todo, "_ed_conn", lambda: None)
    monkeypatch.setattr(todo, "load_settings", lambda: {"use_ed": False})
    assert not any("Ed" in n for n in todo.build(None, [], 7)["notes"])
    monkeypatch.setattr(todo, "load_settings", lambda: {})
    assert any("Ed" in n for n in todo.build(None, [], 7)["notes"])


def test_doctor_does_not_fail_on_a_missing_ed_token_when_ed_is_off(monkeypatch):
    monkeypatch.setattr(doctor.jobs, "have_ed_token", lambda: False)
    monkeypatch.setattr(doctor, "load_settings", lambda: {})
    assert doctor.check_ed()["status"] == doctor.FAIL
    monkeypatch.setattr(doctor, "load_settings", lambda: {"use_ed": False})
    assert doctor.check_ed()["status"] == doctor.OK


def test_disabled_ed_with_a_saved_token_skips_sync_and_checks(monkeypatch, tmp_path):
    from unittest.mock import Mock
    from woban import doctor_deep, edlib
    monkeypatch.setenv("WOBAN_USE_ED", "false")
    monkeypatch.setattr(jobs, "STATUS_FILE", tmp_path / "status.json")
    monkeypatch.setattr(jobs, "have_ed_token", lambda: True)
    ed_sync = Mock(return_value={})
    monkeypatch.setattr(jobs, "sync_ed", ed_sync)
    monkeypatch.setattr(jobs, "sync_moodle", lambda *a, **kw: {"courses": ["ABC1000"]})
    monkeypatch.setattr(jobs.content_index, "index", lambda *a, **kw: {})
    client = Mock()
    monkeypatch.setattr(edlib, "EdClient", client)
    for retry in (False, True):
        jobs.write_status({"errors": {"ed": "old error"}, "ed": {"failed": 1}})
        status = jobs.sync_all(log=lambda *_: None, retry_failed=retry)
        assert status["sync_state"] == "complete" and not status["errors"]
        assert not status.get("ed", {}).get("failed")
    ed_sync.assert_not_called()
    assert doctor.check_ed()["status"] == doctor.OK
    assert doctor_deep.deep_ed(None)["status"] == doctor.OK
    client.assert_not_called()


def test_recording_sync_respects_ed_setting_and_special_characters_in_paths(tmp_path, monkeypatch):
    from woban import edlib, recordings
    from contextlib import closing
    path = tmp_path / "course #1" / "ed.db"
    with closing(edlib.db_connect(path)) as db:
        db.execute("INSERT INTO courses (id,code,tracked) VALUES (7,'FIT2102',1)")
        db.execute("INSERT INTO threads (id,course_id,number,title,body) VALUES (1,7,1,'Week 1 Recording','https://youtu.be/abcdefghijk')")
        db.commit()
    monkeypatch.setattr(recordings, "ED_DB", path)
    calls = []
    monkeypatch.setattr(recordings, "_ed_raw", calls.append)
    monkeypatch.setenv("WOBAN_USE_ED", "false")
    assert recordings.ed_recordings() == [] and not calls
    monkeypatch.setenv("WOBAN_USE_ED", "true")
    assert len(recordings.ed_recordings()) == 1 and calls == [1]


def test_setup_no_ed_takes_priority_over_a_saved_token(monkeypatch):
    from woban import cli, browser_login, location
    saved = {}
    monkeypatch.setattr(cli, "save_settings", saved.update)
    monkeypatch.setattr(cli, "load_settings", lambda: {"materials_only": True})
    monkeypatch.setattr(jobs, "have_ed_token", lambda: True)
    monkeypatch.setattr(location, "first_run", lambda: False)
    monkeypatch.setattr(browser_login, "session_ok", lambda: True)
    monkeypatch.setattr(cli, "choose_courses", lambda **kw: None)
    monkeypatch.setattr(cli, "_yes", lambda *a, **kw: False)
    cli.cmd_setup(cli.build_parser().parse_args(["setup", "--no-ed"]))
    assert saved == {"use_ed": False}
