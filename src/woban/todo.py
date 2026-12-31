"""本周待办：把 Moodle 和 Ed 两边“要我做点什么”的东西合成一张清单。

    monash todo [--days 7]

  - Moodle：接下来 N 天的截止/日历事件（会话失效时用 iCal 订阅链接）、已过截止但没交也没分的作业；
  - 最近 N 天新上的课件（读本地库，不发请求；一门课第一次同步时下来的不算）；
  - Ed：还没做完的 lesson（只到你目前进度的下一周）、最近 N 天的公告、有未读新回复的帖子。

Ed 的部分读本地的 ed.db（只读打开），不发请求；库由 sync 维护。
Moodle 某一块拿不到（比如会话失效后作业汇总要登录）就在 notes 里说一声，其余照常给。
"""
from __future__ import annotations

import re
import sqlite3
import time
import urllib.error
from contextlib import closing
from datetime import datetime, timedelta, timezone

from . import features as F
from .paths import load_settings
from .edlib import DB_PATH as ED_DB
from .edquery import thread_refs
from .moodlelib import MoodleAuthError, MoodleClient, MoodleError, MoodleRefused, db_connect, get_state
from .syncer import ASSETS, course_code
from .timestamps import stamp

# 没网、Moodle 抽风：这些错误只影响 Moodle 那一块，Ed 部分读的是本地库，照常给
NETWORK_ERRORS = (MoodleError, urllib.error.URLError, TimeoutError, ConnectionError)

WEEK_RE = re.compile(r"\bW(?:eek)?\s*(\d{1,2})\b", re.I)


def _week(*texts: str | None) -> int | None:
    for t in texts:
        m = WEEK_RE.search(t or "")
        if m:
            return int(m.group(1))
    return None


def _code(s: str | None) -> str:
    m = re.search(r"[A-Z]{3}\d{4}", s or "")
    return m.group(0) if m else (s or "").strip()


def _ed_conn() -> sqlite3.Connection | None:
    """还没完整同步过 Ed 就返回 None。

    只看 ed.db 在不在不够：没设令牌时查一下 Ed（命令行或 Claude 里）也会建出一个空库，
    这时候待办里 Ed 部分全是空的，却不会再提醒“Ed 还没同步”，看起来像是真的没有新东西。
    """
    db = ED_DB
    if not load_settings().get("use_ed", True) or not db.exists():
        return None
    con = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True, timeout=10)
    con.row_factory = sqlite3.Row
    try:
        synced = con.execute("SELECT 1 FROM runs WHERE finished_at IS NOT NULL LIMIT 1").fetchone()
    except sqlite3.OperationalError:
        synced = None
    if synced is None:
        con.close()
        return None
    return con


def ed_lessons_todo(con: sqlite3.Connection) -> list[dict]:
    """没做完的 lesson，只到“目前进度的下一周”。

    Ed 的 lesson 没有截止日期，也不知道现在是第几周（Monash 有期中假，按开学日推算会差一周），
    所以用你自己的进度判断：每门课里做过（attempted/completed）的最大周次 + 1。
    这样落下的前几周会列出来，还没到的后几周不会刷屏。
    """
    rows = con.execute("""SELECT l.id, l.course_id, l.title, l.status, m.name AS module, c.code
                          FROM lessons l LEFT JOIN modules m ON m.id = l.module_id
                          JOIN courses c ON c.id = l.course_id
                          WHERE c.tracked = 1 AND COALESCE(l.is_hidden, 0) = 0""").fetchall()
    by_course: dict[int, list] = {}
    for r in rows:
        by_course.setdefault(r["course_id"], []).append(r)
    out = []
    for cid, ls in by_course.items():
        done_weeks = [w for r in ls if r["status"] in ("attempted", "completed")
                      and (w := _week(r["title"], r["module"])) is not None]
        upto = (max(done_weeks) + 1) if done_weeks else 1
        for r in ls:
            w = _week(r["title"], r["module"])
            if r["status"] == "completed" or w is None or w > upto:
                continue
            out.append({"course": _code(r["code"]), "week": w, "title": r["title"], "status": r["status"],
                        "url": f"https://edstem.org/au/courses/{cid}/lessons/{r['id']}"})
    return sorted(out, key=lambda x: (x["course"], x["week"], x["title"]))


def ed_announcements(con: sqlite3.Connection, days: int) -> list[dict]:
    """seen：在 Ed 上读过了。"""
    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    try:
        read = {r["thread_id"] for r in con.execute("SELECT thread_id FROM thread_state WHERE is_seen = 1")}
    except sqlite3.OperationalError:       # 旧版本建的库，还没有这张表
        read = set()
    rows = con.execute("""SELECT t.id, t.course_id, t.number, t.title, t.created_at, t.url, c.code AS course_code FROM threads t
                          JOIN courses c ON c.id = t.course_id
                          WHERE c.tracked = 1 AND t.type = 'announcement'
                            AND julianday(t.created_at) >= julianday(?)
                          ORDER BY julianday(t.created_at) DESC""", (since,)).fetchall()
    refs = thread_refs(con, rows)
    return [{"course": _code(r["course_code"]), "source": "ed", "ref": refs[r["id"]],
             "title": r["title"], "time": r["created_at"], "url": r["url"], "seen": r["id"] in read} for r in rows]


def ed_unread_replies(con: sqlite3.Connection) -> list[dict]:
    """last：最后一条回复是什么时候的。mark：这一批没读过的回复的记号，又有人回复才会变（见 pet_alerts.arrivals）。

    Ed 先告诉我们又多了一条没读的，正文要等下次同步才有。所以记号用发现的时间，不用最后一条回复的时间，不然正文一到又会变一次。
    """
    try:
        rows = con.execute("""SELECT t.id, t.course_id, t.number, t.title, t.url, c.code AS course_code, u.new_reply_count, u.is_mine, u.is_watched,
                                     (SELECT r.created_at FROM replies r WHERE r.thread_id = t.id ORDER BY julianday(r.created_at) DESC, r.id DESC LIMIT 1) AS last
                              FROM thread_state u JOIN threads t ON t.id = u.thread_id
                              JOIN courses c ON c.id = t.course_id
                              WHERE c.tracked = 1 AND u.new_reply_count > 0
                              ORDER BY (u.is_mine OR u.is_watched) DESC, julianday(t.updated_at) DESC""").fetchall()
    except sqlite3.OperationalError:       # 还没同步过 Ed
        return []
    try:
        found = {r["thread_id"]: r for r in con.execute("SELECT thread_id, at, last FROM thread_news WHERE at IS NOT NULL")}
    except sqlite3.OperationalError:       # 旧版本建的库，还没有这张表
        found = {}
    out = []
    refs = thread_refs(con, rows)
    for r in rows:
        new = found.get(r["id"])
        ref, code = refs[r["id"]], _code(r["course_code"])
        out.append({"ref": ref, **({"course": code} if not ref.startswith(code + "#") else {}), "title": r["title"], "new": r["new_reply_count"],
                    "mine_or_watched": bool(r["is_mine"] or r["is_watched"]), "last": new["at"] if new and new["last"] == r["last"] else r["last"],
                    "mark": new["at"] if new else r["last"], "url": r["url"]})
    return out


def by_time(news: list[dict]) -> list[dict]:
    return sorted(news, key=lambda n: stamp(n["time"]), reverse=True)


def new_files(courses: list[dict], days: int) -> list[dict]:
    """最近 N 天新上的、或者被老师换过的课件，全部列出来，新的在前。

    synced_at 是这份内容第一次出现的时间（见 syncer._dated）。一门课第一次同步时下来的不是新上的，不算；第一次还没同步完，就还没有新课件。
    courses 是空的，多半是登录过期了，就看以前选好的那几门：课件已经在这台电脑上了，不用登录。
    """
    since, out = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds"), []
    con = db_connect()
    try:
        for cid in {int(c["id"]) for c in courses} or {r["id"] for r in con.execute("SELECT id FROM courses WHERE tracked=1")}:
            course = con.execute("SELECT code, synced_at FROM courses WHERE id=?", (cid,)).fetchone()
            first = (get_state(con, f"first_sync:{cid}") or {}).get("at") or (course and course["synced_at"])
            if not course or not first:
                continue
            out += [{"course": _code(course["code"]), "path": r["path"], "activity": r["title"], "synced_at": r["synced_at"]} for r in con.execute(
                """SELECT path, title, synced_at FROM files WHERE course_id=? AND removed_at IS NULL AND synced_at >= ? AND synced_at > ?
                   AND path NOT LIKE '%.transcript.md' AND COALESCE(section, '') != ?""", (cid, since, first, ASSETS))]
    finally:
        con.close()
    return sorted(out, key=lambda f: (f["synced_at"], f["path"]), reverse=True)


def ed_new_files(con: sqlite3.Connection, days: int) -> list[dict]:
    """Ed Lessons 里最近 N 天新上的或者换过的课件，和 new_files 一样。id：Ed 上插进新的一页，后面的文件名会跟着变，不能靠路径认。"""
    from .content_index import ED_PREFIX
    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")
    try:
        rows = con.execute("""SELECT f.id, f.local_path, f.added_at, l.title AS lesson, c.code FROM lesson_files f
                              JOIN lessons l ON l.id = f.lesson_id JOIN courses c ON c.id = f.course_id
                              WHERE c.tracked = 1 AND f.local_path IS NOT NULL AND f.type != 'webpage' AND f.added_at >= ?""", (since,)).fetchall()
    except sqlite3.OperationalError:       # 旧版本建的库，还没有这一栏
        return []
    return [{"course": _code(r["code"]), "path": ED_PREFIX + r["local_path"], "activity": r["lesson"], "synced_at": r["added_at"], "id": f"ed{r['id']}"} for r in rows]


DRAFT_DAYS = 14          # 过了截止这么多天还在草稿里的不再单独列，“可能漏交”里还有


def _cmid(url: str | None) -> int | None:
    m = re.search(r"/mod/assign/view\.php\?(?:[^#]*&)?id=(\d+)", url or "")
    return int(m.group(1)) if m else None


def with_states(out: dict, items: list[dict], now: float, read: set[int] | None = None) -> dict:
    """把作业的提交状态并进待办：还在草稿里的、可能漏交的，日历里那几条也标上 state。

    read 是这次只重新看了哪几门课，别的课留着原来的。
    """
    def kept(key: str) -> list[dict]:
        return [a for a in out.get(key) or [] if a.get("course_id") not in read] if read is not None else []
    states = {a["cmid"]: "draft" if a["draft"] else "submitted" if a["status"].lower().startswith("submitted") else None for a in items if a["cmid"]}
    due = [{**d, "state": states[_cmid(d.get("url"))]} if _cmid(d.get("url")) in states else d for d in out.get("due") or []]
    drafts = [a for a in items if a["draft"] and (not a["due_ts"] or a["due_ts"] > now - DRAFT_DAYS * 86400)]
    return {**out, "due": due, "drafts": sorted(kept("drafts") + drafts, key=lambda a: a["due_ts"] or float("inf")),
            "possibly_missing": kept("possibly_missing") + [a for a in items if a["missing"]]}


def build(client: MoodleClient | None, courses: list[dict] | None = None, days: int = 7) -> dict:
    """courses 没指定时读取跟踪的课。取不到课程列表也保留独立的日历和本地数据。"""
    notes: list[str] = []
    out: dict = {"days": days, "generated_at": datetime.now(timezone.utc).isoformat(timespec="minutes")}
    if courses is None:
        courses = []
        if client is not None:
            from . import jobs
            try:
                with closing(db_connect()) as moodle:
                    courses = jobs.tracked_courses(moodle, jobs.load_courses(client, moodle))
            except MoodleAuthError:
                client = None  # 下面的 due 仍可使用日历订阅
            except NETWORK_ERRORS:
                notes.append("Moodle 课程列表暂时无法读取：作业汇总和 Moodle 公告缺失")

    sources: set[str] = set()
    try:
        out["due"] = [d for d in F.due(client, days, include_overdue_days=0, sources=sources) if not d["overdue"]]
        if "ical" in sources:          # 一条截止都没有时也要说，不然会被当成“这几天没事”
            notes.append("Moodle 会话失效：截止日期来自日历订阅链接，没有提交状态")
    except MoodleAuthError:
        out["due"] = []
        notes.append("Moodle 没登录（或登录已过期），也没有日历订阅链接：截止日期缺失")
    except NETWORK_ERRORS as e:
        out["due"], out["due_known"] = [], False
        notes.append(f"连不上 Moodle（{e}）：截止日期缺失，稍后再试")

    items, news = [], []
    now = int(time.time())
    read_all = client is not None and bool(courses)
    for c, what in ((c, what) for c in courses for what in ("作业汇总", "公告")):
        if client is None:
            break
        try:
            if what == "公告":
                news += [{"course": course_code(c), "source": "moodle", "ref": None, "title": n["title"], "time": n["time"], "url": n["url"]}
                         for n in F.headlines(client, c, now - days * 86400)]
            else:
                items += F.assignments(client, c)
        except MoodleRefused as e:               # 只有这一样打不开，别的课照看
            notes.append(f"{course_code(c)} 的{what}打不开（{e}）")
            read_all = read_all and what == "公告"
        except MoodleAuthError:
            notes.append("Moodle 会话失效：作业汇总和 Moodle 公告缺失")
            read_all = False
            break
        except NETWORK_ERRORS as e:
            notes.append(f"连不上 Moodle（{e}）：作业汇总和 Moodle 公告缺失")
            read_all = False
            break
    out = with_states(out, items, now)
    out["drafts_known"] = read_all          # 没看全的话，没列出来的不等于已经提交
    out["new_files"] = new_files(courses, days)

    con = _ed_conn()
    if con is None:
        if load_settings().get("use_ed", True):      # 不用 Ed 的人不提醒
            notes.append("还没同步过 Ed（没设置令牌，或者第一次同步还没跑完）：Ed 部分缺失")
        out.update(ed_lessons=[], ed_unread_replies=[])
    else:
        with con:
            try:
                out["ed_lessons"] = ed_lessons_todo(con)
            except sqlite3.OperationalError:
                out["ed_lessons"] = []
            news += ed_announcements(con, days)
            out["ed_unread_replies"] = ed_unread_replies(con)
            out["new_files"] = sorted(out["new_files"] + ed_new_files(con, days), key=lambda f: f["synced_at"], reverse=True)
        con.close()
    out["announcements"] = by_time(news)
    from . import changes
    out["changes"] = changes.recent(limit=20)
    if load_settings().get("ontrack_enabled"):
        from . import ontrack
        ot = ontrack.todo_summary(days)
        if ot is not None:
            if ot.get("missing_cache"):
                notes.append("还没同步过 OnTrack（monash ontrack sync）：OnTrack 任务缺失")
            out["ontrack"] = {
                "synced_at": ot.get("synced_at"),
                "due": ot.get("due", []),
                "attention": ot.get("attention", []),
                "unread_chats": ot.get("unread_chats", []),
            }
    out["notes"] = notes
    return out
