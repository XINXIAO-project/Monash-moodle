"""自动同步每小时一次，平时只问有必要问的活动，隔三个小时才整个看一遍。都用编造的数据，不联网。"""
import pytest
from test_moodle_content import BASE, FakeMoodle, cm, env  # noqa: F401
from test_whats_new import clock, moodle, resource, unit  # noqa: F401

from woban import content_index, jobs, syncer

SECTION = BASE + "/course/section.php?id=1"


@pytest.fixture
def seldom(monkeypatch):
    """整门看一遍的时候还没到。"""
    monkeypatch.setattr(syncer, "WHOLE_HOURS", 1000)


def test_the_hourly_sync_only_asks_about_what_may_have_changed(unit, seldom):  # noqa: F811
    con, files, sync, new = unit
    a, b = resource(1, "a.pdf", b"a"), resource(2, "b.pdf", b"b")
    sync(moodle(a, b), quick=True)                                           # 第一次总是整门看
    calm = moodle(a, b)
    sync(calm, quick=True)
    assert calm.requests == []
    c = resource(3, "c.pdf", b"c")
    more = moodle(a, b, c)
    sync(more, quick=True)
    assert new() == ["c.pdf"] and not any("id=1&" in url or "id=2&" in url for url in more.requests)
    better = resource(3, "c.pdf", b"better", rev=2)                          # 刚传的文件换了一版，下一轮就知道
    sync(moodle(a, b, better), quick=True)
    assert next(files.rglob("c.pdf")).read_bytes() == b"better"


def test_everything_is_looked_at_again_after_three_hours(unit):  # noqa: F811
    con, files, sync, new = unit
    a, gone = resource(1, "a.pdf", b"first"), resource(2, "gone.pdf", b"x")
    sync(moodle(a, gone), quick=True)
    second = resource(1, "a.pdf", b"second", rev=2)
    removed = lambda: con.execute("SELECT removed_at FROM files WHERE cmid=2").fetchone()[0]  # noqa: E731
    for _ in range(2):
        sync(moodle(second), quick=True)
        assert next(files.rglob("a.pdf")).read_bytes() == b"first" and removed() is None
    sync(moodle(second), quick=True)
    assert next(files.rglob("a.pdf")).read_bytes() == b"second" and removed()
    sync(moodle(resource(1, "a.pdf", b"third", rev=3)))                      # 自己点的同步不用等
    assert next(files.rglob("a.pdf")).read_bytes() == b"third"


def test_what_did_not_work_is_tried_again_an_hour_later(unit, seldom):  # noqa: F811
    con, files, sync, new = unit
    a, b = resource(1, "a.pdf", b"a"), resource(2, "b.pdf", b"b")
    broken = moodle(a, b)
    broken.data = {url: body for url, body in broken.data.items() if body == b"a"}
    assert len(sync(broken, quick=True).errors) == 1
    fixed = moodle(a, b)
    stats = sync(fixed, quick=True)
    assert (stats.downloaded, stats.errors, new()) == (1, [], []) and not any("id=1&" in url for url in fixed.requests)
    calm = moodle(a, b)
    sync(calm, quick=True)
    assert calm.requests == []


def test_a_page_that_did_not_open_is_opened_again(unit, seldom, monkeypatch):  # noqa: F811
    con, files, sync, new = unit
    broken = moodle(resource(1, "a.pdf", b"a"))
    monkeypatch.setattr(broken, "html", lambda url: 1 / 0)
    assert len(sync(broken, quick=True).errors) == 1
    fixed = moodle(resource(1, "a.pdf", b"a"))
    sync(fixed, quick=True)
    assert SECTION in fixed.requests


def test_a_new_label_and_a_deleted_file(unit, seldom):  # noqa: F811
    """标签没有自己的网页，附件只在那一节的网页上。自己删掉的课件照样补回来，也不算新的。"""
    con, files, sync, new = unit
    a, b = resource(1, "a.pdf", b"a"), resource(2, "b.pdf", b"b")
    sync(moodle(a, b), quick=True)
    next(files.rglob("a.pdf")).unlink()
    url = f"{BASE}/pluginfile.php/5/mod_label/intro/tips.pdf"
    client = moodle(a, b)
    client.cms.append({**cm("label", 5, "Tips"), "url": None})
    client.pages[SECTION] = f'<ul><li class="activity label" data-id="5"><a href="{url}">Tips</a></li></ul>'
    client.data[url] = b"tips"
    sync(client, quick=True)
    assert next(files.rglob("tips.pdf")).read_bytes() == b"tips" and next(files.rglob("a.pdf")).read_bytes() == b"a"
    assert new() == ["tips.pdf"] and not any("id=2&" in x for x in client.requests)


def test_new_settings_apply_to_every_activity(unit, seldom, monkeypatch):  # noqa: F811
    con, files, sync, new = unit
    items = resource(1, "a.pdf", b"a"), resource(2, "b.zip", b"b")
    monkeypatch.setattr(syncer, "load_settings", lambda: {"skip_types": "archives"})
    sync(moodle(*items), quick=True)
    assert not list(files.rglob("b.zip"))
    monkeypatch.setattr(syncer, "load_settings", dict)
    sync(moodle(*items), quick=True)
    assert list(files.rglob("b.zip"))


def test_a_scan_is_not_a_failed_sync(tmp_path, monkeypatch):
    """扫描件里没有文字。每次同步都说有几项没成功，再重新翻一遍整个文件，都没有用。"""
    monkeypatch.setattr(jobs, "STATUS_FILE", tmp_path / "status.json")
    monkeypatch.setattr(jobs, "LOCK_FILE", tmp_path / "sync.lock")
    monkeypatch.setattr(jobs, "have_ed_token", lambda: False)
    monkeypatch.setattr(jobs, "load_settings", lambda: {"use_ed": False})
    asked = []
    monkeypatch.setattr(jobs, "sync_moodle", lambda log, **how: asked.append(how["quick"]) or {"errors": 0})
    from woban import moodlelib
    monkeypatch.setattr(jobs, "db_connect", lambda: moodlelib.db_connect(tmp_path / "m.db"))
    monkeypatch.setattr(content_index, "FILES_DIR", tmp_path / "files")
    monkeypatch.setattr(content_index, "ED_FILES_DIR", tmp_path / "no-ed")
    monkeypatch.setattr(content_index, "_removed", set)
    (tmp_path / "files").mkdir()
    (tmp_path / "files" / "scan.pdf").write_bytes(b"%PDF-1.4")
    opened = []
    monkeypatch.setattr(content_index, "extract", lambda p: opened.append(p.name) or [])
    for quick in (True, False):
        status = jobs.sync_all(log=lambda *_: None, quick=quick)
        assert status["sync_state"] == "complete" and status["last_complete_sync"] and status["index"]["failed"] == 1
    assert opened == ["scan.pdf"] and asked == [True, False]
    (tmp_path / "files" / "scan.pdf").write_bytes(b"%PDF-1.4 with text now")
    monkeypatch.setattr(content_index, "extract", lambda p: [("p.1", "monads")])
    assert jobs.sync_all(log=lambda *_: None)["index"]["failed"] == 0
