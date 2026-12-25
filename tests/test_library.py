import http.cookiejar
import re
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import pytest

from woban import content_index as CI, edlib, library, moodlelib
from woban.lessons import ensure_lessons_schema


def request(url, headers=None, data=None, opener=None):
    req = urllib.request.Request(url, data=data, headers=headers or {})
    open_fn = opener.open if opener is not None else urllib.request.urlopen
    try:
        response = open_fn(req, timeout=5)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        return response.status, response.headers, response.read()


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


@pytest.fixture
def server(tmp_path, monkeypatch):
    files = tmp_path / "files"
    (files / "FIT2102" / "Week 07").mkdir(parents=True)
    (files / "FIT2102" / "Week 07" / "slides.txt").write_text("functional programming", encoding="utf-8")
    (files / "FIT2102" / "removed.txt").write_text("old", encoding="utf-8")
    (files / "unregistered-secret.txt").write_text("not for download", encoding="utf-8")
    monkeypatch.setattr(library, "DATA_DIR", tmp_path)
    monkeypatch.setattr(library, "ED_DB", tmp_path / "ed.db")
    monkeypatch.setattr(moodlelib, "DATA_DIR", tmp_path)
    monkeypatch.setattr(CI, "FILES_DIR", files)
    conn = moodlelib.db_connect(tmp_path / "moodle.db")
    conn.execute("INSERT INTO courses (id,code,folder) VALUES (1,'FIT2102','Programming paradigms')")
    for path, gone in (("FIT2102/Week 07/slides.txt", None), ("FIT2102/removed.txt", "gone")):
        conn.execute("INSERT INTO files (course_id,source,path,size,title,section,synced_at,removed_at) VALUES (1,?,?,22,?,'Week 07','now',?)",
                     (path, path, '<script>alert(1)</script>', gone))
    conn.commit()
    conn.close()
    srv = library.make_server(0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    base = f"http://127.0.0.1:{srv.server_port}"
    # Exchange the one-time bootstrap link once for the authenticated session cookie.
    status, _, _ = request(library.auth_url(srv), opener=opener)
    assert status == 200
    try:
        yield base, files, tmp_path, opener, srv
    finally:
        srv.shutdown()
        srv.server_close()


def test_a_refused_request_still_gets_its_answer(server):
    """拒绝时不读它带来的内容。对方也要看得到回的是什么，不能只看到“连接中断”。"""
    with socket.create_connection(("127.0.0.1", server[-1].server_port), timeout=5) as link:
        link.sendall(b"POST / HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: 5\r\n\r\n")
        time.sleep(0.2)                                                              # 服务早就回完话了，内容才到
        link.sendall(b"a=1&b")
        time.sleep(0.2)
        answer = b"".join(iter(lambda: link.recv(65536), b""))
    assert answer.startswith(b"HTTP/1.0 405 ")


def test_library_groups_filters_and_escapes_titles(server):
    base, _, _, opener, _ = server
    status, headers, body = request(base + "/?course=FIT2102&q=Week+07", opener=opener)
    assert status == 200 and b"FIT2102" in body and b"Week 07" in body
    assert b"&lt;script&gt;" in body and b"<script>" not in body
    assert b"removed.txt" not in body and b"unregistered-secret" not in body
    assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
    assert b"No matching files" in request(base + "/?q=missing", opener=opener)[2]


def test_library_download_only_registered_active_files(server):
    base, _, _, opener, _ = server
    path = urllib.parse.quote("FIT2102/Week 07/slides.txt")
    status, headers, body = request(base + "/download?path=" + path, opener=opener)
    assert status == 200 and body == b"functional programming"
    assert headers["Content-Disposition"].startswith("attachment;")
    assert headers["X-Content-Type-Options"] == "nosniff"
    for rel in ("../secrets/moodle-cookie", "FIT2102/removed.txt", "unregistered-secret.txt", "/etc/passwd"):
        assert request(base + "/download?" + urllib.parse.urlencode({"path": rel}), opener=opener)[0] == 404


def test_library_refuses_rebinding_cross_origin_and_writes(server):
    base, _, _, opener, _ = server
    for headers in ({"Host": "evil.example"}, {"Origin": "https://evil.example"}, {"Sec-Fetch-Site": "cross-site"}):
        assert request(base + "/", headers)[0] == 403
        assert request(base + "/auth?token=x", headers)[0] == 403
    assert request(base + "/", data=b"submit=1", opener=opener)[0] == 405
    assert request(base + "/?offset=not-a-number", opener=opener)[0] == 400


def test_ed_lesson_files_are_in_the_same_library(server, monkeypatch):
    base, _, temp, opener, _ = server
    ed_files = temp / "ed-files"
    ed_files.mkdir()
    pdf = ed_files / "reading.pdf"
    pdf.write_bytes(b"fake PDF fixture")
    monkeypatch.setattr(CI, "ED_FILES_DIR", ed_files)
    conn = edlib.db_connect(temp / "ed.db")
    ensure_lessons_schema(conn)
    conn.execute("INSERT INTO courses(id,code,name,tracked) VALUES (2,'FIT2109','Workshop',1)")
    conn.execute("INSERT INTO lessons(id,course_id,title,status) VALUES (7,2,'W3 Pre-Class','unattempted')")
    conn.execute("INSERT INTO lesson_files (lesson_id,type,title,local_path) VALUES (7,'pdf','Reading',?)", (str(pdf),))
    conn.commit()
    conn.close()
    assert b"FIT2109" in request(base + "/", opener=opener)[2]
    assert request(base + "/download?path=ed%3Areading.pdf", opener=opener)[2] == b"fake PDF fixture"


def test_library_refuses_symlinks_outside_files(server):
    base, files, temp, opener, _ = server
    outside = temp / "secret.txt"
    outside.write_text("private", encoding="utf-8")
    path = files / "FIT2102/Week 07/slides.txt"
    path.unlink()
    try:
        path.symlink_to(outside)
    except OSError:
        pytest.skip("Symlinks unavailable")
    assert request(base + "/download?path=FIT2102/Week%2007/slides.txt", opener=opener)[0] == 404


def test_library_bootstrap_token_sets_httponly_cookie_and_burns_after_one_use():
    srv = library.make_server(0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    try:
        # Unauthenticated access is blocked before /auth exchange.
        assert request(base + "/")[0] == 401
        assert request(base + "/download?path=x")[0] == 401
        assert request(base + "/export?course=1")[0] == 401
        assert request(base + "/auth?token=wrong")[0] == 401

        # HEAD probes must not burn the one-time token.
        head_req = urllib.request.Request(library.auth_url(srv), method="HEAD")
        with pytest.raises(urllib.error.HTTPError) as head_err:
            urllib.request.urlopen(head_req, timeout=5)
        assert head_err.value.code == 405

        no_redir = urllib.request.build_opener(_NoRedirect())
        status, headers, _ = request(library.auth_url(srv), opener=no_redir)
        assert status == 302 and headers["Location"] == "/"
        cookie = headers["Set-Cookie"]
        assert "monash_library_session=" in cookie
        assert "HttpOnly" in cookie and "SameSite=Strict" in cookie

        # Replay of the same bootstrap token without session cookie is refused.
        assert request(library.auth_url(srv))[0] == 401

        # Authenticated cookie grants access; an expired token is rejected.
        cookie_val = cookie.split(";", 1)[0]
        assert request(base + "/", headers={"Cookie": cookie_val})[0] == 200
    finally:
        srv.shutdown()
        srv.server_close()

    expired = library.make_server(0, bootstrap_ttl_s=0.0)
    threading.Thread(target=expired.serve_forever, daemon=True).start()
    try:
        time.sleep(0.01)
        assert request(library.auth_url(expired))[0] == 401
    finally:
        expired.shutdown()
        expired.server_close()


@pytest.fixture
def two_units(server):
    base, files, temp, opener, srv = server
    conn = moodlelib.db_connect(temp / "moodle.db")
    conn.execute("INSERT INTO courses (id,code,folder) VALUES (2,'FIT2109','FIT2109 Workshop (S2 2026)')")
    for i, path in enumerate(("FIT2109/Week 03 - Editors/notes.pdf", "FIT2109/Assessments/Brief.pdf", "FIT2109/Week 10 - Testing/lab.pdf",
                              "FIT2109/outline.pdf")):
        conn.execute("INSERT INTO files (course_id,source,path,size,title,section,synced_at) VALUES (2,?,?,2300000,?,'1. Written','now')",
                     (f"b{i}", path, path.rsplit("/", 1)[-1]))
    conn.commit()
    conn.close()
    return base, opener


def test_library_opens_as_one_folder_for_each_unit(two_units):
    base, opener = two_units
    body = request(base + "/", opener=opener)[2].decode()
    assert "/download?" not in body and "Week" not in body and body.count('class="pack"') == 2     # 先只看到课，不是一大片数字
    assert 'href="/?course=FIT2109"><b>FIT2109</b><span>Workshop</span><small>4 files</small></a>' in body       # 名字不带学期
    assert '<b>FIT2102</b><span>Programming paradigms</span><small>1 file</small></a>' in body
    assert '<option value="FIT2109">FIT2109 Workshop</option>' in body


def test_library_unit_shows_its_folders_with_weeks_by_number(two_units):
    base, opener = two_units
    unit = request(base + "/?course=FIT2109", opener=opener)[2].decode()
    assert [(name, shown) for name, *_, shown in _folders(unit)] == [
        ("Not in a week", False), ("Assessments", False), ("Week 3", False), ("Week 10", False)]
    assert "PDF 2.3 MB" in unit and '<a href="/">← All units</a>' in unit
    assert "No matching files" in request(base + "/?course=FIT2199", opener=opener)[2].decode()


def test_library_with_one_unit_opens_it_right_away(server):
    base, _, _, opener, _ = server
    body = request(base + "/", opener=opener)[2].decode()
    assert "/download?path=FIT2102%2FWeek+07%2Fslides.txt" in body and "All units</a>" not in body


def test_library_speaks_the_browser_language(two_units):
    base, opener = two_units
    zh = request(base + "/?course=FIT2109", {"Accept-Language": "zh-CN,zh;q=0.9"}, opener=opener)[2].decode()
    assert "第 3 周" in zh and "Week 3<" not in zh and 'lang="zh-CN"' in zh
    status, _, body = request(base + "/download?path=x", {"Accept-Language": "zh"}, opener=opener)
    assert status == 404 and "找不到这个文件" in body.decode()
    status, _, body = request(base + "/auth?token=wrong")
    assert status == 401 and b"monash library" in body
    for words in (library.WORDS, library.NOTICES):
        assert set(words["zh"]) == set(words["en"])


def test_library_pages_forward_and_back(monkeypatch):
    rows = [{"path": f"FIT2102/Week 01/f{i:03}.txt", "title": f"f{i:03}", "course": "FIT2102", "section": "", "bytes": 1,
             "name": "", "week": 1, "group": "Week 01"} for i in range(450)]
    first, middle, last = (library.page(rows, "f", course="FIT2102", offset=n) for n in (0, 200, 400))
    assert "Next</a>" in first and "Previous</a>" not in first and first.count("<li>") == 200
    assert "offset=400" in middle and 'href="/?q=f&amp;course=FIT2102">Previous' in middle
    assert "Next</a>" not in last and "offset=200" in last and last.count("<li>") == 50
    assert "No files yet" in library.page([])
    assert library.page(rows, course="FIT2102").count("<li>") == 450                 # 不搜索时都收在文件夹里，不分页


def _row(path, title, week=None, group="Assessments", **extra):
    return {"path": f"FIT2102/{group}/{path}", "title": title, "course": "FIT2102", "section": "", "bytes": 1, "name": "", "week": week, "group": group, **extra}


def _folders(page):
    """页面上的文件夹：(名字, 几个文件, 开着没有)，按先后顺序。"""
    found = re.findall(r'<details class="folder(?: sub)?" id="(f[0-9a-f]{8})"( open)?><summary>(.*?)</summary>', page)
    assert len({key for key, _, _ in found}) == len(found)                           # 每个文件夹有自己的 id，才记得住开着哪些
    return [(*filter(None, re.split(r"<[^>]+>", name)), bool(shown)) for _, shown, name in found]


def test_files_are_put_away_in_folders():
    rows = [_row("Specification.pdf", "Assignment 1"), _row("Rubric.pdf", "Assignment 1"), _row("Sample exam.pdf", "Sample exam"),
            _row("Slides.pdf", "Slides", 3, "Week 03 - Loops"), _row("Notes.pdf", "Notes", 3, "Week 03 - Loops")]
    page = library.page(rows, course="FIT2102")
    assert _folders(page) == [("Assessments", "3 files", False), ("Assignment 1", "2 files", False), ("Week 3", "Loops", "2 files", False)]
    inside = page.split("Assignment 1</span>")[1]
    assert "<span>Specification.pdf</span>" in inside and inside.count("Assignment 1") == 0      # 名字写在文件夹上，里面只写文件名
    week = library.page(rows[3:], course="FIT2102")
    assert _folders(week) == [("Week 3", "Loops", "2 files", True)]                  # 只有一个文件夹时直接打开
    assert all(shown for *_, shown in _folders(library.page(rows, "rubric")))        # 搜到的不能藏在文件夹里


def test_chapters_of_an_ed_lesson_become_folders():
    ed = {"ed_course": 10, "group": "Ed"}
    rows = [_row(f"{n}.md", title, section="Ed · Course book", **ed) for n, title in
            enumerate(("1 Data", "1.1 Types of data", "1.2 Storage", "2 Models", "2.1 Linear models", "3 Resources"))]
    rows += [_row(f"slides{n}.pdf", "Slides", section=f"Ed · Lesson {n}", **ed) for n in (1, 2)]
    page = library.page(rows, course="FIT2102")
    assert _folders(page) == [("Ed", "8 files", True), ("1 Data", "3 files", False), ("2 Models", "2 files", False)]
    loose = page.rsplit("</details></li>", 1)[1]
    assert "3 Resources" in loose and "Ed · Lesson 1" in loose and "Ed · Lesson 2" in loose      # 不同课里同名的文件不能混成一份
