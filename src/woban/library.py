"""Loopback-only browser for already synced course files.

`monash library` 只能看和下载。桌宠把同一个服务接上 desk.py 以后，才多出待办、设置这些页面和会改本机东西的按钮（do_POST）。
"""
from __future__ import annotations

import hmac
import html
import http.cookies
import re
import secrets
import shutil
import sqlite3
import tempfile
import threading
import time
import urllib.parse
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from . import content_index, desk_pages, errors, theme
from . import units as unit_names
from .local_server import WaitForReader
from .moodlelib import BASE_URL
from .paths import DATA_DIR, ED_DB, ED_FILES_DIR as ED_DIR
from .todo import _week

SESSION_COOKIE = "monash_library_session"
DEFAULT_BOOTSTRAP_TTL_S = 300.0
MAX_FORM = 64 * 1024
CSP = "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"

PAGE_SIZE = 200

STYLE = theme.FIND + """main{max-width:1120px;margin:auto;padding:28px 24px 72px}
a{color:inherit}h1,h2,h3,p,ul{margin:0;padding:0}ul{list-style:none}
.top{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:16px 32px;margin-bottom:28px}
h1{font-size:36px;line-height:1.1;letter-spacing:-.025em}h1 a{text-decoration:none}
.note{margin-bottom:20px;color:var(--soft)}
.packs{display:grid;grid-template-columns:repeat(auto-fill,minmax(236px,1fr));gap:36px 28px}
.pack{display:block;padding-top:14px;text-decoration:none;overflow-wrap:anywhere}
.pack b{position:relative;display:flex;align-items:flex-end;height:136px;padding:16px 18px;margin-bottom:12px;border-radius:0 6px 6px 6px;background:var(--c);color:#fff;font-size:22px;line-height:1.25;transition:transform .15s ease-out}
.pack b::before{content:"";position:absolute;left:0;bottom:calc(100% - 1px);width:46%;height:15px;border-radius:5px 0 0 0;background:var(--c);clip-path:polygon(0 0,84% 0,100% 100%,0 100%)}
.pack:hover b{transform:translateY(-3px)}.pack:hover span{text-decoration:underline;text-underline-offset:4px}.pack span{display:block}small{color:var(--soft);font-size:14px}
.course{margin-bottom:44px}
.band{display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 16px;padding:16px 20px;margin-bottom:16px;border-radius:6px;background:var(--c);color:#fff}
.band h2{font-size:28px;line-height:1.15;letter-spacing:-.015em}.band p{flex:1 1 240px}.band a{font-weight:650;text-underline-offset:4px}
.band button{padding:0;border:0;background:none;color:inherit;font:inherit;font-weight:650;text-decoration:underline;text-underline-offset:4px;cursor:pointer}
.folder{border-top:1px solid var(--rule)}.folder:last-child{border-bottom:1px solid var(--rule)}.folder .folder{border:0}
.folder summary{display:flex;align-items:center;gap:14px;padding:13px 8px;margin:0 -8px;border-radius:4px;list-style:none;cursor:pointer}
.folder summary::-webkit-details-marker{display:none}.folder summary:hover{background:var(--wash)}
.folder summary::before{content:"";flex:none;width:24px;height:18px;background:var(--c);clip-path:polygon(0 0,38% 0,50% 20%,100% 20%,100% 100%,0 100%)}
.folder summary::after{content:"";flex:none;width:8px;height:8px;margin:0 4px;border:solid var(--soft);border-width:0 2px 2px 0;transform:rotate(-45deg)}
.folder[open]>summary::after{transform:translateY(-3px) rotate(45deg)}
.folder summary>:first-child{flex:1;min-width:0}.folder summary>small{white-space:nowrap}
h3{font-size:16px;line-height:1.5;overflow-wrap:anywhere}h3 small{display:inline-block;margin-left:14px;font-weight:400}
.folder ul{padding:0 0 14px 38px}.sub ul{padding-bottom:8px}.sub summary{padding:5px 8px;overflow-wrap:anywhere}.sub summary::before{width:20px;height:15px;opacity:.75}
.file{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:0 20px;width:calc(100% + 16px);padding:5px 8px;margin:0 -8px;border:0;border-radius:4px;background:none;font:inherit;color:inherit;text-align:left;text-decoration:none;overflow-wrap:anywhere;cursor:pointer}
.file:hover{background:var(--wash)}.file:hover span{text-decoration:underline;text-underline-offset:3px}
.file small{grid-column:1}.file .meta{grid-column:2;grid-row:1;white-space:nowrap}
.pages{display:flex;gap:24px;font-weight:650}
@media(max-width:760px){main{padding:20px 16px 56px}.folder ul{padding-left:20px}
.packs{grid-template-columns:repeat(2,minmax(0,1fr));gap:24px 16px}.pack b{height:104px;padding:12px;font-size:18px}.band{padding:14px 16px}.top .find{flex-basis:100%}}
"""

WORDS = {
    "zh": {"title": "课件", "all": "所有课", "course": "课程", "what": "文件名或周次", "find": "查找",
           "home": "{n} 个文件，都在这台电脑上。点一门课的文件夹打开。", "found": "找到 {n} 个文件", "week": "第 {n} 周",
           "loose": "没有分周的文件", "count": "{n} 个文件", "one": "1 个文件", "zip": "打包下载 Ed 课件（.zip）",
           "folder": "打开文件夹", "moodle": "在 Moodle 里打开", "back": "上一页", "next": "下一页", "none": "没有符合的文件。换个词，或者选别的课。",
           "empty": "还没有课件。先在终端运行 monash sync，同步完刷新这一页。"},
    "en": {"title": "Course files", "all": "All units", "course": "Unit", "what": "File name or week", "find": "Find",
           "home": "{n} files, all on this computer. Choose a unit's folder to open it.", "found": "{n} files found", "week": "Week {n}",
           "loose": "Not in a week", "count": "{n} files", "one": "1 file", "zip": "Download the Ed files (.zip)",
           "folder": "Open folder", "moodle": "Open in Moodle", "back": "Previous", "next": "Next", "none": "No matching files. Try another word, or choose another unit.",
           "empty": "No files yet. Run monash sync in a terminal, then reload this page."},
}

# 只有一句话的页面：标题和怎么办
NOTICES = {
    "zh": {"expired": ("这个链接不能用了", "链接只能打开一次，5 分钟内有效。在终端里重新运行 monash library，会给你一个新的。"),
           "gone": ("找不到这个文件", "它可能被老师删了，或者移动过。运行 monash sync 以后再试。")},
    "en": {"expired": ("This link no longer works", "Each link opens once, within 5 minutes. Run monash library again in the terminal for a new one."),
           "gone": ("This file is not here", "It may have been removed or moved by the teaching team. Run monash sync, then try again.")},
}


def _read_db(path: Path):
    if not path.is_file():
        return None
    conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _place(path: str) -> dict:
    """Moodle 课件存成 课/周/文件；从中间那层文件夹看出是哪一周、讲什么。"""
    parts = path.split("/")
    group = parts[1] if len(parts) > 2 else ""
    return {"week": _week(group), "group": group}


def _known() -> dict[str, unit_names.Unit]:
    return unit_names.known(DATA_DIR / "moodle.db", ED_DB)


def catalog() -> list[dict]:
    """List registered files only. Never enumerate a credential or browser directory."""
    out = []
    conn = _read_db(DATA_DIR / "moodle.db")
    if conn is not None:
        try:
            for row in conn.execute("SELECT f.path, f.title, f.section, f.size, c.code, c.folder "
                                    "FROM files f LEFT JOIN courses c ON c.id=f.course_id "
                                    "WHERE f.removed_at IS NULL ORDER BY c.folder, f.path"):
                out.append({"path": row["path"], "title": row["title"] or Path(row["path"]).name,
                            "course": row["code"] or row["folder"] or "Moodle", "section": row["section"] or "",
                            "bytes": row["size"], "name": row["folder"] or "", **_place(row["path"])})
        except sqlite3.OperationalError:
            pass  # no successful sync / old database yet
        finally:
            conn.close()
    conn = _read_db(ED_DB)
    if conn is not None:
        known = _known()
        try:
            for row in conn.execute("SELECT f.local_path, f.title, l.title AS lesson, m.name AS module, c.id AS cid, c.code "
                                    "FROM lesson_files f JOIN lessons l ON l.id=f.lesson_id "
                                    "LEFT JOIN modules m ON m.id=l.module_id "
                                    "JOIN courses c ON c.id=l.course_id WHERE f.local_path IS NOT NULL "
                                    "ORDER BY c.id, l.idx, f.idx"):
                rel = content_index.readable_path(ED_DIR / row["local_path"])
                if rel:
                    # 跟同一门课的 Moodle 课件放在一组，Ed 上写成 “FIT2102/FIT2109 S2 2026” 也一样
                    codes = unit_names.codes(row["code"])
                    code = known[codes[0]].key if codes else (row["code"] or "").strip() or "Ed"
                    section = " · ".join(x for x in ("Ed", row["module"], row["lesson"]) if x)
                    out.append({"path": rel, "title": row["title"] or Path(rel).name, "course": code,
                                "section": section, "bytes": None, "ed_course": row["cid"], "name": "",
                                "week": _week(row["module"], row["lesson"]), "group": row["module"] or "Ed"})
        except sqlite3.OperationalError:
            pass
        finally:
            conn.close()
    return out


def _link(**params) -> str:
    return html.escape("/?" + urllib.parse.urlencode({k: v for k, v in params.items() if v not in ("", None, 0)}), quote=True)


def _size(n: int | None) -> str:
    if not n:
        return ""
    return f"{n / 1e6:.1f} MB" if n >= 1e6 else f"{max(1, round(n / 1e3))} KB"


def _file(row: dict, say, desk: desk_pages.Pages | None = None, inside: bool = False) -> str:
    """inside：放在小文件夹里，文件夹上写过的话不再重复。"""
    name = row["path"].rsplit("/", 1)[-1]
    stem, _, kind = name.rpartition(".")
    title = row["title"]
    if inside:
        title, detail = (title if row.get("ed_course") else name), ""
    elif row.get("ed_course"):
        detail = row["section"]                                  # Ed 的文件名常常一样，得说清是哪一节的
    else:
        detail = "" if row["title"].casefold() in (name.casefold(), stem.casefold()) else name
    meta = " ".join(x for x in (kind.upper() if stem and len(kind) <= 5 else "", _size(row["bytes"])) if x)
    tip, param = html.escape(row["path"], quote=True), urllib.parse.urlencode({"path": row["path"]})
    inner = (f'<span>{html.escape(title)}</span><small class="meta">{html.escape(meta)}</small>'
             f'{f"<small>{html.escape(detail)}</small>" if detail else ""}')
    if desk is None:
        return f'<li><a class="file" href="/download?{html.escape(param, quote=True)}" title="{tip}">{inner}</a></li>'
    if kind.lower() == "pdf":                                    # 浏览器里直接看；别的用电脑上的软件打开
        return f'<li><a class="file" href="/view?{html.escape(param, quote=True)}" target="_blank" title="{tip}">{inner}</a></li>'
    return "<li>" + desk.form("open", f'<button class="file" title="{tip}">{inner}</button>', path=row["path"]) + "</li>"


def _group_key(row: dict) -> tuple[bool, int, str]:
    """不分周的在前，按文件夹分；然后一周一组，同一周的 Moodle 和 Ed 课件放在一起。"""
    return (False, 0, row["group"]) if row["week"] is None else (True, row["week"], "")


def _chapters(rows: list[dict]) -> dict[tuple[str, str], str]:
    """Ed 的一节课常常是一本小书：“2 Models”下面跟着“2.1 …”“2.2 …”。返回 (哪一节, 第几章) -> 那一章的标题。"""
    heads: dict[tuple[str, str], str] = {}
    parts: set[tuple[str, str]] = set()
    for row in rows:
        if row.get("ed_course") and (m := re.match(r"(\d+)(\.\d+)?[.\d]*\s", row["title"])):
            if m[2]:
                parts.add((row["section"], m[1]))
            else:
                heads.setdefault((row["section"], m[1]), row["title"])
    return {key: title for key, title in heads.items() if key in parts}


def _subfolders(rows: list[dict]) -> list[tuple[str, list[dict]]]:
    """同一份作业、同一节课的几个文件收成一个小文件夹；只有一个文件的不用收。小文件夹在前，散的文件在后。"""
    chapters = _chapters(rows)
    found: dict[tuple[bool, str, str], list[dict]] = {}
    for row in rows:
        name = row["title"]
        if row.get("ed_course"):
            number = re.match(r"\d+", name)
            name = chapters.get((row["section"], number[0] if number else ""), row["section"])
        found.setdefault((bool(row.get("ed_course")), row["section"] if row.get("ed_course") else "", name), []).append(row)
    entries = [(key[2], items) for key, items in found.items()]
    return sorted(entries, key=lambda entry: len(entry[1]) == 1)


def _folder(key: str, name: str, inner: str, n: int, say, shown: bool, sub: bool = False) -> str:
    """收起来的文件夹，点开才看到里面。id 给 desk_pages.SCRIPT 记住哪些是开着的。"""
    count = say("count", n=n) if n != 1 else say("one")
    return (f'<details class="folder{" sub" if sub else ""}" id="f{zlib.crc32(key.encode()):08x}"{" open" if shown else ""}>'
            f'<summary>{name}<small>{count}</small></summary><ul>{inner}</ul></details>')


def _groups(rows: list[dict], say, desk: desk_pages.Pages | None = None, shown: bool = False) -> str:
    """一周一个文件夹，不分周的按原来的文件夹。shown：全部打开（搜索结果）；只有一个文件夹时也直接打开。"""
    groups: dict[tuple, list[dict]] = {}
    for row in rows:
        groups.setdefault(_group_key(row), []).append(row)
    out = []
    for (in_week, week, name), items in sorted(groups.items()):
        topic, key = "", f'{items[0]["course"]}/{week if in_week else name}'
        if in_week:
            name = say("week", n=week)
            folder = next((row["group"] for row in items if not row.get("ed_course")), items[0]["group"])
            topic = re.sub(r"^\s*W(?:eek)?\s*\d+\s*[-:–—.]*\s*", "", folder, flags=re.I)
        entries = _subfolders(items)
        inner = "".join(
            _file(files[0], say, desk) if len(files) == 1 else
            "<li>" + _folder(f'{key}/{files[0]["section"]}/{title}', f"<span>{html.escape(title)}</span>",
                             "".join(_file(row, say, desk, inside=True) for row in files), len(files), say, shown or len(entries) == 1, sub=True) + "</li>"
            for title, files in entries)
        head = f'<h3>{html.escape(name or say("loose"))}{f"<small>{html.escape(topic)}</small>" if topic else ""}</h3>'
        out.append(_folder(key, head, inner, len(items), say, shown or len(groups) == 1))
    return "".join(out)


def page(rows: list[dict], query: str = "", course: str = "", offset: int = 0, lang: str = "en",
         desk: desk_pages.Pages | None = None) -> str:
    """desk：放进桌宠的窗口里时，用它的顶栏，文件点了直接打开。"""
    esc = html.escape

    def say(key: str, **values) -> str:
        return WORDS[lang][key].format(**values)

    units: dict[str, list[dict]] = {}
    for row in rows:
        units.setdefault(row["course"], []).append(row)
    slots, every = theme.unit_slots(units, DATA_DIR / "moodle.db"), _known()

    def unit(name: str) -> unit_names.Unit:
        return every.get(name.upper()) or unit_names.Unit(name, ())

    def about(name: str, items: list[dict]) -> str:
        return unit(name).name or unit_names.name(next((row["name"] for row in items if row.get("name")), ""))

    if not (query or course) and len(units) == 1:                 # 只有一门课就不用先选课了
        course = next(iter(units))

    course = unit(course).key if course else ""                   # 合开的课，网址里写哪个课号都行
    options = [("", say("all")), *((name, f"{unit(name).label} {unit(name).name}".strip()) for name in sorted(units))]
    if course and course not in units:
        options.append((course, course))
    select = "".join(f'<option value="{esc(value, quote=True)}"{" selected" if value == course else ""}>{esc(label)}</option>'
                     for value, label in options)
    top = (f'<header class="top"><h1><a href="/">{say("title")}</a></h1><form class="find" method="get" action="/">'
           f'<select name="course" aria-label="{say("course")}">{select}</select>'
           f'<input type="search" name="q" aria-label="{say("what")}" placeholder="{say("what")}" value="{esc(query, quote=True)}">'
           f'<button>{say("find")}</button></form></header>')

    def colour(name: str) -> str:
        return f'style="--c:{theme.unit_colour(slots, name)}"'

    def done(body: str) -> str:
        if desk is not None:
            return desk.shell(say("title"), body, "files", style=STYLE)
        return theme.shell(say("title"), f"<main>{top}{body}</main>", STYLE, lang)

    if not rows and desk is not None:
        return done(desk.banner(desk.t("never"), desk.t("never_do"), desk.go("/setup", desk.t("guide"))))
    if not rows:
        return done(f'<p class="note">{say("empty")}</p>')
    if not (query or course):                                     # 一门课一个文件夹，点进去才看到里面
        folders = "".join(f'<a class="pack" {colour(name)} href="{_link(course=name)}"><b>{esc(unit(name).label)}</b>'
                          f'<span>{esc(about(name, items))}</span><small>{say("count", n=len(items)) if len(items) != 1 else say("one")}</small></a>'
                          for name, items in sorted(units.items()))
        return done(f'<p class="note">{say("home", n=len(rows))}</p><div class="packs">{folders}</div>')

    needle, wanted = query.casefold(), course.casefold()
    found = [row for row in rows if needle in f'{row["title"]} {row["path"]} {row["section"]}'.casefold()
             and wanted in row["course"].casefold()]
    found.sort(key=lambda row: (row["course"], _group_key(row)))   # 先排好再分页，翻页时同一周不会拆到几处
    shown: dict[str, list[dict]] = {}
    size = PAGE_SIZE if query else len(found)                     # 不搜索时都收在文件夹里，不用分页
    for row in found[offset:offset + size]:
        shown.setdefault(row["course"], []).append(row)
    if query or not found:
        body = [f'<p class="note">{say("found", n=len(found)) if found else say("none")}</p>']
    else:
        body = [f'<p class="note"><a href="/">← {say("all")}</a></p>'] if len(units) > 1 else []
    for name, items in shown.items():
        everything = units[name]                                  # 打包看整门课，不受筛选和分页影响
        ed = next((row["ed_course"] for row in everything if row.get("ed_course")), None)
        zip_link = f'<a href="/export?{urllib.parse.urlencode({"course": ed})}">{say("zip")}</a>' if ed else ""
        if desk is not None and any(not row.get("ed_course") for row in everything):
            zip_link = desk.form("folder", f'<button>{say("folder")}</button>', course=name) + zip_link
        if desk is not None and unit(name).moodle:
            zip_link = f'<a {desk.out(f"{BASE_URL}/course/view.php?id={unit(name).moodle}")}>{say("moodle")}</a>' + zip_link
        body.append(f'<section class="course" {colour(name)}><div class="band"><h2>{esc(unit(name).label)}</h2><p>{esc(about(name, everything))}</p>{zip_link}</div>'
                    f'{_groups(items, say, desk, shown=bool(query))}</section>')
    pages = []
    if offset:
        pages.append(f'<a href="{_link(q=query, course=course, offset=max(0, offset - size))}">{say("back")}</a>')
    if offset + size < len(found):
        pages.append(f'<a href="{_link(q=query, course=course, offset=offset + size)}">{say("next")}</a>')
    if pages:
        body.append(f'<nav class="pages">{"".join(pages)}</nav>')
    return done("".join(body))


class LibraryServer(WaitForReader, ThreadingHTTPServer):
    auth_enabled = False
    bootstrap_token = session_token = ""
    bootstrap_expires_at = 0.0
    bootstrap_used = True
    auth_lock: threading.Lock
    landing = "/"                            # 换好 cookie 以后到哪一页
    desk: Any = None                         # 桌宠的窗口（desk.Desk）；单独开课件浏览页时没有


class Handler(BaseHTTPRequestHandler):
    server: LibraryServer

    def log_message(self, *_):
        pass  # paths and filenames may be personal

    def _send(self, status, body=b"", content_type="text/html; charset=utf-8", *, extra_headers: dict[str, str] | None = None):
        headers = {
            "Content-Type": content_type, "Content-Length": str(len(body)), "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": CSP,
            "Referrer-Policy": "same-origin",                   # no-referrer 会让浏览器把表单的 Origin 写成 null
            **(extra_headers or {})}
        self.send_response(status)
        for k, v in headers.items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD" and body:
            self.wfile.write(body)

    def _lang(self) -> str:
        return theme.page_lang(self.headers.get("Accept-Language"))

    def _notice(self, status: int, key: str):
        title, text = NOTICES[self._lang()][key]
        desk = getattr(self.server, "desk", None)
        if desk is not None:                                     # 从桌宠打开的，不提终端
            p = desk.pages()
            title, text = {"expired": (p.t("expired"), p.t("expired_do")), "gone": (p.t("files"), p.t("gone"))}[key]
        return self._send(status, theme.notice(title, text, self._lang()).encode())

    def _has_valid_session(self) -> bool:
        expected = getattr(self.server, "session_token", "")
        if not expected:
            return False
        raw_cookie = self.headers.get("Cookie", "")
        if not raw_cookie:
            return False
        cookie = http.cookies.SimpleCookie()
        try:
            cookie.load(raw_cookie)
        except http.cookies.CookieError:
            return False
        morsel = cookie.get(SESSION_COOKIE)
        return bool(morsel and hmac.compare_digest(morsel.value, expected))

    def _redirect_home(self, cookie_header: str | None = None):
        headers = {"Location": getattr(self.server, "landing", "/")}
        if cookie_header:
            headers["Set-Cookie"] = cookie_header
        return self._send(302, b"", extra_headers=headers)

    def _handle_auth(self, args: dict[str, list[str]]):
        if self.command == "HEAD":
            return self._send(405, b"Use GET")
        if not getattr(self.server, "auth_enabled", False) or self._has_valid_session():
            return self._redirect_home()
        token = args.get("token", [""])[0]
        lock = getattr(self.server, "auth_lock", None)
        expected = getattr(self.server, "bootstrap_token", "")
        expires_at = getattr(self.server, "bootstrap_expires_at", 0.0)
        if lock is None:
            return self._notice(401, "expired")
        with lock:
            if (
                not token
                or not expected
                or not hmac.compare_digest(token, expected)
                or getattr(self.server, "bootstrap_used", True)
                or time.monotonic() >= expires_at
            ):
                return self._notice(401, "expired")
            self.server.bootstrap_used = True
        cookie_val = f"{SESSION_COOKIE}={self.server.session_token}; Path=/; HttpOnly; SameSite=Strict; Max-Age=86400"
        return self._redirect_home(cookie_val)

    def do_HEAD(self):
        self.do_GET()

    def _foreign(self) -> bytes | None:
        """不是自己这个网址来的请求，返回拒绝的理由。"""
        port = self.server.server_port
        if self.headers.get("Host") not in {f"127.0.0.1:{port}", f"localhost:{port}"}:
            return b"Invalid host"
        if self.headers.get("Sec-Fetch-Site") == "cross-site":
            return b"Cross-site access refused"
        origin = self.headers.get("Origin")
        if origin and origin not in {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}:
            return b"Invalid origin"
        return None

    def _desk(self, work, *args) -> bool:
        """交给桌宠的窗口处理。它没有这一页时返回 False。"""
        try:
            reply = work(*args)
        except Exception as e:  # noqa: BLE001  页面出错也要给用户看得懂的一页，而不是浏览器的报错
            errors.note(type(e), e, e.__traceback__)
            p = self.server.desk.pages()
            reply = (500, p.shell(p.t("broke"), p.head(p.t("broke"), "", f'{p.t("broke_do")} ({type(e).__name__})')), {})
        if reply is None:
            return False
        status, body, headers = reply
        self._send(status, body.encode() if isinstance(body, str) else body, extra_headers={"Content-Security-Policy": desk_pages.CSP, **headers})
        return True

    def do_POST(self):
        """只有接了桌宠的窗口才有。除了 cookie，还要来源是自己、表单里带着这个窗口的口令。"""
        desk = getattr(self.server, "desk", None)
        if desk is None:
            return self._send(405, b"Read only")
        if (why := self._foreign()) or not self.headers.get("Origin"):
            return self._send(403, why or b"Invalid origin")
        if not self._has_valid_session():
            return self._notice(401, "expired")
        try:
            size = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            size = -1
        if not 0 <= size <= MAX_FORM:
            self.close_connection = True
            return self._send(413, b"Too large")
        form = urllib.parse.parse_qs(self.rfile.read(size).decode("utf-8", "replace"), keep_blank_values=True)
        if not hmac.compare_digest(form.pop("csrf", [""])[0].encode(), desk.csrf.encode()):
            return self._notice(403, "expired")
        self._desk(desk.post, urllib.parse.urlsplit(self.path).path, form)

    def do_GET(self):
        if why := self._foreign():
            return self._send(403, why)
        url = urllib.parse.urlsplit(self.path)
        args = urllib.parse.parse_qs(url.query)
        if url.path == "/auth":
            return self._handle_auth(args)
        if getattr(self.server, "auth_enabled", False) and not self._has_valid_session():
            return self._notice(401, "expired")
        desk = getattr(self.server, "desk", None)
        if desk is not None and self._desk(desk.get, url.path, args):
            return
        rows = catalog()
        if url.path == "/":
            try:
                offset = max(0, int(args.get("offset", ["0"])[0]))
            except ValueError:
                return self._send(400, b"Invalid offset")
            text = page(rows, args.get("q", [""])[0], args.get("course", [""])[0], offset,
                        desk.lang if desk else self._lang(), desk.pages() if desk else None)
            return self._send(200, text.encode(), extra_headers={"Content-Security-Policy": desk_pages.CSP} if desk else None)
        if url.path == "/export":
            return self._export(rows, args.get("course", [""])[0])
        inline = url.path == "/view" and desk is not None
        if url.path == "/download" or inline:
            rel = args.get("path", [""])[0]
            if rel not in {row["path"] for row in rows}:
                return self._notice(404, "gone")
            try:
                path = content_index.resolve_readable(rel)
                file = path.open("rb")
            except (ValueError, OSError):
                return self._notice(404, "gone")
            inline = inline and path.suffix.lower() == ".pdf"        # 只有 PDF 直接看，网页之类的一律下载
            with file:
                self.send_response(200)
                self.send_header("Content-Type", "application/pdf" if inline else "application/octet-stream")
                self.send_header("Content-Length", str(path.stat().st_size))
                self.send_header("Content-Disposition", ("inline" if inline else "attachment") + "; filename*=UTF-8''" + urllib.parse.quote(path.name))
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                if self.command != "HEAD":
                    shutil.copyfileobj(file, self.wfile)
            return
        self._send(404, b"Not found")


    def _export(self, rows, course: str):
        """整门课的 Ed 课件打成 zip 发给浏览器。只接受课件页上列出的课程 id。"""
        from . import edexport
        if course not in {str(row["ed_course"]) for row in rows if row.get("ed_course")}:
            return self._send(404, b"Course not found")
        conn = _read_db(ED_DB)
        if conn is None:
            return self._send(404, b"Course not found")
        try:
            plan = edexport.plan(conn, int(course))
        except (LookupError, ValueError):
            return self._send(404, b"Course not found")
        finally:
            conn.close()
        with tempfile.TemporaryFile() as tmp:
            edexport.write_zip(plan, tmp)
            size = tmp.tell()
            tmp.seek(0)
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Length", str(size))
            self.send_header("Content-Disposition", "attachment; filename*=UTF-8''"
                             + urllib.parse.quote(edexport.zip_name(plan)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if self.command != "HEAD":
                shutil.copyfileobj(tmp, self.wfile)


def make_server(
    port: int = 8766,
    *,
    require_auth: bool = True,
    bootstrap_ttl_s: float = DEFAULT_BOOTSTRAP_TTL_S,
) -> LibraryServer:
    srv = LibraryServer(("127.0.0.1", port), Handler)
    srv.auth_enabled = require_auth
    srv.bootstrap_token = secrets.token_urlsafe(24)
    srv.session_token = secrets.token_urlsafe(24)
    srv.bootstrap_expires_at = time.monotonic() + bootstrap_ttl_s
    srv.bootstrap_used = False
    srv.auth_lock = threading.Lock()
    return srv


def new_link(server: LibraryServer, path: str = "/") -> str:
    """给已经开着的服务换一个新的一次性链接，打开后到 path 那一页。"""
    with server.auth_lock:
        server.bootstrap_token = secrets.token_urlsafe(24)
        server.bootstrap_expires_at = time.monotonic() + DEFAULT_BOOTSTRAP_TTL_S
        server.bootstrap_used, server.landing = False, path
    return auth_url(server)


def auth_url(server: LibraryServer) -> str:
    if getattr(server, "auth_enabled", False):
        return f"http://127.0.0.1:{server.server_port}/auth?token={server.bootstrap_token}"
    return f"http://127.0.0.1:{server.server_port}/"


def command(args) -> int:
    server = make_server(args.port)
    url = auth_url(server)
    if getattr(server, "auth_enabled", False):
        print(f"Course library (one-time link, valid 5 min): {url} (Ctrl-C to stop)")
    else:
        print(f"Course library: {url} (Ctrl-C to stop)")
    if args.open:
        import webbrowser
        webbrowser.open(url)
    try:
        server.serve_forever()
    finally:
        server.server_close()
    return 0
