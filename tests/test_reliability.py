"""故障分类、旧索引、并发状态、重复导出和恢复：全部使用合成数据。"""
import json
import os
import sqlite3
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from email.message import Message
from pathlib import Path
from types import SimpleNamespace

import pytest

from woban import changes, content_index as CI, export, jobs, local_state
from woban import moodlelib as ML, paths, textextract
from woban import mcp_server as M


@pytest.mark.parametrize("status", [403, 429, 500, 502, 503, 504])
def test_server_errors_do_not_request_login(status, monkeypatch):
    client = ML.MoodleClient(jar={"MoodleSession": "synthetic"}, persist=False)
    client._sesskey = "synthetic"
    monkeypatch.setattr(client, "_request", lambda *a, **k: ML.Response(status, "", {}, b"<html>Unavailable</html>"))
    with pytest.raises(ML.MoodleError):
        client.call("core_session_time_remaining")


def test_confirmed_auth_failure_still_requests_login(monkeypatch):
    client = ML.MoodleClient(jar={}, persist=False)
    client._sesskey = "synthetic"
    body = json.dumps([{"error": True, "exception": {"errorcode": "invalidsesskey"}}]).encode()
    monkeypatch.setattr(client, "_request", lambda *a, **k: ML.Response(200, "", {}, body))
    with pytest.raises(ML.MoodleAuthError):
        client.time_remaining()


def test_read_ajax_retries_503_with_retry_after(monkeypatch):
    client = ML.MoodleClient(jar={}, persist=False)
    client._sesskey = "synthetic"
    h = Message()
    h["Retry-After"] = "4"
    responses = iter([ML.Response(503, "", h, b"no"), ML.Response(200, "", h, b'[{"data":{"timeremaining":42}}]')])
    monkeypatch.setattr(client, "_request_once", lambda *a, **k: next(responses))
    waits = []
    monkeypatch.setattr(ML.time, "sleep", waits.append)
    assert client.time_remaining() == 42
    assert waits == [4]


def test_form_posts_are_not_replayed_and_get_retries_are_bounded(monkeypatch):
    client = ML.MoodleClient(jar={}, persist=False)
    calls = []
    monkeypatch.setattr(client, "_request_once", lambda *a, **k: calls.append(k) or ML.Response(503, "", {}, b"no"))
    monkeypatch.setattr(ML.time, "sleep", lambda _: None)
    client._request("https://synthetic.invalid/form", data=b"form")
    assert len(calls) == 1
    client._request("https://synthetic.invalid/read")
    assert len(calls) == 4


def test_moodle_retry_limit_includes_network_errors(monkeypatch):
    client = ML.MoodleClient(jar={}, persist=False)
    outcomes = iter([OSError(), ML.Response(503, "", {"Retry-After": "3"}), TimeoutError()])

    def request(*args, **kwargs):
        result = next(outcomes)
        if isinstance(result, Exception):
            raise result
        return result

    waits = []
    monkeypatch.setattr(client, "_request_once", request)
    monkeypatch.setattr(ML.time, "sleep", waits.append)
    with pytest.raises(TimeoutError):
        client.get("/read")
    assert waits == [1, 3]


@pytest.mark.parametrize("operation", ["get", "post", "resolve", "download", "call"])
def test_moodle_redirect_checks_login_before_following(operation, monkeypatch, tmp_path):
    client = ML.MoodleClient(jar={}, persist=False)
    client._sesskey = "synthetic"
    responses = iter([ML.Response(303, "", {}, location=ML.BASE_URL + "/login/index.php")])
    monkeypatch.setattr(client, "_request", lambda *a, **kw: next(responses))
    with pytest.raises(ML.MoodleAuthError):
        if operation == "download":
            client.download("/file", tmp_path / "output")
        elif operation == "call":
            client.time_remaining()
        else:
            getattr(client, operation)("/read")
    assert not (tmp_path / "output").exists()


def indexed(tmp_path, monkeypatch):
    p = tmp_path / "FIT0000" / "a.md"
    p.parent.mkdir()
    p.write_text("old assignment requirements")
    monkeypatch.setattr(CI, "FILES_DIR", tmp_path)
    monkeypatch.setattr(CI, "ED_FILES_DIR", tmp_path / "no-ed")
    monkeypatch.setattr(CI, "_removed", lambda: set())
    con = sqlite3.connect(":memory:")
    CI.index(con)
    return p, con


def test_failed_reindex_marks_old_results_stale_and_recovers(tmp_path, monkeypatch):
    p, con = indexed(tmp_path, monkeypatch)
    p.write_text("new assignment requirements updated")
    real = CI.extract
    monkeypatch.setattr(CI, "extract", lambda _: (_ for _ in ()).throw(ValueError("broken")))
    stats = CI.index(con)
    assert stats["failed"] == 1 and stats["failures"][0]["path"] == str(p)
    hit = CI.search(con, "old")[0]
    assert hit["stale"] and hit["indexed_at"] and "上次" in hit["warning"]
    monkeypatch.setattr(CI, "extract", real)
    assert CI.index(con)["failed"] == 0
    assert CI.search(con, "old") == []
    assert not CI.search(con, "updated")[0].get("stale")


def test_selective_reindex_keeps_other_documents(tmp_path, monkeypatch):
    p, con = indexed(tmp_path, monkeypatch)
    other = p.parent / "b.md"
    other.write_text("other material")
    CI.index(con)
    p.write_text("replacement assignment")
    assert CI.index(con, only_paths={str(p)})["indexed"] == 1
    assert CI.search(con, "other")


def test_a_new_lock_file_that_is_already_held_is_waited_for(tmp_path):
    """两个一起第一次用这把锁：先到的已经锁上了，后到的看见的还是空文件。要排队等，不能报“没有权限”。"""
    path = tmp_path / "status.lock"
    with open(path, "a+b") as first:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(first.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(first, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(TimeoutError), local_state.file_lock(path, timeout=0.1):
            pass
    with local_state.file_lock(path, timeout=0):                    # 先到的走了，马上就能用
        with pytest.raises(TimeoutError), local_state.file_lock(path, timeout=0):
            pass


def test_status_updates_merge_across_threads(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "STATUS_FILE", tmp_path / "status.json")
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda n: jobs.update_status({str(n): n}), range(40)))
    assert jobs.read_status() == {str(n): n for n in range(40)}
    assert not list(tmp_path.glob("*.tmp"))


def test_status_updates_merge_across_processes(tmp_path):
    code = ("from pathlib import Path; from woban import jobs; import sys; "
            "jobs.STATUS_FILE=Path(sys.argv[1]); jobs.update_status({sys.argv[2]:True})")
    dest = tmp_path / "status.json"
    children = [subprocess.Popen([sys.executable, "-c", code, str(dest), str(n)]) for n in range(5)]
    assert all(p.wait(timeout=30) == 0 for p in children)
    assert json.loads(dest.read_text()) == {str(n): True for n in range(5)}


def test_atomic_write_failure_keeps_previous_data_and_cleans_temp(tmp_path, monkeypatch):
    dest = tmp_path / "state"
    dest.write_text("old")
    monkeypatch.setattr(local_state.os, "replace", lambda *a: (_ for _ in ()).throw(OSError("disk")))
    with pytest.raises(OSError):
        local_state.atomic_write(dest, "new")
    assert dest.read_text() == "old" and list(tmp_path.iterdir()) == [dest]


def test_atomic_write_waits_while_another_program_reads_the_file(tmp_path, monkeypatch):
    """Windows 上杀毒或备份软件正读着旧的那份时，换上新的会被拒绝。"""
    dest, real, tries, waits = tmp_path / "state", local_state.os.replace, [], []

    def busy(a, b):
        tries.append(1)
        if len(tries) < 3:
            raise PermissionError("in use")
        real(a, b)
    monkeypatch.setattr(local_state.os, "replace", busy)
    monkeypatch.setattr(local_state.time, "sleep", waits.append)
    local_state.atomic_write(dest, "new")
    assert dest.read_text() == "new" and len(tries) == 3 and list(tmp_path.iterdir()) == [dest]
    monkeypatch.setattr(local_state.os, "replace", lambda *a: (_ for _ in ()).throw(PermissionError("locked")))
    with pytest.raises(PermissionError):
        local_state.atomic_write(dest, "newer")
    assert dest.read_text() == "new" and list(tmp_path.iterdir()) == [dest] and sum(waits) < 2


@pytest.fixture
def held(monkeypatch):
    """别的程序占着一个文件：前 times 次去读都被拒绝。"""
    real, left = Path.read_text, {}

    def read(self, *a, **k):
        if left.get(self.name, 0) > 0:
            left[self.name] -= 1
            raise PermissionError("in use")
        return real(self, *a, **k)
    monkeypatch.setattr(Path, "read_text", read)
    monkeypatch.setattr(local_state.time, "sleep", lambda s: None)
    return lambda path, times: left.update({path.name: times})


def test_a_file_held_for_a_moment_is_not_an_empty_one(tmp_path, monkeypatch, held):
    """以前当成什么也没存过：桌宠忘了名字和形象，接着一存，就真的没了。"""
    from woban import attendance_session, home, pet
    for module, name in ((paths, "SETTINGS_FILE"), (jobs, "STATUS_FILE"), (pet, "STATE_FILE"), (attendance_session, "STATUS_FILE")):
        monkeypatch.setattr(module, name, tmp_path / f"{module.__name__}.json")
    elsewhere = tmp_path / "location.json"
    elsewhere.write_text(json.dumps({"home": str(tmp_path / "other")}), encoding="utf-8")
    paths.SETTINGS_FILE.write_text('{"browser": "mine"}', encoding="utf-8")
    jobs.STATUS_FILE.write_text('{"last_sync": "2027-01-01"}', encoding="utf-8")
    pet.STATE_FILE.write_text('{"name": "团子", "look": "cat"}', encoding="utf-8")
    attendance_session.STATUS_FILE.write_text('{"status": "ok"}', encoding="utf-8")
    for path in (elsewhere, paths.SETTINGS_FILE, jobs.STATUS_FILE, pet.STATE_FILE, attendance_session.STATUS_FILE):
        held(path, 3)
    assert home.resolve_home({}, elsewhere, tmp_path) == tmp_path / "other"
    assert paths.load_settings()["browser"] == "mine" and jobs.read_status() == {"last_sync": "2027-01-01"}
    assert (pet.load_state()["name"], pet.load_state()["look"]) == ("团子", "cat") and attendance_session.read_status() == {"status": "ok"}


def test_a_sign_in_held_for_a_moment_is_still_a_sign_in(tmp_path, monkeypatch, held):
    """以前 OnTrack 正要换新的登录时碰上，能续期的那一份就丢了，过几天又要重新登录。"""
    from woban import edlib, edquery, ontrack
    monkeypatch.setattr(ML, "COOKIE_FILE", tmp_path / "moodle-cookie")
    monkeypatch.setattr(edlib, "TOKEN_FILE", tmp_path / "ed-token")
    monkeypatch.setattr(edlib, "DATA_DIR", tmp_path)
    monkeypatch.setattr(ontrack, "SESSION_FILE", tmp_path / "ontrack.json")
    monkeypatch.delenv("ED_TOKEN", raising=False)
    ML.save_cookies({"MoodleSession": "made-up"})
    edlib.save_token("made.up")
    (tmp_path / "cursors.json").write_text('{"news": "2027-01-01"}', encoding="utf-8")
    session = {"base_url": "https://ontrack.example.edu", "username": "alice", "access_token": "made-up-1"}
    ontrack.save_stored_session({**session, "refresh_cookies": [{"name": "refresh_token", "value": "made-up"}]})
    for path in (ML.COOKIE_FILE, edlib.TOKEN_FILE, tmp_path / "cursors.json", ontrack.SESSION_FILE):
        held(path, 3)
    assert ML.load_cookies() == {"MoodleSession": "made-up"} and edlib.load_token() == "made.up" and edquery.read_cursor("news") == "2027-01-01"
    assert ontrack.save_stored_session({**session, "access_token": "made-up-2"})["refresh_cookies"]


def test_what_cannot_be_read_is_never_overwritten(tmp_path, monkeypatch, held):
    monkeypatch.setattr(paths, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(jobs, "STATUS_FILE", tmp_path / "status.json")
    for path, save, load in ((paths.SETTINGS_FILE, paths.save_settings, paths.load_settings), (jobs.STATUS_FILE, jobs.update_status, jobs.read_status)):
        save({"browser": "mine"})
        held(path, 10 ** 6)
        assert load().get("browser") != "mine"                       # 读不出来也照样能启动
        with pytest.raises(PermissionError):
            save({"lang": "en"})
        held(path, 0)
        assert load()["browser"] == "mine"
        path.write_text("{broken", encoding="utf-8")                 # 写坏了的，还是可以重新存
        save({"lang": "en"})
        assert load()["lang"] == "en"


def test_what_was_kept_survives_when_the_file_stays_taken(tmp_path, monkeypatch, held):
    """存新的要先看旧的：旧的读不出来就不存。以前当成没有，OnTrack 能续期的登录、别处看到了哪里、导出过哪些文件，就都丢了。"""
    from woban import edlib, edquery, ontrack
    monkeypatch.setattr(ontrack, "SESSION_FILE", tmp_path / "ontrack.json")
    monkeypatch.setattr(edlib, "DATA_DIR", tmp_path)
    session = {"base_url": "https://ontrack.example.edu", "username": "alice", "access_token": "made-up-1"}
    ontrack.save_stored_session({**session, "refresh_cookies": [{"name": "refresh_token", "value": "made-up"}]})
    con = edlib.db_connect(tmp_path / "ed.db")
    con.executescript(edlib.SCHEMA)
    cursors, manifest = tmp_path / "cursors.json", tmp_path / "FIT0000" / ".monash-export-manifest.json"
    cursors.write_text('{"other": "2027-01-01T00:00:00+00:00"}', encoding="utf-8")
    export.write_dir(export.Plan("FIT0000", entries=[("FIT0000/old.md", "old")]), tmp_path)
    newer = export.Plan("FIT0000", entries=[("FIT0000/current.md", "current")])
    for path, save in ((ontrack.SESSION_FILE, lambda: ontrack.save_stored_session({**session, "access_token": "made-up-2"})),
                       (cursors, lambda: edquery.new_activity(con, cursor="cli")), (manifest, lambda: export.write_dir(newer, tmp_path))):
        before = path.read_bytes()
        held(path, 10 ** 6)
        with pytest.raises(PermissionError):
            save()
        assert path.read_bytes() == before
        held(path, 0)
        save()
    con.close()
    assert ontrack.load_stored_session() == {**session, "access_token": "made-up-2", "refresh_cookies": [{"name": "refresh_token", "value": "made-up"}]}
    assert set(json.loads(cursors.read_text(encoding="utf-8"))) == {"other", "cli", "cli:page"}
    assert not (tmp_path / "FIT0000/old.md").exists() and (tmp_path / "FIT0000/current.md").exists()


def test_a_new_sign_in_is_kept_without_looking_at_the_old_one(tmp_path, monkeypatch, held):
    """新的那份自己带着续期用的，就不用等旧的读得出来。"""
    from woban import ontrack
    monkeypatch.setattr(ontrack, "SESSION_FILE", tmp_path / "ontrack.json")
    session = {"base_url": "https://ontrack.example.edu", "username": "alice", "access_token": "made-up-1", "refresh_cookies": [{"name": "refresh_token", "value": "made-up-1"}]}
    ontrack.save_stored_session(session)
    held(ontrack.SESSION_FILE, 10 ** 6)
    renewed = {**session, "access_token": "made-up-2", "refresh_cookies": [{"name": "refresh_token", "value": "made-up-2"}]}
    ontrack.save_stored_session(renewed)
    held(ontrack.SESSION_FILE, 0)
    assert ontrack.load_stored_session() == renewed


def test_threads_that_come_together_get_the_same_one():
    """打开“分数”时四个线程同时去问 Moodle：证书只读一遍，别各读各的。"""
    made = []

    @local_state.once
    def slow():
        made.append(1)
        threading.Event().wait(0.05)
        return object()
    with ThreadPoolExecutor(6) as pool:
        got = list(pool.map(lambda _: slow(), range(6)))
    assert made == [1] and len(set(map(id, [*got, slow()]))) == 1
    assert ML._opener() is ML._opener()


def test_the_pet_keeps_its_name_even_if_the_file_stays_taken(tmp_path, monkeypatch, held):
    from woban import errors, pet
    noted = []
    monkeypatch.setattr(errors, "note", lambda kind, *_: noted.append(kind))
    monkeypatch.setattr(pet, "STATE_FILE", tmp_path / "pet.json")
    pet.save_state({**pet.load_state(), "name": "团子"})
    held(pet.STATE_FILE, 10 ** 6)
    state = pet.load_state()
    assert state["name"] == "" and noted == [PermissionError]
    held(pet.STATE_FILE, 0)
    pet.save_state({**state, "x": 5})
    assert pet.load_state()["name"] == "团子"


def test_a_power_cut_cannot_leave_an_empty_file(tmp_path, monkeypatch):
    """换上去以前，内容要已经在硬盘上了。"""
    done, real = [], os.replace
    monkeypatch.setattr(local_state.os, "fsync", lambda fd: done.append("written"))
    monkeypatch.setattr(local_state.os, "replace", lambda a, b: (done.append("replaced"), real(a, b)))
    local_state.atomic_write(tmp_path / "state", "new")
    assert done == ["written", "replaced"]


def test_directory_export_cleans_only_owned_unmodified_files(tmp_path):
    p = export.Plan("FIT0000", entries=[("FIT0000/old.md", "old"), ("FIT0000/edited.md", "original")])
    export.write_dir(p, tmp_path)
    (tmp_path / "FIT0000/edited.md").write_text("my notes")
    (tmp_path / "FIT0000/personal.md").write_text("personal")
    stats = export.write_dir(export.Plan("FIT0000", entries=[("FIT0000/current.md", "current")]), tmp_path)
    assert not (tmp_path / "FIT0000/old.md").exists()
    assert (tmp_path / "FIT0000/edited.md").read_text() == "my notes"
    assert (tmp_path / "FIT0000/personal.md").read_text() == "personal"
    assert stats["preserved_modified_files"] == ["FIT0000/edited.md"]


def test_directory_export_rejects_escape_and_does_not_trust_manifest(tmp_path):
    (tmp_path / "outside.md").write_text("keep")
    p = export.Plan("FIT0000", entries=[("FIT0000/../outside.md", "replace")])
    with pytest.raises(ValueError):
        export.write_dir(p, tmp_path)
    assert (tmp_path / "outside.md").read_text() == "keep"


def test_old_directory_export_without_manifest_preserves_untracked_files(tmp_path):
    (tmp_path / "FIT0000").mkdir()
    (tmp_path / "FIT0000/legacy.md").write_text("untracked")
    export.write_dir(export.Plan("FIT0000", entries=[("FIT0000/new.md", "new")]), tmp_path)
    assert (tmp_path / "FIT0000/legacy.md").exists()


def test_pdf_extracts_only_selected_pages_and_cache_invalidates(tmp_path, monkeypatch):
    import pypdf
    p = tmp_path / "slides.pdf"
    p.write_bytes(b"synthetic PDF")
    calls = []
    class Page:
        def __init__(self, n):
            self.n = n
        def extract_text(self):
            calls.append(self.n)
            return f"page {self.n}"
    monkeypatch.setattr(pypdf, "PdfReader", lambda _: SimpleNamespace(is_encrypted=False, pages=[Page(i) for i in range(1, 6)]))
    monkeypatch.setattr(paths, "load_settings", lambda: {"pdf_extractor": "pypdf"})
    textextract._pdf_cache.clear()
    assert textextract.pdf_pages(p, 2, 3) == ["page 2", "page 3"]
    assert textextract.pdf_pages(p, 2, 3) == ["page 2", "page 3"]
    assert calls == [2, 3]
    p.write_bytes(b"a different synthetic PDF")
    textextract.pdf_pages(p, 2, 3)
    assert calls == [2, 3, 2, 3]


def test_mcp_pdf_page_numbers_and_invalid_ranges(tmp_path, monkeypatch):
    p = tmp_path / "a.pdf"
    p.write_bytes(b"synthetic")
    monkeypatch.setattr(CI, "resolve_readable", lambda _: p)
    monkeypatch.setattr(textextract, "pdf_pages", lambda path, start, end: ["selected"])
    assert "第 7 页" in M.t_read_file({"path": "a.pdf", "page_start": 7})
    for args in ({"page_start": 0}, {"page_start": -1}, {"page_start": 3, "page_end": 2}, {"page_start": 1, "page_end": 101}):
        with pytest.raises(ValueError):
            M.t_read_file({"path": "a.pdf", **args})


def test_iana_timezone_handles_dst_and_legacy_offset(monkeypatch):
    monkeypatch.setattr(paths, "load_settings", lambda: {"timezone": "Australia/Melbourne", "tz_offset": 8})
    tz = paths.page_timezone()
    assert datetime(2026, 1, 1, tzinfo=tz).utcoffset().total_seconds() == 11 * 3600
    assert datetime(2026, 7, 1, tzinfo=tz).utcoffset().total_seconds() == 10 * 3600
    monkeypatch.setattr(paths, "load_settings", lambda: {"timezone": "", "tz_offset": 9.5})
    assert datetime(2026, 1, 1, tzinfo=paths.page_timezone()).utcoffset().total_seconds() == 9.5 * 3600


def test_changes_baseline_dedup_and_metadata(tmp_path, monkeypatch):
    monkeypatch.setattr(changes, "DB", tmp_path / "changes.db")
    monkeypatch.setattr(changes, "load_settings", lambda: {})
    base = {"key": "a", "fingerprint": "v1", "kind": "assignment", "course": "FIT0000", "title": "A1", "url": "https://example.invalid/a"}
    changes.observe("course", [base])
    assert changes.recent("2000-01-01T00:00:00Z") == []
    changes.observe("course", [{**base, "fingerprint": "v2"}])
    changes.observe("course", [{**base, "fingerprint": "v2"}])
    items = changes.recent("2000-01-01T00:00:00Z")
    assert len(items) == 1 and items[0]["kind"] == "assignment_changed" and items[0]["url"]
    assert "fingerprint" not in items[0]
    changes.observe("course", [])  # 不完整抓取不能制造下架事件
    assert len(changes.recent("2000-01-01T00:00:00Z")) == 1


def test_deadline_changes_have_old_new_time_and_materials_filter(tmp_path, monkeypatch):
    monkeypatch.setattr(changes, "DB", tmp_path / "changes.db")
    monkeypatch.setattr(changes, "load_settings", lambda: {})
    item = dict(id=1, course="FIT0000", name="A1", due="2026-11-01", due_ts=1, source="api")
    changes.deadlines([item])
    changes.deadlines([{**item, "due": "2026-11-02", "due_ts": 2}])
    event = changes.recent("2000-01-01T00:00:00Z")[0]
    assert event["before"] == "2026-11-01" and event["after"] == "2026-11-02"
    monkeypatch.setattr(changes, "load_settings", lambda: {"materials_only": True})
    assert changes.recent("2000-01-01T00:00:00Z") == []


def test_background_network_failure_retries_soon_and_materials_skip(monkeypatch):
    from woban import update_check
    monkeypatch.setattr(update_check, "enabled", lambda: False)
    monkeypatch.setattr(jobs, "hours_since_sync", lambda: 0)
    monkeypatch.setattr(jobs, "update_status", lambda v: None)
    monkeypatch.setattr(M, "load_settings", lambda: {})
    monkeypatch.setattr(M, "start_mail_sync", lambda: None)
    monkeypatch.setattr(M, "start_attendance_work", lambda: None)
    monkeypatch.setattr(jobs, "keepalive", lambda: (_ for _ in ()).throw(OSError("offline")))
    before = M.time.time()
    last = M._background_tick(3600, 1200, 0)
    assert before - 1141 < last < before - 1139
    monkeypatch.setattr(M, "load_settings", lambda: {"materials_only": True})
    assert M._background_tick(3600, 1200, 0) == 0


def test_recovery_only_uses_headless_login_and_cooldown(tmp_path, monkeypatch):
    from woban import browser_login as BL, session_recovery as SR
    profile = tmp_path / "browser-profile"
    (profile / "Default").mkdir(parents=True)
    monkeypatch.setattr(SR, "BROWSER_PROFILE", profile)
    monkeypatch.setattr(jobs, "STATUS_FILE", tmp_path / "status.json")
    calls = []
    def login(**kw):
        calls.append(kw)
        raise BL.LoginFailed("MFA required")
    monkeypatch.setattr(BL, "ensure_login", login)
    for _ in range(2):
        SR._guard.acquire()
        SR._recover(lambda _: None)
    assert len(calls) == 1 and calls[0]["allow_window"] is False
    assert jobs.read_status()["session"]["state"] == "needs_login"


def test_recovery_disabled_in_materials_or_by_setting(monkeypatch):
    from woban import session_recovery as SR
    monkeypatch.setattr(SR, "load_settings", lambda: {"auto_relogin": False})
    assert SR.start(lambda _: None) is False
    monkeypatch.setattr(SR, "load_settings", lambda: {"materials_only": True})
    assert SR.start(lambda _: None) is False


def test_mcp_login_retry_clears_previous_result_and_error(monkeypatch):
    from woban import browser_login

    started = []
    monkeypatch.setattr(M, "_login", {"running": False, "error": "old", "result": {"time_remaining": 42}})
    monkeypatch.setattr(browser_login, "session_ok", lambda: False)
    monkeypatch.setattr(M, "threading", SimpleNamespace(
        Thread=lambda **kwargs: SimpleNamespace(start=lambda: started.append(kwargs["target"]))))
    M.t_login({})
    assert M._login == {"running": True, "error": None, "result": None}
    M.t_login({})
    assert started == [M._run_login]


def test_invalid_cached_timestamp_expires_instead_of_aborting_sync():
    from woban.timestamps import stamp

    for value in (None, "", 123, ["bad"], "bad"):
        assert stamp(value) == 0.0
    assert stamp("2025-01-01T00:00:00.1Z") == 1735689600.1


@pytest.mark.parametrize("previous", [{}, {"sync_state": "complete", "errors": {}, "last_sync": "previous"}])
def test_busy_sync_never_reports_a_new_success_or_overwrites_status(previous, monkeypatch, tmp_path, capsys):
    from woban import cli, desk

    monkeypatch.setattr(jobs, "STATUS_FILE", tmp_path / "status.json")
    monkeypatch.setattr(jobs, "LOCK_FILE", tmp_path / "sync.lock")
    monkeypatch.setattr(desk, "DATA_DIR", tmp_path)
    monkeypatch.setattr(desk, "SYNC_LOG", tmp_path / "sync.log")
    if previous:
        jobs.write_status(previous)
    messages = []
    monkeypatch.setattr(M, "log", messages.append)
    with jobs.sync_lock():
        cli.cmd_sync(cli.build_parser().parse_args(["sync"]))
        output = capsys.readouterr().out
        assert "另一个同步正在进行" in output and "同步完成" not in output
        M._safe_sync()
        assert len(messages) == 1 and "另一个同步正在进行" in messages[0]
        # 即使事先没发现占用，拿锁失败时也不能截断另一个进程的进度。
        desk.SYNC_LOG.write_text("in progress", encoding="utf-8")
        monkeypatch.setattr(jobs, "syncing", lambda: False)
        assert desk.sync() == desk.BUSY
        assert desk.SYNC_LOG.read_text(encoding="utf-8") == "in progress"
    assert jobs.read_status() == previous
    assert jobs.STATUS_FILE.exists() == bool(previous)


def test_desk_opens_log_under_lock_and_releases_it_on_error(monkeypatch, tmp_path):
    from woban import desk

    monkeypatch.setattr(jobs, "STATUS_FILE", tmp_path / "status.json")
    monkeypatch.setattr(jobs, "LOCK_FILE", tmp_path / "sync.lock")
    monkeypatch.setattr(desk, "DATA_DIR", tmp_path)
    monkeypatch.setattr(desk, "SYNC_LOG", tmp_path / "missing" / "sync.log")
    with pytest.raises(FileNotFoundError):
        desk.sync()
    assert not jobs.syncing()

    monkeypatch.setattr(desk, "SYNC_LOG", tmp_path / "sync.log")
    monkeypatch.setattr(jobs, "load_settings", lambda: {"use_ed": False})
    monkeypatch.setattr(jobs, "keep_pages", lambda: False)
    monkeypatch.setattr(jobs, "db_connect", lambda: sqlite3.connect(":memory:"))
    monkeypatch.setattr(CI, "index", lambda con: {"failed": 0})

    def sync(log, *, quick, **kw):
        assert quick and jobs.syncing()
        log("progress", 1)
        return {"errors": 0}

    monkeypatch.setattr(jobs, "sync_moodle", sync)
    assert desk.sync("quick") == 0
    assert desk.SYNC_LOG.read_text(encoding="utf-8").splitlines() == ["progress 1", "更新全文索引"]
    assert not jobs.syncing()


def test_partial_sync_keeps_last_complete_and_targeted_retry(monkeypatch, tmp_path):
    monkeypatch.setattr(jobs, "STATUS_FILE", tmp_path / "status.json")
    monkeypatch.setattr(jobs, "_lock", lambda: True)
    monkeypatch.setattr(jobs, "_unlock", lambda: None)
    monkeypatch.setattr(jobs, "have_ed_token", lambda: True)
    monkeypatch.setattr(jobs, "load_settings", lambda: {"web_notes": False})
    monkeypatch.setattr(jobs, "sync_ed", lambda *a, **kw: {"failed": 1, "failures": [{"thread_id": 7, "course_id": 1}]})
    monkeypatch.setattr(jobs, "sync_moodle", lambda *a, **kw: {"errors": 0})
    monkeypatch.setattr(CI, "index", lambda *a, **kw: {"failed": 0})
    jobs.update_status({"last_complete_sync": "previous", "session": {"alive": True}})
    st = jobs.sync_all(log=lambda _: None)
    assert st["sync_state"] == "partial" and st["last_complete_sync"] == "previous"
    assert st["session"]["alive"]
    calls = []
    monkeypatch.setattr(jobs, "sync_ed", lambda *a, **kw: calls.append(kw) or {"failed": 0, "failures": []})
    monkeypatch.setattr(jobs, "sync_moodle", lambda *a, **kw: pytest.fail("成功的 Moodle 不应重试"))
    monkeypatch.setattr(CI, "index", lambda *a, **kw: pytest.fail("成功的索引不应重试"))
    st = jobs.sync_all(log=lambda _: None, retry_failed=True)
    assert calls == [{"retry_failures": [{"thread_id": 7, "course_id": 1}]}]
    assert st["sync_state"] == "complete"


def test_failed_web_notes_release_database_before_indexing(tmp_path, monkeypatch):
    from woban import webnotes

    closed = []
    monkeypatch.setattr(jobs, "STATUS_FILE", tmp_path / "status.json")
    monkeypatch.setattr(jobs, "LOCK_FILE", tmp_path / "sync.lock")
    monkeypatch.setattr(jobs, "load_settings", lambda: {"use_ed": False})
    monkeypatch.setattr(jobs, "keep_pages", lambda: True)
    monkeypatch.setattr(jobs, "sync_moodle", lambda *a, **kw: {"errors": 0})
    handles = iter(SimpleNamespace(close=lambda n=i: closed.append(n)) for i in range(2))
    monkeypatch.setattr(jobs, "db_connect", lambda: next(handles))

    def fail(*args):
        raise OSError("offline")

    monkeypatch.setattr(webnotes, "sync", fail)
    monkeypatch.setattr(CI, "index", lambda con: {"closed_before_index": list(closed)})
    status = jobs.sync_all(log=lambda _: None)
    assert status["sync_state"] == "partial" and "web_notes" in status["errors"]
    assert status["index"]["closed_before_index"] == [0]
    assert closed == [0, 1]


def test_selective_moodle_retry_never_prunes_other_activities(tmp_path, monkeypatch):
    from woban import syncer
    state = {"cm": [{"id": 1, "sectionnumber": 1}, {"id": 2, "sectionnumber": 1}],
             "section": [{"number": 1, "cmlist": [1, 2]}]}
    c = SimpleNamespace(course_state=lambda _: state)
    con = SimpleNamespace(execute=lambda sql, *a: SimpleNamespace(fetchone=lambda: None) if sql.startswith("SELECT") else pytest.fail("不能清理完整课程状态"))
    sync = syncer.CourseSync(c, con, {"id": 1, "fullname": "FIT0000 Synthetic"}, only_cmids={2})
    monkeypatch.setattr(syncer, "plan_layout", lambda _: SimpleNamespace(folders={1: "Week 1"}, titles={1: "Week 1"}))
    seen = []
    monkeypatch.setattr(sync, "handle_cm", lambda cm, *a: seen.append(cm["id"]))
    monkeypatch.setattr(sync, "scan_section_pages", lambda *a: pytest.fail("不能扫描所有页面"))
    monkeypatch.setattr(sync, "mark_removed", lambda: pytest.fail("不能把未重试的文件标成下架"))
    sync.run()
    assert seen == [2]


def test_ed_failures_are_reported_and_retry_only_fetches_requested_threads(tmp_path, monkeypatch):
    from woban import edlib, edsync
    db = tmp_path / "ed.db"
    real = edlib.db_connect
    monkeypatch.setattr(edsync, "db_connect", lambda: real(db))
    monkeypatch.setattr(edsync, "upsert_courses", lambda con, _: (
        con.execute("INSERT OR IGNORE INTO courses(id,code,tracked) VALUES(1,'FIT0000',1)"), con.commit()))
    monkeypatch.setattr(edsync, "auto_track", lambda *a: None)
    monkeypatch.setattr(edsync, "my_user_id", lambda _: 1)
    monkeypatch.setattr(edlib, "save_thread_state", lambda *a: None)
    monkeypatch.setattr(edsync, "store_thread", lambda *a: (1, 0))
    got = []
    class Client:
        def courses(self):
            return []
        def threads(self, _):
            return [{"id": 1}, {"id": 2}]
        def thread(self, tid):
            got.append(tid)
            raise OSError("synthetic offline")
    result = edsync.sync(client=Client(), log=lambda _: None, only_threads={2})
    assert got == [2] and result["failed"] == 1
    assert result["failures"][0]["thread_id"] == 2
    conn = real(db)
    assert conn.execute("SELECT note FROM runs").fetchone()[0] == "partial"
    conn.close()


def test_session_cookie_rotation_discards_cached_sesskey():
    client = ML.MoodleClient(jar={"MoodleSession": "old"}, persist=False)
    client._sesskey = "stale"
    h = Message()
    h["Set-Cookie"] = "MoodleSession=new; Secure; HttpOnly"
    client._absorb_cookies(h)
    assert client._sesskey is None and client.jar["MoodleSession"] == "new"


def test_staff_reply_change_summary_excludes_student_replies(tmp_path, monkeypatch):
    from woban import edlib
    monkeypatch.setattr(changes, "DB", tmp_path / "changes.db")
    monkeypatch.setattr(changes, "load_settings", lambda: {})
    conn = edlib.db_connect(tmp_path / "ed.db")
    conn.execute("INSERT INTO courses(id,code) VALUES(1,'FIT0000')")
    conn.execute("INSERT INTO replies(id,thread_id,is_staff,text) VALUES(1,7,1,'Original answer')")
    conn.execute("INSERT INTO replies(id,thread_id,is_staff,text) VALUES(2,7,0,'Student answer')")
    changes.staff(conn, 7, 1, "A1 clarification", "https://example.invalid/7", False, "")
    conn.execute("UPDATE replies SET text='Corrected answer' WHERE id=1")
    conn.execute("UPDATE replies SET text='Different student answer' WHERE id=2")
    changes.staff(conn, 7, 1, "A1 clarification", "https://example.invalid/7", False, "")
    items = changes.recent("2000-01-01T00:00:00Z")
    assert len(items) == 1 and items[0]["kind"] == "staff_reply_changed"
    conn.close()
    monkeypatch.setattr(changes, "load_settings", lambda: {"use_ed": False})
    assert changes.recent("2000-01-01T00:00:00Z") == []
    monkeypatch.setattr(changes, "load_settings", lambda: {"use_ed": True})
    assert changes.recent("2000-01-01T00:00:00Z") == items


def test_empty_text_update_removes_old_search_results(tmp_path, monkeypatch):
    p, con = indexed(tmp_path, monkeypatch)
    p.write_text("")
    assert CI.index(con)["failed"] == 0
    assert CI.search(con, "assignment") == []


def test_real_ed_user_list_shape_is_supported_in_change_tracking(tmp_path, monkeypatch):
    from woban import edlib, edsync
    monkeypatch.setattr(changes, "DB", tmp_path / "changes.db")
    monkeypatch.setattr(changes, "load_settings", lambda: {})
    conn = edlib.db_connect(tmp_path / "ed.db")
    conn.execute("INSERT INTO courses(id,code) VALUES(1,'FIT0000')")
    t = {"id": 7, "user_id": 2, "title": "Clarification", "type": "post"}
    full = {"thread": {"content": "<document><paragraph>Original answer</paragraph></document>"},
            "users": [{"id": 2, "name": "Synthetic teacher", "course_role": "staff"}]}
    edsync.store_thread(conn, 1, t, full, "v1")
    full["thread"]["content"] = "<document><paragraph>Corrected answer</paragraph></document>"
    edsync.store_thread(conn, 1, t, full, "v2", prev={"content_hash": "v1"})
    event = changes.recent("2000-01-01T00:00:00Z")[0]
    assert event["kind"] == "staff_post_changed"
    conn.close()


def test_changes_command_json_and_invalid_timezone(monkeypatch, tmp_path, capsys):
    from woban import cli
    monkeypatch.setattr(changes, "DB", tmp_path / "empty.db")
    assert cli.main(["changes", "--days", "7", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == []
    with pytest.raises(ValueError):
        cli.parse_setting("timezone", "Synthetic/Invalid", "")


def test_successful_material_retry_runs_incremental_index(monkeypatch, tmp_path):
    monkeypatch.setattr(jobs, "STATUS_FILE", tmp_path / "status.json")
    monkeypatch.setattr(jobs, "_lock", lambda: True)
    monkeypatch.setattr(jobs, "_unlock", lambda: None)
    monkeypatch.setattr(jobs, "have_ed_token", lambda: False)
    monkeypatch.setattr(jobs, "load_settings", lambda: {"web_notes": False, "use_ed": False})
    jobs.update_status({"moodle": {"errors": 1, "failures": [{"course_id": 1, "cmid": 2}]}, "index": {"failed": 0}})
    monkeypatch.setattr(jobs, "sync_moodle", lambda *a, **k: {"errors": 0})
    called = []
    monkeypatch.setattr(CI, "index", lambda *a, **k: called.append(k) or {"failed": 0})
    assert jobs.sync_all(log=lambda _: None, retry_failed=True)["sync_state"] == "complete"
    assert called == [{}]


@pytest.mark.parametrize("bad", ["[]", "null", "42", '"text"'])
def test_non_object_settings_and_status_json_recover(tmp_path, monkeypatch, bad):
    from woban import paths, jobs
    settings = tmp_path / "settings.json"
    settings.write_text(bad)
    monkeypatch.setattr(paths, "SETTINGS_FILE", settings)
    assert paths.load_settings()["pdf_extractor"] == paths.DEFAULTS["pdf_extractor"]
    monkeypatch.setattr(jobs, "STATUS_FILE", settings)
    assert jobs.read_status() == {}


def test_presentation_total_xml_size_is_bounded(tmp_path, monkeypatch):
    import zipfile
    from woban import textextract
    path = tmp_path / "large.pptx"
    with zipfile.ZipFile(path, "w") as archive:
        for n in (1, 2):
            archive.writestr(f"ppt/slides/slide{n}.xml", '<a:p xmlns:a="urn:a"><a:t>text</a:t></a:p>')
    monkeypatch.setattr(textextract, "OFFICE_XML_MAX", 60)
    with pytest.raises(ValueError, match="总大小"):
        textextract.office_parts(path)


def test_opening_the_pet_does_not_wait_for_the_certificates():
    """读一遍系统里的证书要 0.1 秒，到发第一个请求时再读。"""
    code = "import ssl, sys; ssl.SSLContext.load_default_certs = lambda *a: sys.exit('read too early'); import woban.pet, woban.todo, woban.ontrack, woban.desk_services"
    done = subprocess.run([sys.executable, "-X", "utf8", "-c", code], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr
