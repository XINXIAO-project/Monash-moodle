"""Bounded evidence collection from Moodle, Ed and mail; never invent codes."""

import hashlib
import itertools
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

from . import units
from .paths import DATA_DIR, ED_DB, ensure_private_dir, load_settings


PICTURES = {".png", ".jpg", ".jpeg", ".webp", ".gif"}


def _tesseract():
    prefix = os.environ.get("WOBAN_TESSERACT_PREFIX")
    found = str(Path(prefix) / "usr/bin/tesseract") if prefix else shutil.which("tesseract")
    return found if found and Path(found).is_file() else None


def extract_file(filename, original_name):
    from . import textextract

    suffix = Path(original_name).suffix.lower()
    if suffix in PICTURES:
        if sys.version_info < (3, 11):
            raise RuntimeError("Image OCR requires Python 3.11+ and Pillow 13+; attendance records still work without OCR")
        from PIL import __version__ as pillow_version
        if int(pillow_version.split(".")[0]) < 13:
            raise RuntimeError("Image OCR requires Pillow 13+; upgrade the attendance dependencies before decoding images")
        prefix, executable = os.environ.get("WOBAN_TESSERACT_PREFIX"), _tesseract()
        if not executable:
            raise RuntimeError("Image OCR needs the tesseract system package")
        environment = dict(os.environ)
        if prefix:
            environment["LD_LIBRARY_PATH"] = str(Path(prefix) / "usr/lib/x86_64-linux-gnu")
            environment["TESSDATA_PREFIX"] = str(Path(prefix) / "usr/share/tesseract-ocr/5/tessdata")
        from PIL import Image

        directory = DATA_DIR / "attendance" / "evidence"
        ensure_private_dir(directory)
        normalized = directory / (hashlib.sha256(Path(filename).read_bytes()).hexdigest() + ".png")
        with Image.open(filename) as image:
            if image.width * image.height > 25_000_000:
                raise ValueError("Image exceeds the OCR pixel limit")
            image.convert("RGB").save(normalized)
        outputs = []
        for psm in (6, 11):
            result = subprocess.run(
                [executable, str(normalized), "stdout", "--psm", str(psm)],
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=45,
                check=True,
                env=environment,
            )
            outputs.append(result.stdout.upper())
        return "\n".join(outputs)
    if suffix == ".pdf":
        return "\n".join(textextract.pdf_pages(Path(filename)))
    if suffix in {".docx", ".pptx"}:
        # office_parts selects format using the suffix, so use a private alias.
        alias = Path(filename).with_name(Path(filename).name + suffix)
        if not alias.exists():
            shutil.copyfile(filename, alias)
            alias.chmod(0o600)
        return "\n".join(text for _, text in textextract.office_parts(alias))
    if suffix in {".txt", ".csv", ".md", ".html"}:
        return Path(filename).read_text(encoding="utf-8", errors="replace")[:300000]
    return ""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **kw):
        return None


def _ed_file(url):
    parsed = urllib.parse.urlsplit(url)
    if (
        parsed.scheme != "https"
        or not f".{parsed.hostname or ''}".endswith(".edusercontent.com")
        or parsed.username
        or parsed.port
    ):
        raise ValueError("Only direct Ed attachment URLs are supported")
    directory = DATA_DIR / "attendance" / "evidence"
    ensure_private_dir(directory)
    name = directory / hashlib.sha256(url.encode()).hexdigest()
    if not name.exists():
        with urllib.request.build_opener(_NoRedirect()).open(url, timeout=30) as response:
            raw = response.read(10 * 1024 * 1024 + 1)
        if len(raw) > 10 * 1024 * 1024:
            raise ValueError("Evidence file exceeds 10 MiB")
        name.write_bytes(raw)
        name.chmod(0o600)
    return name


# 提到签到的才拿去认码。SAYS 更严：说的就是签到码，认不出来的时候把出处给用户自己看
ABOUT = re.compile(r"attendance|check-?in|sign-?in|签到", re.I)
SAYS = re.compile(r"(?:attendance|check-?in|sign-?in)[^\n]{0,80}\bcodes?\b|\bcodes?\b[^\n]{0,80}(?:attendance|check-?in|sign-?in)|签到码", re.I)
PAGES = 40                       # 一门课最多看几页课程页
WEEK = re.compile(r"Week (\d{1,2})\b")
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
WEEKDAY = re.compile(r"\b(mon|tue(?:s)?|wed(?:nes)?|thu(?:rs?)?|fri|sat(?:ur)?|sun)(?:day)?\b", re.I)
CLOCK = re.compile(r"\b(\d{1,2})(?:[:.](\d\d))?\s*([ap])\.?m\b", re.I)
DATE = re.compile(r"\b\d{1,2}\s*(?:st|nd|rd|th)?\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)|\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{1,2}\b|\b\d{1,2}/\d{1,2}\b", re.I)
TYPE = re.compile(r"\b(workshop|tutorial|studio|applied|practical|lab|seminar|lecture)", re.I)
FOR = re.compile(r"\bfor\s+(?:the\s+)?([^:：]{3,60})", re.I)
WRITTEN = re.compile(r"(?:^|[:：=–—-]\s*)((?=[A-Z0-9]*[A-Z])[A-Z0-9]{5})$")


def _attached(coverage, sources, source, read):
    """附件里的文字。读不了的只记一笔，不影响别的。"""
    try:
        if text := read():
            sources.append({**source, "text": source["course"] + "\n" + text, "kind": source["kind"] + "_attachment"})
    except Exception as e:  # noqa: BLE001
        coverage.setdefault("attachment_errors", []).append(type(e).__name__)


def _mail(courses, coverage):
    """学校邮件：默认是最新的几封，直接从 Gmail 读，不存。"""
    from . import gmail

    sources, store = [], gmail.open_store()
    try:
        client = gmail.Client()
        gmail.fill(client, store)
        store.con.create_function("about", 1, lambda text: bool(ABOUT.search(text or "")))
        rows = store.con.execute("SELECT id,thread_id,subject,payload,body FROM messages WHERE deleted=0 AND (about(subject) OR about(body)) "
                                 "ORDER BY internal_date DESC LIMIT 60").fetchall()
        for course, codes in courses.items():
            mine = [r for r in rows if any(c in f"{r['subject']} {r['body']}".upper() for c in codes)]
            for row in mine[:15]:
                source = {"course": course, "title": row["subject"] or "", "url": "https://mail.google.com/mail/#all/" + row["thread_id"], "kind": "gmail"}
                sources.append({**source, "text": f"{course}\n{row['subject'] or ''}\n{row['body'] or ''}"})
                for item in gmail.message_content(json.loads(row["payload"]))["attachments"][:6]:
                    _attached(coverage, sources, source,
                              lambda row=row, item=item: gmail.read_attachment(client, store, row["id"], item["part_id"], max_chars=50000)["text"])
        coverage["gmail"] = store.status()
    except gmail.GmailError as e:                        # 没网或登录过期：别的地方照样找
        coverage["gmail"] = type(e).__name__
        coverage["missed"].append("gmail")
    finally:
        store.close()
    return sources


def _refresh_ed(courses, coverage):
    """签到码常常是下课才发的，先把这几门课的新帖子取下来。正在同步就不用再取。"""
    from . import edsync, jobs

    if not load_settings().get("use_ed", True) or not jobs.have_ed_token():
        return
    con = sqlite3.connect(ED_DB.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        wanted = {code for codes in courses.values() for code in codes}
        ids = [i for i, code, name in con.execute("SELECT id, code, name FROM courses WHERE tracked=1") if wanted & set(units.codes(f"{code} {name}"))]
    finally:
        con.close()
    try:
        if ids:
            with jobs.sync_lock():
                edsync.sync(course_ids=ids, log=lambda *a: None)
    except jobs.SyncBusy:
        pass
    except Exception as e:  # noqa: BLE001  没网或令牌过期：用上次同步下来的
        coverage["ed_refresh"] = type(e).__name__
        coverage["missed"].append("ed")


def _ed(courses, coverage):
    """Ed 帖子、老师的回复和附件。"""
    if not load_settings().get("use_ed", True):
        coverage["ed"] = "Disabled"
        return []
    if not ED_DB.exists():
        coverage["ed"] = "No Ed mirror"
        return []
    sources = []
    try:
        _refresh_ed(courses, coverage)
        con = sqlite3.connect(ED_DB.resolve().as_uri() + "?mode=ro", uri=True)
    except sqlite3.Error as e:
        coverage["ed"] = type(e).__name__
        return []
    con.row_factory = sqlite3.Row
    con.create_function("about", 1, lambda text: bool(ABOUT.search(text or "")))
    try:
        for course, codes in courses.items():
            which = " OR ".join(["c.code LIKE ? OR c.name LIKE ?"] * len(codes))
            rows = con.execute(
                f"SELECT t.* FROM threads t JOIN courses c ON c.id=t.course_id WHERE ({which}) AND (about(t.title) OR about(t.body)) "
                "ORDER BY t.updated_at DESC LIMIT 12", [f"%{c}%" for c in codes for _ in range(2)]).fetchall()
            for row in rows:
                source = {"course": course, "title": row["title"] or "", "url": row["url"], "kind": "ed"}
                staff = [r[0] for r in con.execute("SELECT text FROM replies WHERE thread_id=? AND is_staff=1 ORDER BY created_at", (row["id"],)) if r[0]]
                sources.append({**source, "text": "\n".join([row["title"] or "", row["body"] or "", *staff])})
                for item in con.execute("SELECT kind,name,url FROM attachments WHERE thread_id=? LIMIT 8", (row["id"],)).fetchall():
                    name = item["name"] or urllib.parse.urlsplit(item["url"]).path
                    if item["kind"] == "image" and Path(name).suffix.lower() not in PICTURES:           # Ed 上的图片没有扩展名
                        name += ".png"
                    if Path(name).suffix.lower() in PICTURES and not _tesseract():                      # 认不了图就不用下载，places 里给出帖子
                        coverage["pictures"] = coverage.get("pictures", 0) + 1
                        continue
                    _attached(coverage, sources, source, lambda item=item, name=name: extract_file(_ed_file(item["url"]), name))
        coverage["ed"] = "Newest posts, staff replies and at most eight attachments per matching thread"
    except sqlite3.Error as e:
        coverage["ed"] = type(e).__name__
    finally:
        con.close()
    return sources


def _moodle_pages(course, moodle_id):
    """老师直接写在课程页上的文字，和论坛（包括公告）里的帖子。同步只存文件，这两处不在电脑上，所以现读。"""
    from . import features, webnotes
    from .moodlelib import MoodleAuthError, MoodleClient, MoodleError
    from .syncer import clean, plan_layout

    client, found = MoodleClient(), []
    pages: dict[str, set[str]] = {}
    for post in features.forum_search(client, "attendance", moodle_id, 20):
        found.append({"course": course, "title": post["subject"], "url": post["url"], "kind": "moodle", "text": f"{course}\n{post['subject']}\n{post['text']}"})
    state = client.course_state(moodle_id)
    layout = plan_layout(state)
    for s in state["section"]:
        if s.get("sectionurl") and (s.get("cmlist") or s.get("hassummary")):
            folder = layout.folders.get(s["number"], "")
            pages.setdefault(s["sectionurl"].split("#", 1)[0], set()).add(folder if WEEK.match(folder) else clean(s.get("title")))
    for url, titles in list(pages.items())[:PAGES]:
        try:
            text = webnotes.html_to_text(client.html(url))[1]
        except MoodleAuthError:
            raise
        except (MoodleError, OSError):                                             # 一页打不开，别的照看
            continue
        if ABOUT.search(text):
            title = min(titles, key=lambda x: not WEEK.match(x))
            week = WEEK.match(title) if len(titles) == 1 else None
            found.append({"course": course, "title": title, "url": client.abs(url), "kind": "moodle", "text": f"{course}\n{text}",
                          "week": int(week[1]) if week else None})
    return found


def _moodle(courses, every, coverage):
    """Moodle：现读课程页和论坛，再加上同步下来的课件。"""
    sources = []
    ids = {course: every[course].moodle for course in courses if course in every and every[course].moodle}

    def read(item):
        try:
            return _moodle_pages(*item)
        except Exception as e:  # noqa: BLE001  没网或登录过期：课件照样找
            return e
    with ThreadPoolExecutor(max_workers=4) as pool:
        got = list(pool.map(read, ids.items()))
    sources += [s for found in got if isinstance(found, list) for s in found]
    if failed := [type(e).__name__ for e in got if isinstance(e, Exception)]:
        coverage["moodle_pages"] = failed[0]
        coverage["missed"].append("moodle")
    else:
        coverage["moodle_pages"] = f"Course pages and forum posts of {len(ids)} units, read just now"
    dbfile = DATA_DIR / "moodle.db"
    if not dbfile.exists():
        return sources
    con = sqlite3.connect(dbfile.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        con.create_function("about", 1, lambda text: bool(ABOUT.search(text or "")))
        for course, codes in courses.items():
            rows = con.execute(
                "SELECT f.url,t.text,f.title FROM content_fts t JOIN content_files f ON f.path=t.path "
                f"WHERE f.course IN ({','.join('?' * len(codes))}) AND (about(t.text) OR about(f.title)) ORDER BY f.mtime DESC LIMIT 30", codes).fetchall()
            sources += [{"course": course, "title": title or "", "text": f"{course}\n{title}\n{text}", "url": url or "moodle-cache", "kind": "moodle"}
                        for url, text, title in rows]
        coverage["moodle"] = "Synced files too; pictures of codes need a look by the student"
    except sqlite3.Error as e:
        coverage["moodle"] = type(e).__name__
    finally:
        con.close()
    return sources


def collect(records, gmail_allowed=False):
    """这几节课的签到码可能写在哪。两个课号合开的课，用哪个课号写的都算。coverage["missed"] 是这次没看成的地方。"""
    coverage: dict = {"missed": []}
    every = units.known(DATA_DIR / "moodle.db", ED_DB)
    courses = {c: every[c].codes if c in every else (c,) for c in sorted({row["course"].upper() for row in records})}
    sources = []
    if courses:
        if gmail_allowed:
            sources += _mail(courses, coverage)
        sources += _ed(courses, coverage) + _moodle(courses, every, coverage)
    if not gmail_allowed:
        coverage["gmail"] = "Not included: this client lacks Gmail permission"
    coverage["source_count"] = len(sources)
    coverage["instruction"] = (
        "Evidence collection is bounded, not proof that all sources were checked. OCR candidates require review."
    )
    return {"sources": sources, "coverage": coverage, "codes": courses}


def _clock(text):
    m = CLOCK.search(text or "")
    return (int(m[1]) % 12 + (12 if m[3].lower() == "p" else 0), int(m[2] or 0)) if m else None


def by_weekday(text, codes):
    """没写日期、只写星期和时间的签到码：“Thursday (12 PM): ABCDE”，或者标题写时间，下面一个教室一行。
    给出 [(星期几, 时间, 码, 教室, 上面说的是哪种课)]。带日期的不在这里认，那种由 matchCodesToAttendance 对着日期认。"""
    out, day, clock, left, kind = [], None, None, 0, ""
    for line in filter(None, (x.strip(" *|\t") for x in text.splitlines())):
        if SAYS.search(line):
            day, clock, left = None, None, 25                    # 只看说到签到码以后的几行
            kind = m[1].strip()[:40] if (m := FOR.search(line)) else ""
        if (others := units.codes(line)) and not set(others) & set(codes):
            left = 0                                             # 说的是别的课
        if left <= 0:
            continue
        left -= 1
        named, at, code = WEEKDAY.search(line), _clock(line), WRITTEN.search(line)
        if named or DATE.search(line):
            day, clock = None if DATE.search(line) or not named else DAYS.index(named[1][:3].lower()), None
        clock = at or clock
        if code and day is not None and clock:
            out.append((day, clock, code[1], "" if named or at else line[:code.start()].strip(" :：-")[:40], kind))
    return out


def weekly(sources, row, codes):
    """课程页上按周写的签到码，对上这节课星期和时间的。周次没有日期可以核对，所以只给最新一周的，写明是第几周，让用户自己看对不对。"""
    want, mine = (date.fromisoformat(row["date"]).weekday(), _clock(row["time"])), {x.lower() for x in TYPE.findall(row["session"])}
    found = [(s["week"], s, code, room or kind) for s in sources if s.get("week") and s["course"] == row["course"].upper()
             for day, at, code, room, kind in by_weekday(s["text"], codes)
             if (day, at) == want and not (mine and (said := {x.lower() for x in TYPE.findall(kind)}) and not mine & said)]
    newest = max((f[0] for f in found), default=None)
    out: dict[str, dict[str, str]] = {}
    for week, s, code, note in found:
        if week == newest:
            out.setdefault(code, {"code": code, "confidence": "review", "context": "No date is given there, only the week and weekday; the student has to check that it is this week",
                                  "source": s["url"], "kind": s["kind"], "title": " · ".join(filter(None, (f"Week {week}", note)))})
    return list(out.values())


def places(sources, course):
    """说到签到码、但没能认出来的地方（码在图片里，或者没写是哪天的课）。每种来源先给一个，最多三个。"""
    by: dict[str, list[dict[str, str]]] = {}
    seen: set[str] = set()
    for s in sources:
        if s["course"] == course.upper() and s["url"] not in seen and SAYS.search(" ".join(s["text"].split())):         # 标题写考勤、正文写码的也算
            seen.add(s["url"])
            by.setdefault(s["kind"].split("_")[0], []).append({"source": s["url"], "kind": s["kind"], "title": " ".join(s["title"].split())[:120]})
    return [x for row in itertools.zip_longest(*by.values()) for x in row if x][:3]
