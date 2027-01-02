"""桌宠背后的窗口：待办、课件、搜索、同步、登录、选课、分数和设置，全部用鼠标完成。Ed 和成绩的详情直接去原来的网站。
学校邮箱、OnTrack 和考勤可以另外接上（desk_services.py）。

网页由 library.py 里那个只在本机的服务送出去（一次性链接 + cookie），这里决定每个网址给什么、每个按钮做什么。
Moodle 和 Ed 仍然只读：按钮能改的只有这台电脑上的东西（设置、选课、令牌、同步下来的文件）。
唯一会改学校那边的是考勤签到：先核对，用户点了确认才做一次。

登录和同步各开一个子进程（python -m woban.desk login / sync），桌宠不会卡，中途收起桌宠也不影响它们。
"""
from __future__ import annotations

import ctypes
import os
import re
import secrets
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from itertools import count
from pathlib import Path
from typing import Any, NamedTuple

from . import __version__, desk_services, errors, pet_alerts, pet_art, site_window, theme
from . import units as unit_names
from .desk_pages import NAME_MAX, NAMES, OLD_NAMES
from .desk_service_pages import Pages
from .moodlelib import BASE_URL
from .paths import DATA_DIR, ED_DB, FILES_DIR, HOME, load_settings, save_settings
from .pet_looks import DEFAULT, LOOKS
from .pet_moves import MOVES, PACKS

SYNC_LOG = DATA_DIR / "desk-sync.log"
AUTO_SYNC_MINUTES = 55            # 每小时一次。桌宠半小时看一次到没到点，少算 5 分钟，不然会拖到一个半小时
BELOW_NORMAL = 0x4000             # Windows 的 BELOW_NORMAL_PRIORITY_CLASS，见 Task.start
MAIL_FRESH = 60                  # 打开邮箱页就去 Gmail 读一次；刚读过这么多秒的不重复读
ASK_SECONDS = 15                 # 打开卡片或待办时重新问一次读没读、交没交，最多这么久一次
PAGES_KEPT = 50                  # 记着最近打开的多少页待办列了什么（见 Desk.list_page）
# 双击就打开的种类。别的（程序、脚本、网页）只在文件夹里指给用户看
OPENABLE = {".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx", ".csv", ".txt", ".md", ".rtf", ".odt", ".odp", ".ods", ".epub",
            ".png", ".jpg", ".jpeg", ".gif", ".webp", ".mp4", ".m4a", ".mp3", ".mov", ".webm", ".zip", ".ipynb"}
CHOICES = {"max_file_mb": ("50", "100", "300", "1000", "0"), "timezone": ("Asia/Kuala_Lumpur", "Australia/Melbourne", "Asia/Jakarta")}
BAD_TOKEN = (400, 401, 403)            # 令牌格式不对 Ed 回 400，删掉的回 401

# 子进程的退出码
FAILED, PARTIAL, OFFLINE, BUSY, NO_BROWSER = 1, 2, 3, 4, 5
CONNECT_WORDS = {OFFLINE: "c_offline", BUSY: "join_wait", NO_BROWSER: "no_browser", desk_services.NOT_INSTALLED: "c_not_installed"}


class Reply(NamedTuple):
    status: int
    body: str | bytes = ""
    headers: dict[str, str] = {}


# ---------------------------------------------------------------- 子进程里跑的事

def sign_in() -> int:
    """打开登录窗口，等用户登录完。"""
    from . import browser_login
    from .moodlelib import MoodleError
    if not browser_login.find_browser():
        return NO_BROWSER
    try:
        browser_login.sign_in(log=lambda *_: None)
        return 0
    except browser_login.LoginBusy:
        return BUSY
    except browser_login.LoginFailed:
        return FAILED
    except (MoodleError, OSError):
        return OFFLINE


def sync(how: str = "") -> int:
    """同步一遍，进度写进 SYNC_LOG，网页照着它显示。how 是 quick 就只看有必要看的活动（见 jobs.sync_moodle）。"""
    from . import jobs
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    status = jobs.sync_all(quick=how == "quick", log_file=SYNC_LOG)
    if status.get("sync_state") == "busy":
        return BUSY
    return PARTIAL if status.get("sync_state") == "partial" else 0


def update() -> int:
    from . import updater
    return updater.run()


class Task:
    """登录、同步、更新这类要等的事，各自同一时间只开一个，网页和桌宠都能问它做完没有。"""

    out: int = subprocess.DEVNULL

    def __init__(self, name: str):
        self.name, self.started = name, 0.0
        self.code: int | None = None
        self.proc: subprocess.Popen | None = None
        self.lock = threading.RLock()

    def running(self) -> bool:
        with self.lock:
            if self.proc is None:
                return False
            code = self.proc.poll()
            if code is None:
                return True
            self.proc, self.code = None, code
            return False

    def start(self, *args: str, gently: bool = False) -> bool:
        """args 跟在名字后面传给子进程。已经在做就不再开，返回 False。

        gently：到点了自己做的，不是用户点的，让着别的程序，刚开机、上着课的时候电脑不会因为它变慢。
        """
        with self.lock:                              # 问和开要连着做，不然网页和桌宠同时来点，会开成两个
            if self.running():
                return False
            self.started, self.code = time.time(), None
            nice: dict[str, Any] = {"creationflags": BELOW_NORMAL} if gently and os.name == "nt" else {}
            self.proc = subprocess.Popen([*(["nice"] if gently and os.name != "nt" else []), sys.executable, "-X", "utf8", "-m", "woban.desk", self.name, *args],
                                         stdin=subprocess.DEVNULL, stdout=self.out, stderr=subprocess.DEVNULL, **nice)
        return True

    def stop(self) -> None:
        with self.lock:
            if self.proc is not None:
                self.proc.terminate()
                self.proc.wait()
                self.proc = None


class Reader(Task):
    """子进程读到的东西从管道交回来，只进内存，不写到电脑上。keep 收下它。"""
    out = subprocess.PIPE

    def __init__(self, name: str, keep: Callable[[bytes], None]):
        super().__init__(name)
        self.keep, self.reading = keep, threading.Thread()

    def running(self) -> bool:
        return self.reading.is_alive() or super().running()

    def start(self, *args: str, gently: bool = False) -> bool:
        if not super().start(*args, gently=gently):
            return False
        proc = self.proc
        assert proc is not None and proc.stdout is not None
        pipe = proc.stdout

        def read() -> None:
            with pipe:
                self.keep(pipe.read())
        self.reading = threading.Thread(target=read, daemon=True)
        self.reading.start()
        return True


# ---------------------------------------------------------------- 现在是什么情况

def signed_in_since(ts: float) -> bool:
    """在别处（登录窗口、AI 软件）登录好了，也要马上知道。"""
    from . import jobs
    session = jobs.read_status().get("session") or {}
    try:
        return session.get("state") == "valid" and datetime.fromisoformat(session["checked_at"]).timestamp() > ts
    except (KeyError, TypeError, ValueError):
        return False


def tracked() -> list[tuple[int, str]]:
    """选了的 Moodle 课：(id, 课号)。"""
    from .library import _read_db
    con = _read_db(DATA_DIR / "moodle.db")
    if con is None:
        return []
    try:
        return [(r["id"], theme.unit_key(r["code"] or r["folder"])) for r in con.execute("SELECT id, code, folder FROM courses WHERE tracked=1 ORDER BY code")]
    except sqlite3.OperationalError:
        return []
    finally:
        con.close()


def known() -> dict[str, unit_names.Unit]:
    return unit_names.known(DATA_DIR / "moodle.db", ED_DB)


def units() -> list[str]:
    """选了的课，Moodle 和 Ed 合在一起；两个课号合开的只算一门。"""
    from .library import _read_db
    every = known()
    found = {every[code].key if code in every else code for _, code in tracked()}
    con = _read_db(ED_DB) if load_settings().get("use_ed", True) else None
    if con is not None:
        try:
            for r in con.execute("SELECT code FROM courses WHERE tracked=1"):
                if codes := unit_names.codes(r["code"]):
                    found.add(every[codes[0]].key)
        except sqlite3.OperationalError:
            pass
        finally:
            con.close()
    return sorted(found)


def ed_state() -> str | None:
    from . import jobs
    if not load_settings().get("use_ed", True):
        return "off"
    return "on" if jobs.have_ed_token() else None


def never_synced() -> bool:
    from . import jobs
    return not jobs.last_sync_at()


def read_ed(unread_only: bool = False, days: int = 7) -> dict | None:
    """问一下 Ed 哪些帖子读过了，返回现在还没读的回复和这几天的公告。没用 Ed、还没同步过或问不到都是 None，留着原来的。"""
    from . import edsync, todo
    if ed_state() != "on" or load_settings().get("materials_only") or (con := todo._ed_conn()) is None:
        return None
    try:
        edsync.refresh_state(unread_only)
        return {"ed_unread_replies": todo.ed_unread_replies(con), "announcements": todo.ed_announcements(con, days)}
    except Exception:  # noqa: BLE001  没网、令牌过期：已读状态晚点更新，不耽误别的
        return None
    finally:
        con.close()


def without_ed(data: dict) -> dict:
    """关掉 Ed 后立刻更新待办。保留 Moodle、邮箱等内容，原来的那份可能还在别的线程里用。"""
    from .changes import from_ed
    from .content_index import ED_PREFIX
    return {**data, "ed_unread_replies": [], "ed_lessons": [],
            "announcements": [n for n in data.get("announcements") or [] if n.get("source") != "ed"],
            "new_files": [f for f in data.get("new_files") or [] if not f.get("path", "").startswith(ED_PREFIX)],
            "changes": [c for c in data.get("changes") or [] if not from_ed(c)]}


def read_drafts(data: dict) -> dict | None:
    """还在草稿里的那几个作业，去 Moodle 上看看交了没有。只看有草稿的课。"""
    from . import features, mcp_server, todo
    ids = {a.get("course_id") for a in data.get("drafts") or []}
    if not ids:
        return None
    try:
        courses = [c for c in mcp_server._tracked_or_current() if c["id"] in ids]
        items = [a for c in courses for a in features.assignments(mcp_server.client(), c)]
    except Exception:  # noqa: BLE001  登录过期、没网：不知道交没交，就当还没交
        return None
    got = todo.with_states(data, items, time.time(), {c["id"] for c in courses})
    return {key: got[key] for key in ("due", "drafts", "possibly_missing")}


def guess_zone() -> None:
    """第一次用时按电脑的时区猜校区，免得墨尔本的同学看到的截止时间差两三个小时。设过就不动。"""
    settings = load_settings()
    if settings.get("timezone") or settings.get("tz_offset") != 8:
        return
    offset = datetime.now().astimezone().utcoffset()
    hours = offset.total_seconds() / 3600 if offset else 8
    zones: dict[float, str] = {10: "Australia/Melbourne", 11: "Australia/Melbourne", 7: "Asia/Jakarta"}
    zone = zones.get(hours)
    if zone:
        set_zone(zone)


def set_zone(zone: str) -> None:
    save_settings({"timezone": zone})


def progress(lines: list[str], units: list[str], ed: bool, seconds: float) -> dict:
    """从同步的输出看出做到哪了。每门课开头有一行“Moodle 课号”，下面缩进的是刚拿到的文件。"""
    past: list[str] = []
    current, latest = "ed" if ed else "", ""
    for line in lines:
        if m := re.match(r"Moodle (\S+)", line):
            nxt = next((c for c in unit_names.codes(m[1]) if c in units), theme.unit_key(m[1]))
        elif line.startswith("Ed "):
            nxt = "ed"
        elif line.startswith("更新全文索引"):
            nxt = "index"
        else:
            if m := re.match(r"\s+[+↓✎] (.+)", line):
                latest = re.sub(r" \(\d+ KB\)$", "", m[1]).rstrip("/").rsplit("/", 1)[-1]
            continue
        if nxt != current:
            past.append(current)
            current, latest = nxt, ""
    if current == "index":
        past += ["ed", *units]
    elif current != "ed":
        past.append("ed")
    return {"units": units, "ed": ed, "past": set(past) - {current}, "current": current, "latest": latest, "seconds": seconds}


# ---------------------------------------------------------------- 分数

def mark(grade: str, limits: str) -> str:
    """Moodle 写的 “8.50”和 “0–10” -> “8.5 / 10”；带等级的 “D (72.00)” 原样留着，只去掉多余的 0。"""
    def short(text: str) -> str:
        return re.sub(r"(\d+)\.(\d*?)0+\b", lambda m: f"{m[1]}.{m[2]}" if m[2] else m[1], text.strip())
    top = re.search(r"[-–]\s*(\d+(?:\.\d+)?)\s*$", limits or "")
    grade = short(grade)
    return f"{grade} / {short(top[1])}" if top and re.fullmatch(r"\d+(?:\.\d+)?", grade) else grade


def marks() -> list[dict]:
    """每门课已经出来的分数，按 Moodle 成绩单的顺序。每次现读，不存在电脑上。没登录会抛 MoodleAuthError。"""
    from concurrent.futures import ThreadPoolExecutor

    from . import features
    from .moodlelib import MoodleClient
    every, found = known(), tracked()

    def read(unit: tuple[int, str]) -> dict:
        items = features.grades(MoodleClient(), unit[0], True)
        return {"unit": every.get(unit[1]) or unit_names.of(unit[1]), "url": f"{BASE_URL}/grade/report/user/index.php?id={unit[0]}",
                "items": [{"item": x["item"], "mark": mark(x["grade"], x["range"])} for x in items]}
    with ThreadPoolExecutor(4) as pool:
        return list(pool.map(read, found))


# ---------------------------------------------------------------- 选课

def list_units() -> list[dict]:
    """从 Moodle 和 Ed 取课程列表。两边课号相同的算一门，只列 Moodle 那个。"""
    from . import edlib, edsync, jobs
    from .moodlelib import MoodleClient, db_connect
    from .syncer import course_code, course_folder
    con = db_connect()
    try:
        courses = sorted(jobs.load_courses(MoodleClient(), con), key=lambda c: -(c.get("startdate") or 0))
        on = {c["id"] for c in jobs.tracked_courses(con, courses)}
    finally:
        con.close()
    rows: list[dict[str, Any]] = [{"key": f"m{c['id']}", "unit": unit_names.of(course_folder(c), c["id"], course_code(c)), "name": course_folder(c), "on": c["id"] in on,
                                   "ed_only": False} for c in courses]
    if ed_state() == "on":
        try:
            found = edlib.EdClient().courses()
        except (edlib.EdAuthError, OSError):       # Ed 连不上不耽误选 Moodle 的课
            return rows
        conn = edlib.db_connect()
        try:
            edsync.upsert_courses(conn, found)
            edsync.auto_track(conn, found)
            known = {code for r in rows for code in r["unit"].codes}
            for r in conn.execute("SELECT id, code, name, tracked FROM courses ORDER BY status != 'active', id DESC"):
                codes, title = unit_names.codes(r["code"]), r["name"] or r["code"] or ""
                if not set(codes) & known:
                    unit = unit_names.Unit(codes[0] if codes else title, codes, unit_names.name(title))
                    rows.append({"key": f"e{r['id']}", "unit": unit, "name": title, "on": bool(r["tracked"]), "ed_only": True})
        finally:
            conn.close()
    return rows


def save_units(keys: list[str]) -> None:
    """只动用户改过的：新勾上的课，Ed 上这学期的同一门也跟着选；去掉的一起去掉。"""
    from . import edlib
    from .moodlelib import db_connect
    moodle, ed = ({int(k[1:]) for k in keys if re.fullmatch(kind + r"\d+", k)} for kind in "me")

    def codes(row) -> set[str]:
        return set(theme.UNIT_CODE.findall(f"{row['code'] or ''} {row['folder'] or ''}".upper()))
    con = db_connect()
    try:
        rows = con.execute("SELECT id, code, folder, tracked FROM courses").fetchall()
        con.execute("UPDATE courses SET tracked=0")
        con.executemany("UPDATE courses SET tracked=1 WHERE id=?", [(i,) for i in moodle])
        con.commit()
    finally:
        con.close()
    before = {c for r in rows if r["tracked"] for c in codes(r)}
    after = {c for r in rows if r["id"] in moodle for c in codes(r)}
    known = {c for r in rows for c in codes(r)}
    if not load_settings().get("use_ed", True) or not ED_DB.exists():
        return
    conn = edlib.db_connect()
    try:
        for r in conn.execute("SELECT id, code, status, tracked FROM courses").fetchall():
            mine = set(theme.UNIT_CODE.findall((r["code"] or "").upper()))
            if not mine & known:
                want = r["id"] in ed
            elif mine & (after - before) and r["status"] == "active":
                want = True
            elif mine & (before - after) and not mine & after:
                want = False
            else:
                want = bool(r["tracked"])
            conn.execute("UPDATE courses SET tracked=? WHERE id=?", (int(want), r["id"]))
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------- AI 软件

def ai_apps() -> list[dict]:
    from . import claude_setup, clients
    out = []
    desktop = claude_setup.desktop_config_path()
    if desktop is not None:
        out.append({"key": "claude", "name": "Claude", "on": claude_setup.connected(desktop)})
    if shutil.which("claude"):
        out.append({"key": "claude-code", "name": "Claude Code", "on": claude_setup.connected(Path.home() / ".claude.json")})
    return out + [{"key": c.key, "name": c.name, "on": clients.is_connected(c.key)} for c in clients.CLIENTS.values() if clients.detected(c)]


def connect_ai(app: str) -> str:
    """返回要告诉用户的那句话。"""
    from . import claude_setup, clients

    def quiet(*_: object) -> None:
        pass
    if app == "claude":
        if claude_setup.desktop_running():       # 开着时改的配置会被它自己覆盖掉
            return "join_quit"
        ok = claude_setup.install_desktop(ask=lambda _: "", log=quiet)
    elif app == "claude-code":
        ok = claude_setup.install_code(log=quiet)
    elif app in clients.CLIENTS:
        ok = clients.connect(app, log=quiet)
    else:
        return ""
    return "joined" if ok else "join_bad"


# ---------------------------------------------------------------- 打开窗口和文件

def _user32() -> Any:
    return getattr(ctypes, "windll").user32


def app_windows() -> list[int]:
    """已经开着的那个窗口（Windows）。浏览器标签页的标题后面还有浏览器的名字，不会认错。"""
    if os.name != "nt":
        return []
    from ctypes import wintypes
    user32, found = _user32(), []
    text = ctypes.create_unicode_buffer(512)

    def look(hwnd, _):
        if user32.IsWindowVisible(wintypes.HWND(hwnd)):
            user32.GetClassNameW(wintypes.HWND(hwnd), text, 512)
            if text.value.startswith("Chrome_WidgetWin"):
                user32.GetWindowTextW(wintypes.HWND(hwnd), text, 512)
                if text.value.endswith(tuple(f"· {name}" for name in (*NAMES.values(), *OLD_NAMES.values()))):
                    found.append(hwnd)
        return True
    user32.EnumWindows(getattr(ctypes, "WINFUNCTYPE")(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)(look), 0)
    return found


def close_window(hwnd: int) -> None:
    from ctypes import wintypes
    _user32().PostMessageW(wintypes.HWND(hwnd), 0x0010, 0, 0)       # WM_CLOSE


def show_window(url: str, wait: float = 10) -> None:
    """用 Chrome、Edge 或 Brave 开成单独的窗口，没有标签栏和地址栏；都没有就用默认浏览器。

    同一时间只留一个：新窗口出来以后，把之前的关掉。
    """
    from .browser_login import find_browser
    browser, old = find_browser(), app_windows()
    if browser:
        try:
            subprocess.Popen([browser, f"--app={url}", "--window-size=1180,860"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
        except OSError:
            browser = None
    if not browser:
        import webbrowser
        webbrowser.open(url)
        return
    if os.name != "nt":
        return
    from ctypes import wintypes
    end = time.monotonic() + wait
    while time.monotonic() < end:
        time.sleep(0.15)
        new = [h for h in app_windows() if h not in old]
        if new:
            _user32().keybd_event(0, 0, 0, 0)        # 见 open_path
            _user32().SetForegroundWindow(wintypes.HWND(new[0]))
            for h in old:
                close_window(h)
            return


def open_path(path: Path) -> None:
    """用平时的软件打开文件或文件夹；不认识的种类只在文件夹里选中它。"""
    from .cli import reveal
    if os.name == "nt":
        _user32().keybd_event(0, 0, 0, 0)        # 让系统认为这边刚有过操作，打开的窗口才会出现在最前面
    if path.is_dir() or path.suffix.lower() not in OPENABLE:
        return reveal(str(path))
    if os.name == "nt":
        getattr(os, "startfile")(path)
    else:
        subprocess.run(["open" if sys.platform == "darwin" else "xdg-open", str(path)])


def open_site(url: str) -> None:
    """用平时的浏览器打开网页。窗口自己是用 Chrome 或 Edge 开的，不一定是平时那个。"""
    import webbrowser
    if os.name == "nt":
        _user32().keybd_event(0, 0, 0, 0)        # 见 open_path
    webbrowser.open(url)


def open_app(link: str) -> None:
    """用 claude:// 这样的链接打开电脑上的软件。没装会抛 OSError。"""
    if os.name == "nt":
        _user32().keybd_event(0, 0, 0, 0)        # 见 open_path
        getattr(os, "startfile")(link)
    elif subprocess.run(["open" if sys.platform == "darwin" else "xdg-open", link], stderr=subprocess.DEVNULL).returncode:
        raise OSError(link)


def pet_name(text: str) -> str:
    """用户给桌宠起的名字，只留一行。"""
    return " ".join("".join(c if c.isprintable() else " " for c in text).split())[:NAME_MAX].strip()


def local(path: str, default: str = "/todo") -> str:
    """做完跳回哪一页：只能是自己的网址。"""
    return path if re.fullmatch(r"/[A-Za-z0-9_\-]*(\?[A-Za-z0-9_\-=&%/+.#]*)?", path) else default


# ---------------------------------------------------------------- 网址和按钮

class Desk:
    """state 是桌宠记住的东西（pet.json 那份），改完调 save。autostart 是读、改开机启动的一对函数（见 startup.py）。"""

    def __init__(self, state: dict | None = None, save: Callable[[], None] = lambda: None, *, lang: str = "en",
                 fetch: Callable[[], dict] | None = None, on_data: Callable[[dict | Exception], None] = lambda got: None,
                 autostart: tuple[Callable[[], bool], Callable[[bool], str]] = (lambda: False, lambda on: "")):
        self.state, self.save = {} if state is None else state, save
        self.system_lang, self.fetch, self.on_data, self.autostart = lang, fetch, on_data, autostart
        self.data: dict | None = None
        self.checked: float | None = None
        self.failed = False
        self.login, self.syncing, self.updating = Task("login"), Task("sync"), Task("update")
        self.joining, self.finding, self.attending = Task("connect"), Task("codes"), Task("check-in")
        self.fetching = {name: Reader("refresh", desk_services.keep_mail) if name == "mail" else Task("refresh") for name in desk_services.SERVICES}
        self.doing: set[str] = set()                     # 上次看的时候还在做的（见 settle）
        self.settling = threading.Lock()
        self.asking = threading.Thread()     # 见 look_again
        self.asked = 0.0
        self.turn = 0                        # 从头查过几次待办：look_again 问回来的时候已经重新查过的话，就不用它了
        self.answer: tuple[int, dict] | None = None
        self.listed: dict[str, dict[str, list[str]]] = {}          # 最近打开的每一页待办列了哪些新来的（见 list_page）
        self.numbers = count(1)
        self.updating_page = False           # 是在窗口里点的“更新”，装好以后把窗口也重新打开
        self.wish = ""                       # 在网页上点了哪个动作，桌宠看到就做（见 pet.Pet.tick）
        self.wanted = ""                     # 点了学校的网页，但是要先登录：登录好以后再打开它（见 out）
        self.csrf = secrets.token_urlsafe(24)
        self.server: Any = None

    @property
    def lang(self) -> str:
        return self.state.get("lang") or self.system_lang

    # ---- 开窗口

    def url(self, path: str = "/todo") -> str:
        from . import library
        if self.server is None:
            self.server = library.make_server(0)
            self.server.desk = self
            threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return library.new_link(self.server, path)

    def open(self, path: str = "/todo") -> None:
        threading.Thread(target=show_window, args=(self.url(path),), daemon=True).start()

    def close(self) -> None:
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            self.server = None

    # ---- 去学校的网站

    def visit(self, url: str) -> bool:
        """打开一个网址。安伴登录过的学校网站开在安伴的窗口里，已经登录好（见 site_window）；别的用平时的浏览器。

        返回 False：Moodle 的登录过期了，正在登录，登录好由 arrive 接着打开。要问网络，可能等几秒。
        """
        from . import jobs
        from .moodlelib import MoodleAuthError, MoodleError
        self.opened(url)
        if site_window.ours(url):
            if url.startswith(BASE_URL + "/") and not jobs.surely_alive():
                try:
                    jobs.keepalive()
                except MoodleAuthError:
                    self.wanted = url
                    self.login.start()
                    return False
                except (MoodleError, OSError):               # 没网：照样打开，浏览器会说清楚
                    pass
            if site_window.open_page(url):
                return True
        open_site(url)
        return True

    def out(self, url: str) -> None:
        """桌宠上点的：学校的网站在线程里打开，桌宠不会停住。"""
        if site_window.ours(url):
            threading.Thread(target=self.visit, args=(url,), daemon=True).start()
        else:
            self.visit(url)

    def arrive(self, signed_in: bool) -> None:
        """登录窗口关了。登录好了的话，接着打开刚才点的网页。"""
        url, self.wanted = self.wanted, ""
        if url and signed_in:
            self.out(url)

    def ready(self) -> None:
        """登录换过的话，趁空放进安伴的窗口里，点网页的时候不用等。"""
        threading.Thread(target=site_window.prepare, daemon=True).start()

    # ---- 状态

    def update(self, got: dict | Exception) -> None:
        self.failed = isinstance(got, Exception)
        if not isinstance(got, Exception):
            with self.settling:
                if not load_settings().get("use_ed", True):
                    got = without_ed(got)
                if self.data and not got.get("drafts_known", True):       # 这次没看全（多半是登录过期）：上次还在草稿里的，不能当成已经交了
                    have = {a.get("cmid") for a in got.get("drafts") or []}
                    got["drafts"] = [*(got.get("drafts") or []), *(a for a in self.data.get("drafts") or [] if a.get("cmid") not in have)]
                self.data, self.checked = got, time.time()
                self.turn += 1
            self.ready()

    def look_again(self) -> None:
        """打开卡片或待办时，用户多半刚从 Ed 或 Moodle 回来：在后台问一下帖子读了没有、草稿交了没有。结果由 settle 并进去。"""
        with self.settling:
            data, turn = self.data, self.turn
            if data is None or self.asking.is_alive() or time.time() - self.asked < ASK_SECONDS:
                return
            news = data.get("announcements") or []
            ask = bool(data.get("ed_unread_replies")) or any(n.get("source") == "ed" and not n.get("seen") for n in news)
            if not ask and not data.get("drafts"):
                return

            def work() -> None:
                from .todo import by_time
                with ThreadPoolExecutor(max_workers=2) as pool:
                    posts, drafts = pool.submit(read_ed, True, data.get("days") or 7) if ask else None, pool.submit(read_drafts, data)
                    got = dict(drafts.result() or {})
                    if posts and (left := posts.result()) is not None:
                        got.update(left, announcements=by_time([n for n in news if n.get("source") != "ed"] + left["announcements"]))
                self.answer = (turn, got)
            self.asked, self.asking = time.time(), threading.Thread(target=work, daemon=True)
            self.asking.start()

    def look_at_mail(self) -> None:
        """打开卡片时还有没看过的信的话，去 Gmail 看一眼：用户可能刚在那边读掉了。"""
        if self.data is not None and pet_alerts.unseen(self.data, self.state.get("read") or {}, time.time())["mails"] \
                and time.time() - self.fetching["mail"].started > MAIL_FRESH:
            self.get_new("mail")

    def list_page(self, data: dict | None) -> str:
        """记下这一页待办列了哪些新来的，给它一个编号。窗口开着的时候又来了新的、又开过别的待办，滚到屏幕上时也只算这一页上有的。"""
        number = str(next(self.numbers))
        self.listed[number] = {kind: [key for key, _ in items] for kind, items in pet_alerts.arrivals(data or {}, time.time()).items()}
        for old in list(self.listed)[:-PAGES_KEPT]:
            self.listed.pop(old, None)
        return number

    def saw(self, page: str, kind: str) -> None:
        """那一页待办里的这一样（见 pet_alerts.arrivals）用户刚看到了，卡片上不再算新的。"""
        self._mark(dict.fromkeys(self.listed.get(page, {}).get(kind, []), time.time()))

    def opened(self, where: str) -> None:
        """点开了这个网址或这个课件。是新来的那几样之一的话，窗口里马上收起来，不用等 STAY。"""
        if self.data is not None and where:
            now = time.time()
            self._mark({key: now - pet_alerts.STAY for items in pet_alerts.arrivals(self.data, now).values() for key, x in items if where in (x.get("url"), x.get("path"))})

    def _mark(self, marks: dict[str, float], letter: float = 0) -> None:
        """记下哪些看过了、什么时候看的。letter 是一封信的时间：比它早的信都不算新的（见 pet_alerts.unseen）。"""
        now = time.time()
        with self.settling:
            read: dict[str, float] = self.state.get("read") or {}
            new = {key: at for key, at in marks.items() if at < read.get(key, now + 1)}
            if letter > read.get(pet_alerts.LETTER, 0):
                new[pet_alerts.LETTER] = letter
            if new:
                every = {**read, **new}                  # 桌宠刚打开、还没查过待办的话，不知道哪些还列着，先都留下
                here = {key for items in pet_alerts.arrivals(self.data, now).values() for key, _ in items} | {pet_alerts.LETTER} if self.data is not None else set(every)
                self.state["read"] = {key: at for key, at in every.items() if key in here or now - at < pet_alerts.KEEP_SEEN}
        if new:
            self.save()

    def signed_in(self) -> bool:
        from . import jobs
        if self.data is None or self.checked is None:
            return (jobs.read_status().get("session") or {}).get("state") in ("valid", "network_error")        # 只是没网，不能说成要重新登录
        return not pet_alerts.signed_out(self.data) or signed_in_since(self.checked)

    def run(self) -> dict | None:
        """正在同步的话，做到哪了。"""
        if not self.syncing.running():
            return None
        try:
            lines = SYNC_LOG.read_text(encoding="utf-8").splitlines() if SYNC_LOG.stat().st_mtime >= self.syncing.started - 1 else []
        except OSError:
            lines = []
        return progress(lines, [code for _, code in tracked()], ed_state() == "on", time.time() - self.syncing.started)

    def auto_sync(self) -> bool:
        """桌宠每次查完待办都问一下：离上次同步够久了就在后台同步。第一次由用户自己点。"""
        from . import jobs
        if not self.state.get("auto_sync", True) or never_synced() or self.syncing.running() or self.updating.running() or not self.signed_in():
            return False
        if min(jobs.hours_since_start() * 3600, time.time() - self.syncing.started) < AUTO_SYNC_MINUTES * 60:
            return False
        return self.syncing.start("quick", gently=True)

    def pages(self, said: str = "", names: list[str] | None = None) -> Pages:
        mood = pet_alerts.mood(self.data, time.time())
        p = Pages(self.lang, self.csrf, mood, said, theme.unit_slots(names if names is not None else units(), DATA_DIR / "moodle.db"), never_synced(),
                  self.state.get("name") or "", known(), self.state.get("look") or DEFAULT)
        p.more, p.read = self.more(), self.state.get("read") or {}
        return p

    def banner(self, p: Pages, back: str) -> str:
        """登录过期的提示；第一次用时由引导来说。"""
        if self.login.running():
            return p.sign_in(True, back)
        return "" if self.signed_in() or never_synced() else p.sign_in(False, back)

    # ---- GET

    def get(self, path: str, args: dict[str, list[str]]) -> Reply | None:
        """这里没有的网址返回 None，由 library.py 接着处理（课件页和下载）。"""
        if path == "/view":
            self.opened(args.get("path", [""])[0])       # 页面还是 library.py 给
        kept = {"Cache-Control": "max-age=86400"}
        if path == "/favicon.ico":
            look = args.get("look", [""])[0]             # 网址里带着是哪个形象，换了形象浏览器才会重新拿
            return Reply(200, pet_art.ico(look=look if look in LOOKS else DEFAULT), {"Content-Type": "image/x-icon", **kept})
        if path == "/pet.png":
            look, move = (args.get(k, [""])[0] for k in ("look", "move"))
            return Reply(200, pet_art.strip(look, move), {"Content-Type": "image/png", **kept}) if look in LOOKS and move in MOVES else None
        handler = {"/todo": self.todo, "/search": self.search, "/grades": self.grades, "/sync": self.sync_page,
                   "/setup": self.setup, "/settings": self.settings, "/pet": self.pet, "/units": self.units, "/ed-token": self.token, "/help": self.help,
                   "/report": self.report, "/connect": self.connect, "/mail": self.mail, "/ontrack": self.ontrack, "/attendance": self.attendance, "/attend": self.attend, "/seen": self.seen}.get(path)
        if handler is None:
            return None
        one = {k: v[0] for k, v in args.items()}
        p = self.pages(one.get("said", ""))
        if load_settings().get("materials_only"):       # 只导课程资料的模式不读待办、成绩和帖子
            return Reply(404, p.problem("wrong", "wrong_do"))
        return handler(p, one)

    def _live(self, page: str, on: bool) -> Reply:
        return Reply(200, page, {"Refresh": "2"} if on else {})

    def todo(self, p: Pages, args: dict) -> Reply:
        self.look_again()
        if self.asking.ident:
            self.asking.join(2)                          # 一般不到一秒；再慢就先给看原来的
        self.settle()
        data = self.data                                 # 桌宠随时会换上新的一份：列出来的和记下的要是同一份
        p.number = self.list_page(data)
        page = p.todo(data, self.checked, time.time(), banner=self.banner(p, "/todo"), failed=self.failed, never=never_synced())
        # 刚接上的还一次都没取到，等它。平时在后台取新的不刷新，免得正看着的时候页面跳
        got = (data or {}).get("services") or {}
        first = any(t.running() and (name not in got or name == "mail" and desk_services.MAILBOX is None) for name, t in self.fetching.items())
        return self._live(page, self.login.running() or data is None and not self.failed or first)

    def seen(self, p: Pages, args: dict) -> Reply:
        """待办里的一样滚到了屏幕上（见 desk_pages.SCRIPT）。只改本机的“看过了”，所以不用口令。"""
        self.saw(args.get("page", ""), args.get("kind", ""))
        return Reply(204)

    def search(self, p: Pages, args: dict) -> Reply:
        from . import content_index, edquery, library, todo
        from .moodlelib import db_connect
        query, course = " ".join(args.get("q", "").split())[:200], args.get("course", "")
        if not query:
            return Reply(200, p.search("", "", [], [], [], []))
        words = query.casefold().split()
        files = [r for r in library.catalog() if (not course or r["course"] == course) and all(w in f'{r["title"]} {r["path"]}'.casefold() for w in words)]
        con = db_connect()
        try:
            hits: list[dict] = []
            seen: dict[str, int] = {}
            for h in content_index.search(con, query, course or None, 60):
                seen[h["path"]] = seen.get(h["path"], 0) + 1
                if h["path"] and seen[h["path"]] <= 2:           # 一个文件里处处都有时，别占满整页
                    hits.append(h)
        finally:
            con.close()
        posts, conn = [], todo._ed_conn()
        if conn is not None:
            try:
                posts = edquery.search(conn, query, course or None, limit=20)
            except (edquery.NotFound, ValueError):            # 这门课不在 Ed 上
                pass
            finally:
                conn.close()
        letters = p.letters(desk_services.find_mail(query)) if not course else ""          # 邮件不分课
        return Reply(200, p.search(query, course, units(), files[:8], hits[:30], posts, letters))

    def grades(self, p: Pages, args: dict) -> Reply:
        from .moodlelib import MoodleAuthError
        from .todo import NETWORK_ERRORS
        if self.login.running():
            return self._live(p.grades([], p.sign_in(True, "/grades")), True)
        try:
            return Reply(200, p.grades(marks()))
        except MoodleAuthError:
            return Reply(200, p.grades([], p.sign_in(False, "/grades")))
        except NETWORK_ERRORS:
            return Reply(200, p.problem("offline", "offline_do", "grades"))

    def sync_page(self, p: Pages, args: dict) -> Reply:
        from . import jobs
        run, status = self.run(), jobs.read_status()
        busy = run is None and (self.syncing.code == BUSY or jobs.syncing())
        return self._live(p.sync(run, status, jobs.last_sync_at(status), busy, self.banner(p, "/sync")), bool(run) or busy)

    def setup(self, p: Pages, args: dict) -> Reply:
        run, names = self.run(), units()
        synced = not never_synced()
        s: dict[str, Any] = {"signed_in": self.signed_in(), "signing": self.login.running(), "ed": ed_state(), "units": names, "run": run, "synced": synced,
             "rename": bool(args.get("rename")), "confirmed": synced or bool(self.state.get("units_ok")), "start": self.autostart[0]()}
        return self._live(p.setup(s), s["signing"] or run is not None)

    def settings(self, p: Pages, args: dict) -> Reply:
        from . import jobs, update_check
        values = load_settings()
        zone = values.get("timezone") or ("Asia/Kuala_Lumpur" if values.get("tz_offset") == 8 else "")
        s = {"banner": p.sign_in(True, "/settings") if self.login.running() else "", "signed_in": self.signed_in(), "ed": ed_state(), "units": units(),
             "last": jobs.last_sync_at(), "run": self.syncing.running(), "auto_sync": self.state.get("auto_sync", True),
             "max_file_mb": f"{float(values['max_file_mb']):g}", "download_videos": bool(values["download_videos"]), "start": self.autostart[0](),
             "school_window": bool(values["school_window"]),
             "lang": self.state.get("lang") or "", "timezone": zone, "apps": ai_apps(), "folder": str(FILES_DIR), "version": __version__,
             "update": update_check.info(), "updating": self.updating.running(), "look": update_check.enabled(),
             "update_failed": self.updating.code not in (None, 0)}
        more = p.more_settings([{"name": n, "on": desk_services.connected(n), "problem": desk_services.problem(n)} for n in desk_services.SERVICES if desk_services.offered(n)])
        return self._live(p.settings(s, more), self.login.running() or s["updating"])

    def pet(self, p: Pages, args: dict) -> Reply:
        """选形象，开关动作。"""
        return Reply(200, p.looks(self.state.get("still") or [], args.get("did", "")))

    def units(self, p: Pages, args: dict) -> Reply:
        from .moodlelib import MoodleAuthError
        from .todo import NETWORK_ERRORS
        back = local(args.get("back", ""), "/settings")
        if self.login.running():
            return self._live(p.units([], back, p.sign_in(True, "/units")), True)
        try:
            rows = list_units()
        except MoodleAuthError:
            return Reply(200, p.units([], back, p.sign_in(False, "/units")))
        except NETWORK_ERRORS:
            return Reply(200, p.problem("offline", "offline_do", "settings"))
        p.slots = theme.unit_slots([r["unit"].key for r in rows], DATA_DIR / "moodle.db")
        return Reply(200, p.units(rows, back))

    def token(self, p: Pages, args: dict) -> Reply:
        return Reply(200, p.token(local(args.get("back", ""), "/settings")))

    def help(self, p: Pages, args: dict) -> Reply:
        from . import edlib, jobs
        from .browser_login import find_browser
        from .moodlelib import COOKIE_FILE, MoodleAuthError, MoodleClient
        from .todo import NETWORK_ERRORS
        t = p.t
        gb = shutil.disk_usage(HOME if HOME.exists() else Path.home()).free / 1e9
        rows = [{"name": t("h_browser"), "ok": bool(find_browser()), "text": t("h_ok") if find_browser() else t("h_browser_no")},
                {"name": t("h_disk"), "ok": gb > 2, "text": t("h_disk_ok" if gb > 2 else "h_disk_no", n=f"{gb:.0f}")}]
        row = {"name": t("h_moodle"), "ok": True, "text": t("h_ok")}
        try:
            MoodleClient().time_remaining()
        except MoodleAuthError:
            row.update(ok=False, text=t("out" if COOKIE_FILE.exists() else "s_moodle_no"), fix=p.button("sign-in", t("sign_in"), back="/settings"))
        except NETWORK_ERRORS:
            row.update(ok=False, text=t("h_net"))
        rows.append(row)
        if ed_state() != "off":
            row = {"name": t("h_ed"), "ok": True, "text": t("h_ok")}
            fix = p.go("/ed-token?back=/help", t("ed_link"))
            try:
                if ed_state() is None:
                    row.update(ok=False, text=t("s_ed_no"), fix=fix)
                else:
                    edlib.EdClient().me()
            except edlib.EdAuthError:
                row.update(ok=False, text=t("h_ed_bad"), fix=fix)
            except urllib.error.HTTPError as e:
                row.update({"ok": False, "text": t("h_ed_bad"), "fix": fix} if e.code in BAD_TOKEN else {"ok": False, "text": t("h_net")})
            except (edlib.EdForbidden, OSError):
                row.update(ok=False, text=t("h_net"))
            rows.append(row)
        last = jobs.last_sync_at()
        text = t("sync_last", t=p.moment(last)) if last else t("sync_never")
        fresh = jobs.hours_since_sync() < 72
        rows.append({"name": t("h_sync"), "ok": fresh, "text": t("h_sync_old", t=text) if last and not fresh else text,
                     **({} if fresh else {"fix": p.button("sync", t("sync_now"), back="/sync")})})
        return Reply(200, p.help(rows))

    def report(self, p: Pages, args: dict) -> Reply:
        from . import doctor
        wrong = errors.recent()
        return Reply(200, p.report(doctor.render(doctor.run()) + (f"\n\n最近出的错：\n\n{wrong}" if wrong else "")))

    # ---- POST：library.py 已经查过来源、cookie 和口令

    def post(self, path: str, form: dict[str, list[str]]) -> Reply:
        one = {k: v[0] for k, v in form.items()}
        handler = {"/do/sign-in": self.do_sign_in, "/do/sync": self.do_sync, "/do/check": self.do_check, "/do/ed": self.do_ed, "/do/no-ed": self.do_no_ed,
                   "/do/set": self.do_set, "/do/connect": self.do_connect, "/do/open": self.do_open, "/do/out": self.do_out, "/do/folder": self.do_folder,
                   "/do/act": self.do_act, "/do/look": self.do_look, "/do/update": self.do_update, "/do/join": self.do_join, "/do/cancel-join": self.do_cancel_join, "/do/leave": self.do_leave,
                   "/do/refresh": self.do_refresh, "/do/ai-open": self.do_ai_open, "/do/codes": self.do_codes, "/do/attend": self.do_attend, "/do/attend-go": self.do_attend_go}.get(path)
        if load_settings().get("materials_only") or handler is None and path != "/do/units":
            return Reply(404, self.pages().problem("wrong", "wrong_do"))
        if handler is None:
            return self.do_units(form)
        return handler(one)

    def back(self, form: dict, said: str = "", default: str = "/settings") -> Reply:
        to = local(form.get("back", ""), default)
        if said in Pages.said_words:
            to += ("&" if "?" in to else "?") + "said=" + said
        return Reply(303, "", {"Location": to})

    def do_sign_in(self, form: dict) -> Reply:
        from .browser_login import find_browser
        if not find_browser():
            return self.back(form, "no_browser")
        self.login.start()
        return self.back(form)

    def do_sync(self, form: dict) -> Reply:
        self.syncing.start()
        return self.back(form, default="/sync")

    def do_look(self, form: dict) -> Reply:
        """用户自己点了“检查更新”。"""
        from . import update_check
        try:
            return self.back(form, "" if update_check.look() else "no_update")
        except Exception:  # noqa: BLE001  没网、GitHub 出错都是一句话
            return self.back(form, "look_net")

    def do_update(self, form: dict) -> Reply:
        """装好以后由桌宠重新打开自己（见 pet.py 的 check_tasks）。"""
        from . import jobs, update_check, updater
        if self.syncing.running() or jobs.syncing():
            return self.back(form, "update_busy")
        if update_check.available() and updater.can_update():
            self.updating_page = self.updating.start()
        return self.back(form)

    def do_check(self, form: dict) -> Reply:
        if self.fetch is not None:
            got: dict | Exception
            try:
                got = self.fetch()
            except Exception as e:  # noqa: BLE001  和桌宠自己查的时候一样，出错就留着上次的
                got = e
            self.update(got)
            self.on_data(got)
        for name in desk_services.SERVICES:
            if desk_services.connected(name):
                self.get_new(name)
        return self.back(form, default="/todo")

    def do_ed(self, form: dict) -> Reply:
        from . import edlib
        token = form.get("token", "").strip()
        again = {"back": "/ed-token?back=" + local(form.get("back", ""), "/settings")}
        if not token or any(c.isspace() for c in token):
            return self.back(again, "ed_bad")
        try:
            edlib.EdClient(token=token).me()
        except (edlib.EdAuthError, edlib.EdForbidden, ValueError):
            return self.back(again, "ed_bad")
        except urllib.error.HTTPError as e:
            return self.back(again, "ed_bad" if e.code in BAD_TOKEN else "ed_net")
        except OSError:
            return self.back(again, "ed_net")
        edlib.save_token(token)
        save_settings({"use_ed": True})
        return self.back(form, "ed_ok")

    def do_no_ed(self, form: dict) -> Reply:
        save_settings({"use_ed": False})
        with self.settling:
            self.turn += 1     # 不让之前发出的已读状态查询把 Ed 的内容加回来
            if self.data is not None:
                self.data = without_ed(self.data)
        return self.back(form, "ed_off")

    def do_units(self, form: dict[str, list[str]]) -> Reply:
        one = {"back": form.get("back", [""])[0]}
        if not form.get("unit"):
            return self.back({"back": "/units?back=" + local(one["back"], "/settings")}, "pick_one")
        save_units(form["unit"])
        self.state["units_ok"] = True
        self.save()
        return self.back(one, "saved")

    def do_set(self, form: dict) -> Reply:
        key, value = form.get("key", ""), form.get("value", "")
        if key == "autostart":
            return self.back(form, self.autostart[1](value == "1"))
        if key == "auto_sync":
            self.state["auto_sync"] = value == "1"
        elif key == "name":
            self.state["name"] = pet_name(value)
        elif key == "look" and value in LOOKS:
            self.state["look"] = value
        elif key.startswith("pack-") and key[5:] in PACKS:
            still = {*(self.state.get("still") or []), key[5:]} - ({key[5:]} if value == "1" else set())
            self.state["still"] = [pack for pack in PACKS if pack in still]
        elif key == "lang" and value in ("", "zh", "en"):
            self.state["lang"] = value
        elif key in ("download_videos", "school_window"):
            save_settings({key: value == "1"})
            self.ready()
        elif key == "timezone" and value in CHOICES[key]:
            set_zone(value)
        elif key == "max_file_mb" and value in CHOICES[key]:
            save_settings({key: int(value)})
        self.save()
        return self.back(form)

    def do_act(self, form: dict) -> Reply:
        """让桌宠做一个动作，网页上那一格也跟着动一遍。"""
        move = form.get("move", "")
        if move not in MOVES:
            return self.back(form, default="/pet")
        self.wish = move                     # 桌宠那边随时会拿走，下面不能再读它
        return self.back({"back": f"/pet?did={move}"})

    def do_connect(self, form: dict) -> Reply:
        return self.back(form, connect_ai(form.get("app", "")))

    def do_open(self, form: dict) -> Reply:
        from . import content_index, library
        rel = form.get("path", "")
        if rel in {row["path"] for row in library.catalog()}:
            try:
                open_path(content_index.resolve_readable(rel))
                self.opened(rel)
                return Reply(204)
            except (ValueError, OSError):
                pass
        return Reply(404, self.pages().problem("files", "gone", "files"))

    def do_out(self, form: dict) -> Reply:
        """窗口里点了学校网站的链接（见 desk_pages.SCRIPT）。"""
        url = form.get("url", "")
        if not url.startswith(("https://", "http://")):
            return Reply(404, self.pages().problem("wrong", "wrong_do"))
        return Reply(204) if self.visit(url) else self.back(form, default="/todo")        # 要先登录：这一页重新打开，上面会说登录窗口开着

    def do_folder(self, form: dict) -> Reply:
        """某门课的文件夹；没说哪门就开放课件的那个。"""
        from . import content_index, library
        folder, course = FILES_DIR, form.get("course")
        if course:
            row = next((r for r in library.catalog() if r["course"] == course and not r.get("ed_course")), None)
            if row:
                try:
                    folder = FILES_DIR / content_index.resolve_readable(row["path"]).relative_to(FILES_DIR.resolve()).parts[0]
                except (ValueError, OSError):
                    pass
        folder.mkdir(parents=True, exist_ok=True)
        open_path(folder)
        return Reply(204)

    # ---- 学校邮箱、OnTrack 和考勤（见 desk_services.py）

    def more(self) -> tuple[tuple[str, str], ...]:
        """接上了的才有标签。"""
        return tuple((n, f"/{n}") for n in ("ontrack", "attendance", "mail") if desk_services.connected(n))

    def auto_refresh(self) -> bool:
        """桌宠每次查完待办都问一下：接上的这几样，有该取的就在后台取一次。"""
        return any([self.get_new(n) for n in desk_services.SERVICES if desk_services.due(n)])

    def get_new(self, name: str) -> bool:
        if self.login.running() or self.joining.running() or self.updating.running() or not self.fetching[name].start(name):
            return False
        self.doing.add(name)
        return True

    def settle(self) -> None:
        """连接、取数据或签到刚做完的话，把新的并进待办，不用再去问 Moodle。桌宠一直在问，打开待办时也问一次。"""
        with self.settling:
            now = {key for key, task in {"connect": self.joining, "check-in": self.attending, **self.fetching}.items() if task.running()}
            done, self.doing = self.doing - now, now
            answer, self.answer = self.answer, None
            if answer and answer[0] == self.turn and self.data is not None and any(self.data.get(key) != value for key, value in answer[1].items()):
                self.data = {**self.data, **answer[1]}
        if done:
            self.merge()
        if "connect" in done:
            self.auto_refresh()                          # 第一次只取了最近的，剩下的接着取

    def merge(self) -> None:
        with self.settling:
            if self.data is not None:
                self.data = desk_services.add(dict(self.data))
        # 只看最新几封：以后出现比这里面最早的还早的，是删掉一封以后从下面补上来的，不是新来的
        self._mark({}, min((pet_alerts.stamp(x["time"]) for x in desk_services.mailbox()["items"]), default=0))

    def service_state(self, name: str) -> dict:
        at = desk_services.last(name)
        return {"busy": self.fetching[name].running(), "problem": desk_services.problem(name), "at": datetime.fromtimestamp(at).astimezone().isoformat() if at else ""}

    def connect(self, p: Pages, args: dict) -> Reply:
        name = args.get("to", "")
        if name not in desk_services.SERVICES:
            return Reply(404, p.problem("wrong", "wrong_do"))
        (latest, step), running = desk_services.step(), self.joining.running()
        here = latest == name
        if here and not running and self.joining.code == 0 and desk_services.connected(name):         # 刚连好：直接去看内容。以后从设置里来的才是管理
            self.joining.code = None
            self.fetching[name].started = 0.0            # 换了账号的话，刚才读的不算
            return Reply(303, "", {"Location": f"/{name}"})
        s = {**self.service_state(name), "step": step if running and here else "", "on": desk_services.connected(name),
             "manage": name == "mail" and bool(load_settings().get("gmail_manage_enabled")),
             "failed": CONNECT_WORDS.get(self.joining.code or 0, "c_failed") if here and not running and self.joining.code else ""}
        return self._live(p.connect(name, s), bool(s["step"]))

    def mail(self, p: Pages, args: dict) -> Reply:
        if not desk_services.connected("mail"):
            return Reply(303, "", {"Location": "/connect?to=mail"})
        if time.time() - self.fetching["mail"].started > MAIL_FRESH:
            self.get_new("mail")
        box, now = desk_services.mailbox(), time.time()
        self._mark({f"mail:{x['id']}": now for x in box["items"]}, max((pet_alerts.stamp(x["time"]) for x in box["items"]), default=0))
        s = self.service_state("mail")
        return self._live(p.mail(box, {**s, "apps": [a for a in ai_apps() if a["on"]]}), s["busy"])

    def do_ai_open(self, form: dict) -> Reply:
        """打开用户自己的 Claude，把问题填好，发不发由用户。问题里没有信的内容，信由那边用安伴的工具读。"""
        if not desk_services.connected("mail"):
            return Reply(404, self.pages().problem("wrong", "wrong_do"))
        try:
            open_app("claude://claude.ai/new?" + urllib.parse.urlencode({"q": self.pages().t("l_ask")}, quote_via=urllib.parse.quote))
        except OSError:
            return self.back({"back": "/mail"}, "l_no_ai")
        return Reply(204)

    def ontrack(self, p: Pages, args: dict) -> Reply:
        if not desk_services.connected("ontrack"):
            return Reply(303, "", {"Location": "/connect?to=ontrack"})
        found, s = desk_services.tasks(), self.service_state("ontrack")
        p.slots = theme.unit_slots([*units(), *(u["course"] for u in found)], DATA_DIR / "moodle.db")
        return self._live(p.ontrack(found, {**s, "url": found[0]["url"].split("/projects/")[0] if found else ""}), s["busy"])

    def attendance(self, p: Pages, args: dict) -> Reply:
        if not desk_services.connected("attendance"):
            return Reply(303, "", {"Location": "/connect?to=attendance"})
        found, s, busy = desk_services.classes(), self.service_state("attendance"), self.finding.running()
        none = self.finding.code is not None and not any(c["codes"] or c["places"] for c in found if c["state"] == "todo")
        p.slots = theme.unit_slots([*units(), *(c["course"] for c in found)], DATA_DIR / "moodle.db")
        return self._live(p.attendance(found, {**s, "url": desk_services.portal(), "codes": "busy" if busy else "none" if none else "", "missed": desk_services.missed()}), s["busy"] or busy)

    def attend(self, p: Pages, args: dict) -> Reply:
        """核对一次签到，确认以后也在这里看结果。"""
        from . import attendance, attendance_auto, service_actions
        ticket = service_actions.look(desk_services.OWNER, args.get("id", ""))
        if ticket is None or ticket["kind"] != "attendance.submit":
            return Reply(404, p.problem("wrong", "wrong_do"))
        record, state = ticket["review"]["record"], ticket["state"]
        if self.attending.running() and state in ("pending", "executing"):
            state = "running"
        start = attendance_auto._start(record, attendance.TZ)
        page = p.attend(state, record, ticket["review"]["code"], start.timestamp() if start else time.time(), args["id"], ticket["digest"], desk_services.portal(),
                        desk_services.problem("attendance") == "out")
        return self._live(page, state == "running")

    def do_join(self, form: dict) -> Reply:
        name = form.get("to", "")
        to = {"back": f"/connect?to={name}"}
        if name not in desk_services.SERVICES or not desk_services.offered(name):
            return Reply(404, self.pages().problem("wrong", "wrong_do"))
        if name != "mail" and self.login.running():             # 学校的几样都在同一个登录窗口里登录
            return self.back(to, "join_wait")
        if self.joining.running():
            return self.back(to, "" if desk_services.step()[0] == name else "join_busy")
        desk_services.say_step(name, "start")
        self.joining.start(name)
        self.doing.add("connect")
        return self.back(to)

    def do_cancel_join(self, form: dict) -> Reply:
        self.joining.stop()
        return self.back({"back": f'/connect?to={form.get("to", "")}'})

    def do_leave(self, form: dict) -> Reply:
        name = form.get("to", "")
        if name not in desk_services.SERVICES:
            return Reply(404, self.pages().problem("wrong", "wrong_do"))
        if self.joining.running() or self.attending.running():
            return self.back({"back": f"/connect?to={name}"}, "join_busy")
        self.fetching[name].stop()
        desk_services.leave(name)
        self.ready()                                         # 安伴的窗口里那一份登录也拿掉
        self.merge()
        return self.back({"back": "/settings"}, "c_left")

    def do_refresh(self, form: dict) -> Reply:
        name = form.get("to", "")
        if name in desk_services.SERVICES and desk_services.connected(name):
            self.get_new(name)
        return self.back({"back": f"/{name}"})

    def do_codes(self, form: dict) -> Reply:
        if desk_services.connected("attendance"):
            self.finding.start()
        return self.back({"back": "/attendance"})

    def do_attend(self, form: dict) -> Reply:
        """填好了签到码：开一张确认单给用户核对，这时候还什么都没做。"""
        from . import attendance, service_actions
        here = {"back": "/attendance"}
        code = form.get("code", "").strip()
        if not desk_services.connected("attendance"):
            return self.back(here)
        if form.get("went") != "1":
            return self.back(here, "att_went")
        if not re.fullmatch(r"[A-Za-z0-9]{5}", code):
            return self.back(here, "att_code")
        try:
            review = attendance.prepare(form.get("record", ""), code, True)
        except ValueError:
            return self.back(here, "att_changed")
        ticket = service_actions.prepare(desk_services.OWNER, "attendance.submit", review)
        return Reply(303, "", {"Location": f'/attend?id={ticket["action_id"]}'})

    def do_attend_go(self, form: dict) -> Reply:
        """用户核对过，点了“确认签到”。确认单只能用一次，内容对不上或者过了 10 分钟都不会执行。"""
        from . import service_actions
        ticket = service_actions.look(desk_services.OWNER, form.get("id", ""))
        if ticket and ticket["state"] == "pending" and desk_services.connected("attendance"):
            self.attending.start(form["id"], form.get("digest", ""))
            self.doing.add("check-in")
        return self.back({"back": f'/attend?id={form.get("id", "")}'}, default="/attendance")


def main(argv: list[str] | None = None) -> int:
    errors.catch()
    argv = sys.argv[1:] if argv is None else argv
    todo: dict[str, Callable[..., int]] = {"login": sign_in, "sync": sync, "update": update, "connect": desk_services.connect, "refresh": desk_services.refresh,
                                           "codes": desk_services.codes, "check-in": desk_services.check_in}
    return todo[argv[0]](*argv[1:]) if argv and argv[0] in todo else FAILED


if __name__ == "__main__":
    sys.exit(main())
