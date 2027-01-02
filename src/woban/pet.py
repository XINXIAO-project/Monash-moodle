"""桌宠：常驻桌面的小动物，替你盯着截止日期。待办、课件、搜索、Ed、成绩、同步和设置都从它这里打开（见 desk.py）。

    monash pet                启动（关掉终端也留在桌面上）
    monash pet stop           退出
    monash pet install        开机自动出现（见 startup.py）；uninstall 取消

窗口用 Python 自带的 tkinter，不多装东西：透明无边框、置顶、可以拖、右键菜单。
形象和动作都是用代码画的（见 pet_looks.py、pet_moves.py），没有用别人的图。

数据就是 monash todo 那一份，只读。取数据在另一个线程里，网慢时桌宠不会卡住。
"""
from __future__ import annotations

import contextlib
import ctypes
import importlib
import json
import os
import queue
import random
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from datetime import datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any

from . import __version__, desk_services, errors, pet_alerts, pet_art, theme, update_check
from . import units as unit_names
from .browser_login import okta_since
from .desk import BUSY, NO_BROWSER, OFFLINE, Desk, app_windows, close_window, guess_zone, known, local, marks, never_synced, pet_name, read_ed, signed_in_since
from .desk_pages import ED_HOME, NAMES, RESULTS
from .keepalive_service import NO_WINDOW, _platform, system_lang
from .local_state import atomic_write, file_lock, patiently, read_text
from .paths import DATA_DIR, HOME, load_settings
from .pet_looks import DEFAULT, LOOKS, Pose
from .pet_moves import MOVES, PACKS, of
from .units import Unit
from .updater import NOTHING_NEW

STATE_FILE = DATA_DIR / "pet.json"
SAVING = threading.Lock()
DRESSING = threading.Lock()
NAMED = "1.0.6"                  # 从这一版起叫安伴，以前叫窝伴
LOCK_FILE = DATA_DIR / "pet.lock"
STOP_FILE = DATA_DIR / "pet.stop"
SHOW_FILE = DATA_DIR / "pet.show"
REFRESH_MINUTES = 30
SURE_SECONDS = 180               # 催交草稿以前，数据比这旧就先重新查一次，免得刚交完还在催
MARKS_MINUTES = 5                 # 卡片上的分数放多久，之后点开会重新读
RETRY_SECONDS = (20, 40, 80, 160, 300)       # 没查到的话隔多久再查：刚开机、刚醒来时网络常常要过一会儿才通
SIZES = (2, 3, 4, 5)
SIZE_LABELS = {"zh": ("小", "中", "大", "特大"), "en": ("Small", "Medium", "Large", "Extra large")}
EVERY = (50, 110)                 # 没事的时候隔多少秒做一个动作
ALONE = 60                        # 键盘鼠标这么多秒没动，说话的时候电脑前可能没有人
KEEP_IMAGES = 80                  # 放大好的画面最多留几张
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()

TEXT: dict[str, dict[str, str]] = {
    "zh": {"week": "接下来 7 天", "loading": "正在查", "none": "这几天没有要交的", "missing": "可能没交", "today": "今天", "tomorrow": "明天",
           "replies": "新回复 {n}", "files": "新文件 {n}", "news": "新公告 {n}", "hand_in": "去提交", "draft": "草稿没提交", "past": "截止已过", "rest": "还有 {n} 件", "failed": "没查到，过几分钟再试",
           "stale": "这是 {t} 查到的", "login": "Moodle 登录过期了，清单可能不全",
           "sign_in": "登录 Moodle", "signing": "正在打开登录窗口", "signing_do": "登录好以后窗口会自己关掉",
           "signed_in": "登录好了", "signed_in_do": "正在查最新的清单", "sign_in_failed": "没有登录成功",
           "sign_in_again": "可以再试一次", "offline": "连不上 Moodle", "offline_do": "检查一下网络，再试一次",
           "no_browser": "没找到 Chrome、Edge 或 Brave", "no_browser_do": "装一个再登录",
           "sign_in_busy": "已经在登录了", "sign_in_busy_do": "在打开的那个窗口里登录就行",
           "update": "更新", "update_new": "有新版本 {v}", "update_to": "更新到 {v}", "updating": "正在更新", "updating_do": "一两分钟就好，好了我会自己重新打开",
           "updated": "更新好了，现在是 {v}", "updated_do": "Claude 这类软件要重新打开，才会用上新版本",
           "updated_name": "更新好了，窝伴改名叫安伴了", "updated_name_do": "图标上的名字也换了，数据和设置都没动。AI 软件要重新打开，才会用上新版本。",
           "update_failed": "没有更新成功", "update_failed_do": "现在的版本照常能用，可以再试一次",
           "update_offline": "连不上网，没有更新", "update_offline_do": "现在的版本照常能用。检查一下网络，再试一次",
           "update_busy": "正在同步课件", "update_busy_do": "同步完再更新", "update_none": "没有发现新版本", "update_none_do": "现在用的就是最新的",
           "hello": "你好！给我起个名字吧", "hello_do": "再花几分钟把你的课接进来，我就帮你盯着要交的东西。", "start": "开始", "name_it": "起名字", "name_do": "叫什么都行，以后也能在设置里改。",
           "hello_as": "你好，我是{name}", "named": "我叫{name}！", "named_do": "谢谢你给我起的名字。",
           "syncing": "正在同步课件", "syncing_do": "好了我告诉你", "synced": "同步好了", "synced_do": "新文件 {n} 个",
           "sync_failed": "同步没有全部成功", "sync_failed_do": "点“同步课件”看是哪几项",
           "todo": "待办", "library": "课件", "search": "搜索", "ed": "Ed", "grades": "成绩", "settings": "设置",
           "ontrack": "OnTrack", "attendance": "考勤", "mail": "邮箱", "check_in": "去签到", "mails": "新邮件 {n}",
           "details": "查看详情", "marks_wait": "正在从 Moodle 读成绩", "marks_none": "还没有公布分数", "marks_final": "学期最终成绩，去学生门户看", "marks_more": "还有 {n} 项",
           "marks_failed": "连不上 Moodle，检查一下网络。", "marks_units": "还没有选课", "again": "再试一次", "marks_out": "先登录 Moodle", "choose": "选课",
           "refresh": "现在查一次", "sync": "同步课件", "mute": "今天别打扰", "top": "总在最前面",
           "looks": "形象和动作", "rename": "给它改名", "size": "大小", "login_start": "开机时出现",
           "back": "回到桌面", "quit": "退出"},
    "en": {"week": "Next 7 days", "loading": "Checking", "none": "Nothing due on these days", "missing": "May not be in", "today": "Today",
           "tomorrow": "Tomorrow", "replies": "New replies {n}", "files": "New files {n}", "news": "News {n}", "hand_in": "Go and submit", "draft": "Not submitted", "past": "past due", "rest": "{n} more",
           "failed": "Could not check, trying again soon", "stale": "Checked at {t}",
           "login": "Moodle sign-in has expired, so this list may be incomplete",
           "sign_in": "Sign in to Moodle", "signing": "Opening the sign-in window", "signing_do": "It closes by itself when you are done",
           "signed_in": "Signed in", "signed_in_do": "Getting the latest list", "sign_in_failed": "Not signed in",
           "sign_in_again": "You can try again", "offline": "Cannot reach Moodle", "offline_do": "Check your connection and try again",
           "no_browser": "No Chrome, Edge or Brave found", "no_browser_do": "Install one, then sign in",
           "sign_in_busy": "Already signing in", "sign_in_busy_do": "Use the window that is open",
           "update": "Update", "update_new": "Version {v} is out", "update_to": "Update to {v}", "updating": "Updating", "updating_do": "It takes a minute or two. I will open again by myself.",
           "updated": "Updated to {v}", "updated_do": "Reopen Claude or your other AI app to use the new version there",
           "updated_name": "Updated: Woban is now Anban", "updated_name_do": "Your icons have the new name too. Your data and settings are as they were. Reopen Claude or your other AI app to use the new version there.",
           "update_failed": "The update did not work", "update_failed_do": "This version still works. You can try again.",
           "update_offline": "No connection, so nothing changed", "update_offline_do": "This version still works. Check your connection and try again.",
           "update_busy": "Your files are syncing", "update_busy_do": "Update when that is done", "update_none": "No new version found", "update_none_do": "You already have the latest one",
           "hello": "Hi! Please give me a name", "hello_do": "Then take a few minutes to bring in your units, and I will keep an eye on what is due.", "start": "Start", "name_it": "Name me", "name_do": "Anything you like. You can change it in Settings later.",
           "hello_as": "Hi, I am {name}", "named": "I am {name}!", "named_do": "Thank you for my name.",
           "syncing": "Syncing your files", "syncing_do": "I will tell you when it is done", "synced": "Sync finished", "synced_do": "{n} new files",
           "sync_failed": "Some things did not sync", "sync_failed_do": "Choose “Sync files” to see which",
           "todo": "To do", "library": "Files", "search": "Search", "ed": "Ed", "grades": "Grades", "settings": "Settings",
           "ontrack": "OnTrack", "attendance": "Attendance", "mail": "Mail", "check_in": "Check in", "mails": "New mail {n}",
           "details": "View details", "marks_wait": "Reading your marks from Moodle", "marks_none": "No marks released yet", "marks_final": "Final results are in the Student Portal", "marks_more": "{n} more",
           "marks_failed": "Cannot reach Moodle. Check your connection.", "marks_units": "No units chosen yet", "again": "Try again", "marks_out": "Sign in to Moodle first", "choose": "Choose units",
           "refresh": "Check now", "sync": "Sync files", "mute": "Do not disturb today", "top": "Stay on top",
           "looks": "Looks and moves", "rename": "Rename", "size": "Size", "login_start": "Start with the computer",
           "back": "Back to the desktop", "quit": "Quit"},
}
# 藏到了哪里 -> 菜单里怎么写、第一次藏起来时怎么说（见 tray.py）
AWAY = {
    "zh": {"tray": ("最小化到隐藏栏", "我在右下角的隐藏栏里", "点图标我就回来，右键可以退出。要交东西时我在这里提醒你。"),
           "menubar": ("最小化到菜单栏", "我在屏幕顶上的菜单栏里", "点图标可以让我回来，也可以退出。要交东西时我会发通知。"),
           "panel": ("最小化到面板", "我在面板的图标里", "点图标可以让我回来，也可以退出。要交东西时我会发通知。"),
           "apps": ("先藏起来", "我先藏起来了", "从应用列表里点安伴，我就回来。要交东西时我会发通知。")},
    "en": {"tray": ("Minimise to the hidden icons", "I am in the hidden icons", "Click my icon to bring me back, or right-click to quit. I will tell you here when work is due."),
           "menubar": ("Minimise to the menu bar", "I am in the menu bar", "Click my icon at the top of the screen to bring me back or quit. I will send a notification when work is due."),
           "panel": ("Minimise to the panel", "I am in the panel", "Click my icon to bring me back or quit. I will send a notification when work is due."),
           "apps": ("Hide", "I am hidden now", "Open Anban from your list of apps to bring me back. I will send a notification when work is due.")},
}
PAGES = (("todo", "/todo"), ("library", "/"), ("search", "/search"), ("ed", ED_HOME), ("grades", "grades"), ("settings", "/settings"))


def _winreg() -> Any:
    return importlib.import_module("winreg")      # 只有 Windows 有


def _windll() -> Any:
    return getattr(ctypes, "windll")


# ---------------------------------------------------------------- 记住的东西

def load_state() -> dict:
    base: dict[str, Any] = {"x": None, "y": None, "size": 3, "top": True, "mute_until": 0, "seen": {}, "read": {},
                            "lang": "", "auto_sync": True, "units_ok": False, "welcomed": False, "name": "", "away": False, "version": "",
                            "look": DEFAULT, "still": []}       # still：关掉了哪几组动作
    try:
        saved = json.loads(read_text(STATE_FILE))
        base.update({k: v for k, v in saved.items() if k in base})
    except (FileNotFoundError, ValueError, AttributeError):
        pass
    except OSError:                               # 有，可是读不出来：这次先照新的来，但不存，不然它的名字和样子就真没了
        errors.note(*sys.exc_info())
        base["unread"] = True
    if base["size"] not in SIZES:
        base["size"] = 3
    base["name"] = pet_name(str(base["name"] or ""))
    if str(base["look"]) not in LOOKS:
        base["look"] = DEFAULT
    base["still"] = [pack for pack in PACKS if pack in base["still"]] if isinstance(base["still"], list) else []
    if not isinstance(base["seen"], dict):
        base["seen"] = {}
    base["read"] = {k: at for k, at in base["read"].items() if isinstance(at, (int, float))} if isinstance(base["read"], dict) else {}
    return base


def save_state(state: dict) -> None:
    """窗口那边（网页上看过了什么）和桌宠会同时来存，一个一个来，不然旧的可能盖掉新的。"""
    if state.get("unread"):
        return
    with SAVING:
        try:
            atomic_write(STATE_FILE, json.dumps(state, ensure_ascii=False))
        except OSError:
            pass


def running() -> bool:
    if not LOCK_FILE.exists():
        return False
    try:
        with file_lock(LOCK_FILE, timeout=0):
            return False
    except TimeoutError:
        return True


# ---------------------------------------------------------------- 启动、停止（开机启动见 startup.py）

def command() -> list[str]:
    return [sys.executable, "-m", "woban.pet"]


def problem() -> str | None:
    if load_settings().get("materials_only"):
        return "只导课程资料模式不读待办，桌宠没有东西可提醒"
    try:
        import tkinter  # noqa: F401
    except ImportError:
        return "这个 Python 没带窗口组件 tkinter。Linux 上装 python3-tk，Homebrew 装 python-tk，或者用 uv 安装本工具"
    if _platform() == "other" and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return "没有图形桌面，桌宠出不来"
    return None


def start() -> bool:
    """在后台打开。已经在桌面上就返回 False。"""
    if running():
        return False
    _clear(STOP_FILE)
    HOME.mkdir(parents=True, exist_ok=True)
    state = load_state()
    if state["away"]:                             # 特地打开的，就该看得见；开机自启的才照上次那样藏着
        save_state(state | {"away": False})
    launch()
    return True


def launch(*extra: str) -> None:
    # 不能用 DETACHED_PROCESS：没有控制台时，uv 的启动器会给桌宠另开一个黑窗口，用户一关桌宠就退出
    flags: dict[str, Any] = {"creationflags": NO_WINDOW | 0x00000200} if os.name == "nt" else {"start_new_session": True}
    python, *rest = command()
    subprocess.Popen([python, "-X", "utf8", *rest, *extra], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     cwd=str(HOME), **flags)


def show(path: str = "/todo") -> None:
    """请桌面上的那只打开窗口（又点了一次桌面图标，或者刚更新完）。"""
    try:
        atomic_write(SHOW_FILE, path)
    except OSError:
        pass


def _waiting(note: Path) -> bool:
    """有没有这张字条。正被删掉的文件，Windows 连在不在都不让问：当作没有，下一轮再问。"""
    try:
        return note.exists()
    except OSError:
        return False


def _clear(note: Path) -> None:
    """收掉留给它的一张字条。实在收不掉也不耽误别的。"""
    with contextlib.suppress(OSError):
        patiently(lambda: note.unlink(missing_ok=True))


def stop(wait: float = 5) -> bool:
    """请它自己退出，把图标也收好。返回之前是不是开着。"""
    if not running():
        return False
    STOP_FILE.write_text("", encoding="utf-8")
    end = time.monotonic() + wait
    while running() and time.monotonic() < end:
        time.sleep(0.1)
    return True


# ---------------------------------------------------------------- 窗口

def fetch() -> dict:
    from . import mcp_server
    read_ed()                     # 先问 Ed 哪些读过了，下面算未读时才是准的
    data = mcp_server.study_todo()
    if pet_alerts.signed_out(data) and _renew():
        data = mcp_server.study_todo()
    if not data.get("due_known", True):           # 查到一半断了网。照用的话会说成“没有要交的”，当作没查到，过一会儿再查
        raise ConnectionError("due dates")
    return desk_services.add(data)


def _renew() -> bool:
    """登录过期时先在后台自动登录一次，不弹窗口。已经知道要本人登录就不再试，等用户点“登录 Moodle”。"""
    from . import jobs, session_recovery
    if not load_settings().get("auto_relogin", True) or jobs.read_status().get("session", {}).get("state") == "needs_login":
        return False
    return session_recovery.recover_now(lambda *_: None) == "valid"


# 子进程的退出码 -> 说什么
SIGN_IN_WORDS = {0: "signed_in", OFFLINE: "offline", BUSY: "sign_in_busy", NO_BROWSER: "no_browser"}
UPDATE_WORDS = {OFFLINE: "update_offline", BUSY: "update_busy", NOTHING_NEW: "update_none"}


def when(ts: float, now: float, lang: str) -> str:
    at, today = datetime.fromtimestamp(ts), datetime.fromtimestamp(now).date()
    gap = (at.date() - today).days
    day = TEXT[lang]["today"] if gap == 0 else TEXT[lang]["tomorrow"] if gap == 1 else f"{at.month}/{at.day}" if lang == "zh" else f"{at.day} {MONTHS[at.month - 1]}"
    return f"{day} {at:%H:%M}"


def is_dark() -> bool:
    try:
        if _platform() == "windows":
            winreg = _winreg()
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
                return winreg.QueryValueEx(key, "AppsUseLightTheme")[0] == 0
        if _platform() == "mac":
            return subprocess.run(["defaults", "read", "-g", "AppleInterfaceStyle"], capture_output=True, timeout=5).returncode == 0
        if _platform() == "other":
            asked = subprocess.run(["gsettings", "get", "org.gnome.desktop.interface", "color-scheme"], capture_output=True, timeout=5)
            return b"dark" in asked.stdout
    except (OSError, subprocess.SubprocessError):
        pass
    return False


def presenting() -> bool:
    """正在全屏放映、玩全屏游戏：先躲起来，别把待办亮给别人看。"""
    if _platform() != "windows":
        return False
    state = ctypes.c_int()
    ok = _windll().shell32.SHQueryUserNotificationState(ctypes.byref(state)) == 0
    return ok and state.value in (2, 3, 4)


def idle() -> float:
    """键盘鼠标多少秒没动了。问不到的系统上当作一直有人。"""
    try:
        if _platform() == "windows":
            last = (ctypes.c_uint * 2)(8)                    # LASTINPUTINFO：自己多大、上次动是开机后第几毫秒
            if _windll().user32.GetLastInputInfo(last):
                return max(0, ctypes.c_int(_windll().kernel32.GetTickCount() - last[1]).value) / 1000
        if _platform() == "mac":
            ask = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics").CGEventSourceSecondsSinceLastEventType
            ask.restype, ask.argtypes = ctypes.c_double, (ctypes.c_int, ctypes.c_uint)
            return max(0.0, ask(0, 0xFFFFFFFF))              # 不管是哪个程序收到的、哪一种动作
    except (OSError, AttributeError):
        pass
    return 0.0


def screen_at(x: int, y: int) -> tuple[int, int, int, int] | None:
    """这一点在哪个显示器上，左上右下；哪个都照不到它，就给最近的那个。只有 Windows 上问得到。"""
    if _platform() != "windows":
        return None
    from ctypes import wintypes
    user, about = _windll().user32, (ctypes.c_long * 10)(40)      # MONITORINFO：自己多大、整个显示器、去掉任务栏以后、是不是主屏
    user.MonitorFromPoint.restype, user.MonitorFromPoint.argtypes = wintypes.HMONITOR, (wintypes.POINT, wintypes.DWORD)
    user.GetMonitorInfoW.argtypes = (wintypes.HMONITOR, ctypes.c_void_p)
    if not user.GetMonitorInfoW(user.MonitorFromPoint(wintypes.POINT(x, y), 2), about):
        return None
    return about[1], about[2], about[3], about[4]


def open_window(tk):
    """Tcl 读启动脚本偶尔会失败（文件正被杀毒软件占着），隔一会儿再试就好。"""
    for wait in (0.3, 1, None):
        try:
            return tk.Tk()
        except tk.TclError:
            if wait is None:
                raise
            time.sleep(wait)


class Pet:
    KEY = "#010203"                 # Windows 上当作透明的颜色，画面里不会用到

    def __init__(self, fetcher=fetch, lang: str | None = None, dark: bool | None = None):
        import tkinter as tk
        from . import startup
        self.tk, self.fetcher, self.startup = tk, fetcher, startup
        self.state = load_state()
        self.inbox: queue.Queue = queue.Queue()
        self.desk = Desk(self.state, lambda: save_state(self.state), lang=lang or system_lang(), fetch=fetcher, on_data=self.inbox.put,
                         autostart=(startup.is_on, startup.turn))
        self.speak()
        self.new = never_synced()                   # 第一次用：先带着走一遍引导，不提醒别的
        self.data: dict | None = None
        self.checked: float | None = None
        self.failed = self.busy = self.hidden = self.again = False
        self.tries = 0                              # 连着几次没查到
        self.step = 0
        self.happy_until = self.walk_until = 0.0
        self.look = self.state["look"]
        self.move: str | None = None                # 正在做哪个动作，做到第几格
        self.beat = 0
        self.last = ""                              # 上次做的是哪个，不连着做两遍
        self.next_move = time.time() + 30
        self.direction = 1
        self.drag: tuple[int, int, int, int] | None = None
        self.dragged = False
        self.card = self.bubble = None
        self.telling: list[str] = []                # 气泡里这条提醒，和并进“还有 N 条”的，在 seen 里的 key
        self.told_at = 0.0
        self.missed: set[str] = set()               # 说的时候电脑前没有人的，等人回来再说
        self.hold = 0.0                             # 提醒没能冒出来：到这个时候再试
        self.signing = self.syncing = self.sync_quiet = self.updating = False
        self.news = update_check.info()             # 有没有新版本，几秒看一次缓存；真去查是在 refresh 里
        self.reopen: list[str] | None = None        # 更新好了：退出以后带着这些参数重新打开
        self.view = "week"                          # 卡片上是接下来 7 天还是分数
        self.drawn: dict | None = None              # 卡片上的数字是照哪一份“看过了”算的
        self.marks: list[dict] | Exception | None = None      # 分数只放在内存里，几分钟后重新读
        self.marks_at = 0.0
        self.marks_box: queue.Queue = queue.Queue()
        self.tray: Any = None                       # 隐藏栏、菜单栏或面板里的图标（见 tray.py）
        self.clicks: queue.Queue = queue.Queue()
        self.note_page = "/todo"                    # 点了最近那条系统通知，打开哪一页
        self.jobs: dict[str, str] = {}
        self.images: dict = {}
        self._menu: Any = None
        self.vars: list = []
        self.size_var: Any = None

        if _platform() == "windows":
            try:
                _windll().shcore.SetProcessDpiAwareness(1)      # 不设的话高分屏上会被系统拉糊
            except (OSError, AttributeError):
                pass
        root = self.root = open_window(tk)
        self.name = self.state["name"]              # 用户起的；没起就空着，不替它取
        root.title(self.name or NAMES[self.desk.lang])
        root.withdraw()
        self.dpi = 1.0 if _platform() == "mac" else max(1.0, root.winfo_fpixels("1i") / 96)       # 苹果自己会放大
        dark = is_dark() if dark is None else dark
        self.paper, self.wash, self.ink, self.soft, self.rule, self.late, self.link = (
            ("#14161e", "#1f222d", "#eceef6", "#a4abbf", "#343947", "#ff8d7e", "#9db0ff") if dark else
            ("#ffffff", "#f1f3f8", "#11142a", "#575e74", "#d8dde8", "#bf2318", "#2447d6"))

        root.overrideredirect(True)
        root.attributes("-topmost", self.state["top"])
        self.back = self.paper
        if _platform() == "windows":
            self.back = self.KEY
            root.attributes("-transparentcolor", self.KEY)
        elif _platform() == "mac":
            root.attributes("-transparent", True)
        self.outline: Any = None                    # Linux 和苹果上没有透明色，改成把窗口裁成它的形状
        if _platform() == "other":
            try:
                from .x11_shape import Shape
                root.update_idletasks()
                self.outline = Shape(root.winfo_id())
            except (OSError, AttributeError, ValueError):
                pass
        root.configure(bg=self.back)

        class PetLabel(tk.Label):
            image: tk.PhotoImage | None = None  # 让当前画面随控件保留，直到主线程释放

        self.label = PetLabel(root, bg=self.back, bd=0, highlightthickness=0, cursor="hand2")
        self.label.pack()
        self.label.bind("<ButtonPress-1>", self.press)
        self.label.bind("<B1-Motion>", self.pull)
        self.label.bind("<ButtonRelease-1>", self.release)
        self.label.bind("<Button-3>", self.menu)
        self.label.bind("<Button-2>", self.menu)                       # macOS 的右键
        self.label.bind("<Control-Button-1>", self.menu)
        self.label.bind("<Destroy>", self._release_tk_resources)
        root.report_callback_exception = self.trouble               # 一次出错不该让它消失
        self.resize()
        self.room = self.area()
        self.place()
        self.show(root, self.state["top"])
        if self.outline:
            self.draw()                             # 出现以后外面才有那一层，马上裁好
        if _platform() == "mac":
            try:
                from .mac_shape import Shape as MacShape
                self.outline = MacShape(root)
                self.draw()
            except Exception:  # noqa: BLE001  裁不了就是方的，照样能用
                self.outline = None

    def speak(self):
        """用哪种语言。设置里改了，下一次说话就换过来。"""
        self.lang = self.desk.lang
        self.t = TEXT[self.lang]
        family = {"windows": "Microsoft YaHei UI" if self.lang == "zh" else "Segoe UI", "mac": "PingFang SC"}.get(_platform(), "sans-serif")
        self.fonts: dict[str, Any] = {"body": (family, 10), "bold": (family, 10, "bold"), "small": (family, 9), "title": (family, 13, "bold")}

    # ---- 尺寸和位置

    def resize(self):
        """w、h 是它站着时占的地方，x、y 是那一块的左上角。窗口四周还多出一圈透明的，留给动作（见 place）。"""
        self.scale = max(1, round(self.state["size"] * self.dpi))
        self.w, self.h = pet_art.BODY_W * self.scale, pet_art.BODY_H * self.scale
        self.images.clear()
        self.draw()

    def area(self) -> tuple[int, int, int, int]:
        """能放的范围，左上右下。Windows 上包括所有显示器，不含主屏的任务栏。"""
        if _platform() == "windows":
            m = _windll().user32.GetSystemMetrics
            left, top = m(76), m(77)
            return left, top, left + m(78), top + m(79)
        return 0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight()

    def floor(self) -> tuple[int, int]:
        """第一次出现的地方：主屏右下角，站在任务栏上面。"""
        if _platform() == "windows":
            from ctypes import wintypes
            r = wintypes.RECT()
            if _windll().user32.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0):
                return r.right - self.w - 24, r.bottom - self.h
        return self.root.winfo_screenwidth() - self.w - 24, self.root.winfo_screenheight() - self.h - 80

    def place(self, x: int | None = None, y: int | None = None):
        if x is None or y is None:
            x, y = self.state["x"], self.state["y"]
        if not (isinstance(x, int) and isinstance(y, int)):
            x, y = self.floor()
        self.x, self.y = self.within(self.area(), x, y)               # 拔掉显示器以后也要找得到它
        cx, cy = self.x + self.w // 2, self.y + self.h // 2
        screen = screen_at(cx, cy)                                   # 几个显示器不一样高，围着它们的长方形里就有照不到的角落
        if screen and not (screen[0] <= cx < screen[2] and screen[1] <= cy < screen[3]):
            self.x, self.y = self.within(screen, self.x, self.y)
        n = self.scale                                               # 在主屏左边、上边时坐标是负的，要写成 +-9；写成 -9 会从右边数
        self.root.geometry(f"{pet_art.W * n}x{pet_art.H * n}+{self.x - pet_art.LEFT * n}+{self.y - pet_art.TOP * n}")
        for window in (self.card, self.bubble):
            if window is not None:
                self.beside(window)

    def within(self, room: tuple[int, int, int, int], x: int, y: int) -> tuple[int, int]:
        left, top, right, bottom = room
        return max(left, min(x, right - self.w)), max(top, min(y, bottom - self.h))

    def beside(self, window):
        """卡片和气泡放在桌宠上方，放不下就放下面，不伸到别的显示器上去。"""
        window.update_idletasks()
        w, h, gap = window.winfo_reqwidth(), window.winfo_reqheight(), 6
        left, top, right, bottom = screen_at(self.x + self.w // 2, self.y + self.h // 2) or self.area()
        x = max(left + 8, min(self.x + self.w - w, right - w - 8))
        y = self.y - h - gap if self.y - h - gap >= top else min(self.y + self.h + gap, bottom - h)
        window.geometry(f"+{int(x)}+{int(y)}")

    # ---- 画

    def mood(self) -> str:
        if time.time() < self.happy_until:
            return "happy"
        if self.new:
            return "calm"
        return pet_alerts.mood(self.data, time.time())

    def pose(self) -> Pose:
        if self.move:
            return MOVES[self.move].pose(self.beat, LOOKS[self.look])
        return pet_art.stand(self.mood(), self.step, self.step % 9 == 8, time.time() < self.walk_until, LOOKS[self.look].sweat)

    def picture(self, pose: Pose, flip: bool):
        key = (self.look, pose, flip)
        if key not in self.images:
            small = self.tk.PhotoImage(master=self.root, width=pet_art.W, height=pet_art.H)
            for y, row in enumerate(pet_art.draw(self.look, pose, flip)):
                for x, colour in enumerate(row):
                    if colour:
                        small.put(colour, (x, y))
            if len(self.images) >= KEEP_IMAGES:                       # 动作的画面多，做过的不一直占着内存
                self.images.pop(next(iter(self.images)))
            self.images[key] = small.zoom(self.scale, self.scale)
        return self.images[key]

    def draw(self):
        pose, flip = self.pose(), self.direction < 0 and not self.move       # 动作里有字，不能反过来
        shown = self.picture(pose, flip)
        self.label.configure(image=shown)
        self.label.image = shown                     # 正在显示的那张不能被清掉
        if self.outline:
            from .x11_shape import rows_of
            self.outline.cut(rows_of(pet_art.draw(self.look, pose, flip), self.scale))

    def _release_tk_resources(self, event):
        # 图片和菜单变量的析构都会调用 Tcl。趁主线程还在关窗口时释放，别留给后台线程的垃圾回收。
        self.label.image = None
        self.images.clear()
        self.vars.clear()
        self.size_var = self._menu = None

    # ---- 动作

    def pick(self) -> str:
        """下一个做什么：先挑一组，再从里面挑一个，这样每一组轮到的机会一样多。都关掉了就是空的。
        24 小时内有东西要交的时候不玩，只陪着学习。"""
        busy = self.mood() == "urgent"
        packs = [of(pack) for pack in PACKS if pack not in self.state["still"] and (pack == "study" or not busy)]
        fresh = [left for pack in packs if (left := [what for what in pack if what != self.last])]
        return random.choice(random.choice(fresh or packs)) if packs else ""

    def act(self, what: str):
        """做一个动作。走动要挪窗口，由 tick 一步一步来。"""
        self.rest()
        self.last, self.next_move = what, time.time() + random.uniform(*EVERY)
        if self.hidden or what not in MOVES:
            return
        if what == "walk":
            self.direction, self.walk_until = -self.direction, time.time() + 4
        else:
            self.move = what
            self.play()

    def play(self, beat: int = 0):
        """画出动作的第几格，过一会儿换下一格。"""
        if self.move is None:
            return
        if beat >= MOVES[self.move].length:
            return self.rest()
        self.beat = beat
        self.draw()
        self.later("move", MOVES[self.move].ms, partial(self.play, beat + 1))

    def rest(self):
        """动作做完了，或者被打断了：回到平时的样子。"""
        if self.move or self.walk_until:
            self.move, self.beat, self.walk_until = None, 0, 0.0
            self.draw()

    def change(self):
        """换了形象：马上换过来，招招手。"""
        self.look = self.state["look"]
        self.images.clear()
        if self.tray:
            from .tray import dress
            dress(self.tray, DATA_DIR, self.look)
        self.dress_icons()
        self.act("wave")

    def dress_icons(self):
        """桌面、开始菜单这些地方的图标也换成现在的形象。另开一个线程：桌面存在网盘里的话，可能要等它下载。"""
        def work():
            from . import shortcut
            with DRESSING:                        # 连着换了几个，一个一个来，最后留下的是现在这个
                shortcut.wear(self.look)
        threading.Thread(target=work, daemon=True).start()

    def tick(self):
        """半秒一轮。哪一步出了意外都记下来，别的几步照做，下一轮照样来：停在这里的话，它就再也不动了，不提醒，请它退出也不听。"""
        if _waiting(STOP_FILE):
            return self.quit()
        self.step += 1
        for part in (self.asked, self.catch_up, self.receive, self.check_tasks, self.look_around, self.wander, self.draw):
            self.safely(part)
            if self.reopen is not None:
                return self.quit()
        self.later("tick", 180 if time.time() < self.walk_until else 550, self.tick)

    def safely(self, part: Callable[[], object]):
        try:
            part()
        except Exception:  # noqa: BLE001
            self.trouble(*sys.exc_info())

    def trouble(self, *what):
        """出了意外：记下来。没搭完的卡片和气泡收掉，它们看不见，却会让后面的提醒一直等。"""
        errors.note(*what)
        for name in ("card", "bubble"):
            window = getattr(self, name)
            try:
                if window is not None and (not window.winfo_exists() or window.state() == "withdrawn"):
                    self.close(name)
            except Exception:  # noqa: BLE001  连它怎么样了都问不出来：当作没有了
                setattr(self, name, None)

    def asked(self):
        """又点了一次桌面图标，或者刚更新完：那边留了一张字条，写着打开哪一页。

        先拿到一边再看：看的时候又来一张的话，那张留到下一轮。
        """
        try:
            taken = SHOW_FILE.with_suffix(".taken")
            if not taken.exists():
                os.replace(SHOW_FILE, taken)
            path = local(taken.read_text(encoding="utf-8", errors="replace"))
            taken.unlink()
        except OSError:                                      # 没有字条。或者正被别的程序占着，下一轮再来：收不掉就不能照做，不然半秒开一次
            return
        if path == "/todo":                                  # 更新完重开时，藏着的还藏着
            self.come_back()
        if self.state["welcomed"] or not self.new:           # 第一次出现时引导会自己打开
            self.go(path)

    def catch_up(self):
        """在窗口里换了语言、名字、形象，这里跟着换。"""
        if self.desk.lang != self.lang:
            self.speak()
        if self.state["name"] != self.name:
            self.renamed()
        if self.state["look"] != self.look:
            self.change()

    def look_around(self):
        """有没有新版本，屏幕变了没有，该不该躲起来。"""
        if self.step % 10 == 0:
            self.news = update_check.info()
        if self.step % 4 == 0:
            if self.room != (room := self.area()) and not self.drag:   # 接上、拔掉了显示器，或者刚开机时屏幕还没都亮：回到用户放的地方
                self.room = room
                self.place()
            self.hide(self.away() or presenting())
            if self.tray:
                self.tray.update(self.name or NAMES[self.lang], self.tray_items())

    def wander(self):
        """没事的时候自己动一动。"""
        now = time.time()
        if self.desk.wish:                                            # 在网页上点了一个动作：藏着的也出来做给人看
            wish, self.desk.wish = self.desk.wish, ""
            self.come_back()
            self.close("card")                                        # 提醒不收：每件事只说一次，收了就没人再说了
            if not self.hidden:
                self.act(wish)
        elif now >= self.next_move and not (self.move or self.card or self.bubble or self.drag or self.hidden) and self.playful(now):
            self.act(self.pick())
        if now < self.walk_until:
            there = self.x + self.direction * self.scale * 2
            self.place(there, self.y)
            if self.x != there:                                       # 走到边上了
                self.rest()

    def playful(self, now: float) -> bool:
        """现在适不适合自己动一动。夜里睡着的时候、说了别打扰的时候都安静待着。"""
        return self.mood() != "sleep" and now >= self.state["mute_until"]

    def show(self, window, top: bool = True):
        """让窗口出现。苹果的 Tk 记不住没出现过的窗口要在最前面，还会把阴影加回来，所以每次都再说一遍。"""
        window.deiconify()
        if _platform() == "mac":
            window.update_idletasks()
            window.attributes("-topmost", top)
            if window is self.root and self.outline:
                self.outline.plain()

    def hide(self, yes: bool):
        if yes == self.hidden:
            return
        self.hidden = yes
        if yes:
            self.rest()
            self.close("card")
            self.take_back()
            self.close("bubble")
            self.root.withdraw()
        else:
            self.show(self.root, self.state["top"])

    # ---- 隐藏栏、菜单栏、面板里的图标

    def open_tray(self):
        from .shortcut import installed
        try:
            from .tray import open_tray
            self.tray = open_tray(DATA_DIR, self.name or NAMES[self.lang], self.tray_items(), self.clicks.put, installed, self.look)
        except Exception:  # noqa: BLE001  没有图标，桌宠也照样能用
            self.tray = None
        self.hide(self.away())
        self.hear()

    def tray_items(self) -> list[tuple[str, str]]:
        t = self.t
        new = [("update", t["update_to"].format(v=self.news["version"])), ("", "")] if self.news and self.can_update() else []
        return [*new, ("away", t["back"] if self.state["away"] else self.away_words()[0]), ("quit", t["quit"])]

    def away_words(self) -> tuple[str, str, str]:
        return AWAY[self.lang][self.tray.place if self.tray else "tray"]

    def hear(self):
        """用户在图标上点了什么。"""
        self.later("tray", 150, self.hear)
        try:
            word = self.clicks.get_nowait()
        except queue.Empty:
            return
        actions: dict[str, Callable[[], object]] = {
            "open": self.from_tray, "note": partial(self.go, self.note_page), "update": self.update,
            "away": self.come_back if self.state["away"] else self.minimise, "quit": self.quit,
        }
        actions[word]()

    def away(self) -> bool:
        """最小化着。图标不在的时候不算，不然就再也找不到它了。"""
        return bool(self.state["away"] and self.tray and self.tray.shown)

    def note(self, title: str, text: str, page: str = "todo"):
        """最小化着，用系统通知来说。点了打开 page 那一页。"""
        self.note_page = f"/{page}"
        self.tray.note(title, text, self.t[page])

    def minimise(self):
        self.heard()
        self.state["away"] = True
        self.hide(self.away())
        if self.away() and "tray" not in self.state["seen"]:          # 第一次告诉用户去了哪里
            self.state["seen"]["tray"] = time.time()
            self.note(*self.away_words()[1:])
        save_state(self.state)

    def come_back(self):
        if self.state["away"]:
            self.state["away"] = False
            save_state(self.state)
        self.hide(presenting())

    def from_tray(self):
        """点图标和点桌宠一样，看待办；藏着的先出来。"""
        shown = bool(self.card)
        self.come_back()
        if self.hidden:
            return
        if self.new:
            self.hello()
        elif shown:
            self.close("card")
        else:
            self.open_card()

    def open_card(self):
        """点桌宠看待办。刚在网页上读过的、交掉的，几秒后这里跟着变。"""
        self.desk.look_again()
        self.desk.look_at_mail()
        self.show_card()

    def later(self, name: str, ms: int, fn):
        if name in self.jobs:
            self.root.after_cancel(self.jobs[name])
        self.jobs[name] = self.root.after(ms, fn)

    # ---- 数据

    def refresh(self):
        self.later("refresh", REFRESH_MINUTES * 60_000, self.refresh)
        if self.busy:
            self.again = True                 # 正在查的那次可能还是登录前的，查完再来一次
            return
        self.busy, self.again = True, False
        update_check.refresh_in_background()

        def work():
            try:
                self.inbox.put(self.fetcher())
            except Exception as e:  # noqa: BLE001  没网、登录过期之外的意外也不能让桌宠消失
                self.inbox.put(e)
        threading.Thread(target=work, daemon=True).start()

    def receive(self):
        try:
            got = self.inbox.get_nowait()
        except queue.Empty:
            got = None
        else:
            self.busy = False
            self.desk.update(got)
            self.failed = self.desk.failed
            if self.failed:
                self.later("refresh", RETRY_SECONDS[min(self.tries, len(RETRY_SECONDS) - 1)] * 1000, self.refresh)
                self.tries += 1
            else:
                self.tries = 0
                self.data, self.checked = self.desk.data, self.desk.checked
                if self.desk.auto_sync():
                    self.sync_quiet = True
                self.desk.auto_refresh()
            if self.again:
                self.refresh()
            if self.card and self.view == "week":
                self.show_card()
        self.receive_marks()
        # 数据半小时才换一次，但“还剩 3 小时”要到点就说，所以每次都看一眼
        now = time.time()
        if self.new or self.data is None or self.card or self.bubble or self.drag or now < self.hold or self.hidden and (not self.away() or presenting()):
            return
        if self.missed and idle() < ALONE:         # 人回来了，刚才没人看见的再说一遍
            self.missed.clear()
        news, muted = None if self.updating else self.news, now < self.state["mute_until"]
        found = [a for a in pet_alerts.alerts({**self.data, "update": news}, now, self.lang) if a["key"] not in self.missed]
        said = dict(self.state["seen"])
        item, more = pet_alerts.pick(found, dict(said), now, muted)
        if item and item.get("action") == "submit" and not self.failed and now - (self.checked or 0) > SURE_SECONDS:
            if not self.busy:
                self.refresh()
            return
        item, more = pet_alerts.pick(found, self.state["seen"], now, muted)
        if self.state["seen"] != said:             # 登录好了会划掉“请登录”，那时没有话要说，也得存。不然重开以后再过期就不提醒了
            save_state(self.state)
        if item:
            fresh = [key for key in self.state["seen"] if key not in said]
            try:
                self.remind(item, more)
            except Exception:                      # 没冒出来就不算说过。隔一分钟再试，不然会半秒试一次
                self.telling, self.hold = fresh, now + 60
                self.take_back()
                raise
            if not self.away():
                self.telling, self.told_at = fresh, now

    def remind(self, item: dict, more: int):
        """说一条提醒：看得见它时用气泡，收在图标里时用系统通知。"""
        if item["key"].startswith("update:"):
            update_check.should_notify()                 # 记下说过了，后台续期任务不用再弹一次
        if not self.away():
            return self.say(item, more)
        unit = self.units()(item["course"]).label if item["course"] else ""
        head, body = (item["note"], f'{unit} {item["title"]}') if unit else (item["title"], item["note"])
        self.note(head, "\n".join((body, pet_alerts.WORDS[self.lang]["more"].format(n=more)) if more else (body,)),
                  "settings" if item["key"].startswith("update:") else "attendance" if item.get("action") == "attendance" else "todo")

    def heard(self):
        """用户正在点它，冒着的那条就是看见了。"""
        self.telling = []

    def take_back(self):
        """提醒刚冒出来就被别的话盖掉、被全屏的程序挡住：当作还没说过，过后再说一遍。"""
        if self.telling:
            for key in self.telling:
                self.state["seen"].pop(key, None)
            self.telling = []
            save_state(self.state)

    def fade(self):
        """气泡的时间到了。从说之前到现在一直没人碰过电脑的，多半没人看见，等人回来再说一遍。"""
        if self.telling and idle() > time.time() - self.told_at + ALONE:
            self.missed.update(self.telling)
            self.take_back()
        self.close("bubble")

    # ---- 登录和同步：在子进程里做，网页上点的也归这里报结果

    def sign_in(self):
        self.heard()
        self.tell("signing" if self.desk.login.start() else "sign_in_busy")

    def sync(self):
        if self.new:
            return self.desk.open("/setup")
        self.heard()
        if self.desk.syncing.start():
            self.tell("syncing")
        else:
            self.desk.open("/sync")

    def can_update(self) -> bool:
        return bool(self.news and self.news["one_click"] and not self.updating)

    def update(self):
        """点了“更新”：在子进程里装，装好了自己重新打开。"""
        from . import jobs
        self.heard()
        if self.desk.syncing.running() or jobs.syncing():
            return self.tell("update_busy")
        self.desk.updating.start()
        self.updating = True
        self.tell("updating")

    def restart(self):
        """换成新版本：退出以后由 main 重新打开。窗口连着的是这个进程，开着的话也要跟着换。"""
        windows = app_windows()
        for w in windows:
            close_window(w)
        self.reopen = ["show", "/settings"] if windows or self.desk.updating_page else []

    def check_tasks(self):
        was, self.updating = self.updating, self.desk.updating.running()
        if was and not self.updating:
            code = self.desk.updating.code
            if code == 0:
                return self.restart()
            message = UPDATE_WORDS.get(code) if code is not None else None
            self.tell(message or "update_failed", again="update" if code not in (BUSY, NOTHING_NEW) else None)
        was, self.signing = self.signing, self.desk.login.running()
        if self.signing and not was and self.desk.wanted:                # 点了一个网页，发现要先登录
            self.tell("signing")
        if was and not self.signing:
            code = self.desk.login.code
            self.desk.arrive(code == 0)
            if code == 0:
                self.happy_until = time.time() + 6
                self.marks, self.marks_at = None, 0.0
                self.refresh()
            message = SIGN_IN_WORDS.get(code) if code is not None else None
            self.tell(message or "sign_in_failed", again="login" if code not in (0, BUSY) else None)
        elif self.step % 10 == 0 and self.data and self.checked and not self.busy and not self.signing:
            if pet_alerts.signed_out(self.data) and (signed_in_since(self.checked) or okta_since(self.checked)):
                self.refresh()
        was, self.syncing = self.syncing, self.desk.syncing.running()
        if was and not self.syncing:
            from . import jobs
            quiet, self.sync_quiet, self.new = self.sync_quiet, False, never_synced()
            self.refresh()
            if self.desk.syncing.code == 0 and not quiet:
                self.happy_until = time.time() + 6
                self.tell("synced", n=(jobs.read_status().get("moodle") or {}).get("downloaded") or 0)
            elif self.desk.syncing.code not in (0, BUSY) and not quiet:
                self.tell("sync_failed")
        self.desk.settle()
        if self.data is not None and self.desk.data is not None and self.desk.data is not self.data:        # 邮箱、OnTrack 或考勤有新的，或者断开了
            self.data, self.drawn = self.desk.data, None
        if self.card and self.view == "week" and self.drawn is not self.state["read"]:          # 或者刚在窗口里看过了
            self.show_card()

    def tell(self, word: str, again: str | None = None, **values):
        title, note = (self.t[w].format(**values) for w in (word, "sign_in_again" if word == "sign_in_failed" else word + "_do"))
        if self.hidden:
            if word.startswith("updat") and self.away() and not presenting():
                self.note(title, note, "settings")
            return
        self.say({"course": "", "title": title, "note": note, "url": None, "action": again, "plain": not again})

    # ---- 气泡和卡片

    def popup(self, name: str):
        self.rest()                                  # 有话要说，先不玩了
        self.close("card")
        self.close("bubble")
        window = self.tk.Toplevel(self.root, bg=self.ink)
        window.withdraw()
        window.overrideredirect(True)
        window.attributes("-topmost", True)
        window.bind("<Escape>", lambda e: self.close(name))
        setattr(self, name, window)
        body = self.tk.Frame(window, bg=self.paper, padx=self.px(14), pady=self.px(10))
        body.pack(padx=2, pady=2)
        return window, body

    def px(self, n: int) -> int:
        return round(n * self.dpi)

    def close(self, name: str):
        window = getattr(self, name)
        if window is None:
            return
        setattr(self, name, None)
        if name == "bubble":
            self.telling = []
        if _platform() == "mac":                     # 刚出现就销毁的窗口，苹果会一直留在屏幕上
            window.withdraw()
            self.root.after(400, window.destroy)
        else:
            window.destroy()

    def text(self, parent, words, font="body", colour=None, **options):
        return self.tk.Label(parent, text=words, font=self.fonts[font], fg=colour or self.ink, bg=self.paper, justify="left", anchor="w", **options)

    def chip(self, parent, unit: Unit, slots: dict):
        """课号的色块。两个课号合开的课两个都写。"""
        return self.tk.Label(parent, text="\n".join(unit.codes) or unit.key, font=self.fonts["bold"], fg="#ffffff", bg=theme.unit_colour(slots, unit.key), padx=self.px(6), width=8)

    def units(self) -> Callable[[str], Unit]:
        """课号 -> 那门课。选课会变，每次打开卡片时现查。"""
        every = known()
        return lambda course: every.get(theme.unit_key(course)) or unit_names.of(course)

    def words_for(self, word: str, path: str) -> str:
        return self.t[word] + (" ↗" if "://" in path else "")       # 会离开桌宠，去原来的网站

    def button(self, parent, words: str, do, main: bool = True):
        """main：蓝底的主要按钮；不然是浅色的小按钮。"""
        button = self.tk.Label(parent, text=words, font=self.fonts["bold" if main else "body"], fg="#ffffff" if main else self.ink,
                               bg="#2447d6" if main else self.wash, padx=self.px(12 if main else 8), pady=self.px(4), cursor="hand2")
        button.bind("<Button-1>", lambda e: do())
        if not main:
            button.bind("<Enter>", lambda e: button.configure(bg=self.rule))
            button.bind("<Leave>", lambda e: button.configure(bg=self.wash))
        return button

    def sign_in_button(self, parent):
        self.button(parent, self.t["sign_in"], self.sign_in).pack(anchor="w", pady=(self.px(8), 0))

    def go(self, path: str):
        """打开窗口的某一页，把卡片和气泡收掉。成绩先在卡片上看。"""
        if path == "grades" and not self.new:
            return self.open_marks()
        self.close("card")
        self.close("bubble")
        if "://" in path:            # 原来的网站上就有。去了网页，小窗口就别再挡着
            self.desk.out(path)
        else:
            self.desk.open(path if path == "/pet" or not self.new else "/setup")

    def opens(self, widget, url: str | None, font: str = "body"):
        """点了就去：网址在浏览器里开，/ 开头的是窗口里的一页。"""
        if not url or not url.startswith(("https://", "http://", "/")):
            return
        widget.configure(cursor="hand2")
        widget.bind("<Button-1>", lambda e: self.go(url))
        widget.bind("<Enter>", lambda e: widget.configure(font=(*self.fonts[font], "underline")))
        widget.bind("<Leave>", lambda e: widget.configure(font=self.fonts[font]))

    def say(self, item: dict, more: int = 0):
        self.take_back()
        window, body = self.popup("bubble")
        if self.name and not item.get("plain"):
            self.text(body, self.name, "small", self.soft).pack(anchor="w", pady=(0, self.px(3)))
        head = self.tk.Frame(body, bg=self.paper)
        head.pack(anchor="w")
        unit = self.units()(item["course"]) if item["course"] else None
        if unit:
            self.chip(head, unit, theme.unit_slots([unit.key])).pack(side="left", padx=(0, self.px(8)))
        self.text(head, item["note"] if item["course"] else item["title"], "bold",
                  self.ink if item.get("plain") else self.late).pack(side="left")
        words = self.text(body, item["title"] if item["course"] else item["note"], wraplength=self.px(260))
        words.pack(anchor="w", pady=(self.px(5), 0))
        self.opens(words, item["url"])
        if unit and unit.name:
            self.text(body, unit.name, "small", self.soft, wraplength=self.px(260)).pack(anchor="w")
        if item.get("action") == "login":
            self.sign_in_button(body)
        elif item.get("action") == "update":
            self.button(body, self.t["update"], self.update).pack(anchor="w", pady=(self.px(8), 0))
        elif item.get("action") == "submit":
            self.button(body, self.t["hand_in"] + " ↗", partial(self.go, item["url"] if str(item["url"]).startswith(("https://", "http://")) else "/todo#drafts")).pack(anchor="w", pady=(self.px(8), 0))
        elif item.get("action"):
            word, path = {"setup": ("start", "/setup"), "settings": ("settings", "/settings"), "attendance": ("check_in", "/attendance"), "name": ("name_it", "/settings#pet-name")}[item["action"]]
            self.button(body, self.t[word], partial(self.go, path)).pack(anchor="w", pady=(self.px(8), 0))
        if more:
            self.text(body, pet_alerts.WORDS[self.lang]["more"].format(n=more), "small", self.soft).pack(anchor="w", pady=(self.px(4), 0))
        self.beside(window)
        self.show(window)
        self.later("bubble", 600_000 if item.get("action") in ("name", "submit") else 20_000, self.fade)      # 起名只问一次；忘了提交要扣分，别一闪就没了

    def welcome(self):
        """第一次出现时直接打开引导；关掉了也没关系，点它还能再开。课早就同步好的，只请用户起个名字。"""
        first, self.state["welcomed"] = not self.state["welcomed"], True
        save_state(self.state)
        if self.new:
            if first:
                self.desk.open("/setup")
            self.hello()
        elif first:
            self.say({"course": "", "title": self.t["hello"], "note": self.t["name_do"], "url": None, "action": "name", "plain": True})

    def hello(self):
        title = self.t["hello_as"].format(name=self.name) if self.name else self.t["hello"]
        self.say({"course": "", "title": title, "note": self.t["hello_do"], "url": None, "action": "setup", "plain": True})
        self.act("wave")

    def renamed(self):
        self.name = self.state["name"]
        self.root.title(self.name or NAMES[self.lang])
        if self.name:
            self.happy_until = time.time() + 6
            self.say({"course": "", "title": self.t["named"].format(name=self.name), "note": self.t["named_do"], "url": None, "plain": True})

    def load_marks(self):
        self.marks, self.marks_at = None, time.time()

        def work():
            try:
                self.marks_box.put(marks())
            except Exception as e:  # noqa: BLE001  没网、没登录都在卡片上说，不能让桌宠消失
                self.marks_box.put(e)
        threading.Thread(target=work, daemon=True).start()

    def receive_marks(self):
        try:
            self.marks = self.marks_box.get_nowait()
        except queue.Empty:
            return
        if self.card and self.view == "grades":
            self.show_marks()

    def open_marks(self):
        """点了“成绩”：上次没读到，或者放久了，就重新读。"""
        if isinstance(self.marks, Exception) or self.marks == [] or time.time() - self.marks_at > MARKS_MINUTES * 60:
            self.load_marks()
        self.show_marks()

    def show_marks(self):
        """每门课的分数先列在卡片上；“查看详情”去 Moodle 上那门课的成绩页。"""
        from .moodlelib import MoodleAuthError
        window, body = self.popup("card")
        self.view, t, got = "grades", self.t, self.marks
        self.head(body, t["grades"])
        if got is None:
            self.text(body, t["marks_wait"], colour=self.soft).pack(anchor="w")
        elif isinstance(got, MoodleAuthError):
            self.text(body, t["marks_out"], "bold", self.late).pack(anchor="w")
            self.sign_in_button(body)
        elif isinstance(got, Exception):
            self.text(body, t["marks_failed"], colour=self.soft).pack(anchor="w")
            self.button(body, t["again"], self.open_marks).pack(anchor="w", pady=(self.px(8), 0))
        elif not got:
            self.text(body, t["marks_units"], colour=self.soft).pack(anchor="w")
            self.button(body, t["choose"], partial(self.go, "/units")).pack(anchor="w", pady=(self.px(8), 0))
        else:
            self.mark_rows(body, got)
        final = self.text(body, t["marks_final"] + " ↗", colour=self.link)           # 总评不在 Moodle 上，没登录也能去
        final.pack(anchor="w", pady=(self.px(12), 0))
        self.opens(final, RESULTS)
        self.foot(body)
        self.beside(window)
        self.show(window)

    def mark_rows(self, body, got: list[dict]):
        slots = theme.unit_slots([u["unit"].key for u in got])
        room = max(1, min(4, 12 // len(got)))                 # 课多的时候每门少列几项，卡片才放得下
        table = self.tk.Frame(body, bg=self.paper)
        table.pack(fill="x")
        table.columnconfigure(1, weight=1)
        row = 0
        for u in got:
            items, above = u["items"], (self.px(12) if row else 0, self.px(2))
            shown = items if len(items) <= room + 1 else items[-room:]
            self.chip(table, u["unit"], slots).grid(row=row, column=0, rowspan=2, sticky="nw", pady=above)
            self.text(table, u["unit"].name or u["unit"].label, "bold", wraplength=self.px(230)).grid(row=row, column=1, sticky="nw", padx=self.px(10), pady=above)
            link = self.text(table, self.t["details"] + " ↗", colour=self.link)
            link.grid(row=row, column=2, sticky="ne", pady=above)
            self.opens(link, u["url"])
            for x in shown:
                row += 1
                self.text(table, self.fit(x["item"], 230)).grid(row=row, column=1, sticky="nw", padx=self.px(10))
                self.text(table, x["mark"], "bold").grid(row=row, column=2, sticky="ne")
            if len(shown) < max(1, len(items)):
                row += 1
                note = self.t["marks_more"].format(n=len(items) - len(shown)) if items else self.t["marks_none"]
                self.text(table, note, "small", self.soft).grid(row=row, column=1, sticky="nw", padx=self.px(10))
            row += 1

    def fit(self, words: str, width: int, font: str = "body") -> str:
        """一行放不下就截短，后面加省略号。"""
        from tkinter.font import Font
        measure = Font(root=self.root, font=self.fonts[font]).measure
        if measure(words) <= self.px(width):
            return words
        while words and measure(words + "…") > self.px(width):
            words = words[:-1]
        return words.rstrip() + "…"

    def show_card(self):
        window, body = self.popup("card")
        self.view, self.drawn = "week", self.state["read"]
        now, t, data = time.time(), self.t, self.data
        self.head(body, t["week"])
        if data is None:
            self.text(body, t["failed"] if self.failed else t["loading"], colour=self.soft).pack(anchor="w")
        else:
            drafts, missing = data.get("drafts") or [], pet_alerts.missing(data)
            due = pet_alerts.to_do(data, now)
            slots, find = theme.unit_slots([d.get("course") for d in drafts + missing + due]), self.units()
            lines = [(a.get("course"), a.get("name"), "\n".join((t["draft"], *([t["past"] if a["due_ts"] < now else when(a["due_ts"], now, self.lang)] if a.get("due_ts") else []))),
                      self.late, a.get("url")) for a in drafts[:4]]
            lines += [(m.get("course"), m.get("name"), t["missing"], self.late, m.get("url")) for m in missing[:3]]
            lines += [(d.get("course"), d.get("activity") or d.get("name"), when(d["due_ts"], now, self.lang),
                       self.late if d["due_ts"] - now < 24 * 3600 and pet_alerts.is_deadline(d) else self.ink, d.get("url")) for d in due[:6]]
            table = self.tk.Frame(body, bg=self.paper)
            table.pack(fill="x")
            table.columnconfigure(1, weight=1)
            for i, (course, title, note, colour, url) in enumerate(lines):
                unit = find(course or "")
                self.chip(table, unit, slots).grid(row=i, column=0, sticky="nw", pady=self.px(4))
                about = self.tk.Frame(table, bg=self.paper)
                about.grid(row=i, column=1, sticky="nw", padx=self.px(10), pady=self.px(3))
                words = self.text(about, title or "", wraplength=self.px(210))
                words.pack(anchor="w")
                if unit.name:
                    self.text(about, unit.name, "small", self.soft, wraplength=self.px(210)).pack(anchor="w")
                self.opens(words, url)
                self.text(table, note, "bold" if colour == self.late else "body", colour).grid(row=i, column=2, sticky="ne", pady=self.px(3))
            rest = len(drafts) + len(missing) + len(due) - len(lines)
            if not due and not drafts and not pet_alerts.signed_out(data):      # 没登录时查不全，不能说“没有要交的”
                self.text(body, t["none"], colour=self.soft).pack(anchor="w", pady=self.px(3))
            if rest > 0:
                self.button(body, t["rest"].format(n=rest), partial(self.go, "/todo"), main=False).pack(anchor="w", pady=(self.px(4), 0))
            if pet_alerts.signed_out(data):
                self.text(body, t["login"], "bold", self.late, wraplength=self.px(330)).pack(anchor="w", pady=(self.px(6), 0))
                if not self.signing:
                    self.sign_in_button(body)
                else:
                    self.text(body, t["signing_do"], colour=self.soft).pack(anchor="w", pady=(self.px(4), 0))
            self.tk.Frame(body, bg=self.rule, height=1).pack(fill="x", pady=self.px(8))
            self.counts(body, data, now)
            if self.failed and self.checked:
                self.text(body, t["stale"].format(t=f"{datetime.fromtimestamp(self.checked):%H:%M}"), "small", self.soft).pack(anchor="w")
        self.foot(body)
        self.beside(window)
        self.show(window)

    def counts(self, body, data: dict, now: float):
        """最下面那行数字，是上次看过以后新来的。每个都能点：只有一条就直接去那一条，多了去待办里看是哪些，邮件去讲它们说了什么的那一页。

        0 也能点，不然刚看过一眼、关了窗口还想再看的人会以为坏了：待办里打开的是看过的那些，一条都没有就说没有。
        """
        new = pet_alerts.unseen(data, self.state["read"], now)
        row = self.tk.Frame(body, bg=self.paper)
        row.pack(anchor="w")
        for kind in ("replies", "files", "news", "mails") if (data.get("services") or {}).get("mail") else ("replies", "files", "news"):
            items, page = new[kind], "/mail" if kind == "mails" else f"/todo#{kind}"
            label = self.text(row, self.t[kind].format(n=len(items)), "small", self.link if items else self.soft)
            label.pack(side="left", padx=(0, self.px(14)))
            self.opens(label, items[0].get("url") or page if len(items) == 1 and kind != "mails" else page, "small")

    def head(self, body, words: str):
        """卡片的标题，右边是最小化和关掉。"""
        row = self.tk.Frame(body, bg=self.paper)
        row.pack(fill="x", pady=(0, self.px(6)))
        self.text(row, words, "title").pack(side="left")
        for sign, do in (("×", partial(self.close, "card")), ("–", self.minimise))[:2 if self.tray and self.tray.shown else 1]:
            button = self.text(row, sign, "title", self.soft, cursor="hand2", padx=self.px(8))
            button.pack(side="right")
            button.bind("<Button-1>", lambda e, do=do: do())
            button.bind("<Enter>", lambda e, button=button: button.configure(bg=self.wash, fg=self.ink))
            button.bind("<Leave>", lambda e, button=button: button.configure(bg=self.paper, fg=self.soft))

    def foot(self, body):
        """卡片底下：有新版本就先说一声，再是那一排按钮。"""
        if self.news or self.updating:
            line = self.tk.Frame(body, bg=self.paper)
            line.pack(fill="x", pady=(self.px(10), 0))
            words = self.t["updating"] if self.updating or not self.news else self.t["update_new"].format(v=self.news["version"])
            self.text(line, words, "bold").pack(side="left")
            if not self.updating:
                do, label = (self.update, "update") if self.can_update() else (partial(self.go, "/settings"), "settings")
                self.button(line, self.t[label], do).pack(side="right")
        for n, pages in enumerate(filter(None, (PAGES, self.desk.more()))):          # 另外接上的几样放在第二排
            row = self.tk.Frame(body, bg=self.paper)
            row.pack(fill="x", pady=(self.px(4 if n else 10), 0))
            for i, (word, path) in enumerate(pages):
                row.columnconfigure(i, weight=1)
                self.button(row, self.words_for(word, path), partial(self.go, path), main=False).grid(row=0, column=i, sticky="ew", padx=(self.px(4) if i else 0, 0))

    # ---- 鼠标

    def press(self, e):
        self.rest()
        self.drag, self.dragged = (e.x_root, e.y_root, self.x, self.y), False

    def pull(self, e):
        if self.drag:
            dx, dy = e.x_root - self.drag[0], e.y_root - self.drag[1]
            if self.dragged or abs(dx) + abs(dy) > 5:
                self.dragged = True
                self.place(self.drag[2] + dx, self.drag[3] + dy)

    def release(self, e):
        if self.drag is None:
            return
        self.drag = None
        if self.dragged:
            return self.remember()
        self.happy_until = time.time() + 2.5
        self.draw()
        if self.card:
            self.close("card")
        elif self.new:
            self.hello()
        else:
            self.open_card()

    def remember(self):
        self.state.update(x=self.x, y=self.y)
        save_state(self.state)

    def menu(self, e):
        """右键只放卡片上没有的。待办、课件、设置这些点一下桌宠就有，不再列一遍。"""
        tk, t, s = self.tk, self.t, self.state
        # 有些平台 tk_popup 返回时菜单还开着。等下次打开再销毁旧菜单和它的回调。
        if self._menu is not None:
            self._menu.destroy()
        m = self._menu = tk.Menu(self.root, tearoff=0)
        m.add_command(label=t["refresh"], command=self.refresh)
        m.add_command(label=t["sync"], command=self.sync)
        m.add_separator()
        self.vars = [tk.BooleanVar(self.root, value=v) for v in (time.time() < s["mute_until"], s["top"], self.startup.is_on())]
        for name, var, fn in zip(("mute", "top", "login_start"), self.vars, (self.toggle_mute, self.toggle_top, self.toggle_startup)):
            m.add_checkbutton(label=t[name], variable=var, command=fn)
        sizes = tk.Menu(m, tearoff=0)
        self.size_var = tk.IntVar(self.root, value=s["size"])
        for n, label in zip(SIZES, SIZE_LABELS[self.lang]):
            sizes.add_radiobutton(label=label, value=n, variable=self.size_var, command=self.set_size)
        m.add_cascade(label=t["size"], menu=sizes)
        m.add_command(label=t["looks"], command=partial(self.go, "/pet"))
        m.add_command(label=t["rename"], command=partial(self.go, "/settings#pet-name"))
        m.add_separator()
        if self.tray and self.tray.shown:
            m.add_command(label=self.away_words()[0], command=self.minimise)
        m.add_command(label=t["quit"], command=self.quit)
        try:
            m.tk_popup(e.x_root, e.y_root)
        finally:
            m.grab_release()
        self.drag = None

    def toggle_top(self):
        self.state["top"] = not self.state["top"]
        self.root.attributes("-topmost", self.state["top"])
        save_state(self.state)

    def toggle_mute(self):
        midnight = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
        self.state["mute_until"] = 0 if time.time() < self.state["mute_until"] else midnight.timestamp()
        save_state(self.state)

    def toggle_startup(self):
        if (said := self.startup.turn(not self.startup.is_on())):
            self.go(f"/settings?said={said}")                         # 没成：设置页上说为什么

    def set_size(self):
        feet, right = self.y + self.h, self.x + self.w
        self.state["size"] = self.size_var.get()
        self.resize()
        self.place(right - self.w, feet - self.h)                     # 脚和右边不动
        self.remember()

    def quit(self):
        """哪一样没收好都要退出。位置在拖完时就存好了：这时屏幕可能少了一块，不能照现在的存。"""
        self.safely(self.desk.close)
        if self.tray:
            self.safely(self.tray.close)
        _clear(STOP_FILE)
        self.root.destroy()

    def note_version(self):
        """更新以后第一次打开，说一声换好了。"""
        before, self.state["version"] = self.state["version"], __version__
        if before != __version__:
            save_state(self.state)
        if before and update_check.is_newer(__version__, before):
            self.happy_until = time.time() + 6
            self.later("updated", 1500, partial(self.tell, "updated_name" if update_check.is_newer(NAMED, before) else "updated", v=__version__))

    def run(self):
        self.startup.refresh()
        self.dress_icons()                        # 从只有袋熊图标的版本更新来的，或者上次没换成
        self.open_tray()
        self.note_version()
        self.refresh()
        self.tick()
        if "hello" not in self.state["still"]:
            self.later("greet", 600, partial(self.act, "wave"))
        if self.new:
            guess_zone()
        if self.new or not (self.state["welcomed"] or self.name):
            self.later("welcome", 1200, self.welcome)
        self.root.mainloop()


def main(argv: list[str] | None = None) -> int:
    """后台进程的入口：python -m woban.pet；加 show 表示是点图标来的，顺便打开窗口（后面可以写哪一页）"""
    if problem():
        return 1
    errors.catch()
    if sys.flags.isolated:                        # 从图标或者开机启动来的（见 shortcut.command），子进程也一样不受影响
        for name in ("PYTHONHOME", "PYTHONPATH"):
            os.environ.pop(name, None)
    HOME.mkdir(parents=True, exist_ok=True)
    os.chdir(HOME)
    argv = sys.argv[1:] if argv is None else argv
    show(*argv[1:2]) if argv[:1] == ["show"] else _clear(SHOW_FILE)
    try:
        with file_lock(LOCK_FILE, timeout=0):
            _clear(STOP_FILE)
            _clear(SHOW_FILE.with_suffix(".taken"))
            pet = Pet()
            pet.run()
    except TimeoutError:
        return 0                                  # 已经有一只了
    except Exception:  # noqa: BLE001
        errors.note(*sys.exc_info())
        errors.tell(load_state()["lang"] or system_lang())
        return 1
    if pet.reopen is not None:                    # 等锁放开了再开，不然新的那只以为已经有一只了
        launch(*pet.reopen)
    return 0


if __name__ == "__main__":
    sys.exit(main())
