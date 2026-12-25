"""从窝伴点开的学校网页：开在窝伴自己的一个浏览器窗口里，带着窝伴已经有的登录，不用再过一次 Okta。

  * 平时的浏览器里登录过学校没有，窝伴不知道，也不去看。在那边点开，常常又要登录一次。
  * 这个窗口有自己的配置目录（HOME 下的 pages-1）。打开网页之前，先把窝伴手里的登录放进去：Moodle，和接上了的 OnTrack、考勤。
    放的只有这几个网站自己的 cookie。Okta 的窝伴从来不取；别的网址还是用平时的浏览器打开。
  * 放的时候浏览器在后台开一两秒，放好就关。给用户看的那个窗口不开调试口，别的程序控制不了它。
  * 窗口开着的时候放不进新的。这时候窝伴又重新登录过的话，就用下一个目录另开一个窗口，原来那个留给用户自己关。
  * 喜欢用平时的浏览器，可以在设置里换（school_window）。
"""
from __future__ import annotations

import contextlib
import ctypes
import hashlib
import json
import os
import shutil
import subprocess
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

from . import browser_login, moodlelib
from .browser_login import find_browser
from .local_state import atomic_write, file_lock
from .paths import HOME, ensure_private_dir, load_settings

KEPT = "woban.json"              # 放在窗口的目录里：上次放进去的是哪几个网站的登录，只有指纹，没有内容
DAYS = 30                        # 网站说“关掉浏览器就作废”的 cookie，放进去要写个日子才留得住。真正什么时候过期由网站定
MOST = 5                         # 最多同时开着这么多个窗口。都没关的话，再点就用平时的浏览器
NO_MODEL = "--disable-features=OptimizationGuideOnDeviceModel"        # Chrome 自带的 AI 模型有几 GB，每个配置目录各下一份，这里用不着


def _cookie(site: str, name: str, value: str, **more) -> dict:
    """给 CDP 的一个 cookie。只写网址不写 domain：和网站自己发的是同一个，网站再发新的会换掉它，不会变成两个。"""
    return {"name": name, "value": value, "url": site + "/", "path": "/", "secure": site.startswith("https:"), "httpOnly": True,
            "sameSite": "Lax", "expires": time.time() + DAYS * 86400, **more}


def logins() -> dict[str, list[dict]]:
    """窝伴手里的登录：网站的主机名 → 要放进窗口的 cookie。没登录、没接上、已经过期的不在里面。"""
    got: dict[str, list[dict]] = {}
    settings = load_settings()
    with contextlib.suppress(moodlelib.MoodleAuthError, OSError):
        got[moodlelib.HOST] = [_cookie(moodlelib.BASE_URL, k, v) for k, v in moodlelib.load_cookies().items() if k.startswith("MoodleSession")]
    if settings.get("ontrack_enabled"):
        from . import ontrack
        stored = ontrack.load_stored_session() or {}
        base = stored.get("base_url") or ""
        kept = ontrack.filter_applicable_cookies(stored.get("refresh_cookies") or [], base, datetime.now(timezone.utc))
        if any(c["name"] == "refresh_token" for c in kept):
            got[_host(base)] = [
                _cookie(base, c["name"], c["value"], sameSite="Strict", **({"expires": c["expires"]} if isinstance(c.get("expires"), (int, float)) else {})) for c in kept]
    if settings.get("attendance_enabled"):
        from . import attendance, attendance_session
        with contextlib.suppress(OSError, ValueError):
            state = json.loads(attendance.STATE_FILE.read_text(encoding="utf-8"))
            if state["cookies"] and attendance_session.read_status().get("status") != "needs_login":
                got[_host(attendance.ORIGIN)] = [_cookie(attendance.ORIGIN, c["name"], c["value"]) for c in state["cookies"]]
    return got


def _wanted(have: dict[str, list[dict]]) -> dict[str, dict]:
    """记在 KEPT 里的：放了哪几个 cookie，内容变过没有（mark），是不是同一次登录（who）。"""
    want = {}
    for host, cookies in have.items():
        mark = hashlib.sha256("\n".join(c["value"] for c in cookies).encode()).hexdigest()[:16]
        want[host] = {"url": cookies[0]["url"][:-1], "names": [c["name"] for c in cookies], "mark": mark, "who": _attendance_login() if _is_attendance(host) else mark}
    return want


def _host(url: str) -> str:
    return urllib.parse.urlsplit(url).hostname or ""


def _is_attendance(host: str) -> bool:
    if not load_settings().get("attendance_enabled"):
        return False
    from . import attendance
    return host == _host(attendance.ORIGIN)


def _attendance_login() -> str:
    """考勤网站用着用着会换一份新的 cookie，还是同一次登录。所以认登录的时间，不认内容。"""
    from . import attendance_auto
    return str(attendance_auto._load().get("login_at") or "")


def _wake_attendance() -> None:
    """考勤的登录过期得快：打开之前问一下，过期了就在后台登回去。登不回去的话 logins 里就没有它了。"""
    from . import attendance, attendance_http, attendance_session
    try:
        attendance_http.keepalive()
    except attendance_http.FastPathUnavailable:
        pass                                                 # 这台电脑问不了，就当还在
    except attendance.AttendanceAuthError:
        attendance_session.maintain(force=True)


def ours(url: str) -> bool:
    """这个网址该不该在窝伴的窗口里开：窝伴登录过的学校网站，而且用户没有改成平时的浏览器。"""
    return bool(load_settings().get("school_window", True)) and url.startswith("https://") and _host(url) in logins()


def _running(folder: Path) -> bool:
    """用这个目录的浏览器开着没有。"""
    if os.name == "nt":
        return (folder / "lockfile").exists()                # 开着的时候才有。浏览器退出，意外退出也算，系统会删掉它
    try:
        os.kill(int(os.readlink(folder / "SingletonLock").rsplit("-", 1)[1]), 0)
        return True
    except PermissionError:
        return True
    except (OSError, ValueError, IndexError):
        return False


def _kept(folder: Path) -> dict[str, dict]:
    try:
        got = json.loads((folder / KEPT).read_text(encoding="utf-8"))
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def _put(folder: Path, have: dict[str, list[dict]], want: dict[str, dict], kept: dict[str, dict]) -> None:
    """把登录放进这个目录。以前放过、现在窝伴已经断开的网站，从里面拿掉。"""
    prefs = folder / "Default" / "Preferences"
    if not prefs.exists():                                   # 学校的网页都是英文的，不写这个，中文的浏览器每开一页都弹出来问要不要翻译。右键照样能翻译
        ensure_private_dir(prefs.parent)
        prefs.write_text('{"translate_blocked_languages": ["en"]}', encoding="utf-8")
    gone = [_cookie(site["url"], name, "", expires=1) for host, site in kept.items() if host not in want for name in site["names"]]
    browser = browser_login.Browser("about:blank", headless=True, profile=folder)
    try:
        browser.cdp.call("Storage.setCookies", {"cookies": gone + [c for cookies in have.values() for c in cookies]})
    finally:
        browser.close()
    atomic_write(folder / KEPT, json.dumps(want))


def _ready(host: str) -> Path | None:
    """给 host 用的那个目录，登录已经放好。窝伴自己没登录这个网站，或者开着的窗口太多，就是 None。"""
    have = logins()
    if host not in have:
        return None
    want = _wanted(have)
    for folder in (HOME / f"pages-{n}" for n in range(1, MOST + 1)):
        kept = _kept(folder)
        if not _running(folder):
            if kept != want:
                _put(folder, have, want, kept)
            return folder
        if kept.get(host, {}).get("who") == want[host]["who"]:
            return folder
    return None


def prepare() -> None:
    """趁空把窗口里的登录换成最新的，点网页的时候就不用等。桌宠每次查完都来一下，没有变化就什么都不做。

    用不着的目录删掉：另开过、已经关了的窗口；都没登录，或者用户改用平时的浏览器了，就一个也不留。
    """
    on = load_settings().get("school_window", True) and find_browser()
    try:
        with file_lock(HOME / "pages.lock", timeout=0):
            have = logins() if on else {}
            keep = {HOME / "pages-1", _ready(next(iter(have)))} if have else set()
            for folder in HOME.glob("pages-[0-9]*"):
                if folder not in keep and not _running(folder):
                    shutil.rmtree(folder, ignore_errors=True)
    except (OSError, RuntimeError):                           # 正好有人在开网页，或者浏览器没起来：下次再说
        pass


def open_page(url: str) -> bool:
    """在窝伴的窗口里打开 url。窝伴没登录这个网站，或者窗口没能准备好，返回 False，调用方改用平时的浏览器。"""
    exe, host = find_browser(), _host(url)
    if not exe or not ours(url):
        return False
    try:
        if _is_attendance(host):
            _wake_attendance()
        with file_lock(HOME / "pages.lock", timeout=20):
            folder = _ready(host)
        if folder is None:
            return False
        if os.name == "nt":
            getattr(ctypes, "windll").user32.keybd_event(0, 0, 0, 0)        # 见 desk.open_path
        subprocess.Popen([exe, f"--user-data-dir={folder}", "--no-first-run", "--no-default-browser-check", "--disable-sync", NO_MODEL, url],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        return True
    except (OSError, RuntimeError):
        return False
