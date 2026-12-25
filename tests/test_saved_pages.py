"""课件里只放老师上传的文件：网页上的文字、讲义网页和链接清单默认不存成 md。全是编造的，不联网。"""
import json

import pytest
from test_ed_export import FakeEd, _paths, ed  # noqa: F401
from test_moodle_content import BASE, FakeMoodle, cm, env, run  # noqa: F401
from test_webnotes import HTML, _setup

from woban import content_index as CI, edexport, jobs, lesson_reader, lessons as L, library, paths, syncer, webnotes

LINKS = '<a href="https://example.edu/notes">Notes</a>'


def moodle():
    page, assign, book = cm("page", 1, "Welcome"), cm("assign", 2, "Report"), cm("book", 3, "Guide")
    file, notes = cm("resource", 4, "Slides"), cm("resource", 5, "Readme")
    pdf, md = f"{BASE}/pluginfile.php/4/mod_resource/content/1/slides.pdf", f"{BASE}/pluginfile.php/5/mod_resource/content/1/readme.md"
    client = FakeMoodle([page, assign, book, file, notes], {
        page["url"]: f'<main id="region-main"><div class="generalbox">Hello {LINKS}<img src="{BASE}/pluginfile.php/1/mod_page/content/1/a.png"></div></main>',
        assign["url"]: '<main><div id="intro">Write a report</div></main>'}, {pdf: b"%PDF-1.4", md: b"# From the teacher"})
    plain = client.resolve
    client.resolve = lambda url: plain({file["url"]: pdf, notes["url"]: md}.get(url.replace("&redirect=1", ""), url))
    return client


def listed(con):
    return {r[0].rsplit("/", 1)[-1] for r in con.execute("SELECT path FROM files WHERE removed_at IS NULL")}


def sync(env):  # noqa: F811
    con, files = env
    if not paths.keep_pages():
        syncer.set_pages_aside(con)
    s = run(env, moodle())
    syncer.write_links_md(con, 1, s.root)
    return s, {p.name for p in files.rglob("*") if p.is_file()}


def test_only_uploaded_files_are_saved(env, monkeypatch):  # noqa: F811
    con, files = env
    monkeypatch.setattr(CI, "FILES_DIR", files)
    _, on_disk = sync(env)
    assert on_disk == {"slides.pdf", "readme.md"} == listed(con)                              # 老师自己传的 md 照样收
    assert [r[0] for r in con.execute("SELECT url FROM links")] == ["https://example.edu/notes"]   # 链接还记着
    assert {f["title"].rsplit("/", 1)[-1] for f in CI.candidates()} == on_disk


def test_pages_saved_before_leave_the_list_but_not_the_disk(env, monkeypatch):  # noqa: F811
    con, files = env
    monkeypatch.setattr(CI, "FILES_DIR", files)
    monkeypatch.setattr(CI, "_removed", lambda: {r[0] for r in con.execute("SELECT path FROM files WHERE removed_at IS NOT NULL")})
    with monkeypatch.context() as m:
        m.setenv("WOBAN_SAVE_PAGES", "1")
        _, before = sync(env)
        assert {"Welcome.md", "Report.md", "links.md"} <= before and "Welcome.md" in listed(con)
    s, after = sync(env)
    assert {"Welcome.md", "Report.md", "links.md"} <= after                                   # 文件不替用户删
    assert listed(con) == {"slides.pdf", "readme.md"} == {f["title"].rsplit("/", 1)[-1] for f in CI.candidates()}
    monkeypatch.setenv("WOBAN_SAVE_PAGES", "1")                                              # 又打开
    sync(env)
    assert {"Welcome.md", "Report.md"} <= listed(con)


def test_web_notes_come_back_when_wanted_again(tmp_path, monkeypatch):
    con = _setup(tmp_path, monkeypatch)
    monkeypatch.setattr(syncer, "FILES_DIR", tmp_path / "files")
    asked = []
    get = lambda url, etag, lm: asked.append(url) or {"status": "ok", "html": HTML.replace("is handy", "is handy " * 40), "etag": None, "last_modified": None}  # noqa: E731
    webnotes.sync(con, log=lambda _: None, fetcher=get)
    note = next((tmp_path / "files").rglob("*.md"))
    syncer.set_pages_aside(con)
    assert not listed(con) and note.exists()
    webnotes.sync(con, log=lambda _: None, fetcher=get)
    assert listed(con) == {note.name} and len(asked) == 1                                     # 副本还在，不用再抓
    note.unlink()
    webnotes.sync(con, log=lambda _: None, fetcher=get)
    assert note.exists() and len(asked) == 2


def test_ed_pages(ed, monkeypatch):  # noqa: F811
    conn, files, _, client = ed
    monkeypatch.setenv("WOBAN_SAVE_PAGES", "1")
    L.sync_lessons(conn, client, 4242, log=lambda m: None)
    old = files / _paths(conn)["Instructions"]
    monkeypatch.delenv("WOBAN_SAVE_PAGES")
    L.sync_lessons(conn, client, 4242, log=lambda m: None)
    got = _paths(conn)
    assert got["Instructions"] is None and got["Workshop 3 Slides.pdf"] and got["starter.zip"] and old.exists()
    monkeypatch.setattr(CI, "FILES_DIR", files / "none")
    monkeypatch.setattr(CI, "_ed_labels", lambda: {p: ("FIT2109", p, None) for p in got.values() if p})
    assert {f["path"].rsplit(".", 1)[-1] for f in CI.candidates()} == {"pdf", "zip"}
    monkeypatch.setattr(lesson_reader, "ED_FILES_DIR", files)
    text = lesson_reader.lesson_markdown(conn, "FIT2109", "Workshop")["markdown"]
    assert "在 Ed 上看：https://edstem.org/" in text and "没有能读的内容" not in text
    assert [m["reason"] for m in edexport.plan(conn, "FIT2109")["missing"] if m["title"] == "Instructions"] == [edexport.NOT_SAVED]


def test_materials_only_always_keeps_them(monkeypatch):
    assert not paths.keep_pages({}) and paths.keep_pages({"materials_only": True}) and paths.keep_pages({"save_pages": True})
    assert paths.DEFAULTS["save_pages"] is False


@pytest.mark.parametrize("on", (False, True))
def test_the_whole_sync(monkeypatch, tmp_path, on):
    """sync_all 只在要的时候去抓讲义网页。"""
    asked = []
    monkeypatch.setattr(jobs, "STATUS_FILE", tmp_path / "status.json")
    monkeypatch.setattr(jobs, "have_ed_token", lambda: False)
    monkeypatch.setattr(jobs, "sync_moodle", lambda *a, **k: {})
    monkeypatch.setattr(webnotes, "sync", lambda con, log: asked.append(1) or {})
    monkeypatch.setenv("WOBAN_SAVE_PAGES", "1" if on else "0")
    jobs.sync_all(log=lambda *a: None)
    assert bool(asked) is on and ("web_notes" in json.loads((tmp_path / "status.json").read_text(encoding="utf-8"))) is on


def test_the_library_does_not_list_them(monkeypatch, tmp_path):
    from woban import moodlelib
    monkeypatch.setattr(library, "DATA_DIR", tmp_path)
    con = moodlelib.db_connect(tmp_path / "moodle.db")
    con.execute("INSERT INTO courses (id, code, folder, fullname, tracked) VALUES (7, 'FIT2102', 'U', 'x', 1)")
    for source, path in (("md:page:1", "U/Week 01/Welcome.md"), ("web:https://example.edu", "U/Course notes (web)/Notes.md"), ("https://example.edu/a", "U/Week 01/Slides.pdf")):
        con.execute("INSERT INTO files (course_id, source, path, size, title, synced_at) VALUES (7, ?, ?, 1, 'x', 'now')", (source, path))
    syncer.set_pages_aside(con)
    con.close()
    assert [r["path"] for r in library.catalog()] == ["U/Week 01/Slides.pdf"]
