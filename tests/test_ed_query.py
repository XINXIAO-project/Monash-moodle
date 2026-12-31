import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from woban import edlib, edsync
from woban import edquery as query


def iso(**ago) -> str:
    return (datetime.now(timezone.utc) - timedelta(**ago)).isoformat(timespec="seconds")


def seed(conn):
    conn.executescript(edlib.SCHEMA)
    conn.executemany("INSERT INTO courses (id, code, name, tracked) VALUES (?,?,?,?)", [
        (47340, "FIT2102", "Programming paradigms", 1),
        (50026, "FIT2109 S2 2026 Malaysia ", "Computer science workshop", 1),
        (11111, "FIT1000", "Old unit", 0),
    ])
    # Ed 的时间带 +10:00；3 小时前发的帖，按字符串比会被 --since 2h 误判
    local = datetime.now(timezone(timedelta(hours=10)))
    rows = [
        (1, 47340, 42, "question", "Quiz 3 deadline", "Quizzes", "Alice", 0, 0, 2,
         (local - timedelta(hours=3)).isoformat(), "When is quiz 3 due?", iso(hours=3)),
        (2, 47340, 43, "announcement", "A1 marks are up", "Assignments", "Staff", 1, 1, 0,
         (local - timedelta(days=5)).isoformat(), "See [marks](https://x/m)", iso(days=5)),
        (3, 50026, 42, "question", "Interview allocation", "Assignments", "Bob", 0, 0, 1,
         (local - timedelta(days=1)).isoformat(), "Where is the sheet?", iso(days=1)),
    ]
    for r in rows:
        conn.execute("""INSERT INTO threads (id, course_id, number, type, title, category, author,
            is_pinned, is_staff_answered, reply_count, created_at, updated_at, body, url, first_seen,
            is_private, is_answered)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,0)""",
                     (*r[:10], r[10], r[10], r[11], f"https://edstem.org/au/courses/{r[1]}/discussion/{r[0]}", r[12]))
    conn.executemany("""INSERT INTO replies (id, thread_id, parent_id, kind, depth, author, is_staff,
        is_endorsed, vote_count, created_at, text, first_seen) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""", [
        (10, 1, None, "answer", 0, "Tutor", 1, 1, 0, iso(hours=2), "Friday 11:55pm, on Moodle", iso(hours=2)),
        (11, 1, 10, "comment", 1, "Alice", 0, 0, 0, iso(hours=1), "thanks!", iso(minutes=5)),
        (12, 3, None, "comment", 0, "Tutor", 1, 0, 0, iso(days=1), "Pinned post has the allocation sheet", iso(days=1)),
    ])
    conn.execute("INSERT INTO attachments VALUES (1, 10, 'file', 'rubric.pdf', 'https://s/r')")
    conn.execute("INSERT INTO runs (started_at, finished_at) VALUES (?, ?)", (iso(minutes=10), iso(minutes=9)))
    conn.commit()


class QueryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_data = edlib.DATA_DIR
        edlib.DATA_DIR = Path(self.tmp.name)
        self.conn = edlib.db_connect(Path(self.tmp.name) / "ed.db")
        seed(self.conn)

    def tearDown(self):
        edlib.DATA_DIR = self.old_data
        self.conn.close()
        self.tmp.cleanup()

    def test_course_by_code_word_id_or_name(self):
        self.assertEqual(query.resolve_course(self.conn, "FIT2109")["id"], 50026)
        self.assertEqual(query.resolve_course(self.conn, "fit2102")["id"], 47340)
        self.assertEqual(query.resolve_course(self.conn, "47340")["id"], 47340)
        self.assertEqual(query.resolve_course(self.conn, "paradigms")["id"], 47340)
        with self.assertRaises(query.NotFound):
            query.resolve_course(self.conn, "FIT9999")

    def _second_campus(self):
        """FIT2109 在 Ed 上再多两门：另一个校区（有同编号的帖子）和单独放课件的一门。"""
        from woban.lessons import ensure_lessons_schema
        c = self.conn
        ensure_lessons_schema(c)
        c.executemany("INSERT INTO courses (id, code, name, tracked) VALUES (?,?,?,1)", [
            (50500, "FIT2109 S2 2026 Clayton", "Computer science workshop"), (7001, "FIT2109 - Textbook", "Textbook")])
        c.execute("""INSERT INTO threads (id, course_id, number, type, title, category, author, created_at, updated_at,
                     body, url, first_seen, is_private, is_answered, is_staff_answered, is_pinned, reply_count)
                     VALUES (4, 50500, 42, 'question', 'Clayton room', 'General', 'Cat', ?, ?, 'Which room is the sheet in?',
                     'u', ?, 0, 0, 0, 0, 0)""", (iso(hours=1), iso(hours=1), iso(hours=1)))
        c.execute("INSERT INTO lessons (id, course_id, idx, title, status) VALUES (71, 7001, 0, 'Chapter 1', 'attempted')")
        c.commit()

    def test_unit_code_covers_every_tracked_ed_course(self):
        self._second_campus()
        ids = lambda ref: [c["id"] for c in query.resolve_courses(self.conn, ref)]  # noqa: E731
        self.assertEqual(ids("FIT2109"), [50500, 50026, 7001])
        self.assertEqual(ids("fit2109 malaysia"), [50026])            # 加上校区或写 id 就只剩一门
        self.assertEqual(ids("50026"), [50026])
        self.assertEqual(ids("Textbook"), [7001])
        self.assertEqual({t["id"] for t in query.list_threads(self.conn, "FIT2109")}, {3, 4})
        self.assertEqual({t["id"] for t in query.search(self.conn, "sheet", "FIT2109")}, {3, 4})
        new = query.new_activity(self.conn, since="2d", course="FIT2109")
        self.assertEqual({t["id"] for t in new["new_threads"]}, {3, 4})
        # 课件只在 Textbook 那门里，写课号也要找得到
        self.assertEqual([l["title"] for l in query.lessons(self.conn, "FIT2109")], ["Chapter 1"])
        self.conn.execute("UPDATE courses SET tracked=0 WHERE id=50500")
        self.assertEqual(ids("FIT2109"), [50026, 7001])               # 没跟踪的不混进来

    def test_same_number_in_two_courses_is_never_guessed(self):
        self._second_campus()
        refs = {t["id"]: t["ref"] for t in query.list_threads(self.conn)}
        self.assertEqual(refs, {1: "FIT2102#42", 2: "FIT2102#43", 3: "50026#42", 4: "50500#42"})
        for tid, ref in refs.items():
            self.assertEqual(query.resolve_thread(self.conn, ref), tid)
        self.assertEqual(query.resolve_thread(self.conn, "FIT2109 Clayton#42"), 4)
        with self.assertRaisesRegex(query.NotFound, "50026#42.*50500#42"):
            query.resolve_thread(self.conn, "FIT2109#42")

    def test_lessons_from_two_courses_say_which_one(self):
        self._second_campus()
        self.conn.execute("INSERT INTO lessons (id, course_id, idx, title, status) VALUES (72, 50026, 0, 'Chapter 1', 'completed')")
        self.assertEqual([(l["id"], l["course"]) for l in query.lessons(self.conn, "FIT2109")],
                         [(71, "FIT2109 - Textbook"), (72, "FIT2109 S2 2026 Malaysia")])
        from woban.cli_ed import _render_lessons
        self.assertIn("# FIT2109 - Textbook", _render_lessons(query.lessons(self.conn, "FIT2109")))
        from woban.lesson_reader import find_lesson
        with self.assertRaisesRegex(query.NotFound, "71 Chapter 1（FIT2109 - Textbook）"):
            find_lesson(self.conn, "FIT2109", "Chapter 1")
        self.assertEqual(find_lesson(self.conn, "FIT2109", 72)["id"], 72)

    def test_thread_refs(self):
        self.assertEqual(query.resolve_thread(self.conn, "FIT2109#42"), 3)
        self.assertEqual(query.resolve_thread(self.conn, "https://edstem.org/au/courses/47340/discussion/2"), 2)
        self.assertEqual(query.resolve_thread(self.conn, "1"), 1)
        with self.assertRaises(query.NotFound):     # #42 两门课都有
            query.resolve_thread(self.conn, "#42")

    def test_since_compares_real_instants_not_strings(self):
        refs = [t["ref"] for t in query.list_threads(self.conn, since="4h")]
        self.assertEqual(refs, ["FIT2102#42"])
        self.assertEqual([t["ref"] for t in query.list_threads(self.conn, since="2h")], [])

    def test_filters_and_untracked_courses_hidden(self):
        self.assertEqual([t["id"] for t in query.list_threads(self.conn)], [1, 3, 2])
        self.assertEqual([t["id"] for t in query.list_threads(self.conn, unanswered=True)], [1, 3])
        self.assertEqual([t["id"] for t in query.list_threads(self.conn, "FIT2102", category="assign")], [2])
        self.assertEqual(query.list_threads(self.conn, "FIT2102", type_="announcement")[0]["title"], "A1 marks are up")

    def test_search_needs_every_word_and_looks_in_replies(self):
        hits = query.search(self.conn, "friday moodle")
        self.assertEqual([h["id"] for h in hits], [1])
        self.assertEqual(hits[0]["match_in"], "reply")
        self.assertEqual(query.search(self.conn, "quiz nothing-like-this"), [])
        self.assertEqual([h["id"] for h in query.search(self.conn, "allocation", course="FIT2109")], [3])

    def test_thread_nests_replies_and_attachments(self):
        t = query.get_thread(self.conn, "FIT2102#42")
        self.assertEqual([r["id"] for r in t["replies"]], [10, 11])
        self.assertEqual(t["replies"][0]["attachments"], [{"kind": "file", "name": "rubric.pdf", "url": "https://s/r"}])
        md = query.thread_markdown(t)
        self.assertIn("# Quiz 3 deadline", md)
        self.assertIn("**✅ Tutor**", md)
        self.assertIn("  thanks!", md)

    def test_thread_keeps_all_descendants_when_the_parent_is_gone(self):
        self.conn.execute("UPDATE replies SET parent_id=9 WHERE id=10")
        t = query.get_thread(self.conn, "FIT2102#42")
        self.assertEqual([r["id"] for r in t["replies"]], [10, 11])
        self.assertIn("thanks!", query.thread_markdown(t))

    def test_todo_can_reopen_same_number_posts_from_different_campuses(self):
        from woban import todo
        self._second_campus()
        self.conn.execute("UPDATE threads SET type='announcement' WHERE id IN (3,4)")
        self.conn.execute("INSERT INTO thread_state(thread_id, new_reply_count) VALUES (3,1),(4,1)")
        for posts in (todo.ed_announcements(self.conn, 3), todo.ed_unread_replies(self.conn)):
            self.assertEqual({query.resolve_thread(self.conn, r["ref"]) for r in posts}, {3, 4})

    def test_new_activity_advances_cursor(self):
        first = query.new_activity(self.conn, cursor="t")          # 第一次默认 3 天
        self.assertEqual([t["id"] for t in first["new_threads"]], [1, 3])
        self.assertEqual(first["threads_with_new_replies"], [])    # 帖 1 本身就是新帖，不重复列
        again = query.new_activity(self.conn, cursor="t")
        self.assertEqual(again["new_threads"], [])
        peek = query.new_activity(self.conn, since="30m", cursor="t", advance=True)
        self.assertEqual([r["text"] for t in peek["threads_with_new_replies"] for r in t["new_replies"]], ["thanks!"])
        self.assertEqual(query.read_cursor("t"), again["until"])   # 给了 since 不动游标

    def test_course_cursor_does_not_consume_another_unit_or_the_whole_feed(self):
        def ids(course):
            return {t["id"] for t in query.new_activity(self.conn, course=course)["new_threads"]}
        self.assertEqual(ids("FIT2102"), {1})
        self.assertEqual(ids("47340"), set())  # 同一门课换个写法，进度一样
        self.assertEqual(ids("FIT2109"), {3})
        self.assertEqual(ids(None), {1, 3})
        self.assertEqual(ids("FIT2109"), set())

    def test_limited_feed_keeps_unread_threads_and_replies(self):
        from woban import mcp_server
        from unittest.mock import patch
        self.conn.execute("UPDATE threads SET first_seen=? WHERE id IN (1,3)", (iso(minutes=2),))
        self.conn.execute("INSERT INTO replies(id, thread_id, first_seen, created_at, text) VALUES(13,2,?,?,?)",
                          (iso(minutes=1), iso(minutes=1), "older post"))
        with patch.object(mcp_server, "_ed", return_value=self.conn):
            first = mcp_server.t_ed_updates({"limit": 1})
            self.assertEqual([t["id"] for t in first["new_threads"]], [1])
            self.assertEqual([t["id"] for t in first["threads_with_new_replies"]], [2])
            self.assertTrue(first["has_more"])
            peek = mcp_server.t_ed_updates({"limit": 1, "peek": True})
            second = mcp_server.t_ed_updates({"limit": 1})
            for key in ("new_threads", "threads_with_new_replies", "has_more", "since"):
                self.assertEqual(peek[key], second[key])
            self.assertEqual([t["id"] for t in second["new_threads"]], [3])
            self.assertEqual(second["threads_with_new_replies"], [])
            self.assertFalse(second["has_more"])
            self.assertEqual(mcp_server.t_ed_updates({})["new_threads"], [])

    def test_mcp_large_reply_batch_keeps_valid_json_and_every_thread_reference(self):
        from unittest.mock import patch
        from woban import mcp_server as mcp
        self.conn.execute("UPDATE threads SET first_seen=?", (iso(days=10),))
        self.conn.executemany("INSERT INTO replies(id,thread_id,first_seen,created_at,text) VALUES (?,1,?,?,?)",
                              [(20 + i, iso(minutes=1), iso(seconds=80 - i), '中"\\' * 390) for i in range(70)])
        with patch.object(mcp, "_ed", return_value=self.conn):
            response = mcp.call_tool("list_ed_updates", {})["content"][0]["text"]
            self.assertLessEqual(len(response), mcp.MAX_OUT)
            data = json.loads(response)
            replies = {t["id"]: t for t in data["threads_with_new_replies"]}
            self.assertEqual(set(replies), {1, 3})
            for t in replies.values():
                self.assertEqual(query.resolve_thread(self.conn, t["ref"]), t["id"])
            self.assertEqual(len(replies[1]["new_replies"]) + replies[1]["omitted_replies"], 72)
            self.assertEqual(len(replies[3]["new_replies"]), 1)
            self.assertIn("read_ed_thread", data["note"])
            self.assertFalse(mcp.t_ed_updates({})["threads_with_new_replies"])

    def test_mcp_large_titles_keep_clickable_references_across_pages(self):
        from unittest.mock import patch
        from woban import mcp_server as mcp
        ts = iso(minutes=2)
        self.conn.executemany("INSERT INTO threads(id,course_id,number,title,first_seen,created_at) VALUES (?,47340,?,?,?,?)",
                              [(tid, tid, "长标题" * 500, ts, ts) for tid in range(1000, 1110)])
        got = []
        with patch.object(mcp, "_ed", return_value=self.conn):
            for _ in range(5):
                text = mcp.call_tool("list_ed_updates", {"limit": 1000})["content"][0]["text"]
                self.assertLessEqual(len(text), mcp.MAX_OUT)
                page = json.loads(text)
                got.extend(query.resolve_thread(self.conn, t["ref"]) for t in page["new_threads"])
                if not page["has_more"]:
                    break
        self.assertCountEqual(got, [1, 3, *range(1000, 1110)])

    def test_old_post_replies_are_paged_without_skips_or_repeats(self):
        self.conn.execute("UPDATE threads SET first_seen=?", (iso(days=10),))
        first = query.new_activity(self.conn, limit=1)
        self.assertEqual([t["id"] for t in first["threads_with_new_replies"]], [1])
        second = query.new_activity(self.conn, limit=1)
        self.assertEqual([t["id"] for t in second["threads_with_new_replies"]], [3])
        self.assertEqual(query.new_activity(self.conn, limit=1)["threads_with_new_replies"], [])

    def test_an_ed_sync_batch_committed_after_a_check_is_not_lost(self):
        from contextlib import closing
        with closing(edlib.db_connect(Path(self.tmp.name) / "ed.db")) as writer:
            # 同步每 20 帖提交一次。查询时另外的连接还看不到这一批，但 first_seen 已经写好了。
            at = iso(seconds=5)
            writer.execute("INSERT INTO threads(id, course_id, number, first_seen, created_at) VALUES (98,47340,98,?,?)", (at, at))
            writer.execute("INSERT INTO replies(id,thread_id,first_seen,text) VALUES (99,2,?,'late')", (at,))
            before = query.new_activity(self.conn)
            self.assertNotIn(98, [t["id"] for t in before["new_threads"]])
            writer.commit()
        next_page = query.new_activity(self.conn)
        self.assertEqual([t["id"] for t in next_page["new_threads"]], [98])
        self.assertEqual([r["text"] for t in next_page["threads_with_new_replies"] for r in t["new_replies"]], ["late"])
        after = query.new_activity(self.conn)
        self.assertEqual((after["new_threads"], after["threads_with_new_replies"]), ([], []))

    def test_updates_arriving_in_the_cursor_second_and_bad_limit(self):
        from unittest.mock import patch
        with self.assertRaises(ValueError):
            query.new_activity(self.conn, limit=0)
        self.assertIsNone(query.read_cursor("cli"))
        at = edlib.now_iso()
        with patch.object(edlib, "now_iso", return_value=at):
            query.new_activity(self.conn)
            self.conn.execute("INSERT INTO replies(id,thread_id,first_seen,text) VALUES (21,1,?,?)", (at, "new"))
            got = query.new_activity(self.conn)["threads_with_new_replies"]
            self.assertEqual([r["text"] for t in got for r in t["new_replies"]], ["new"])
            self.assertEqual(query.new_activity(self.conn)["threads_with_new_replies"], [])
            self.conn.execute("INSERT INTO replies(id,thread_id,first_seen,text) VALUES (22,1,?,?)", (at, "next"))
            got = query.new_activity(self.conn)["threads_with_new_replies"]
            self.assertEqual([r["text"] for t in got for r in t["new_replies"]], ["next"])

    def test_since_parsing(self):
        self.assertTrue(query.parse_since("2026-09-01").startswith("2026-08-3") or
                        query.parse_since("2026-09-01").startswith("2026-09-01"))
        with self.assertRaises(ValueError):
            query.parse_since("yesterday")


class CliTests(unittest.TestCase):
    """管道里默认输出 JSON；找不到东西退 4。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        conn = edlib.db_connect(Path(self.tmp.name) / "data" / "ed.db")
        seed(conn)
        conn.close()
        self.env = {**os.environ, "WOBAN_HOME": self.tmp.name}

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-m", "woban", "ed", *args], env=self.env,
                              capture_output=True, text=True, encoding="utf-8", timeout=30)

    def test_piped_output_is_json(self):
        r = self.run_cli("threads", "FIT2102")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([t["ref"] for t in json.loads(r.stdout)], ["FIT2102#42", "FIT2102#43"])

    def test_text_flag_and_search_without_course(self):
        r = self.run_cli("search", "allocation", "--text")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("FIT2109#42", r.stdout)

    def test_show_markdown_and_missing_thread(self):
        self.assertIn("rubric.pdf", self.run_cli("show", "1", "--json").stdout)
        r = self.run_cli("show", "FIT2102#999")
        self.assertEqual(r.returncode, 4)
        self.assertIn("没有帖子", r.stderr)


class ThreadStateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.conn = edlib.db_connect(Path(self.tmp.name) / "ed.db")
        seed(self.conn)
        # 列表项的样子照 Ed 实际返回：is_watched 没关注时是 null
        edlib.save_thread_state(self.conn, [
            {"id": 1, "user_id": 1001, "is_starred": False, "is_watched": True, "is_seen": True,
             "new_reply_count": 1, "accepted_id": 10},
            {"id": 2, "user_id": 5, "is_starred": True, "is_watched": None, "is_seen": True,
             "new_reply_count": 0, "accepted_id": None},
            {"id": 3, "user_id": 6, "is_starred": False, "is_watched": None, "is_seen": False,
             "new_reply_count": None, "accepted_id": None},
        ], me=1001)
        self.conn.commit()

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def refs(self, **kw):
        return [t["ref"] for t in query.list_threads(self.conn, **kw)]

    def test_state_filters(self):
        self.assertEqual(self.refs(state=("starred",)), ["FIT2102#43"])
        self.assertEqual(self.refs(state=("mine",)), ["FIT2102#42"])
        self.assertEqual(self.refs(state=("watching",)), ["FIT2102#42"])
        self.assertEqual(self.refs(state=("unseen",)), ["FIT2109#42"])
        self.assertEqual(self.refs(state=("mine", "starred")), [])
        row = query.list_threads(self.conn, state=("mine",))[0]
        self.assertTrue(row["is_mine"] and row["is_watched"] and not row["is_starred"])
        self.assertEqual(row["new_reply_count"], 1)

    def test_following_returns_only_the_unread_replies(self):
        rows = query.following(self.conn)
        self.assertEqual([t["ref"] for t in rows], ["FIT2102#42"])
        self.assertEqual([r["text"] for r in rows[0]["new_replies"]], ["thanks!"])   # 最新的 1 条

    def test_following_prioritises_watched_threads_before_applying_the_limit(self):
        at = iso(minutes=10)
        ids = range(1000, 1501)
        self.conn.executemany("INSERT INTO threads(id,course_id,number,created_at,updated_at) VALUES (?,47340,?,?,?)",
                              [(n, n, at, at) for n in ids])
        self.conn.executemany("INSERT INTO thread_state(thread_id,new_reply_count) VALUES (?,1)", [(n,) for n in ids])
        self.assertEqual([t["id"] for t in query.following(self.conn, limit=1)], [1])

    def test_accepted_answer_is_marked(self):
        md = query.thread_markdown(query.get_thread(self.conn, "FIT2102#42"))
        self.assertIn("✔ 已采纳 ✅ Tutor", md)
        self.assertIn("我发的", md)

    def test_reading_on_ed_clears_the_count_without_a_full_sync(self):
        class Client:
            asked: list = []

            def me(self):
                return {"user": {"id": 1001}}

            def threads(self, cid):
                self.asked.append(cid)
                return [{"id": 2, "user_id": 5, "is_seen": True, "new_reply_count": 0}]      # 1 在 Ed 上删了
        self.conn.execute("UPDATE courses SET tracked=1")
        self.conn.commit()
        both = [r[0] for r in self.conn.execute("SELECT id FROM courses ORDER BY id")]
        real, edsync.db_connect = edsync.db_connect, lambda: edlib.db_connect(Path(self.tmp.name) / "ed.db")
        try:
            edsync.refresh_state(True, Client())
            self.assertEqual(Client.asked, [self.conn.execute("SELECT course_id FROM threads WHERE id=1").fetchone()[0]])      # 只问还有未读的那门课
            self.assertEqual(query.following(self.conn), [])
            edsync.refresh_state(client=Client())
            self.assertEqual(sorted(Client.asked[1:]), both)
        finally:
            edsync.db_connect = real

    def test_threads_without_state_still_list(self):
        self.conn.execute("DELETE FROM thread_state")
        self.assertEqual(len(query.list_threads(self.conn)), 3)
