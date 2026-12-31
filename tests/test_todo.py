import json
import sqlite3
import time
from datetime import datetime, timedelta, timezone

from woban import todo
from woban.moodlelib import MoodleAuthError, MoodleClient, Response, db_connect


def ed_db(path):
    con = sqlite3.connect(path)
    con.executescript("""
        CREATE TABLE courses (id INTEGER PRIMARY KEY, code TEXT, tracked INTEGER);
        CREATE TABLE modules (id INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE lessons (id INTEGER PRIMARY KEY, course_id INTEGER, module_id INTEGER, title TEXT,
                              status TEXT, is_hidden INTEGER);
        CREATE TABLE threads (id INTEGER PRIMARY KEY, course_id INTEGER, number INTEGER, type TEXT, title TEXT,
                              created_at TEXT, updated_at TEXT, url TEXT);
        CREATE TABLE thread_state (thread_id INTEGER PRIMARY KEY, new_reply_count INTEGER, is_mine INTEGER,
                                   is_watched INTEGER);
        CREATE TABLE replies (id INTEGER PRIMARY KEY, thread_id INTEGER, created_at TEXT);
        INSERT INTO replies VALUES (1, 12, '2026-10-01T00:00:00+00:00'), (2, 12, '2026-10-02T00:00:00+00:00');
        CREATE TABLE runs (id INTEGER PRIMARY KEY AUTOINCREMENT, started_at TEXT, finished_at TEXT);
        INSERT INTO runs (started_at, finished_at) VALUES ('2026-10-18T18:01:00+00:00', '2026-10-18T18:02:00+00:00');
    """)
    con.execute("INSERT INTO courses VALUES (50026, 'FIT2109 S2 2026 Malaysia ', 1), (1, 'FIT9999', 0)")
    con.execute("INSERT INTO modules VALUES (1, 'Week 3: Editors'), (2, 'Week 4: Git'), (3, 'Week 9: Perf')")
    con.executemany("INSERT INTO lessons VALUES (?,?,?,?,?,0)", [
        (1, 50026, 1, "W3 Pre-Class", "unattempted"),
        (2, 50026, 1, "W3 Workshop", "completed"),
        (3, 50026, 2, "W4 Workshop", "attempted"),       # 进度到第 4 周 → 列到第 5 周
        (4, 50026, 3, "W9 Pre-Class", "unattempted"),    # 太远，不列
        (5, 50026, None, "Getting Started", "unattempted"),   # 没有周次，不列
        (6, 1, 1, "W1 Other unit", "unattempted"),       # 没跟踪的课
    ])
    now = datetime.now(timezone(timedelta(hours=10)))
    con.executemany("INSERT INTO threads VALUES (?,?,?,?,?,?,?,?)", [
        (10, 50026, 402, "announcement", "Interview slots", (now - timedelta(days=2)).isoformat(), None, "u1"),
        (11, 50026, 12, "announcement", "Old news", (now - timedelta(days=30)).isoformat(), None, "u2"),
        (12, 50026, 99, "question", "My question", (now - timedelta(days=1)).isoformat(), now.isoformat(), "u3"),
    ])
    con.execute("INSERT INTO thread_state VALUES (12, 2, 1, 0)")
    con.commit()
    con.close()


class DeadClient:
    def call(self, *a, **k):
        raise MoodleAuthError("expired")

    def html(self, *a, **k):
        raise MoodleAuthError("expired")


def test_todo_ed_parts_and_dead_session(tmp_path, monkeypatch):
    ed_db(tmp_path / "ed.db")
    monkeypatch.setattr(todo, "ED_DB", tmp_path / "ed.db")
    monkeypatch.setattr(todo.F, "load_calendar_url", lambda: None)
    out = todo.build(DeadClient(), [{"id": 53804, "fullname": "FIT2109 x"}], days=7)

    assert [(l["week"], l["title"], l["status"]) for l in out["ed_lessons"]] == [
        (3, "W3 Pre-Class", "unattempted"), (4, "W4 Workshop", "attempted")]
    assert [a["ref"] for a in out["announcements"]] == ["FIT2109#402"]
    assert out["ed_unread_replies"] == [{"ref": "FIT2109#99", "title": "My question", "new": 2,
                                         "mine_or_watched": True, "last": "2026-10-02T00:00:00+00:00", "mark": "2026-10-02T00:00:00+00:00", "url": "u3"}]
    assert out["drafts"] == [] and out["drafts_known"] is False            # 没读到不等于没有草稿
    assert out["due"] == [] and out["possibly_missing"] == []
    assert any("截止日期缺失" in n for n in out["notes"])
    assert any("作业汇总" in n for n in out["notes"])


def test_news_read_on_ed_is_marked(tmp_path, monkeypatch):
    ed_db(tmp_path / "ed.db")
    con = sqlite3.connect(tmp_path / "ed.db")
    con.execute("ALTER TABLE thread_state ADD COLUMN is_seen INTEGER")
    con.execute("INSERT INTO thread_state (thread_id, is_seen) VALUES (10, 0)")
    con.commit()
    monkeypatch.setattr(todo, "ED_DB", tmp_path / "ed.db")
    seen = lambda: [a["seen"] for a in todo.ed_announcements(todo._ed_conn(), 7)]  # noqa: E731
    assert seen() == [False]
    con.execute("UPDATE thread_state SET is_seen = 1 WHERE thread_id = 10")
    con.commit()
    con.close()
    assert seen() == [True]


def test_todo_without_ed(tmp_path, monkeypatch):
    monkeypatch.setattr(todo, "ED_DB", tmp_path / "nope" / "ed.db")
    monkeypatch.setattr(todo.F, "load_calendar_url", lambda: None)
    out = todo.build(DeadClient(), [], days=7)
    assert out["ed_lessons"] == [] and any("还没同步过 Ed" in n for n in out["notes"])


def test_todo_hides_old_ed_cache_until_enabled_again(tmp_path, monkeypatch):
    ed_db(tmp_path / "ed.db")
    monkeypatch.setattr(todo, "ED_DB", tmp_path / "ed.db")
    monkeypatch.setattr(todo.F, "load_calendar_url", lambda: None)
    monkeypatch.setenv("WOBAN_USE_ED", "false")
    out = todo.build(None, [])
    assert not (out["ed_lessons"] or out["announcements"] or out["ed_unread_replies"])
    assert not any("Ed" in note for note in out["notes"])
    monkeypatch.setenv("WOBAN_USE_ED", "true")
    assert todo.build(None, [])["announcements"][0]["ref"] == "FIT2109#402"


def test_todo_empty_ed_db_still_says_ed_not_synced(tmp_path, monkeypatch):
    # 没设令牌时查一下 Ed 也会建出空的 ed.db；待办不能因此就不提醒 Ed 还没同步
    from woban import edlib
    edlib.db_connect(tmp_path / "ed.db").close()
    monkeypatch.setattr(todo, "ED_DB", tmp_path / "ed.db")
    monkeypatch.setattr(todo.F, "load_calendar_url", lambda: None)
    out = todo.build(DeadClient(), [], days=7)
    assert out["ed_lessons"] == [] and out["ed_unread_replies"] == []
    assert any("还没同步过 Ed" in n for n in out["notes"])


class OfflineClient:
    def courses(self):
        raise ConnectionError("offline")

    def call(self, *a, **k):
        from woban.moodlelib import MoodleError
        raise MoodleError("GET /my/courses.php -> 503")

    def html(self, *a, **k):
        import urllib.error
        raise urllib.error.URLError("no network")


def test_todo_keeps_ed_parts_when_moodle_is_unreachable(tmp_path, monkeypatch):
    ed_db(tmp_path / "ed.db")
    monkeypatch.setattr(todo, "ED_DB", tmp_path / "ed.db")
    out = todo.build(OfflineClient(), [{"id": 53804, "fullname": "FIT2109 x"}], days=7)
    assert out["due"] == [] and out["possibly_missing"] == []
    assert [a["ref"] for a in out["announcements"]] == ["FIT2109#402"]      # Ed 部分照常
    assert sum("连不上 Moodle" in n for n in out["notes"]) == 2


def test_utc_timestamps_in_ed_and_moodle_are_the_same_on_python_310(monkeypatch):
    from woban import cli_ed, edquery, output, pet_alerts
    monkeypatch.setenv("WOBAN_TIMEZONE", "Asia/Kuala_Lumpur")
    old = "2026-10-01T03:30:00Z"
    newer = "2026-10-01T03:30:00.1234567Z"
    stamp = datetime(2026, 10, 1, 3, 30, tzinfo=timezone.utc).timestamp()
    assert output.local_time(old, "%H:%M") == "11:30"
    assert output.local_time(newer, "%H:%M") == "11:30"
    assert cli_ed._when(old) == cli_ed._when(old[:-1] + "+00:00")
    assert todo.F._posted([{"datetime": old}]) == (old, stamp)
    assert pet_alerts.stamp(old) == stamp
    assert edquery.parse_since(newer) == old[:-1] + "+00:00"
    assert todo.by_time([{"time": old}, {"time": newer}])[0]["time"] == newer
    data = {"ed_unread_replies": [{"last": old}, {"last": newer, "mine_or_watched": True}]}
    recent, older = pet_alerts.replies(data, stamp + 8 * 86400)
    assert [r["last"] for r in recent] == [newer] and older == [{"last": old}]


def test_course_listing_failure_keeps_local_todo_in_cli_and_mcp(tmp_path, monkeypatch, capsys):
    from woban import cli, mcp_server
    ed_db(tmp_path / "ed.db")
    monkeypatch.setattr(todo, "ED_DB", tmp_path / "ed.db")
    monkeypatch.setattr(cli, "MoodleClient", OfflineClient)
    monkeypatch.setattr(mcp_server, "_client_or_none", OfflineClient)
    for command in ("todo", "semester"):
        assert cli.main([command, "--json"]) == 0
        view = json.loads(capsys.readouterr().out)
        assert view["announcements"][0]["ref"] == "FIT2109#402"
        assert any("课程列表" in n for n in view["notes"])
    out = mcp_server.study_todo()
    assert out["ed_lessons"] and out["ed_unread_replies"]
    assert out["due_known"] is False and out["drafts_known"] is False
    assert not any("没登录" in note for note in out["notes"])

    # 只有课程接口故障，日历还可以读取。
    monkeypatch.setattr(todo.F, "due", lambda *a, **kw: [{"id": 1, "overdue": False}])
    out = mcp_server.study_todo()
    assert out["due"] == [{"id": 1, "overdue": False}] and not out["drafts_known"]
    assert any("课程列表" in n for n in out["notes"])


class OddClient(MoodleClient):
    """Moodle 好好的，只是有几页不给看。每门课两个公告论坛，每个论坛一条今天的公告；每门课一份草稿。"""

    def __init__(self, *closed):
        super().__init__(jar={}, persist=False)
        self.closed = closed

    def get(self, url, max_hops=8):
        page, _, number = url.rpartition("?id=")
        if any(url.endswith(x) for x in self.closed):
            return Response(404, url, {})
        row = (f'<tr data-region="discussion-list-item" data-discussionid="{number}"><td><a class="w-100" href="https://example.edu/d{number}">News {number}</a></td>'
               f'<td><time data-timestamp="{int(time.time()) - 60}">today</time></td></tr>') if "forum" in page else (
               f'<tr><td>Week 1</td><td><a href="https://example.edu/mod/assign/view.php?id={number}">Essay {number}</a></td><td>-</td><td>Draft (not submitted)</td><td>-</td></tr>')
        return Response(200, url, {}, f'<table class="generaltable">{row}</table>'.encode())

    def call(self, method, args=None):
        assert method == "core_courseformat_get_state"
        return json.dumps({"cm": [{"id": args["courseid"] * 10 + n, "name": f"Announcements {n}", "module": "forum", "sectionnumber": 0} for n in (1, 2)]})


def test_one_page_that_does_not_open_hides_nothing_else(tmp_path, monkeypatch):
    monkeypatch.setattr(todo, "ED_DB", tmp_path / "nope" / "ed.db")
    monkeypatch.setattr(todo.F, "due", lambda *a, **k: [])
    units = [{"id": 1, "fullname": "FIT2102 x"}, {"id": 2, "fullname": "FIT2109 x"}, {"id": 3, "fullname": "ETW1001 x"}]
    seen = lambda out: ([n["title"] for n in out["announcements"]], [a["name"] for a in out["drafts"]], out["drafts_known"])  # noqa: E731

    news, drafts, known = seen(todo.build(OddClient(), units))
    assert sorted(news) == ["News 11", "News 12", "News 21", "News 22", "News 31", "News 32"] and drafts == ["Essay 1", "Essay 2", "Essay 3"] and known
    news, drafts, known = seen(todo.build(OddClient("forum/view.php?id=11"), units))          # 一个论坛不给看：草稿一样是看全了的
    assert sorted(news) == ["News 12", "News 21", "News 22", "News 31", "News 32"] and drafts == ["Essay 1", "Essay 2", "Essay 3"] and known
    out = todo.build(OddClient("assign/index.php?id=1"), units)
    news, drafts, known = seen(out)
    assert len(news) == 6 and drafts == ["Essay 2", "Essay 3"] and not known
    assert [n for n in out["notes"] if "FIT2102" in n and "作业汇总" in n]


def test_files_already_here_still_count_when_the_sign_in_has_run_out(tmp_path, monkeypatch):
    monkeypatch.setattr(todo, "db_connect", lambda: db_connect(tmp_path / "moodle.db"))
    monkeypatch.setattr(todo, "ED_DB", tmp_path / "ed.db")
    con = todo.db_connect()
    con.execute("INSERT INTO courses (id, code, folder, fullname, tracked, synced_at) VALUES (1, 'FIT2102', 'FIT2102 x', 'FIT2102 x', 1, '2026-01-01T00:00:00+00:00')")
    con.execute("INSERT INTO courses (id, code, folder, fullname, tracked, synced_at) VALUES (2, 'FIT2109', 'FIT2109 x', 'FIT2109 x', 0, '2026-01-01T00:00:00+00:00')")
    today = datetime.now(timezone.utc).isoformat(timespec="seconds")
    con.executemany("INSERT INTO files (course_id, source, path, size, title, synced_at) VALUES (?, ?, ?, 1, 'x', ?)", [(1, "a", "FIT2102 x/a.pdf", today), (2, "b", "FIT2109 x/b.pdf", today)])
    con.commit()
    con.close()
    out = todo.build(DeadClient(), [])
    assert [f["path"] for f in out["new_files"]] == ["FIT2102 x/a.pdf"]


def assignment(cmid, status, due_ts, course_id=1, **extra):
    draft = status.startswith("Draft")
    return {"cmid": cmid, "course_id": course_id, "course": "FIT2102", "name": f"A{cmid}", "status": status, "draft": draft, "due_ts": due_ts, "due": None,
            "missing": bool(due_ts and due_ts < 1000 and not status.startswith("Submitted")), "url": f"https://example.edu/mod/assign/view.php?id={cmid}", **extra}


def test_due_work_says_whether_it_is_a_draft_or_submitted():
    due = [{"id": n, "url": f"https://example.edu/mod/assign/view.php?id={n}"} for n in (1, 2, 3)] + [{"id": 4, "url": "https://example.edu/mod/quiz/view.php?id=1"}]
    items = [assignment(1, "Draft (not submitted)", 2000), assignment(2, "Submitted for grading", 2000), assignment(3, "No submission", 2000),
             assignment(5, "Draft (not submitted)", 900), assignment(6, "Draft (not submitted)", None), assignment(7, "Draft (not submitted)", 1000 - 40 * 86400)]
    out = todo.with_states({"due": due}, items, 1000)
    assert [d.get("state") for d in out["due"]] == ["draft", "submitted", None, None]
    assert [a["cmid"] for a in out["drafts"]] == [5, 1, 6]                       # 早就过了的那个只算可能漏交
    assert [a["cmid"] for a in out["possibly_missing"]] == [5, 7]
    # 只重新看了课 1：交掉的消失，别的课的留着
    before = {**out, "drafts": [*out["drafts"], assignment(9, "Draft (not submitted)", 5000, course_id=2)]}
    again = todo.with_states(before, [assignment(1, "Submitted for grading", 2000)], 1000, {1})
    assert [a["cmid"] for a in again["drafts"]] == [9] and again["due"][0]["state"] == "submitted"
