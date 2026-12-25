"""卡片上的新回复、新文件、新公告、新邮件：什么算新的，什么不算。都用编造的数据，不联网。"""
import io
import time
import urllib.error
import zipfile
from datetime import datetime, timedelta, timezone

import pytest
from test_ed_export import FakeEd, ed  # noqa: F401
from test_moodle_content import BASE, FakeMoodle, cm, env  # noqa: F401

from woban import edlib, edsync, features, google_export, lessons, mcp_server, moodlelib, pet_alerts, syncer, todo, webnotes

HOUR = 3600


class Clock:
    """每次同步隔一个小时。"""

    def __init__(self):
        self.at = datetime.now(timezone.utc) - timedelta(days=3)

    def __call__(self):
        return self.at.isoformat(timespec="seconds")

    def later(self, hours=1):
        self.at += timedelta(hours=hours)


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    for module in (syncer, webnotes, google_export, lessons, edlib):
        monkeypatch.setattr(module, "now_iso", c)
    return c


@pytest.fixture
def unit(env, monkeypatch, clock):  # noqa: F811
    """一门课。sync 同步一次（隔一小时），new 是卡片上会算新的课件。"""
    con, files = env
    monkeypatch.setattr(moodlelib, "DATA_DIR", files.parent)
    monkeypatch.setattr(todo, "db_connect", lambda: moodlelib.db_connect(files.parent / "m.db"))
    con.execute("INSERT INTO courses (id, code, folder, tracked) VALUES (1, 'FIT1000', 'FIT1000 Sample', 1)")
    con.commit()

    def sync(client, **more):
        clock.later()
        s = syncer.CourseSync(client, con, {"id": 1, "fullname": "FIT1000 Sample"}, log=lambda _: None, **more)
        s.run()
        return s.stats

    def new():
        return sorted(f["path"].rsplit("/", 1)[-1] for f in todo.new_files([{"id": 1}], 7))
    return con, files, sync, new


def resource(n, name, body, rev=1):
    """一个单独的课件：(活动, 网页跳到哪里, 文件)。"""
    c = cm("resource", n, name)
    url = f"{BASE}/pluginfile.php/{n}/mod_resource/content/{rev}/{name}"
    return c, {c["url"] + "&redirect=1": url}, {url: body}


def moodle(*items):
    client = FakeMoodle([c for c, _, _ in items])
    for _, pages, data in items:
        client.pages.update(pages)
        client.data.update(data)
    return client


def packed(**files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, body in files.items():
            z.writestr(name.replace("_", "."), body)
    return out.getvalue()


def folder(n, **files):
    c = cm("folder", n, "Slides")
    return c, {}, {f"{BASE}/mod/folder/download_folder.php?id={n}": packed(**files)}


# ---------------------------------------------------------------- 新文件

def test_what_came_with_the_first_sync_is_not_new(unit):
    con, _, sync, new = unit
    first = resource(1, "Intro.pdf", b"one")
    assert new() == []                                                      # 还没同步过
    sync(moodle(first))
    assert new() == []
    sync(moodle(first, resource(2, "Week 2.pdf", b"two")))
    assert new() == ["Week 2.pdf"]
    con.execute("DELETE FROM state")                                        # 以前的版本没记第一次是什么时候：拿上次同步完的时间当
    con.commit()
    assert new() == []
    sync(moodle(first, resource(2, "Week 2.pdf", b"two"), resource(3, "Week 3.pdf", b"three")))
    assert new() == ["Week 3.pdf"]


def test_what_the_first_sync_could_not_get_is_not_new_later(unit):
    _, _, sync, new = unit
    a, b, c = resource(1, "Intro.pdf", b"one"), resource(2, "Outline.pdf", b"two"), resource(3, "Week 3.pdf", b"three")
    broken = moodle(a, b)
    broken.data.pop(next(iter(b[2])))                                       # 下到一半断网了
    assert sync(broken).errors
    assert sync(broken).errors and new() == []
    sync(moodle(a, b, c))
    assert new() == ["Week 3.pdf"]


def test_a_folder_fetched_again_only_brings_what_changed(unit, clock):
    con, files, sync, new = unit
    clock.later(-8 * 24)
    sync(moodle(folder(1, a_pdf=b"a", b_pdf=b"b", c_txt=b"c", old_pdf=b"old")))
    mine = next(files.rglob("c.txt"))
    mine.write_text("my own notes")
    clock.later(8 * 24)                                                     # Moodle 不说文件夹什么时候改过，所以每七天整个重下一次
    assert sync(moodle(folder(1, a_pdf=b"a", b_pdf=b"B", c_txt=b"c", d_pdf=b"d"))).downloaded == 2
    assert new() == ["b.pdf", "d.pdf"]
    assert next(files.rglob("b.pdf")).read_bytes() == b"B" and mine.read_text() == "my own notes" and not list(files.rglob(".dl-*"))
    assert [p.rsplit("/", 1)[-1] for p in moodlelib.removed_paths(con)] == ["old.pdf"]


def test_a_folder_from_an_older_version_is_not_new_either(unit, clock):
    """以前的版本没记每个文件的指纹，和硬盘上那份比。"""
    con, files, sync, new = unit
    sync(moodle(folder(1, a_pdf=b"a", b_pdf=b"b")))
    con.execute("DELETE FROM state WHERE k LIKE 'folder:%'")
    con.execute("UPDATE files SET synced_at='2026-01-01T00:00:00+00:00'")
    con.commit()
    assert sync(moodle(folder(1, a_pdf=b"a", b_pdf=b"C"))).downloaded == 1 and new() == ["b.pdf"]


def test_a_file_saved_again_without_changes_is_not_new(unit):
    con, files, sync, new = unit
    sync(moodle(resource(1, "Brief.pdf", b"same")))
    sync(moodle(resource(1, "Brief.pdf", b"same", rev=2)))                  # 老师点了一下保存，网址变了，内容没变
    assert new() == [] and con.execute("SELECT count(*) FROM files WHERE removed_at IS NULL").fetchone()[0] == 1
    sync(moodle(resource(1, "Brief.pdf", b"changed", rev=3)))
    assert new() == ["Brief.pdf"]
    seen = todo.new_files([{"id": 1}], 7)
    sync(moodle(resource(1, "Brief.pdf", b"changed", rev=4)))
    assert todo.new_files([{"id": 1}], 7) == seen                           # 日期也没变，看过的不会又冒出来


def test_a_file_you_deleted_comes_back_without_counting(unit):
    con, files, sync, new = unit
    course = moodle(resource(1, "Intro.pdf", b"one"), folder(2, a_pdf=b"a", b_pdf=b"b"))
    sync(course)
    for name in ("Intro.pdf", "a.pdf"):
        next(files.rglob(name)).unlink()
    assert sync(course).downloaded == 2 and new() == [] and len(list(files.rglob("*.pdf"))) == 3


def test_a_renamed_file_is_not_new_and_a_second_attachment_is(unit):
    con, files, sync, new = unit
    c = cm("assign", 1, "Assignment")

    def brief(*names):
        urls = {f"{BASE}/pluginfile.php/1/mod_assign/introattachment/0/{name}": body for name, body in names}
        return c, {c["url"]: '<div id="intro">Brief' + "".join(f'<a href="{u}">x</a>' for u in urls) + "</div>"}, urls
    sync(moodle(brief(("Brief.pdf", b"one"))))
    sync(moodle(brief(("Brief final.pdf", b"one"))))
    assert new() == []
    sync(moodle(brief(("Brief final.pdf", b"one"), ("Data.csv", b"1,2"))))
    assert new() == ["Data.csv"]


def test_two_files_with_one_name_and_your_notes_in_one(unit):
    con, files, sync, new = unit
    sync(moodle(resource(1, "Notes.pdf", b"first"), resource(2, "Notes.pdf", b"second")))
    sync(moodle(resource(1, "Notes.pdf", b"first", rev=2), resource(2, "Notes.pdf", b"second", rev=2)))
    assert new() == [] and {p.read_bytes() for p in files.rglob("Notes*.pdf")} == {b"first", b"second"}
    next(files.rglob("Notes.pdf")).write_bytes(b"first, with my notes")             # 自己在上面写过，老师又点了一下保存
    sync(moodle(resource(1, "Notes.pdf", b"first", rev=3), resource(2, "Notes.pdf", b"second", rev=2)))
    assert new() == []


def test_videos_you_turn_on_later_are_as_old_as_they_are(unit, monkeypatch):
    con, files, sync, new = unit
    lecture, extra = resource(1, "Lecture.mp4", b"v"), resource(2, "Extra.mp4", b"w")
    sync(moodle(lecture))
    sync(moodle(lecture, extra))                                            # 后来才上的，设置里没让下
    assert new() == []
    monkeypatch.setenv("WOBAN_DOWNLOAD_VIDEOS", "true")
    sync(moodle(lecture, extra))
    assert new() == ["Extra.mp4"] and len(list(files.rglob("*.mp4"))) == 2


def test_every_new_file_counts_but_an_assistant_gets_a_short_list(unit, monkeypatch):
    con, _, sync, new = unit
    sync(moodle(resource(99, "Intro.pdf", b"x")))
    sync(moodle(resource(99, "Intro.pdf", b"x"), *(resource(n, f"Extra {n}.pdf", b"%d" % n) for n in range(1, 41))))
    assert len(new()) == 40
    files = todo.new_files([{"id": 1}], 7)
    monkeypatch.setattr(mcp_server, "study_todo", lambda days=7: {"new_files": list(files)})
    told = mcp_server.t_todo({})
    assert len(told["new_files"]) == mcp_server.NEW_FILES == 30 and told["new_files_total"] == 40
    monkeypatch.setattr(mcp_server, "study_todo", lambda days=7: {"new_files": files[:3]})
    assert mcp_server.t_todo({"days": 3}) == {"new_files": files[:3]}


def test_saved_pages_keep_their_date_until_the_text_changes(unit, pages):
    con, _, sync, new = unit
    page = lambda text: FakeMoodle([cm("page")], {cm("page")["url"]: f'<main id="region-main"><div class="generalbox"><p>{text}</p></div></main>'})  # noqa: E731
    sync(page("Week one"))
    sync(page("Week one"))
    assert new() == []
    sync(page("Week two"))
    assert new() == ["Sample.md"]


def test_page_pictures_are_not_new_files(unit, pages):
    con, _, sync, new = unit
    a = BASE + "/pluginfile.php/1/mod_page/content/1/a.png"
    intro = resource(5, "Intro.pdf", b"x")
    sync(moodle(intro))
    c = cm("page")
    sync(moodle(intro, (c, {c["url"]: f'<main id="region-main"><div class="generalbox"><p>Text</p><img src="{a}"></div></main>'}, {a: b"image"})))
    assert new() == ["Sample.md"]


# ---------------------------------------------------------------- Google 导出、讲义网页

def test_google_files_are_as_old_as_the_link_until_they_change(unit, clock, monkeypatch):
    con, files, _, new = unit
    con.execute("INSERT INTO links VALUES (1, 'Week 1', 's', 'Brief', 'https://docs.google.com/document/d/abc/edit', ?)", (clock(),))
    moodlelib.set_state(con, "first_sync:1", {"at": clock(), "owed": []})
    body = [b"one"]
    monkeypatch.setattr(google_export, "download", lambda url, client=None: ("Brief.pdf", body[0]))
    go = lambda: clock.later() or google_export.sync_course(con, {"id": 1, "fullname": "FIT1000 Sample"}, refresh=True, log=lambda _: None)  # noqa: E731
    go()
    go()
    assert new() == [] and next(files.rglob("Brief.pdf")).read_bytes() == b"one"        # 刚授权 Google，以前就有的不算新的
    body[0] = b"two"
    go()
    assert new() == ["Brief.pdf"]
    seen = todo.new_files([{"id": 1}], 7)
    go()
    assert todo.new_files([{"id": 1}], 7) == seen


def test_saved_note_sites_are_new_only_when_the_text_changes(unit, clock, monkeypatch):
    con, files, _, new = unit
    monkeypatch.setattr(webnotes, "FILES_DIR", files)
    monkeypatch.setattr(webnotes, "ED_DB", files / "none.db")
    monkeypatch.setattr(webnotes, "GAP", 0)
    con.execute("INSERT INTO links VALUES (1, 'Week 1', 's', 'Functor', 'https://example.github.io/notes/', ?)", (clock(),))
    moodlelib.set_state(con, "first_sync:1", {"at": clock(), "owed": []})
    text = ["zebra " * 90]

    def go(days):
        clock.later()
        webnotes.sync(con, log=lambda _: None, now=datetime(2026, 9, 1, tzinfo=timezone.utc) + timedelta(days=days),
                      fetcher=lambda *a: {"status": "ok", "html": f"<main><h1>Functor</h1><p>{text[0]}</p></main>"})
    go(0)
    go(10)
    assert new() == [] and len(list(files.rglob("Functor.md"))) == 1
    text[0] = "giraffe " * 90
    go(20)
    assert new() == ["Functor.md"]


# ---------------------------------------------------------------- Ed Lessons 的课件

def test_new_ed_lesson_files_count_and_the_first_ones_do_not(ed, clock):  # noqa: F811
    con, files, _, client = ed
    sync = lambda: clock.later() or lessons.sync_lessons(con, client, 4242, log=lambda _: None)  # noqa: E731
    new = lambda: [(f["path"].rsplit("/", 1)[-1], f["activity"], f["course"]) for f in todo.ed_new_files(con, 7)]  # noqa: E731
    sync()
    sync()
    assert new() == []
    pdf = {"id": 204, "index": 0, "type": "pdf", "title": "Extra reading.pdf", "file_url": client.slides[12][0]["file_url"].replace(".pdf", "-2.pdf") + "x"}
    client.slides[12].insert(0, pdf)
    sync()
    was = todo.ed_new_files(con, 7)
    assert new() == [("01 Extra reading.pdf", "W3 Workshop", "FIT2109")] and was[0]["path"].startswith("ed:")
    client.slides[12].insert(0, {"id": 205, "index": 0, "type": "quiz", "title": "Warm up"})
    for n, slide in enumerate(client.slides[12]):
        slide["index"] = n
    sync()
    now = todo.ed_new_files(con, 7)
    assert now[0]["path"] != was[0]["path"] and [k for k, _ in pet_alerts.arrivals({"new_files": now}, 0)["files"]] == [k for k, _ in pet_alerts.arrivals({"new_files": was}, 0)["files"]]
    pdf["file_url"] += "y"                                                  # 老师换了一份
    sync()
    assert todo.ed_new_files(con, 7)[0]["synced_at"] > was[0]["synced_at"]


@pytest.mark.parametrize("why, count", [(urllib.error.URLError("no network"), 0), (edlib.EdForbidden("locked"), 2)])
def test_ed_lessons_missing_from_the_first_sync(ed, clock, why, count):  # noqa: F811
    """第一次同步时断网的，以后补上不算新的；还没开放的，开放以后才算。"""
    con, _, _, client = ed
    get, missing = client.get, {"/lessons/12"}

    def shaky(path, params=None):
        if path in missing:
            raise why
        return get(path, params)
    client.get = shaky
    sync = lambda: clock.later() or lessons.sync_lessons(con, client, 4242, log=lambda _: None)  # noqa: E731
    sync()
    sync()
    missing.clear()
    sync()
    assert con.execute("SELECT count(*) FROM lesson_files WHERE local_path IS NOT NULL").fetchone()[0] == 2 and len(todo.ed_new_files(con, 7)) == count


def test_an_ed_file_uploaded_again_unchanged_is_not_new(ed, clock, monkeypatch):  # noqa: F811
    con, files, _, client = ed
    monkeypatch.setattr(lessons, "download_pdf", lambda url, dest, *a, **k: dest.parent.mkdir(parents=True, exist_ok=True) or dest.write_bytes(url.split("?")[0].encode()) or True)
    sync = lambda: clock.later() or lessons.sync_lessons(con, client, 4242, log=lambda _: None)  # noqa: E731
    sync()
    client.slides[12][0]["file_url"] += "?again"
    sync()
    assert todo.ed_new_files(con, 7) == []
    client.slides[12][0]["file_url"] = "https://static.example/other.pdf"
    sync()
    assert len(todo.ed_new_files(con, 7)) == 1


def test_an_ed_database_from_an_older_version_still_works(tmp_path):
    con = edlib.db_connect(tmp_path / "ed.db")
    con.execute("CREATE TABLE lesson_files (id INTEGER PRIMARY KEY, lesson_id INTEGER, course_id INTEGER, type TEXT, title TEXT, file_url TEXT, url TEXT, local_path TEXT, idx INTEGER)")
    con.execute("CREATE TABLE lessons (id INTEGER PRIMARY KEY, title TEXT)")
    con.execute("DROP TABLE thread_news")
    con.execute("INSERT INTO courses (id, code, tracked) VALUES (1, 'FIT2102', 1)")
    con.execute("INSERT INTO threads (id, course_id, number, title, url) VALUES (5, 1, 3, 'Post', 'u')")
    con.execute("INSERT INTO thread_state (thread_id, new_reply_count, is_mine) VALUES (5, 1, 1)")
    assert todo.ed_new_files(con, 7) == [] and [r["ref"] for r in todo.ed_unread_replies(con)] == ["FIT2102#3"]
    con.close()


# ---------------------------------------------------------------- 新回复

@pytest.fixture
def post(tmp_path, clock):
    """我发的一个帖子。listing 是 Ed 列表里说的：一共几条回复、几条没读；reply 是同步把正文抓下来了。"""
    con = edlib.db_connect(tmp_path / "ed.db")
    con.execute("INSERT INTO courses (id, code, tracked) VALUES (1, 'FIT2102', 1)")
    con.execute("INSERT INTO threads (id, course_id, number, type, title, url) VALUES (5, 1, 3, 'question', 'Post', 'https://edstem.org/5')")

    def listing(total, unread):
        clock.later(0.5)
        edlib.save_thread_state(con, [{"id": 5, "user_id": 9, "reply_count": total, "new_reply_count": unread}], 9, 1)

    def reply(n):
        con.execute("INSERT INTO replies (id, thread_id, created_at) VALUES (?,5,?)", (n, (clock.at - timedelta(minutes=5)).isoformat()))

    def keys():
        data = {"ed_unread_replies": todo.ed_unread_replies(con), "days": 7}
        found = [k for k, _ in pet_alerts.arrivals(data, time.time())["replies"]]
        assert found == [a["key"] for a in pet_alerts.alerts(data, time.time())]             # 气泡和卡片算的是同一批
        return found
    yield con, listing, reply, keys
    con.close()


def test_a_reply_you_have_seen_does_not_come_back_when_its_text_arrives(post):
    con, listing, reply, keys = post
    listing(0, 0)
    assert keys() == []
    listing(1, 1)                                                           # 半小时一次的检查先看到多了一条
    first = keys()
    assert len(first) == 1
    listing(1, 1)
    reply(1)                                                                # 每小时一次的同步才把正文抓下来
    listing(1, 1)
    assert keys() == first
    listing(2, 2)                                                           # 又有人回复
    second = keys()
    reply(2)
    assert second != first and keys() == second
    listing(2, 0)                                                           # 在 Ed 上读了
    assert keys() == []


def test_a_new_reply_right_after_reading_the_last_one_counts(post):
    con, listing, reply, keys = post
    reply(1)
    listing(1, 0)
    listing(2, 1)
    first = keys()
    listing(3, 1)                                                           # 两次检查之间，读掉一条又来了一条：没读的还是 1 条
    assert len(first) == 1 and keys() != first
    now = keys()
    listing(3, 1)
    assert keys() == now


def test_unread_replies_say_when_they_came(post):
    con, listing, reply, keys = post
    reply(1)
    listing(1, 0)
    listing(2, 1)
    r = todo.ed_unread_replies(con)[0]
    assert r["last"] == r["mark"] > con.execute("SELECT max(created_at) FROM replies").fetchone()[0]     # 正文还没到，先写发现的时间
    reply(2)
    r = todo.ed_unread_replies(con)[0]
    assert r["last"] == con.execute("SELECT max(created_at) FROM replies").fetchone()[0] and r["mark"] != r["last"]
    listing(2, 1)
    con.execute("DELETE FROM threads")
    edlib.save_thread_state(con, [], 9, 1)
    assert todo.ed_unread_replies(con) == []


def test_ed_is_asked_again_while_an_announcement_is_unread(tmp_path, monkeypatch):
    path = tmp_path / "ed.db"
    con = edlib.db_connect(path)
    con.execute("INSERT INTO courses (id, code, tracked) VALUES (1, 'FIT2102', 1), (2, 'FIT2109', 1), (3, 'FIT2004', 1)")
    now = datetime.now(timezone.utc)
    for tid, cid, days in ((1, 1, 2), (2, 2, 30)):                          # 第二门课的公告是上个月的，不用管
        con.execute("INSERT INTO threads (id, course_id, number, type, title, created_at) VALUES (?,?,1,'announcement','News',?)", (tid, cid, (now - timedelta(days=days)).isoformat()))
        con.execute("INSERT INTO thread_state (thread_id, is_seen, new_reply_count) VALUES (?,0,0)", (tid,))
    con.commit()
    asked = []

    class Client:
        def me(self):
            return {"user": {"id": 9}}

        def threads(self, cid):
            asked.append(cid)
            return [{"id": 1, "is_seen": True}]
    monkeypatch.setattr(edsync, "db_connect", lambda: edlib.db_connect(path))
    edsync.refresh_state(True, Client())
    assert asked == [1] and [a["seen"] for a in todo.ed_announcements(con, 7)] == [True]
    edsync.refresh_state(True, Client())
    assert asked == [1]                                                     # 都读过了，就不再问
    con.close()


# ---------------------------------------------------------------- 新公告

def row(n, title, ts, pinned=False):
    when = f'<time data-timestamp="{int(ts)}" datetime="">x</time>' if ts else ""
    pin = '<i title="This discussion has been pinned"></i>' if pinned else ""
    return (f'<tr data-region="discussion-list-item" data-discussionid="{n}"><td>{pin}</td><th><a class="w-100" href="{BASE}/mod/forum/discuss.php?d={n}">{title}</a></th>'
            f'<td class="author-info"><div>Someone</div><div>{when}</div></td><td><time data-timestamp="{int(time.time())}"></time></td></tr>')


class Forums:
    def __init__(self, posts=None, **rows):
        self.rows, self.posts, self.asked = rows, posts or {}, []

    def course_state(self, cid):
        return {"cm": [{"id": i, "module": "forum", "name": name.replace("_", " "), "sectionnumber": 0, "url": f"{BASE}/mod/forum/view.php?id={i}"} for i, name in enumerate(self.rows, 1)],
                "section": [{"number": 0, "title": "General", "cmlist": [str(i) for i in range(1, len(self.rows) + 1)]}]}

    def html(self, url):
        self.asked.append(url)
        if "discuss.php" in url:
            return self.posts[int(url.rsplit("=", 1)[1])]
        return "<table>" + "".join(list(self.rows.values())[int(url.rsplit("=", 1)[1]) - 1]) + "</table>"


def test_new_announcements_are_not_hidden_behind_old_ones():
    now = time.time()
    old = [row(n, f"Pinned {n}", now - 60 * 86400, pinned=True) for n in range(1, 4)]                 # 置顶的旧公告占着最前面三行
    fresh = [row(n, f"News {n}", now - n * HOUR) for n in range(10, 15)]
    client = Forums(Announcements=[*old, *fresh, row(20, "Last month", now - 30 * 86400)])
    got = features.headlines(client, {"id": 1, "fullname": "FIT1000 Sample"}, now - 7 * 86400)
    assert [d["title"] for d in got] == [f"News {n}" for n in range(10, 15)]
    assert not any("discuss.php" in u for u in client.asked)                                          # 列表上就有时间，不用一帖一帖去开
    assert got[0]["time_ts"] == int(now - 10 * HOUR) and 0 <= got[0]["time_ts"] - datetime.fromisoformat(got[0]["time"]).timestamp() < 60


def test_announcements_of_every_campus_count():
    now = time.time()
    client = Forums(Announcements=[row(1, "For all", now - 5 * HOUR)], Announcements_Malaysia=[row(2, "Room change", now - HOUR)], Questions=[row(3, "Help", now)])
    assert [d["title"] for d in features.headlines(client, {"id": 1, "fullname": "FIT1000 Sample"}, now - 86400)] == ["Room change", "For all"]


def test_announcements_without_a_date_in_the_list_are_looked_up(monkeypatch):
    now = int(time.time())
    client = Forums(Announcements=[row(n, f"News {n}", 0) for n in range(1, 9)])
    client.rows = {"Announcements": [r.replace(f'data-timestamp="{now}"', "").replace("<time", "<i") for r in client.rows["Announcements"]]}
    monkeypatch.setattr(features, "discussion_posts", lambda c, n: [{"time": f"t{n}", "time_ts": now - n * 86400}])
    got = features.headlines(client, {"id": 1, "fullname": "FIT1000 Sample"}, now - 2.5 * 86400)
    assert [(d["title"], d["time"]) for d in got] == [("News 1", "t1"), ("News 2", "t2")]


# ---------------------------------------------------------------- 新邮件

def test_an_older_letter_that_moves_up_is_not_new():
    now = time.time()
    letter = lambda i, hours: {"id": f"m{i}", "title": f"Letter {i}", "time": datetime.fromtimestamp(now - hours * HOUR).astimezone().isoformat(timespec="minutes")}  # noqa: E731
    left = lambda *items: [x["id"] for x in pet_alerts.unseen({"services": {"mail": {"items": list(items)}}}, read, now)["mails"]]  # noqa: E731
    read = {}
    assert left(letter(1, 1), letter(2, 5)) == ["m1", "m2"]
    read = {"mail:m1": now, "mail:m2": now, pet_alerts.LETTER: pet_alerts.stamp(letter(1, 1)["time"])}
    assert left(letter(1, 1), letter(2, 5)) == []
    assert left(letter(2, 5), letter(3, 30)) == []                          # 删掉一封，下面补上来一封更早的
    assert left(letter(4, 0), letter(1, 1)) == ["m4"]
