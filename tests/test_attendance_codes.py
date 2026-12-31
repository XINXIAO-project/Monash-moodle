"""在 Moodle、Ed 和邮件里找签到码。课、码和帖子全是编造的，不联网。"""
import ast
import contextlib
import sqlite3
from datetime import date, timedelta
from pathlib import Path

import pytest
from test_desk import home, window  # noqa: F401  同一个编造的窗口
from test_desk_services import _quiet, clean, joined, klass  # noqa: F401

from woban import attendance, attendance_evidence as E, content_index, desk_services as DS, edlib, features, jobs, moodlelib

THURSDAY = date(2026, 8, 13)
PAGE = """<html><body><nav>Attendance</nav><main><h2>Week 5</h2>
<div><p>(FIT2109) Attendance code for practical session:</p><p>Thursday (12 PM): ZEBR4</p><p>Thursday (2 PM): OTTER</p>
<p>(FIT2109) Attendance code for tutorial session:</p><p>Thursday (12 PM): HIPPO</p>
<h4>Attendance codes</h4><h4>Thu 4 pm</h4><p>6303: 12ABC</p><p>6304: KOALA</p>
<p>(ETW1001) Attendance code for practical session:</p><p>Thursday (12 PM): WRONG</p></div></main></body></html>"""


def row(at="12:00 PM", session="Practical 01", course="FIT2102", day=THURSDAY):
    return {"id": f"{session}{at}", "course": course, "session": session, "time": at, "date": day.isoformat(), "completed": False,
            "attendanceDate": {"iso": day.isoformat(), "key": day.strftime("%d_%b_%y")}}


def page(week, text):
    return {"course": "FIT2102", "week": week, "url": f"https://example.edu/{week}", "kind": "moodle", "title": f"Week {week}", "text": text}


def text(html=PAGE):
    from woban import webnotes
    return webnotes.html_to_text(html)[1]


CODES = ("FIT2102", "FIT2109")


def test_codes_written_by_weekday():
    noon, four = (3, (12, 0)), (3, (16, 0))
    got = E.by_weekday(text(), CODES)
    assert got == [(*noon, "ZEBR4", "", "practical session"), (3, (14, 0), "OTTER", "", "practical session"), (*noon, "HIPPO", "", "tutorial session"),
                   (*four, "12ABC", "6303", ""), (*four, "KOALA", "6304", "")]                 # 最后那个是别的课的
    assert E.by_weekday("Thursday (12 PM): ZEBR4", CODES) == []                               # 没说是签到码
    assert E.by_weekday("Attendance codes\nThursday, 13 Aug\n12:00PM\nZEBR4", CODES) == []      # 有日期的对着日期认，不在这里猜
    assert E.by_weekday("Attendance codes\nThursday 12 PM\nBring your notes: today", CODES) == []


def test_only_the_newest_week_is_offered_and_it_says_which(monkeypatch):
    old = "Attendance code for practical session:\nThursday (12 PM): STALE"
    sources = [page(4, old), page(5, text()), {**page(None, old.replace("STALE", "UNSUR")), "week": None}]
    got = E.weekly(sources, row(), CODES)
    assert [(c["code"], c["title"], c["confidence"]) for c in got] == [("ZEBR4", "Week 5 · practical session", "review")]
    assert [c["title"] for c in E.weekly(sources, row("4:00 PM"), CODES)] == ["Week 5 · 6303", "Week 5 · 6304"]
    assert E.weekly(sources, row("9:00 AM"), CODES) == [] and E.weekly(sources, row(day=THURSDAY + timedelta(1)), CODES) == []


def test_places_name_where_a_code_may_be():
    def at(kind, n, words):
        return {"course": "FIT2102", "kind": kind, "url": f"https://example.edu/{kind}{n}", "title": f"  {kind}\n{n} ", "text": words}
    says = "The attendance code for today is in the picture"
    sources = [at("ed", 1, says), at("ed", 2, says), at("ed", 3, says), at("ed_attachment", 1, says), at("moodle", 1, "签到码在图里"), at("gmail", 1, "Attendance is taken in class")]
    assert [p["title"] for p in E.places(sources, "fit2102")] == ["ed 1", "moodle 1", "ed 2"] and E.places(sources, "ETW1001") == []


class Moodle:
    """假的 Moodle：第 5 周一页，别的一页打不开。"""
    asked = []

    def course_state(self, cid):
        def part(n, title, parent=None, url=""):
            return {"number": n, "title": title, "parent": parent, "cmlist": ["1"], "sectionurl": url}
        return {"section": [part(0, "General", None, "https://example.edu/broken"), part(1, "Week 5 - Trees"), part(2, "Post-class", 1, "https://example.edu/week5#a")], "cm": []}

    def html(self, url):
        self.asked.append(url)
        if "broken" in url:
            raise moodlelib.MoodleError("x")
        return PAGE

    @staticmethod
    def abs(url):
        return url


@pytest.fixture
def libraries(monkeypatch, tmp_path):
    """一门两个课号合开的课，Moodle 和 Ed 上都有东西。"""
    tmp_path = tmp_path / "课件 #1"
    tmp_path.mkdir()
    monkeypatch.setattr(E, "DATA_DIR", tmp_path)
    monkeypatch.setattr(E, "ED_DB", tmp_path / "ed.db")
    monkeypatch.setattr(moodlelib, "MoodleClient", Moodle)
    monkeypatch.setattr(jobs, "have_ed_token", lambda: False)
    monkeypatch.setattr(E, "_tesseract", lambda: None)
    monkeypatch.setattr(features, "forum_search", lambda client, word, cid, limit: [
        {"subject": "Codes for week 5", "url": "https://example.edu/news", "text": "Attendance code: see the picture"}] if (word, cid) == ("attendance", 7) else [])
    con = moodlelib.db_connect(tmp_path / "moodle.db")
    content_index.ensure_schema(con)
    con.execute("INSERT INTO courses (id, code, folder, fullname, tracked) VALUES (7, 'FIT2102', 'x', 'FIT2102-FIT2109 Made up (S2 2026)', 1)")
    con.execute("INSERT INTO content_files (path, course, title, mtime) VALUES ('a', 'FIT2102', 'Slides', 1), ('b', 'ETW1001', 'Slides', 1)")
    con.execute("INSERT INTO content_fts (text, path, loc) VALUES ('Attendance matters', 'a', '1'), ('Attendance matters', 'b', '1')")
    con.commit()
    con.close()
    ed = sqlite3.connect(E.ED_DB)
    ed.executescript(edlib.SCHEMA)
    ed.execute("INSERT INTO courses (id, code, name, tracked) VALUES (1, 'FIT2102/FIT2109', 'Made up', 1)")
    ed.execute("INSERT INTO threads (id, course_id, title, body, url, updated_at) VALUES (5, 1, 'Attendance', 'Codes below', 'https://example.edu/ed', '2026')")
    ed.execute("INSERT INTO replies (id, thread_id, text, is_staff, created_at) VALUES (1, 5, 'Staff answer', 1, '1'), (2, 5, 'Student answer', 0, '2')")
    ed.execute("INSERT INTO attachments (thread_id, kind, name, url) VALUES (5, 'image', 'abc', 'https://static.au.edusercontent.com/files/abc')")
    ed.commit()
    ed.close()


def test_every_place_is_searched_under_both_unit_codes(libraries):
    got = E.collect([row(course="FIT2109")])                                                  # 考勤网站上写的是另一个课号
    assert [(s["kind"], s["url"]) for s in got["sources"]] == [("ed", "https://example.edu/ed"), ("moodle", "https://example.edu/news"),
                                                                ("moodle", "https://example.edu/week5"), ("moodle", "moodle-cache")]
    assert "Staff answer" in got["sources"][0]["text"] and "Student answer" not in got["sources"][0]["text"]
    assert got["sources"][2]["week"] == 5 and got["sources"][2]["title"] == "Week 05 - Trees"
    assert got["coverage"]["missed"] == [] and got["coverage"]["pictures"] == 1                # 认不了图就不下载
    assert E.collect([])["sources"] == []


def test_disabled_ed_is_skipped_even_if_an_old_mirror_is_present(libraries, monkeypatch):
    monkeypatch.setenv("WOBAN_USE_ED", "false")
    result = E.collect([row(course="FIT2109")])
    assert result["sources"] and {s["kind"] for s in result["sources"]} == {"moodle"}
    assert result["coverage"]["ed"] == "Disabled"


def test_what_could_not_be_looked_at_is_said(libraries, monkeypatch):
    def out(*a):
        raise moodlelib.MoodleAuthError("x")
    monkeypatch.setattr(features, "forum_search", out)
    monkeypatch.setattr(jobs, "have_ed_token", lambda: True)
    monkeypatch.setattr(jobs, "sync_lock", contextlib.nullcontext)
    from woban import edsync
    monkeypatch.setattr(edsync, "sync", lambda **k: out())
    got = E.collect([row()])
    assert got["coverage"]["missed"] == ["ed", "moodle"] and [s["kind"] for s in got["sources"]] == ["ed", "moodle"]


def test_files_are_read_the_same_on_every_computer():
    """中文 Windows 默认按 GBK 读文件：没写编码的话，认码的脚本一打开就出错。"""
    calls = [(p.name, node) for p in Path(E.__file__).parent.rglob("*.py") for node in ast.walk(ast.parse(p.read_text(encoding="utf-8"))) if isinstance(node, ast.Call)]
    loose = [f"{name}:{node.lineno}" for name, node in calls if getattr(node.func, "attr", "") in ("read_text", "write_text") and not any(k.arg == "encoding" for k in node.keywords)]
    assert loose == []


def test_ed_files_only_come_from_ed(monkeypatch):
    for url in ("https://edusercontent.com.example.org/x", "https://notedusercontent.com/x", "http://static.au.edusercontent.com/x", "https://static.au.edusercontent.com/x".replace("//", "//me@")):
        with pytest.raises(ValueError):
            E._ed_file(url)


class Chromium:
    """不开浏览器：认码的那段脚本当作一个都没认出来。"""
    chromium = property(lambda self: self)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return None

    def launch(self, headless):
        return self

    new_page = close = lambda self: self

    def evaluate(self, script, given):
        assert given["items"] and "matchCodesToAttendance" in script
        return [{"id": given["items"][0]["id"], "code": ""}]


def test_a_class_gets_its_codes_or_where_to_look(libraries, monkeypatch):
    rows = [row(), row("9:00 AM", "Workshop 02")]
    monkeypatch.setattr(attendance, "overview", lambda days: {"records": rows})
    monkeypatch.setattr(attendance, "_playwright", lambda: Chromium)
    first, second = attendance.find_codes(7)["records"]
    assert [c["code"] for c in first["candidates"]] == ["ZEBR4"] and first["confidence"] == "review" and first["places"] == []
    assert second["candidates"] == [] and second["confidence"] == "missing"
    assert [p["title"] for p in second["places"]] == ["Attendance", "Codes for week 5", "Week 05 - Trees"]


def test_the_attendance_page_shows_them(window, joined, monkeypatch):  # noqa: F811
    d, b = window
    _quiet(d, monkeypatch)
    monkeypatch.setattr(attendance, "find_codes", lambda days, gmail_allowed: {"coverage": {"missed": ["moodle", "gmail"]}, "records": [
        {"id": "r1", "candidates": [{"code": "ZEBR4", "source": "https://example.edu/w5", "kind": "moodle", "title": "Week 5 · <b>6303"}], "places": []},
        {"id": "r5", "candidates": [], "places": [{"source": "https://example.edu/p", "kind": "ed", "title": "Codes <i>here"}]}]})
    assert DS.codes() == 0
    page = b.get("/attendance")[2]
    folds = {i: page[page.index(f'id="at-{i}"'):].split("</details>")[0] for i in ("r1", "r5")}
    assert "ZEBR4" in folds["r1"] and "Week 5 · &lt;b&gt;6303, check that it is this week" in folds["r1"] and 'value=""' in folds["r1"]          # 不替用户填
    assert 'href="https://example.edu/p"' in folds["r5"] and "Ed post: Codes &lt;i&gt;here" in folds["r5"] and "No code recognised" in folds["r5"]
    assert "Could not look at: Moodle, university mail" in page
    monkeypatch.setattr(attendance, "find_codes", lambda days, gmail_allowed: {"coverage": {"missed": []}, "records": [
        {"id": "r1", "candidates": [{"code": "ZEBR4", "source": "https://example.edu/w5", "kind": "ed"}], "places": []}]})
    DS.codes()
    page = b.get("/attendance")[2]
    assert 'value="ZEBR4"' in page and "Could not look at" not in page
