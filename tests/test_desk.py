"""桌宠打开的窗口：每一页都能看，按钮只听自己页面的，选课、令牌、打开文件的规矩。"""
import html
import http.cookiejar
import re
import sys
import time
import types
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

import pytest

from woban import content_index as CI, desk, desk_pages, edlib, jobs, library, moodlelib, paths, pet_alerts, todo, units
from woban.lessons import ensure_lessons_schema

DATA = {"due": [{"id": 1, "course": "FIT2102", "activity": "<b>Quiz</b>", "kind": "due", "due_ts": 4e9, "url": "https://example.edu/q"}],
        "notes": [], "ed_unread_replies": [], "changes": []}


@pytest.fixture
def home(tmp_path, monkeypatch):
    files = tmp_path / "files"
    unit = files / "FIT2102 Programming paradigms (S2 2026)"
    (unit / "Week 07").mkdir(parents=True)
    (unit / "Week 07" / "Slides.pdf").write_bytes(b"%PDF-1.4 made up")
    (unit / "Week 07" / "Brief.docx").write_bytes(b"made up")
    (files / "secret.docx").write_bytes(b"not registered")
    for module in (desk, library, moodlelib, edlib, todo, jobs, CI):
        for name, value in {"DATA_DIR": tmp_path, "FILES_DIR": files, "ED_DB": tmp_path / "ed.db", "ED_DIR": tmp_path, "DB_PATH": tmp_path / "ed.db"}.items():
            if hasattr(module, name):
                monkeypatch.setattr(module, name, value)
    monkeypatch.setattr(desk, "SYNC_LOG", tmp_path / "sync.log")
    monkeypatch.setattr(jobs, "STATUS_FILE", tmp_path / "status.json", raising=False)
    con = moodlelib.db_connect(tmp_path / "moodle.db")
    con.execute("INSERT INTO courses (id,code,folder,tracked) VALUES (1,'FIT2102','FIT2102 Programming paradigms (S2 2026)',1)")
    con.execute("INSERT INTO courses (id,code,folder,tracked) VALUES (2,'FIT2109','FIT2109 Workshop (S2 2026)',0)")
    for i, name in enumerate(("Slides.pdf", "Brief.docx")):
        con.execute("INSERT INTO files (course_id,source,path,size,title,section,synced_at) VALUES (1,?,?,9,?,'Week 07','now')",
                    (f"s{i}", f"FIT2102 Programming paradigms (S2 2026)/Week 07/{name}", name[:-5]))
    con.commit()
    con.close()
    ed = edlib.db_connect(tmp_path / "ed.db")
    ensure_lessons_schema(ed)
    for cid, code, on in ((10, "FIT2102 S2 2026", 1), (11, "FIT2109 S2 2026", 0), (12, "FIT2004 S2 2026", 0)):
        ed.execute("INSERT INTO courses (id,code,name,status,tracked) VALUES (?,?,?,'active',?)", (cid, code, code, on))
    ed.commit()
    ed.close()
    yield tmp_path
    paths.SETTINGS_FILE.unlink(missing_ok=True)


class Browser:
    """像浏览器一样：记住 cookie，提交页面里的表单。"""

    def __init__(self, d):
        class Stay(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a):
                return None
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()), Stay())
        link = d.url("/setup")
        self.base = link.split("/auth")[0]
        assert self.get(link[len(self.base):])[1]["Location"] == "/setup"

    def ask(self, page, data=None, headers=None):
        try:
            r = self.opener.open(urllib.request.Request(self.base + page, data=data, headers=headers or {}), timeout=10)
        except urllib.error.HTTPError as e:
            r = e
        with r:
            return r.status, r.headers, r.read().decode("utf-8", "replace")

    def get(self, path):
        return self.ask(path)

    def post(self, page, headers=None, /, **form):
        return self.ask(page, urllib.parse.urlencode(form, doseq=True).encode(), {"Origin": self.base, **(headers or {})})


@pytest.fixture
def window(home, monkeypatch):
    monkeypatch.setattr(jobs, "last_sync_at", lambda *a: "2026-09-14T01:00:00+00:00")
    d = desk.Desk({}, lang="en", fetch=lambda: DATA)
    d.update(DATA)
    try:
        yield d, Browser(d)
    finally:
        d.close()


def test_every_page_opens_in_both_languages(window, monkeypatch):
    d, b = window
    monkeypatch.setattr(desk, "list_units", lambda: [{"key": "m1", "unit": units.of("FIT2102 Programming"), "name": "FIT2102 Programming", "on": True, "ed_only": False}])
    from woban import doctor
    monkeypatch.setattr(doctor, "run", lambda: [])
    monkeypatch.setattr(doctor, "render", lambda rows: "<fine>")
    for lang in ("en", "zh"):
        d.state["lang"] = lang
        for path in ("/", "/?course=FIT2102", "/todo", "/search", "/search?q=slides", "/sync", "/setup", "/settings", "/units", "/ed-token", "/help", "/report"):
            status, headers, text = b.get(path)
            assert status == 200, path
            assert text.count(f"· {desk_pages.NAMES[lang]}</title>") == 1 and "<script>alert" not in text, path
            assert "'unsafe-inline'" not in headers["Content-Security-Policy"].split("script-src")[1], path
    assert "&lt;b&gt;Quiz" in b.get("/todo")[2] and b.get("/nothing")[0] == 404


def test_ed_and_unit_pages_go_to_the_real_sites(window):
    """原网站上有的页面不再自己做一份。"""
    _, b = window
    page = b.get("/todo")[2]
    assert re.search(r'<a href="https://edstem\.org/au/dashboard" target="_blank" rel="noreferrer">', page) and '<a href="/grades">Grades</a>' in page
    assert {b.get(p)[0] for p in ("/ed", "/thread?ref=FIT2102%231")} == {404}
    assert 'href="https://learning.monash.edu/course/view.php?id=1"' in b.get("/?course=FIT2102")[2]


@pytest.mark.parametrize("grade, limits, want", [
    ("8.50", "0–10", "8.5 / 10"), ("100.00", "0–100", "100 / 100"), ("17.05", "0–20.00", "17.05 / 20"), ("0.00", "0–5", "0 / 5"),
    ("D (72.00)", "0–100", "D (72)"), ("Satisfactory", "", "Satisfactory"), ("9.00", "–", "9")])
def test_marks_are_short(grade, limits, want):
    assert desk.mark(grade, limits) == want


def test_marks_come_first_and_details_are_on_moodle(window, monkeypatch):
    from woban import features
    d, b = window
    rows = [{"item": "Quiz <1>", "grade": "8.50", "range": "0–10"}]
    monkeypatch.setattr(moodlelib, "MoodleClient", lambda: None)
    monkeypatch.setattr(features, "grades", lambda client, course, graded_only: rows if (course, graded_only) == (1, True) else [])
    page = b.get("/grades")[2]
    assert "Quiz &lt;1&gt;" in page and "8.5 / 10" in page and "Programming paradigms" in page
    assert re.search(r'href="https://learning\.monash\.edu/grade/report/user/index\.php\?id=1" target="_blank" rel="noreferrer">View details', page)
    assert "FIT2109" not in page.split("<main>")[1]                               # 没选的课不读
    assert not any(b"8.50" in f.read_bytes() or b"8.5 / 10" in f.read_bytes() for f in paths.DATA_DIR.rglob("*") if f.is_file())
    for site in (desk_pages.RESULTS, desk_pages.WES_RESULTS):                    # 总评不在 Moodle 上，去学校网站看
        assert f'href="{site}" target="_blank" rel="noreferrer"' in page
    rows.clear()
    assert "No marks released yet" in b.get("/grades")[2]


def test_marks_without_a_sign_in_or_a_connection(window, monkeypatch):
    _, b = window

    def fail(error):
        def marks():
            raise error
        monkeypatch.setattr(desk, "marks", marks)
        return b.get("/grades")
    code, _, page = fail(moodlelib.MoodleAuthError("signed out"))
    assert code == 200 and 'action="/do/sign-in"' in page and 'name="back" value="/grades"' in page and desk_pages.RESULTS in page
    code, _, page = fail(urllib.error.URLError("offline"))
    assert code == 200 and "Cannot reach Moodle" in page
    paths.save_settings({**paths.load_settings(), "materials_only": True})
    assert b.get("/grades")[0] == 404                                             # 只导资料的模式不读成绩


def test_no_connection_right_after_the_start_is_not_a_missing_sign_in(window):
    """刚开机，网还没连上，待办也还没查到：以前这时打开窗口会叫人重新登录，其实登录还在。"""
    d, b = window
    d.data = d.checked = None
    for state, asks in (("network_error", False), ("valid", False), ("needs_login", True)):
        jobs.update_status({"session": {"state": state}})
        assert d.signed_in() is not asks
        assert ('action="/do/sign-in"' in b.get("/todo")[2].split("<main>")[1]) is asks


def test_replies_open_the_post_on_ed(window):
    d, b = window
    posts = [{"ref": f"FIT2102#{n}", "title": f"Post {n}", "new": 1, "mine_or_watched": n < 3, "url": f"https://edstem.org/au/courses/10/discussion/{n}"} for n in range(1, 6)]
    d.update({**DATA, "ed_unread_replies": posts})
    page = b.get("/todo")[2]
    assert all(f'href="{p["url"]}" target="_blank"' in page for p in posts)
    first, rest = page.split('<details id="replies-new">')
    assert "Post 2" in first and "Post 3" not in first and "3 more posts with new replies" in rest
    # 别人的帖子，几个月前的回复收在一边；自己的不管多久都算
    d.update({**DATA, "ed_unread_replies": [{**p, "last": "2020-01-01T00:00:00+00:00"} for p in posts]})
    first, rest = b.get("/todo")[2].split('<details id="replies-past">')
    assert "Post 2" in first and "Post 3" not in first and '<details id="replies-new">' not in first and "3 older posts" in rest


def seen_links(page):
    """页面里新来的那几样，滚到屏幕上时要告诉桌宠的网址（真的滚动在浏览器里试过）。"""
    return {re.search(r"kind=(\w+)", url)[1]: html.unescape(url) for url in re.findall(r'data-seen="([^"]+)"', page)}


def test_what_you_have_looked_at_is_not_new_any_more(window, monkeypatch):
    d, b = window
    saved = []
    d.save = lambda: saved.append(dict(d.state["read"]))
    news = [{"course": "FIT2102", "title": f"Notice {n}", "time": "2026-09-14T01:00:00+00:00", "url": f"https://example.edu/n{n}"} for n in range(3)]
    files = [{"course": "FIT2102", "path": f"FIT2102/Week {n}.pdf", "synced_at": "2026-09-14T01:00:00+00:00"} for n in range(9)]
    news[2]["seen"] = True                                                       # 在 Ed 上读过了
    d.update({**DATA, "announcements": news, "new_files": files})
    left = lambda: [len(pet_alerts.unseen(d.data, d.state.get("read") or {}, time.time())[k]) for k in ("news", "files")]  # noqa: E731
    assert left() == [2, 9]
    b.get("/settings")
    assert left() == [2, 9] and not saved                                        # 看别的页不算
    page = b.get("/todo")[2]
    links = seen_links(page)
    assert left() == [2, 9] and set(links) == {"news", "files"} and "data-seen" in desk_pages.SCRIPT      # 打开待办只看了截止日期，下面的公告还没看到
    d.update({**d.data, "announcements": [{**news[0], "title": "Just in"}, *news]})
    assert b.get(links["news"])[0] == 204 and left() == [1, 9]                   # 页面打开以后才来的不算看过
    d.update({**d.data, "announcements": news})
    assert b.get(links["files"])[0] == 204 and left() == [0, 0] and "example.edu" in "".join(saved[0])
    assert b.get("/seen?kind=nothing")[0] == b.get("/seen?page=1")[0] == b.get("/seen?page=999&kind=news")[0] == 204 and len(saved) == 2
    assert seen_links(b.get("/todo")[2]) == {}                                   # 都看过了，不用再说
    new, seen = page.split('<details id="news-old">')
    assert "Notice 1" in new and "Notice 2" not in new and "1 already seen" in seen
    assert page.index("Week 5.pdf") < page.index('<details id="files-new">') < page.index("Week 6.pdf") and "3 more new" in page
    assert b.get("/todo")[2].count("Notice 0") == 1 and "Notice 0" in b.get("/todo")[2].split('<details id="news-old">')[0]      # 刷新一下不会正看着就没了

    monkeypatch.setattr(desk, "open_site", lambda url: None)
    monkeypatch.setattr(desk, "open_path", lambda path: None)
    b.post("/do/out", csrf=d.csrf, url="https://example.edu/n0")                 # 点开看过的马上收起来
    b.get("/view?path=" + urllib.parse.quote("FIT2102/Week 0.pdf"))
    page = b.get("/todo")[2]
    assert "Notice 0" in page.split('<details id="news-old">')[1] and "Notice 1" in page.split('<details id="news-old">')[0]
    assert "Week 0.pdf" in page.split('<details id="files-old">')[1]

    d.state["read"] = {k: at - 3600 for k, at in d.state["read"].items()}        # 过一会儿再来
    page = b.get("/todo")[2]
    assert "3 already seen" in page and "9 already seen" in page and "All course files" not in page and "Notice 1" in page.split('<details id="news-old">')[1]

    d.update({**d.data, "new_files": [{**files[0], "synced_at": "2026-09-15T01:00:00+00:00"}, *files[1:]], "announcements": [{**news[0], "title": "Room change"}, *news]})
    assert left() == [1, 1]                                                      # 老师换了新版本、又发了公告：重新算新的


def test_old_marks_are_forgotten_but_not_the_ones_still_listed(window):
    d, _ = window
    d.update({**DATA, "announcements": [{"title": "A", "url": "https://example.edu/a"}, {"title": "B", "url": "https://example.edu/b"}]})
    ages = time.time() - 100 * 86400
    d.state["read"] = {"news:https://example.edu/a:A": ages, "news:https://example.edu/gone:G": ages}
    d.saw(d.list_page(d.data), "news")
    assert set(d.state["read"]) == {"news:https://example.edu/a:A", "news:https://example.edu/b:B"}


def test_nothing_is_forgotten_before_the_first_check(window):
    """桌宠刚打开还没查过待办，这时候点开一封信：以前记下的不能丢。"""
    d, _ = window
    d.data, d.state["read"] = None, {"news:https://example.edu/a:A": time.time() - 100 * 86400}
    d._mark({"mail:m1": time.time()}, 1000.0)
    assert set(d.state["read"]) == {"news:https://example.edu/a:A", "mail:m1", pet_alerts.LETTER}
    d.opened("https://example.edu/a")
    d.look_again()
    d.look_at_mail()
    assert d.list_page(None)


def test_two_windows_do_not_mix_up_what_was_seen(window):
    d, b = window
    item = lambda n: {"course": "FIT2102", "title": f"Notice {n}", "time": "2026-09-14T01:00:00+00:00", "url": f"https://example.edu/n{n}"}  # noqa: E731
    left = lambda: [n["title"] for n in pet_alerts.unseen(d.data, d.state.get("read") or {}, time.time())["news"]]  # noqa: E731
    d.update({**DATA, "announcements": [item(1)]})
    old = seen_links(b.get("/todo")[2])["news"]
    d.update({**DATA, "announcements": [item(2), item(1)]})
    new = seen_links(b.get("/todo")[2])["news"]                                  # 又开了一个，旧的那个还开着
    b.get(old)
    assert left() == ["Notice 2"]
    b.get(new)
    assert left() == []
    for _ in range(desk.PAGES_KEPT + 5):
        d.list_page(d.data)
    assert len(d.listed) == desk.PAGES_KEPT


def test_a_number_that_is_zero_still_says_something(window):
    d, b = window
    d.update({**DATA, "ed_unread_replies": [], "new_files": [], "announcements": [], "notes": []})
    page = b.get("/todo")[2]
    for kind, words in (("replies", "No new replies"), ("files", "No new files in the last 7 days"), ("news", "No news in the last 7 days")):
        assert re.search(f'<section id="{kind}" class="empty"><h2>[^<]+</h2><p class="soft">{words}</p>', page)
    assert ".empty:not(:target),.empty:target~.nothing{display:none}" in page and "/seen?" not in page          # 平时不显示，从那个数字点进来才看得到
    d.update({**d.data, "notes": ["Moodle 会话失效：作业汇总和 Moodle 公告缺失"]})
    page = b.get("/todo")[2]
    assert "Sign in to Moodle to see news" in page and "No news in" not in page          # 查不全，不能说没有


def test_a_new_file_from_an_ed_lesson_opens_in_the_window(window, home, monkeypatch):
    d, b = window
    monkeypatch.setattr(CI, "ED_FILES_DIR", home)
    path = home / "FIT2102" / "Week 7" / "01 Extra reading.pdf"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"%PDF-1.4 from Ed")
    ed = edlib.db_connect(home / "ed.db")
    ed.execute("INSERT INTO lessons (id, course_id, title) VALUES (5, 10, 'W7 Workshop')")
    ed.execute("INSERT INTO lesson_files (id, lesson_id, course_id, type, title, local_path, idx, added_at) VALUES (9, 5, 10, 'pdf', 'Extra reading', ?, 0, ?)",
               (path.relative_to(home).as_posix(), datetime.now(timezone.utc).isoformat(timespec="seconds")))
    ed.commit()
    d.update({**DATA, "new_files": todo.ed_new_files(ed, 7)})
    ed.close()
    page = b.get("/todo")[2]
    assert "01 Extra reading.pdf" in page and "W7 Workshop" in page                 # Ed 的文件名常常一样，写清是哪一节的
    status, _, body = b.get(html.unescape(re.search(r'href="(/view[^"]+)"', page)[1]))
    assert status == 200 and body == "%PDF-1.4 from Ed"
    assert pet_alerts.unseen(d.data, d.state["read"], time.time())["files"] == []      # 点开了就算看过


def test_replies_you_have_seen_are_put_away(window):
    d, b = window
    posts = [{"ref": f"FIT2102#{n}", "title": f"Post {n}", "new": 1, "mine_or_watched": n < 9, "mark": f"m{n}", "url": f"https://edstem.org/{n}"} for n in range(1, 11)]
    d.update({**DATA, "ed_unread_replies": posts})
    page = b.get("/todo")[2]
    first, rest = page.split('<details id="replies-new">')
    assert "Post 6" in first and "Post 7" not in first and "4 more posts" in rest and all(f"Post {n}<" in rest for n in (7, 8, 9, 10))
    b.get(seen_links(page)["replies"])
    assert "Post 1<" in b.get("/todo")[2].split('<details id="replies-new">')[0]   # 正看着，先不收
    d.state["read"] = {k: at - 3600 for k, at in d.state["read"].items()}
    page = b.get("/todo")[2]
    assert "replies-new" not in page and "10 already seen" in page.split('<details id="replies-old">')[1]
    d.update({**d.data, "ed_unread_replies": [{**posts[9], "new": 2, "mark": "later"}, *posts[:9]]})
    page = b.get("/todo")[2]
    assert "1 posts with new replies" in page and "9 already seen" in page and set(seen_links(page)) == {"replies"}


def draft(n, due_ts, **extra):
    return {"cmid": n, "course_id": 1, "course": "FIT2102", "name": f"Essay {n}", "draft": True, "due_ts": due_ts, "url": f"https://example.edu/mod/assign/view.php?id={n}", **extra}


def test_a_draft_stands_out_and_stays_until_moodle_says_it_is_submitted(window):
    d, b = window
    late = draft(2, 1000.0)
    due = [{"id": 1, "course": "FIT2102", "activity": "Essay 1", "kind": "due", "due_ts": 4e9, "state": "draft"},
           {"id": 2, "course": "FIT2102", "activity": "Done", "kind": "due", "due_ts": 4e9, "state": "submitted"}]
    d.update({**DATA, "due": due, "drafts": [late, draft(1, 4e9)], "possibly_missing": [late], "drafts_known": True})
    page = b.get("/todo")[2]
    assert "Still a draft, not submitted" in page and "Submit assignment" in page and "Past the due date" in page and "Draft, not submitted" in page and "Submitted" in page
    assert 'href="https://example.edu/mod/assign/view.php?id=1"' in page and "May not be handed in" not in page       # 同一个作业不说两遍
    d.update({**DATA, "drafts": [], "drafts_known": False})                 # 登录过期，没看到不等于交了
    assert [a["cmid"] for a in d.data["drafts"]] == [2, 1]
    d.update({**DATA, "drafts": [], "drafts_known": True})
    assert d.data["drafts"] == [] and "Still a draft" not in b.get("/todo")[2]


def test_what_was_read_or_submitted_goes_away_when_the_list_opens(window, monkeypatch):
    d, b = window
    posts = [{"ref": f"FIT2102#{n}", "title": f"Post {n}", "new": 1, "mine_or_watched": True, "url": f"https://edstem.org/au/courses/10/discussion/{n}"} for n in (1, 2)]
    asked = []
    monkeypatch.setattr(desk, "read_ed", lambda unread_only=False, days=7: asked.append(unread_only) or {"ed_unread_replies": posts[1:], "announcements": []})
    monkeypatch.setattr(desk, "read_drafts", lambda data: {"drafts": [], "due": [], "possibly_missing": []})
    d.update({**DATA, "ed_unread_replies": posts, "drafts": [draft(1, 4e9)], "drafts_known": True})
    page = b.get("/todo")[2]
    assert "Post 1" not in page and "Post 2" in page and "Essay 1" not in page and asked == [True]
    b.get("/todo")
    assert asked == [True]                                                  # 刚问过，不再问
    d.asked = 0.0
    monkeypatch.setattr(desk, "read_ed", lambda unread_only=False, days=7: None)      # 问不到就留着原来的
    monkeypatch.setattr(desk, "read_drafts", lambda data: None)
    assert "Post 2" in b.get("/todo")[2]


def test_an_announcement_read_on_ed_is_not_new_when_you_come_back(window, monkeypatch):
    d, _ = window
    on_ed = {"source": "ed", "course": "FIT2102", "title": "Room change", "time": "2026-09-14T03:00:00+00:00", "url": "https://edstem.org/9", "seen": False}
    notice = {"source": "moodle", "course": "FIT2102", "title": "Notice", "time": "2026-09-15T03:00:00+00:00", "url": "https://example.edu/n"}
    asked = []
    monkeypatch.setattr(desk, "read_ed", lambda unread_only=False, days=7: asked.append(days) or {"ed_unread_replies": [], "announcements": [{**on_ed, "seen": True}]})
    monkeypatch.setattr(desk, "read_drafts", lambda data: None)
    left = lambda: [n["title"] for n in pet_alerts.unseen(d.data, {}, time.time())["news"]]  # noqa: E731
    d.update({**DATA, "ed_unread_replies": [], "drafts": [], "announcements": [on_ed, notice]})
    d.look_again()
    d.asking.join(5)
    d.merge()                                                                    # 这时候正好取到了邮件，刚问回来的不能丢
    assert left() == ["Room change", "Notice"]
    d.settle()
    assert left() == ["Notice"] and [n["title"] for n in d.data["announcements"]] == ["Notice", "Room change"] and asked == [7]
    d.asked = 0.0
    d.look_again()
    assert asked == [7]                                                          # Ed 上的都读过了，不用再问
    d.update({**d.data, "announcements": [on_ed]})
    d.look_again()
    d.asking.join(5)
    d.update({**d.data, "announcements": [{**on_ed, "title": "Fresh"}]})          # 问的时候又从头查了一遍：用新查的
    d.settle()
    assert left() == ["Fresh"]


def test_a_unit_with_two_codes_shows_both_and_its_name(window, home):
    """两个课号合开的课只算一门：两个课号和课名都写出来，用哪个课号都找得到。"""
    d, b = window
    con, ed = moodlelib.db_connect(home / "moodle.db"), edlib.db_connect(home / "ed.db")
    folder = "FIT2004-FIT1008 Algorithms and data structures (S2 2026)"
    con.execute("INSERT INTO courses (id,code,folder,fullname,tracked) VALUES (3,'FIT2004',?,'FIT2004-FIT1008 Algorithms and data structures - S2 2026',1)", (folder,))
    path = home / "files" / folder / "Week 02" / "Sorting.txt"
    path.parent.mkdir(parents=True)
    path.write_text("Merge sort is stable.", encoding="utf-8")
    con.execute("INSERT INTO files (course_id,source,path,size,title,section,synced_at) VALUES (3,'s9',?,9,'Sorting','Week 02','now')", (path.relative_to(home / "files").as_posix(),))
    con.commit()
    CI.index(con)
    con.close()
    ed.execute("INSERT INTO courses (id,code,name,status,tracked) VALUES (13,'FIT1008/FIT2004 - S2 2026','Algorithms',  'active',1)")
    ed.commit()
    ed.close()
    assert desk.units() == ["FIT2004", "FIT2102"]
    d.update({**DATA, "due": [{**DATA["due"][0], "course": "FIT2004"}]})
    chip, name = "<i>FIT2004</i><i>FIT1008</i>", "Algorithms and data structures"
    page = b.get("/todo")[2]
    assert chip in page and f"<small>{name}" in page and "S2 2026" not in page
    for path, words in (("/settings", f"FIT2004 / FIT1008 {name}\nFIT2102 Programming paradigms"), ("/setup", f"FIT2004 / FIT1008 {name}, FIT2102 Programming paradigms"),
                        ("/", "<b>FIT2004 / FIT1008</b>"), ("/?course=FIT1008", "<h2>FIT2004 / FIT1008</h2>")):
        assert words in b.get(path)[2], path
    for code in ("FIT2004", "FIT1008"):
        page = b.get("/search?q=stable&course=" + code)[2]
        assert chip in page and "Sorting.txt" in page and f"FIT2004 / FIT1008<small>{name}</small>" in page, code


def test_the_only_script_allowed_is_ours(window):
    import base64
    import hashlib
    _, headers, text = window[1].get("/settings")
    script = re.search(r"<script>(.*)</script>", text, re.S)[1]
    assert f"'sha256-{base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()}'" in headers["Content-Security-Policy"]
    assert not re.search(r"\son[a-z]+=", text)


def test_buttons_only_work_from_our_own_page(window, monkeypatch):
    d, b = window
    saved = []
    monkeypatch.setattr(d, "save", lambda: saved.append(1))
    form = {"key": "auto_sync", "value": "0"}
    assert b.post("/do/set", **form)[0] == 403                                                    # 没有口令
    assert b.post("/do/set", csrf="wrong", **form)[0] == 403
    assert b.post("/do/set", {"Origin": "https://example.edu"}, csrf=d.csrf, **form)[0] == 403
    assert b.ask("/do/set", urllib.parse.urlencode({"csrf": d.csrf, **form}).encode())[0] == 403  # 没说从哪来
    assert not saved
    stranger = Browser.__new__(Browser)
    stranger.base, stranger.opener = b.base, urllib.request.build_opener()
    assert stranger.post("/do/set", csrf=d.csrf, **form)[0] == 401                                # 没有登录这个窗口
    assert b.post("/do/set", csrf=d.csrf, value="x" * 70_000)[0] == 413
    assert b.get("/do/set")[0] == 404 and b.post("/do/nothing", csrf=d.csrf)[0] == 404 and not saved
    status, headers, _ = b.post("/do/set", csrf=d.csrf, **form)
    assert status == 303 and headers["Location"] == "/settings" and d.state["auto_sync"] is False and saved


def test_a_button_never_leads_off_the_window():
    for bad in ("https://example.edu", "//example.edu", "/\\example.edu", "/a/../b", "/ok\r\nX: y", "javascript:1", ""):
        assert desk.local(bad, "/settings") == "/settings"
    assert desk.local("/ed-token?back=/setup") == "/ed-token?back=/setup"


def test_settings_only_take_the_offered_choices(window):
    d, b = window
    for key, value in (("max_file_mb", "7"), ("timezone", "Mars/Base"), ("lang", "fr"), ("materials_only", "1"), ("auto_relogin", "0")):
        assert b.post("/do/set", csrf=d.csrf, key=key, value=value)[0] == 303
    s = paths.load_settings()
    assert s["max_file_mb"] == 300 and not s.get("timezone") and not d.state.get("lang") and not s["materials_only"] and s["auto_relogin"]
    b.post("/do/set", csrf=d.csrf, key="max_file_mb", value="100")
    b.post("/do/set", csrf=d.csrf, key="download_videos", value="1")
    b.post("/do/set", csrf=d.csrf, key="lang", value="zh")
    s = paths.load_settings()
    assert s["max_file_mb"] == 100 and s["download_videos"] is True and "设置" in b.get("/settings")[2]


def test_the_user_names_the_pet(window):
    d, b = window
    page = b.get("/setup")[2]
    assert 'id="pet-name"' in page and "Its name is" not in page                # 不替用户取名
    _, headers, _ = b.post("/do/set", csrf=d.csrf, key="name", value=" Bis\ncuit <b> and a very long tail ", back="/setup")
    assert headers["Location"] == "/setup" and d.state["name"] == "Bis cuit <b> and"
    page = b.get("/setup")[2]
    assert "Bis cuit &lt;b&gt; and" in page and "<b> and" not in page and 'id="pet-name"' not in page
    assert 'value="Bis cuit &lt;b&gt; and"' in b.get("/setup?rename=1")[2] and 'id="pet-name"' in b.get("/settings")[2]
    b.post("/do/set", csrf=d.csrf, key="name", value="  ")
    assert d.state["name"] == ""


def test_opening_files(window, home, monkeypatch):
    d, b = window
    opened = []
    monkeypatch.setattr(desk, "open_path", lambda p: opened.append(p.name))
    folder = "FIT2102 Programming paradigms (S2 2026)"
    assert b.post("/do/open", csrf=d.csrf, path=f"{folder}/Week 07/Brief.docx")[0] == 204
    assert b.post("/do/folder", csrf=d.csrf, course="FIT2102")[0] == 204
    for bad in ("secret.docx", "../sync.log", str(home / "files" / "secret.docx"), ""):
        assert b.post("/do/open", csrf=d.csrf, path=bad)[0] == 404
    assert opened == ["Brief.docx", folder]
    status, headers, _ = b.get("/view?" + urllib.parse.urlencode({"path": f"{folder}/Week 07/Slides.pdf"}))
    assert status == 200 and headers["Content-Type"] == "application/pdf" and headers["Content-Disposition"].startswith("inline")
    _, headers, _ = b.get("/view?" + urllib.parse.urlencode({"path": f"{folder}/Week 07/Brief.docx"}))
    assert headers["Content-Disposition"].startswith("attachment")               # 别的种类不在窗口里显示


def test_only_document_types_are_launched(tmp_path, monkeypatch):
    from woban import cli
    shown, ran = [], []
    monkeypatch.setattr(cli, "reveal", lambda p: shown.append(p.rsplit(".", 1)[-1]))
    monkeypatch.setattr(desk, "_user32", lambda: types.SimpleNamespace(keybd_event=lambda *a: None))
    monkeypatch.setattr(desk.os, "startfile", lambda p: ran.append(p.suffix), raising=False)
    monkeypatch.setattr(desk.subprocess, "run", lambda cmd, **k: ran.append("." + cmd[-1].rsplit(".", 1)[-1]))
    for name in ("a.docx", "run.exe", "x.bat", "m.py", "page.html", "link.lnk", "s.ps1"):
        desk.open_path(tmp_path / name)
    assert ran == [".docx"] and shown == ["exe", "bat", "py", "html", "lnk", "ps1"]


def test_choosing_units(window, home):
    d, b = window

    def on():
        con, ed = moodlelib.db_connect(home / "moodle.db"), edlib.db_connect(home / "ed.db")
        try:
            return ({r[0] for r in con.execute("SELECT id FROM courses WHERE tracked=1")}, {r[0] for r in ed.execute("SELECT id FROM courses WHERE tracked=1")})
        finally:
            con.close()
            ed.close()
    assert "said=pick_one" in b.post("/do/units", csrf=d.csrf)[1]["Location"] and on() == ({1}, {10})      # 一门都不选多半是手滑
    b.post("/do/units", csrf=d.csrf, unit=["m1", "m2"], back="/setup")
    assert on() == ({1, 2}, {10, 11}) and d.state["units_ok"]                    # Ed 上的同一门跟着选
    b.post("/do/units", csrf=d.csrf, unit=["m2", "e12", "x9", "m1 OR 1"])
    assert on() == ({2}, {11, 12}) and desk.units() == ["FIT2004", "FIT2109"]


def test_connecting_ed(window, monkeypatch):
    d, b = window
    kept = []
    monkeypatch.setattr(edlib, "save_token", kept.append)

    def client(error=None):
        def me(self):
            if error:
                raise error
        monkeypatch.setattr(edlib, "EdClient", lambda token=None: types.SimpleNamespace(me=lambda: me(None)))

    def said(token):
        return re.search(r"said=(\w+)", b.post("/do/ed", csrf=d.csrf, token=token, back="/setup")[1]["Location"])[1]
    client(urllib.error.HTTPError("u", 400, "bad", {}, None))
    assert said("made-up") == "ed_bad" and said("") == "ed_bad" and said("two words") == "ed_bad"
    client(urllib.error.HTTPError("u", 503, "down", {}, None))
    assert said("made-up") == "ed_net"
    client(OSError())
    assert said("made-up") == "ed_net" and not kept
    client()
    assert said(" made-up ") == "ed_ok" and kept == ["made-up"] and paths.load_settings()["use_ed"]
    b.post("/do/no-ed", csrf=d.csrf)
    assert desk.ed_state() == "off"
    assert "made-up" not in b.get("/ed-token")[2]


def test_turning_off_ed_hides_the_current_list_and_late_replies(window):
    d, b = window
    original = {**DATA, "ed_unread_replies": [{"ref": "FIT2102#4"}], "ed_lessons": [{"title": "Lesson"}],
                "announcements": [{"source": "ed"}, {"source": "moodle"}],
                "new_files": [{"path": "ed:lesson.pdf"}, {"path": "slides.pdf"}],
                "changes": [{"kind": "staff_reply_added"}, {"kind": "deadline_changed"}]}
    d.update(original)
    d.answer = (d.turn, {"announcements": [{"source": "ed"}]})
    b.post("/do/no-ed", csrf=d.csrf)
    d.settle()
    for late in (False, True):
        if late:
            d.update(original)  # 关掉之前开始的后台请求，现在才回来
        assert d.data is not original and d.data["due"] == original["due"]
        assert not d.data["ed_unread_replies"] and not d.data["ed_lessons"]
        assert d.data["announcements"] == [{"source": "moodle"}]
        assert d.data["new_files"] == [{"path": "slides.pdf"}]
        assert d.data["changes"] == [{"kind": "deadline_changed"}]


def test_materials_only_mode_has_no_desk(window, monkeypatch):
    d, b = window
    monkeypatch.setattr(desk, "load_settings", lambda: {"materials_only": True})
    assert {b.get(p)[0] for p in ("/todo", "/search?q=x", "/settings")} == {404}
    assert b.post("/do/check", csrf=d.csrf)[0] == 404 and b.get("/")[0] == 200


def test_a_page_that_breaks_says_so_in_plain_words(window, monkeypatch):
    d, b = window
    monkeypatch.setattr(d, "run", lambda: 1 / 0)
    status, _, text = b.get("/sync")
    assert status == 500 and "division by" not in text and "Traceback" not in text and "Anban" in text


def test_first_run_shows_only_the_guide(home, monkeypatch):
    monkeypatch.setattr(jobs, "last_sync_at", lambda *a: None)
    d = desk.Desk({}, lang="en")
    try:
        text = Browser(d).get("/setup")[2]
        assert "<header" not in text and text.count('class="step') == 4 and 'id="pet-name"' in text
        assert not d.auto_sync()                                                 # 第一次同步由用户自己点
    finally:
        d.close()


def test_links_open_in_the_usual_browser_when_woban_is_not_signed_in_there(window, monkeypatch):
    import webbrowser
    d, b = window
    opened = []
    monkeypatch.setattr(webbrowser, "open", opened.append)
    monkeypatch.setattr(desk.site_window, "open_page", lambda url: pytest.fail("not signed in there"))
    for path in ("/todo", "/", "/settings"):                                     # 每一页都带着这张表，脚本把点到的网址填进去
        assert b.get(path)[2].count('<form id="out" method="post" action="/do/out" hidden>') == 1
    assert "a[target]" in desk_pages.SCRIPT and "f.submit()" in desk_pages.SCRIPT
    assert b.post("/do/out", csrf=d.csrf, url="https://learning.monash.edu/grade/report/overview/index.php?a=1&b=2")[0] == 204
    assert opened == ["https://learning.monash.edu/grade/report/overview/index.php?a=1&b=2"]
    for url in ("file:///C:/Windows/notepad.exe", "claude://x", "calc.exe", "", "javascript:alert(1)"):
        assert b.post("/do/out", csrf=d.csrf, url=url)[0] == 404
    assert b.post("/do/out", csrf="wrong", url="https://example.edu")[0] == 403 and len(opened) == 1


@pytest.mark.skipif(sys.platform != "win32", reason="只有 Windows 上要自己找开着的窗口")
def test_windows_opened_under_the_earlier_name_are_found_too(monkeypatch):
    open_now = {1: ("Chrome_WidgetWin_1", "设置 · 安伴"), 2: ("Chrome_WidgetWin_1", "Settings · Anban"), 3: ("Chrome_WidgetWin_1", "设置 · 窝伴"),
                4: ("Chrome_WidgetWin_1", "Settings · Woban"), 5: ("Chrome_WidgetWin_1", "设置 · 安伴 - Google Chrome"), 6: ("Notepad", "记事本 · 安伴")}
    monkeypatch.setattr(desk, "_user32", lambda: types.SimpleNamespace(
        IsWindowVisible=lambda hwnd: True, EnumWindows=lambda look, _: [look(hwnd, 0) for hwnd in open_now],
        GetClassNameW=lambda hwnd, text, size: setattr(text, "value", open_now[hwnd.value][0]),
        GetWindowTextW=lambda hwnd, text, size: setattr(text, "value", open_now[hwnd.value][1])))
    assert desk.app_windows() == [1, 2, 3, 4]


@pytest.fixture
def school(window, monkeypatch):
    """登录过 Moodle 的安伴。went 里是哪个网址去了哪边。"""
    import webbrowser
    d, b = window
    went = []
    monkeypatch.setattr(webbrowser, "open", lambda url: went.append(("usual", url)))
    monkeypatch.setattr(desk.site_window, "open_page", lambda url: went.append(("ours", url)) or True)
    monkeypatch.setattr(desk.site_window, "ours", lambda url: url.startswith("https://learning.monash.edu/"))
    monkeypatch.setattr(jobs, "read_status", lambda: {"session": {"state": "valid", "time_remaining": 14400, "checked_at": datetime.now(timezone.utc).isoformat()}})
    monkeypatch.setattr(jobs, "keepalive", lambda: pytest.fail("still signed in for sure"))
    d.login = types.SimpleNamespace(on=False, code=None, running=lambda: d.login.on, start=lambda: setattr(d.login, "on", True))
    return d, b, went


def test_school_pages_open_already_signed_in(school, monkeypatch):
    d, b, went = school
    page = "https://learning.monash.edu/mod/assign/view.php?id=7"
    assert b.post("/do/out", csrf=d.csrf, url=page, back="/todo")[0] == 204 and went == [("ours", page)]
    assert b.post("/do/out", csrf=d.csrf, url="https://edstem.org/au/dashboard", back="/todo")[0] == 204 and went.pop() == ("usual", "https://edstem.org/au/dashboard")
    monkeypatch.setattr(desk.site_window, "open_page", lambda url: False)                       # 窗口没能准备好，照样打得开
    assert b.post("/do/out", csrf=d.csrf, url=page, back="/todo")[0] == 204 and went.pop() == ("usual", page)
    assert "f.elements.back.value=" in desk_pages.SCRIPT and '<input type="hidden" name="back">' in b.get("/todo")[2]


def test_a_school_page_waits_for_the_sign_in(school, monkeypatch):
    """点了 Moodle 的网页才发现登录过期：先登录，登录好以后接着打开刚才那一页，不用再点一次。"""
    d, b, went = school
    page = "https://learning.monash.edu/mod/assign/view.php?id=7"
    monkeypatch.setattr(jobs, "read_status", lambda: {"session": {"state": "valid", "time_remaining": 14400, "checked_at": "2026-01-01T00:00:00+00:00"}})

    def expired():
        raise moodlelib.MoodleAuthError("expired")
    monkeypatch.setattr(jobs, "keepalive", expired)
    status, headers, _ = b.post("/do/out", csrf=d.csrf, url=page, back="/todo")
    assert (status, headers["Location"]) == (303, "/todo") and d.login.on and not went and d.wanted == page
    assert "The sign-in window is open" in b.get("/todo")[2]
    d.arrive(False)
    assert not went and not d.wanted                                                            # 没登录成，就不打开了
    monkeypatch.setattr(jobs, "keepalive", lambda: 14400)
    d.wanted = page
    d.arrive(True)
    for _ in range(100):
        if went:
            break
        time.sleep(0.02)
    assert went == [("ours", page)] and not d.wanted
    monkeypatch.setattr(jobs, "keepalive", lambda: (_ for _ in ()).throw(OSError("offline")))   # 没网：照样打开，浏览器会说清楚
    assert d.visit(page) and went == [("ours", page)] * 2


def test_where_school_pages_open_is_a_setting(window):
    d, b = window
    assert paths.load_settings()["school_window"] and 'name="key" value="school_window"' in b.get("/settings")[2]
    b.post("/do/set", csrf=d.csrf, key="school_window", value="0", back="/settings")
    assert paths.load_settings()["school_window"] is False
    b.post("/do/set", csrf=d.csrf, key="school_window", value="1", back="/settings")
    assert paths.load_settings()["school_window"] is True


def test_sync_in_the_background(window, monkeypatch):
    d, _ = window
    started = []
    monkeypatch.setattr(d.syncing, "start", lambda how, gently: started.append((how, gently)) or True)
    ago = lambda minutes: {"session": {"state": "valid"}, "sync_started_at": (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat()}  # noqa: E731
    monkeypatch.setattr(jobs, "read_status", lambda: ago(31))
    assert not d.auto_sync()
    monkeypatch.setattr(jobs, "read_status", lambda: ago(60))                    # 每小时一次，从上次开始算
    assert d.auto_sync() and started == [("quick", True)]
    d.syncing.started = time.time() - 31 * 60                                    # 刚同步过但没成功，也不马上再来
    assert not d.auto_sync()
    d.syncing.started = 0
    d.state["auto_sync"] = False
    assert not d.auto_sync()
    d.state["auto_sync"] = True
    d.update({"due": [], "notes": ["Moodle 会话失效"]})
    monkeypatch.setattr(desk, "signed_in_since", lambda ts: False)
    assert not d.auto_sync()


def test_what_nobody_asked_for_makes_way_for_other_programs(monkeypatch):
    began = []
    monkeypatch.setattr(desk.subprocess, "Popen", lambda cmd, **how: began.append((cmd, how.get("creationflags"))))
    for gently in (False, True):
        assert desk.Task("sync").start(gently=gently)
    (clicked, usual), (quiet, low) = began
    assert clicked[0] == sys.executable and usual is None
    assert (quiet, low) == (clicked, 0x4000) if sys.platform == "win32" else quiet == ["nice", *clicked]


def test_two_clicks_at_the_same_moment_start_it_once(monkeypatch):
    """网页和桌宠在不同的线程里，可能同时来点“同步”。"""
    import threading
    together, began = threading.Barrier(6), []

    class Slow:
        def __init__(self, *a, **k):
            time.sleep(0.05)
            began.append(1)

        def poll(self):
            return None
    monkeypatch.setattr(desk.subprocess, "Popen", Slow)
    task, answers = desk.Task("sync"), []

    def click():
        together.wait()
        answers.append(task.start())
    clicks = [threading.Thread(target=click) for _ in range(6)]
    for c in clicks:
        c.start()
    for c in clicks:
        c.join()
    assert len(began) == 1 and sorted(answers) == [False] * 5 + [True] and task.running()


def test_progress_follows_the_log():
    codes = ["FIT2102", "FIT2109"]
    lines = ["Ed 检查 2 门课", "Moodle FIT2102_S2_2026", "  + FIT2102 x/Week 7/Slides.pdf (12 KB)"]
    p = desk.progress(lines, codes, True, 5)
    assert p["past"] == {"ed"} and p["current"] == "FIT2102" and p["latest"] == "Slides.pdf"
    p = desk.progress([*lines, "Moodle FIT2109_S2_2026"], codes, True, 5)
    assert p["past"] == {"ed", "FIT2102"} and p["current"] == "FIT2109" and p["latest"] == ""
    p = desk.progress([*lines, "更新全文索引"], codes, True, 5)
    assert p["past"] >= {"ed", *codes} and p["current"] == "index"
    assert desk.progress([], codes, False, 0)["current"] == ""
    assert desk.progress(["Moodle FIT1008-FIT2109_S2_2026"], codes, True, 5)["current"] == "FIT2109"


def test_time_zone_is_guessed_once(monkeypatch):
    chosen, values = [], {"tz_offset": 8}
    monkeypatch.setattr(desk, "set_zone", chosen.append)
    monkeypatch.setattr(desk, "load_settings", lambda: values)

    def at(hours):
        from datetime import datetime, timedelta, timezone

        class Now(datetime):
            @classmethod
            def now(cls, tz=None):
                return cls(2026, 9, 14, tzinfo=timezone(timedelta(hours=hours)))

            def astimezone(self, tz=None):
                return self
        monkeypatch.setattr(desk, "datetime", Now)
        desk.guess_zone()
    for hours in (8, 10, 11, 7, 1):
        at(hours)
    assert chosen == ["Australia/Melbourne", "Australia/Melbourne", "Asia/Jakarta"]
    values["timezone"] = "Asia/Kuala_Lumpur"
    at(10)
    assert len(chosen) == 3


def test_sign_in_process_reports_what_happened(monkeypatch):
    from woban import browser_login as B, pet
    from woban.moodlelib import MoodleError
    monkeypatch.setattr(B, "find_browser", lambda: "chrome")
    for error, code in ((None, 0), (B.LoginFailed("x"), desk.FAILED), (B.LoginBusy("x"), desk.BUSY), (OSError(), desk.OFFLINE), (MoodleError("503"), desk.OFFLINE)):
        def sign_in(log):
            if error:
                raise error
        monkeypatch.setattr(B, "sign_in", sign_in)
        assert desk.main(["login"]) == code
    monkeypatch.setattr(B, "find_browser", lambda: None)
    assert desk.main(["login"]) == desk.NO_BROWSER and desk.main([]) == desk.FAILED
    assert all(w in pet.TEXT["en"] for w in pet.SIGN_IN_WORDS.values())


def test_both_languages_have_the_same_words():
    zh, en = desk_pages.WORDS["zh"], desk_pages.WORDS["en"]
    assert zh.keys() == en.keys() and set(desk_pages.SAID) <= zh.keys()
    for key in zh:
        assert set(re.findall(r"{(\w+)}", zh[key])) == set(re.findall(r"{(\w+)}", en[key])), key
        assert not re.search(r"monash [a-z]+|终端|PowerShell|terminal|command line", zh[key] + en[key]), key     # 不教命令


def test_settings_checks_and_updates_with_one_click(window, monkeypatch):
    from woban import update_check, updater
    d, b = window
    news: dict = {}
    monkeypatch.setattr(update_check, "enabled", lambda: True)
    monkeypatch.setattr(update_check, "info", lambda: news.get("info"))
    monkeypatch.setattr(update_check, "available", lambda: "99.0.0")
    monkeypatch.setattr(updater, "can_update", lambda: True)
    monkeypatch.setattr(jobs, "syncing", lambda: False)
    monkeypatch.setattr(d.updating, "start", lambda: news.update(started=True) or True)

    def press(action):
        page = b.get("/settings")[2]
        csrf = re.search(r'name="csrf" value="([^"]+)"', page)[1]
        assert f'action="/do/{action}"' in page
        return b.post(f"/do/{action}", csrf=csrf, back="/settings")[1]["Location"]
    monkeypatch.setattr(update_check, "look", lambda: None)
    assert press("look") == "/settings?said=no_update" and "No new version found" in b.get("/settings?said=no_update")[2]

    def offline():
        raise OSError
    monkeypatch.setattr(update_check, "look", offline)
    assert press("look") == "/settings?said=look_net"
    info = {"version": "99.0.0", "one_click": True, "important": False, "notes": {"en": "<b>Faster</b>"}}
    news["info"] = info
    assert "Version 99.0.0 is available" in b.get("/settings")[2] and "&lt;b&gt;Faster" in b.get("/settings")[2]
    monkeypatch.setattr(jobs, "syncing", lambda: True)
    assert press("update") == "/settings?said=update_busy" and "started" not in news
    monkeypatch.setattr(jobs, "syncing", lambda: False)
    assert press("update") == "/settings" and news["started"] and d.updating_page
    d.updating.code = desk.FAILED
    assert "The update did not work" in b.get("/settings")[2]
    monkeypatch.setattr(d.updating, "running", lambda: True)
    _, headers, page = b.get("/settings")
    assert headers["Refresh"] == "2" and "Updating. This takes" in page and "/do/update" not in page
    monkeypatch.setattr(d.updating, "running", lambda: False)
    news["info"] = {**info, "one_click": False}
    page = b.get("/settings")[2]
    assert update_check.LATEST_PAGE in page and "/do/update" not in page and "Install-Windows" in page
