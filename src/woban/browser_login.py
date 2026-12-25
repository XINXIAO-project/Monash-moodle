"""专用登录窗口：用单独的浏览器配置目录打开 Moodle，登录完只从这个窗口里取 Moodle 的 cookie。

为什么这样做：
  * Monash 走 Okta SAML + MFA，命令行没法自己登录，只能让人在真浏览器里登。
  * 不去读日常 Chrome 的 cookie：那要钥匙串里的解密密钥，能解开所有网站的登录状态。
    这里用的是 BROWSER_PROFILE 这个独立目录，里面只有你在这个窗口里登录过的东西。
  * 独立目录会记住 Okta 的“保持登录”，所以下次过期时可以先在后台（无界面）试着自动登录，
    Okta 那边还认你的话就不用再弹窗；不认才打开窗口让你登。

浏览器：Chrome、Edge、Brave、Chromium 都行（Windows 自带 Edge）。`monash config browser <路径>` 可以指定。
Chrome 136 起不许对默认配置目录开远程调试，独立目录不受影响。
"""
from __future__ import annotations

import contextlib
import ctypes
import os
import shutil
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path
from typing import Any

from .cdp import CDP, PipeCDP, WebSocketClosed
from .local_state import file_lock
from .moodlelib import BASE_URL, HOST, MoodleAuthError, MoodleClient, now_iso, save_cookies
from .paths import BROWSER, BROWSER_PROFILE, ensure_private_dir

KEEP = ("MoodleSession", "MOODLEID", "AWSALB", "AWSELB")   # 只留 Moodle 自己要的，别存一堆统计 cookie


OKTA_SETTLE = 10        # 后台登录时，Okta 页面停住不动这么多秒，就是在等人输密码或 MFA


class LoginFailed(RuntimeError):
    pass


class LoginBusy(LoginFailed):
    """登录窗口已经开着，或者另一个程序正在用专用配置登录。"""


def find_browser() -> str | None:
    if BROWSER:
        return BROWSER
    if sys.platform == "darwin":
        for app, exe in (("Google Chrome", "Google Chrome"), ("Microsoft Edge", "Microsoft Edge"),
                         ("Brave Browser", "Brave Browser"), ("Chromium", "Chromium")):
            for root in (Path("/Applications"), Path.home() / "Applications"):
                p = root / f"{app}.app" / "Contents" / "MacOS" / exe
                if p.exists():
                    return str(p)
        return None
    if os.name == "nt":
        roots = [os.environ.get(k) for k in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
        for rel in (r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe",
                    r"BraveSoftware\Brave-Browser\Application\brave.exe"):
            for root in filter(None, roots):
                p = Path(root) / rel
                if p.exists():
                    return str(p)
        return None
    for name in ("google-chrome", "google-chrome-stable", "microsoft-edge", "microsoft-edge-stable", "brave-browser", "brave",
                 "chromium", "chromium-browser"):          # Chromium 放最后：Ubuntu 上是 snap，读不了登录用的那个文件夹
        if shutil.which(name):
            return shutil.which(name)
    return None


class Browser:
    """一个用 BROWSER_PROFILE 启动、能用 CDP 控制的浏览器（POSIX 走管道，Windows 走本机端口）。"""

    def __init__(self, url: str, headless: bool = False):
        exe = find_browser()
        if not exe:
            raise LoginFailed("没找到 Chrome / Edge / Brave。装一个 Chrome，或者用 monash config browser <路径> 指定浏览器程序")
        ensure_private_dir(BROWSER_PROFILE)
        flags = ["--no-first-run", "--no-default-browser-check", "--disable-sync",
                 "--window-size=1100,860", "--new-window", url]
        if headless:
            flags.insert(0, "--headless=new")
        if os.name != "nt":
            # 不开端口：DevTools 走管道，登录窗口开着的时候本机别的程序也连不上它
            self.cdp = PipeCDP([exe, f"--user-data-dir={BROWSER_PROFILE}", "--remote-debugging-pipe", *flags])
            self.proc = self.cdp.proc
            try:
                self.cdp.call("Browser.getVersion", timeout=30)
            except (OSError, RuntimeError, TimeoutError) as e:
                self.proc.kill()
                raise LoginFailed("浏览器没能启动（如果这个专用窗口已经开着，先把它关掉再试）") from e
            return
        # Windows：随机端口，端口号写在专用配置目录里（只有自己能读）
        port_file = BROWSER_PROFILE / "DevToolsActivePort"
        port_file.unlink(missing_ok=True)
        self.proc = subprocess.Popen([exe, f"--user-data-dir={BROWSER_PROFILE}", "--remote-debugging-port=0", *flags],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if port_file.exists():
                lines = port_file.read_text(encoding="utf-8").split()
                if len(lines) >= 2:
                    self.cdp = CDP(f"ws://127.0.0.1:{lines[0]}{lines[1]}")
                    return
            if self.proc.poll() is not None:
                break
            time.sleep(0.2)
        self.proc.kill()
        raise LoginFailed("浏览器没能启动（如果这个专用窗口已经开着，先把它关掉再试）")

    def cookies(self) -> dict[str, str]:
        got = self.cdp.call("Storage.getCookies").get("cookies", [])
        return {c["name"]: c["value"] for c in got
                if _domain_matches(c.get("domain", "")) and c["name"].startswith(KEEP)}

    def page_urls(self) -> list[str]:
        infos = self.cdp.call("Target.getTargets").get("targetInfos", [])
        return [t.get("url", "") for t in infos if t.get("type") == "page"]

    def show(self) -> None:
        """把登录窗口放到最上面。Windows 不让后台程序（桌宠、AI 软件）开的窗口跑到前面，会被别的窗口挡住。"""
        if os.name != "nt":
            return
        from ctypes import wintypes
        user32: Any = getattr(ctypes, "windll").user32
        pid = wintypes.DWORD()

        def ours(hwnd, _):
            user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
            if pid.value == self.proc.pid and user32.IsWindowVisible(wintypes.HWND(hwnd)):
                for order in (-1, -2):          # HWND_TOPMOST 再 HWND_NOTOPMOST：提到最上面，但不一直压着别的窗口
                    user32.SetWindowPos(wintypes.HWND(hwnd), wintypes.HWND(order), 0, 0, 0, 0, 0x0001 | 0x0002)
                user32.SetForegroundWindow(wintypes.HWND(hwnd))
            return True
        callback = getattr(ctypes, "WINFUNCTYPE")(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)(ours)
        user32.EnumWindows(callback, 0)

    def close(self) -> None:
        try:
            self.cdp.call("Browser.close", timeout=5)
        except Exception:  # noqa: BLE001
            pass
        try:
            self.cdp.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()


def _domain_matches(domain: str) -> bool:
    """cookie 的 domain 是 Moodle 本站或它的上级域名。按点分段比，免得 "ash.edu" 也算进 monash.edu。"""
    d = domain.lstrip(".").lower()
    return bool(d) and (HOST == d or HOST.endswith("." + d))


def _on_moodle(urls: list[str]) -> bool:
    """有页面停在 Moodle 本站、而且不是登录页，大概登录完了，值得验证一下。"""
    for u in urls:
        p = urllib.parse.urlsplit(u)
        if p.hostname == HOST and not p.path.startswith(("/login", "/auth")):
            return True
    return False


def _on_okta(urls: list[str]) -> bool:
    return any((urllib.parse.urlsplit(u).hostname or "").endswith("okta.com") for u in urls)


@contextlib.contextmanager
def _one_at_a_time(interactive: bool, log):
    """专用配置目录同一时间只能给一个浏览器用。桌宠、AI 软件、终端和定时任务可能同时要登录，在这里排队。"""
    folder = BROWSER_PROFILE.parent
    with contextlib.ExitStack() as held:
        if interactive:
            try:
                held.enter_context(file_lock(folder / "login-window.lock", timeout=0))
            except TimeoutError:
                raise LoginBusy("登录窗口已经开着了，在那个窗口里登录就行") from None
        try:
            held.enter_context(file_lock(folder / "login-profile.lock", timeout=0))
        except TimeoutError:
            if not interactive:
                raise LoginBusy("另一个程序正在登录") from None
            log("后台正在试自动登录，等它结束就打开窗口…")
            try:
                held.enter_context(file_lock(folder / "login-profile.lock", timeout=60))
            except TimeoutError:
                raise LoginBusy("另一个程序正在登录，过一会儿再试") from None
        yield


def login_moodle(interactive: bool = True, timeout: float = 600, log=print) -> dict:
    """登录 Moodle 并保存 cookie。返回 {"userid", "time_remaining"}。

    interactive=False：无界面试一次，靠专用目录里记住的 Okta 登录状态自动登进去；Okta
    页面停住不动就算失败（调用方再决定要不要弹窗）。
    """
    with _one_at_a_time(interactive, log):
        return _login_moodle(interactive, timeout, log)


def _login_moodle(interactive: bool, timeout: float, log) -> dict:
    browser = Browser(f"{BASE_URL}/my/", headless=not interactive)
    if interactive:
        log("已打开登录窗口：在里面登录 Monash（Okta + MFA），登录成功后窗口会自动关闭。")
    started = settled = time.monotonic()
    seen: list[str] = []
    shown = False
    tried: dict[str, float] = {}     # 会话值 → 上次验证的时间；登录前的匿名会话也叫 MoodleSession
    try:
        while time.monotonic() - started < timeout:
            time.sleep(1.5)
            try:
                urls = browser.page_urls()
                # Mac 上关掉最后一个窗口，Chrome 进程还在但没有页面了；这时再读 cookie 会报
                # “Browser context management is not supported”，一样当成窗口被关掉
                if interactive and not shown and urls:
                    browser.show()
                    shown = True
                if interactive and not urls:
                    raise LoginFailed("登录窗口被关掉了，没有完成登录（重新运行 monash login，登录完窗口会自己关）")
                jar = browser.cookies()
            except (WebSocketClosed, OSError, RuntimeError):
                raise LoginFailed("登录窗口被关掉了，没有完成登录（重新运行 monash login，登录完窗口会自己关）") from None
            if urls != seen:
                seen, settled = urls, time.monotonic()
            if not interactive and _on_okta(urls) and time.monotonic() - settled > OKTA_SETTLE:
                raise LoginFailed("自动登录不行（Okta 要重新输入密码或 MFA）")
            session = jar.get("MoodleSession")
            if not session or not _on_moodle(urls) or time.monotonic() - tried.get(session, -99) < 6:
                continue
            tried[session] = time.monotonic()
            client = MoodleClient(dict(jar), persist=False)
            try:
                left = client.time_remaining()
            except MoodleAuthError:
                continue
            save_cookies(client.jar)
            _mark_valid(left)
            _save_calendar_url(client, log)
            return {"userid": client.userid, "time_remaining": left}
        raise LoginFailed(f"等了 {timeout / 60:.0f} 分钟还没登录成功，窗口已关掉，可以再试一次" if interactive else "自动登录超时")
    finally:
        browser.close()


def _mark_valid(left: int | None) -> None:
    """马上更新登录状态：不然 monash status、桌宠和 AI 软件还以为要登录，后台重试也还在冷却。"""
    from . import jobs
    jobs.update_status({"session": {"alive": True, "state": "valid", "checked_at": now_iso(), "time_remaining": left}})


def _save_calendar_url(client: MoodleClient, log) -> None:
    """顺手存下 iCal 订阅链接：以后会话过期了，截止日期还能靠它拿到。"""
    from .paths import load_settings
    if load_settings().get("materials_only"):
        return
    from . import features as F
    if F.load_calendar_url():
        return
    try:
        F.calendar_url(client)
    except Exception as e:  # noqa: BLE001
        log(f"（日历订阅链接没拿到：{e}）")


def ensure_login(log=print, allow_window: bool = True) -> dict:
    """先无界面试自动登录（专用窗口以前登录过才试），不行再开窗口。

    已经知道 Okta 要本人登录时直接开窗口，不再白试一遍。
    """
    from . import jobs
    needs_person = allow_window and jobs.read_status().get("session", {}).get("state") == "needs_login"
    if (BROWSER_PROFILE / "Default").exists() and not needs_person:
        if allow_window:
            log("先试自动登录，十几秒内就有结果…")
        try:
            return login_moodle(interactive=False, timeout=45, log=log)
        except LoginBusy:
            if not allow_window:
                raise
        except LoginFailed as e:
            if not allow_window:
                raise
            log(f"{e}，打开登录窗口…")
    elif not allow_window:
        raise LoginFailed("还没在登录窗口里登录过，没法自动登录")
    return login_moodle(interactive=True, log=log)


def sign_in(log=print, window: bool = False) -> dict:
    """用户主动要登录时用。本来就登录着就续一次期、不开浏览器（结果带 already）；window=True 一定开窗口。

    连不上 Moodle 时照常抛网络错误，不去开一个打不开网页的窗口。
    """
    if window:
        return login_moodle(interactive=True, log=log)
    try:
        left = MoodleClient().touch()
    except MoodleAuthError:
        return ensure_login(log=log)
    _mark_valid(left)
    return {"time_remaining": left, "already": True}


def session_ok() -> bool:
    try:
        MoodleClient().time_remaining()
        return True
    except (MoodleAuthError, OSError):
        return False

