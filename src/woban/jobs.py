"""同步、续期、状态：`monash sync` 和 MCP 的后台线程共用。

一次完整同步 = Ed 帖子 + Ed Lessons（有令牌的话）→ Moodle 课件（登录着的话）→ 全文索引。
哪一边没登录就跳过那一边，在状态里记一笔，不影响另一边。
"""
from __future__ import annotations

import json
import os
import re
import time
from contextlib import AbstractContextManager, ExitStack, closing, contextmanager
from datetime import datetime, timezone
from functools import partial
from pathlib import Path
from typing import TypedDict

from . import content_index, edlib, edsync, lessons
from .edlib import EdAuthError
from .moodlelib import DATA_DIR, MoodleAuthError, MoodleClient, db_connect, get_state, now_iso, set_state
from .paths import HOME, FILES_DIR, keep_pages, load_settings
from .local_state import atomic_write, file_lock, read_text
from .syncer import CourseSync, clean, course_code, course_folder, set_pages_aside, write_links_md

STATUS_FILE = HOME / "status.json"
LOCK_FILE = HOME / "sync.lock"


# ---------------------------------------------------------------- Moodle 课程

def load_courses(client: MoodleClient, con) -> list[dict]:
    courses = client.courses()
    for c in courses:
        con.execute("INSERT INTO courses (id, code, folder, fullname) VALUES (?,?,?,?)"
                    " ON CONFLICT(id) DO UPDATE SET code=excluded.code, folder=excluded.folder,"
                    " fullname=excluded.fullname",
                    (c["id"], course_code(c), course_folder(c), clean(c["fullname"])))
    con.commit()
    return courses


TERM_RE = re.compile(r"\b(S1|S2|Summer|Winter)\b(?:\s+MUM)?\s*(20\d\d)?", re.I)
TERM_ORDER = {"s1": 1, "winter": 2, "s2": 3, "summer": 4}


def course_term(course: dict) -> tuple[int, int] | None:
    """课名或分类里的学期标签 → (年, 学期序号)。"FIT2102 … - S2 2026" → (2026, 3)。"""
    text = f"{clean(course.get('fullname', ''))} {course.get('coursecategory') or ''}"
    best = None
    for m in TERM_RE.finditer(text):
        year = m.group(2) or (re.search(r"20\d\d", text) or [None])[0]
        if year:
            t = (int(year), TERM_ORDER[m.group(1).lower()])
            best = max(best, t) if best else t
    return best


def current_courses(courses: list[dict], now: float | None = None) -> list[dict]:
    """本学期的课。

    Moodle 上的开课/结课日期不可靠（有的课 3 月就“开课”、下学期的课也已经挂出来），所以主要看
    课名/分类里的学期标签：已经开课的课里，最新的那个学期就是本学期。没有学期标签的课退回按日期判断。
    """
    now = now or time.time()
    coded = [c for c in courses if course_code(c)]
    started = [c for c in coded if (c.get("startdate") or 0) <= now + 7 * 86400]
    terms = [t for c in started if (t := course_term(c))]
    if terms:
        cur = max(terms)
        return [c for c in started if course_term(c) == cur]
    return [c for c in started if (c.get("enddate") or now + 1) > now
            and (c.get("startdate") or 0) > now - 200 * 86400]


def tracked_courses(con, courses: list[dict]) -> list[dict]:
    """跟踪的课；一门都没选过就自动选本学期的课（以后 `monash courses` 可以改）。"""
    tracked = {r["id"] for r in con.execute("SELECT id FROM courses WHERE tracked=1")}
    if not tracked:
        picked = current_courses(courses)
        con.executemany("UPDATE courses SET tracked=1 WHERE id=?", [(c["id"],) for c in picked])
        con.commit()
        return picked
    return [c for c in courses if c["id"] in tracked]


# ---------------------------------------------------------------- 同步

class MoodleStats(TypedDict):
    courses: list[str | None]
    downloaded: int
    bytes: int
    removed: int
    errors: int
    failures: list[dict[str, int]]
    too_large: int
    skipped_types: int
    new_skips: list[dict]


def sync_moodle(log=print, only: list[dict] | None = None, dry_run: bool = False, refresh_google: bool = False, retry_failures: list | None = None, quick: bool = False) -> MoodleStats:
    """quick：自动同步用，多数时候只看有变化的活动（见 syncer.CourseSync._changed）。"""
    client, con = MoodleClient(), db_connect()
    try:
        courses = load_courses(client, con)
        targets = only or tracked_courses(con, courses)
        if not dry_run and not keep_pages():
            set_pages_aside(con)
        total: MoodleStats = {
            "courses": [], "downloaded": 0, "bytes": 0, "removed": 0, "errors": 0, "failures": [],
            "too_large": 0, "skipped_types": 0, "new_skips": [],
        }
        for course in targets:
            cmids = None if retry_failures is None else {f["cmid"] for f in retry_failures if f["course_id"] == course["id"]}
            if cmids == set():
                continue
            code = course_code(course)
            log(f"Moodle {code or course_folder(course)}")
            sync = CourseSync(client, con, course, dry_run=dry_run, log=log, only_cmids=cmids, quick=quick)
            stats = sync.run()
            whole = sync.only_cmids is None
            if not dry_run and retry_failures is None:
                if whole or stats.links:
                    from . import google_export
                    econ = edlib.db_connect() if load_settings().get("use_ed", True) else None
                    try:
                        google_export.sync_course(con, course, ed_conn=econ, refresh=refresh_google, log=log)
                    finally:
                        if econ is not None:
                            econ.close()
                write_links_md(con, course["id"], course_folder(course))
            if not dry_run:
                from . import changes
                changes.files(con, course["id"], code, FILES_DIR)
            total["courses"].append(code)
            total["downloaded"] += stats.downloaded
            total["bytes"] += stats.bytes
            total["removed"] += stats.removed
            total["too_large"] += stats.too_large if whole else con.execute(
                "SELECT COUNT(*) FROM skipped WHERE course_id=? AND reason='size'", (course["id"],)).fetchone()[0]
            total["skipped_types"] += stats.skipped_types
            total["new_skips"] += sync.new_skips[:50]
            total["errors"] += len(stats.errors)
            total["failures"] += [{"course_id": course["id"], "cmid": cid} for cid in stats.failed_cmids]
        if not dry_run:
            set_state(con, "last_sync", {"at": now_iso(), "new_files": total["downloaded"]})
        return total
    finally:
        con.close()


def sync_ed(log=print, course_code: str | None = None, lessons_only: bool = False, retry_failures: list | None = None) -> edsync.SyncResult:
    """lessons_only：只同步 Lessons 课件，不抓论坛帖子（导出课程资料时用）。"""
    client = edlib.EdClient()
    ids = None
    materials = lessons_only or load_settings().get("materials_only", False)
    listing = client.courses() if materials or course_code else []
    out: edsync.SyncResult = {"new_threads": 0, "new_replies": 0, "failed": 0, "failures": []}
    if course_code:
        ids = [c["id"] for c in listing if course_code.upper() in re.split(r"[/\s]+", (c.get("code") or "").upper())]
        if not ids:
            return out
    if materials:
        conn = edlib.db_connect()
        try:
            edsync.upsert_courses(conn, listing)
            edsync.auto_track(conn, listing)
        finally:
            conn.close()
    else:
        out = edsync.sync(course_ids=ids, log=log, client=client,
                          only_threads=None if retry_failures is None else {f["thread_id"] for f in retry_failures if "thread_id" in f})
    conn = edlib.db_connect()
    try:
        targets = ids if ids is not None else [r[0] for r in conn.execute("SELECT id FROM courses WHERE tracked=1")]
        for cid in targets:
            wanted = None if retry_failures is None else {f["lesson_id"] for f in retry_failures if f.get("course_id") == cid and "lesson_id" in f}
            if wanted == set():
                continue
            lessons.sync_lessons(conn, client, cid, log=log, failures=out["failures"], only_lessons=wanted)
    finally:
        conn.close()
    out["failed"] = len(out["failures"])
    return out


def have_ed_token() -> bool:
    return bool(os.environ.get("ED_TOKEN")) or edlib.TOKEN_FILE.exists()


def sync_all(log=print, refresh_google: bool = False, retry_failed: bool = False, quick: bool = False,
             *, log_file: Path | None = None) -> dict:
    """能同步的都同步一遍。拿不到锁就返回 busy，不改上次状态或正在写的进度。quick 见 sync_moodle。"""
    if not _lock():
        log("另一个同步正在进行，这次跳过")
        return {"sync_state": "busy"}
    with ExitStack() as stack:
        stack.callback(_unlock)
        if log_file is not None:
            stream = stack.enter_context(log_file.open("w", encoding="utf-8", buffering=1))
            log = partial(print, file=stream)
        previous = read_status()
        errors: dict[str, str] = {}
        status: dict[str, object] = {"errors": errors, "sync_started_at": now_iso()}
        def needed(name):
            old = previous.get(name) or {}
            return not retry_failed or name in previous.get("errors", {}) or bool(old.get("failed") or old.get("errors"))
        def retry_args(name):
            old = previous.get(name) or {}
            return {"retry_failures": old["failures"]} if retry_failed and old.get("failures") else {}

        use_ed = load_settings().get("use_ed", True)
        if not use_ed:
            status["ed"] = {}  # update_status 会合并旧状态，不能留下已停用的失败项
        elif not needed("ed"):
            status["ed"] = previous.get("ed", {})
        elif have_ed_token():
            try:
                status["ed"] = {**sync_ed(log, **retry_args("ed")), "at": now_iso()}
            except EdAuthError as e:
                errors["ed"] = str(e)
            except Exception as e:  # noqa: BLE001  网络问题之类，下次再试
                errors["ed"] = f"{type(e).__name__}: {e}"
        else:
            errors["ed"] = "还没设置 Ed 令牌（monash login ed；不用 Ed 就 monash config use_ed false）"
        try:
            status["moodle"] = ({**sync_moodle(log, refresh_google=refresh_google, quick=quick, **retry_args("moodle")), "at": now_iso()}
                                if needed("moodle") else previous.get("moodle", {}))
        except MoodleAuthError as e:
            errors["moodle"] = str(e)
        except Exception as e:  # noqa: BLE001
            errors["moodle"] = f"{type(e).__name__}: {e}"
        if keep_pages() and load_settings().get("web_notes", True) and needed("web_notes"):
            try:
                from . import webnotes
                with closing(db_connect()) as con:
                    status["web_notes"] = webnotes.sync(con, log)
            except Exception as e:  # noqa: BLE001  讲义站抓不到不影响别的
                errors["web_notes"] = f"{type(e).__name__}: {e}"
        try:
            con = db_connect()
            try:
                material_retry = needed("moodle") or (use_ed and needed("ed") and (
                    "ed" in previous.get("errors", {}) or any(
                        "lesson_id" in f for f in previous.get("ed", {}).get("failures", []))))
                log("更新全文索引")
                if not retry_failed or material_retry:
                    status["index"] = content_index.index(con)
                elif previous.get("index", {}).get("failures"):
                    status["index"] = content_index.index(con, only_paths={
                        f["path"] for f in previous["index"]["failures"]})
                else:
                    status["index"] = previous.get("index", {})
            finally:
                con.close()
        except Exception as e:  # noqa: BLE001
            errors["index"] = f"{type(e).__name__}: {e}"
        status["last_sync"] = now_iso()  # 兼容旧客户端：这是尝试时间
        incomplete = bool(errors) or any(     # 扫描件里读不出文字，不算同步没成：文件已经下好了，再试也一样
            isinstance(v, dict) and (v.get("failed") or v.get("errors"))
            for k, v in status.items() if k not in ("errors", "index"))
        status["sync_state"] = "partial" if incomplete else "complete"
        if not incomplete:
            status["last_complete_sync"] = status["last_sync"]
        return update_status(status)


def surely_alive() -> bool:
    """上次续期时说的剩余时间还没用完，会话肯定还在，不用再去问 Moodle。"""
    session = read_status().get("session") or {}
    try:
        return session.get("state") == "valid" and datetime.fromisoformat(session["checked_at"]).timestamp() + session["time_remaining"] - 60 > time.time()
    except (KeyError, TypeError, ValueError):
        return False


def keepalive() -> int | None:
    """给 Moodle 会话续期一次（会话空闲 4 小时就过期）。返回剩余秒数。"""
    left = MoodleClient().touch()
    update_status({"session": {"alive": True, "state": "valid", "checked_at": now_iso(), "time_remaining": left}})
    return left


# ---------------------------------------------------------------- 状态文件

def _stored_status() -> dict:
    """和 paths._stored_settings 一样：有这个文件却读不出来就报错。当成空的接着一存，哪天同步过、登录着没有就都忘了。"""
    try:
        data = json.loads(read_text(STATUS_FILE))
    except (FileNotFoundError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def read_status() -> dict:
    try:
        return _stored_status()
    except OSError:
        return {}


def write_status(status: dict) -> None:
    with file_lock(STATUS_FILE.with_suffix(".lock")):
        atomic_write(STATUS_FILE, json.dumps(status, ensure_ascii=False, indent=2))


def update_status(values: dict) -> dict:
    """锁住整个读取、合并、写入过程，续期和同步不互相覆盖。"""
    with file_lock(STATUS_FILE.with_suffix(".lock")):
        status = _stored_status()
        status.update(values)
        atomic_write(STATUS_FILE, json.dumps(status, ensure_ascii=False, indent=2))
        return status


def last_sync_at(status: dict | None = None) -> str | None:
    """上次同步的时间。服务器上自己部署时课件是另一个脚本同步的，不写 status.json，
    只在库里记 last_sync，所以 status.json 没有就看库里的。"""
    at = (status or read_status()).get("last_sync")
    if at:
        return at
    if not (DATA_DIR / "moodle.db").exists():
        return None
    try:
        con = db_connect()
        try:
            return (get_state(con, "last_sync") or {}).get("at")
        finally:
            con.close()
    except Exception:  # noqa: BLE001
        return None


def hours_since_sync(status: dict | None = None) -> float:
    at = last_sync_at(status)
    if not at:
        return float("inf")
    return (datetime.now(timezone.utc) - datetime.fromisoformat(at)).total_seconds() / 3600


def hours_since_start() -> float:
    """上次同步是多久以前开始的。每隔多久同步一次按开始算，不然同步越慢隔得越久。"""
    at = read_status().get("sync_started_at")
    return (datetime.now(timezone.utc) - datetime.fromisoformat(at)).total_seconds() / 3600 if at else hours_since_sync()


_held: AbstractContextManager | None = None       # 这个进程正拿着的同步锁


def _lock() -> bool:
    """跨进程的同步锁（CLI 和 MCP 可能同时想同步）。锁在系统手里，不看文件在不在：AI 软件一关，
    正在同步的 MCP 进程会被直接结束，来不及清理，系统会自动放锁，下次马上能接着同步。"""
    global _held
    lock = file_lock(LOCK_FILE, timeout=0)
    try:
        lock.__enter__()
    except TimeoutError:
        return False
    _held = lock
    return True


def _unlock() -> None:
    """只放锁，不删文件：删的时候别的进程可能正好打开了它，两边就会各拿各的锁。"""
    global _held
    lock, _held = _held, None
    if lock is not None:
        lock.__exit__(None, None, None)


class SyncBusy(RuntimeError):
    """另一个进程（多半是 AI 软件里的后台同步）正在同步。"""


def syncing() -> bool:
    """有没有哪个进程正在同步。"""
    try:
        with file_lock(LOCK_FILE, timeout=0):
            return False
    except TimeoutError:
        return True


@contextmanager
def sync_lock():
    """只同步一门课、补下跳过的文件这些也要拿同一把锁：两边同时写同一个课程目录，
    clean_partials 会删掉对方正在下的临时文件，数据库也会互相覆盖。"""
    if not _lock():
        raise SyncBusy("后台正在同步，等它跑完再试（monash status 能看到进度）")
    try:
        yield
    finally:
        _unlock()
