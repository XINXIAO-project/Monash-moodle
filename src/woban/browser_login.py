"""专用登录窗口：用单独的浏览器配置目录打开 Moodle，登录完只从这个窗口里取 Moodle 的 cookie。

为什么这样做：
  * Monash 走 Okta SAML + MFA，命令行没法自己登录，只能让人在真浏览器里登。
  * 不去读日常 Chrome 的 cookie：那要钥匙串里的解密密钥，能解开所有网站的登录状态。
    这里用的是 BROWSER_PROFILE 这个独立目录，里面只有你在这个窗口里登录过的东西。
  * Moodle、OnTrack 和考勤走的是同一个 Okta，都在这里登录（见 visit）。登录一次以后，Okta 还认得
    这个窗口的时候（Monash 是 6 小时），哪一样过期了都能在后台（无界面）自己登回去；不认了才打开窗口让你登。
  * Okta 的登录是“关掉浏览器就作废”的那种 cookie，而这个窗口登录完就关。所以每次启动都要接着上次的来
    （RESUME），不然它每次都忘，每次都要 Okta Verify。登录页上的“保持登录”也替用户勾上（REMEMBER），
    而且要抢在用户点下一步之前（WATCH）：没勾着交上去，学校就不会记住这台电脑。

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
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

from .cdp import CDP, PipeCDP, WebSocketClosed, browser_executable
from .local_state import file_lock
from .moodlelib import BASE_URL, HOST, MoodleAuthError, MoodleClient, now_iso, save_cookies
from .paths import BROWSER, BROWSER_PROFILE, ensure_private_dir

KEEP = ("MoodleSession", "MOODLEID", "AWSALB", "AWSELB")   # 只留 Moodle 自己要的，别存一堆统计 cookie


OKTA = "okta.com"
OKTA_HOURS = 6          # Monash 的 Okta 登录一次管这么久，从输完密码和验证码算起，中间用不用都一样（2026-12 量过）
OKTA_SETTLE = 10        # 后台登录时，Okta 页面停住不动这么多秒，就是在等人输密码或 MFA
WAIT = 30               # 后台登录时，前面还有一个后台登录在用专用目录的话，最多等它这么多秒
RESUME = "--restore-last-session"        # 接着上次的来。不带它，浏览器一启动就把“关掉就作废”的 cookie 全删掉
CLOSED = "登录窗口被关掉了，没有完成登录。再试一次，登录好以后窗口会自己关"
# 登录页上的“保持登录”：勾了它，学校才会在浏览器关掉以后还记得这台电脑。用户自己又取消的话就随他，不再勾回去
REMEMBER = """(() => { const box = document.querySelector('input[type=checkbox][name=rememberMe]'), told = document.documentElement.dataset;
if (!box || box.dataset.woban || told.woban === 'no') return;
box.dataset.woban = 'yes'; if (!box.checked) box.click();
box.addEventListener('change', () => { told.woban = box.checked ? '' : 'no' }) })()"""
# 守着登录页，框一出来马上勾。用户名是浏览器替用户填好的，框出来不到一秒就交上去了，隔一会儿看一次赶不上
WATCH = """if (('.' + location.hostname).endsWith('.%s'))
new MutationObserver(() => %s).observe(document, {childList: true, subtree: true})"""
Found = TypeVar("Found")
Result = TypeVar("Result")


class LoginFailed(RuntimeError):
    pass


class LoginBusy(LoginFailed):
    """登录窗口已经开着，或者另一个程序正在用专用配置登录。"""


def find_browser() -> str | None:
    if BROWSER:
        return browser_executable(BROWSER)
    if sys.platform == "darwin":
        for app, exe in (("Google Chrome", "Google Chrome"), ("Microsoft Edge", "Microsoft Edge"),
                         ("Brave Browser", "Brave Browser"), ("Chromium", "Chromium")):
            for root in (Path("/Applications"), Path.home() / "Applications"):
                p = root / f"{app}.app" / "Contents" / "MacOS" / exe
                if p.exists():
                    return browser_executable(str(p))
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
    """一个能用 CDP 控制的浏览器（POSIX 走管道，Windows 走本机端口）。profile 不给就是专用登录窗口的配置目录。"""

    cdp: CDP | PipeCDP

    def __init__(self, url: str, headless: bool = False, profile: Path | None = None):
        exe = find_browser()
        if not exe:
            raise LoginFailed("没找到 Chrome / Edge / Brave。装一个 Chrome，或者用 monash config browser <路径> 指定浏览器程序")
        folder, self.resumes = profile or BROWSER_PROFILE, profile is None
        ensure_private_dir(folder)
        flags = ["--no-first-run", "--no-default-browser-check", "--disable-sync", "--window-size=1100,860", "about:blank"]
        if self.resumes:
            flags.insert(0, RESUME)
        if headless:
            flags.insert(0, "--headless=new")
        try:
            self._start(exe, folder, flags)
            self._open()
            if not headless:
                self.watch()
            self.go(url)
        except BaseException as e:
            self._release(force=True)
            if not isinstance(e, (OSError, RuntimeError, subprocess.SubprocessError)):
                raise
            raise LoginFailed("浏览器没能启动（如果这个专用窗口已经开着，先把它关掉再试）") from e

    def _start(self, exe: str, folder: Path, flags: list[str]) -> None:
        if os.name != "nt":
            # 不开端口：DevTools 走管道，登录窗口开着的时候本机别的程序也连不上它
            self.cdp = PipeCDP([exe, f"--user-data-dir={folder}", "--remote-debugging-pipe", *flags])
            self.proc = self.cdp.proc
            self.cdp.call("Browser.getVersion", timeout=30)
            return
        # Windows：随机端口，端口号写在配置目录里（只有自己能读）
        port_file = folder / "DevToolsActivePort"
        port_file.unlink(missing_ok=True)
        self.proc = subprocess.Popen([exe, f"--user-data-dir={folder}", "--remote-debugging-port=0", *flags],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and self.proc.poll() is None:
            lines = port_file.read_text(encoding="utf-8").split() if port_file.exists() else []
            if len(lines) >= 2:
                self.cdp = CDP(f"ws://127.0.0.1:{lines[0]}{lines[1]}")
                return
            time.sleep(0.2)
        raise LoginFailed("没有启动")

    def _open(self) -> None:
        """开一个空白页，别的页面都关掉：接着上次的来，上次留下的页面也会一起回来，和这次的抢着登录会互相打断。"""
        end = time.monotonic() + 10
        while not (old := self._pages()) and time.monotonic() < end:        # 它们和窗口是一起出来的，有了一个就都有了
            time.sleep(0.1)
        page = self.cdp.call("Target.createTarget", {"url": "about:blank"})["targetId"]
        self._drop(old)
        self.page = self.cdp.call("Target.attachToTarget", {"targetId": page, "flatten": True})["sessionId"]

    def watch(self) -> None:
        """以后在这一页里打开的登录页，“保持登录”的框一出来就勾上。self.page 断开就不管用了，所以一直连着。"""
        self.cdp.call("Page.enable", session_id=self.page)
        self.cdp.call("Page.addScriptToEvaluateOnNewDocument", {"source": WATCH % (OKTA, REMEMBER)}, session_id=self.page)

    def forget(self, host: str) -> None:
        """把这个网站的登录从窗口里拿掉。登录还没过期的话，网站直接就进去了，不会给新的。"""
        for cookie in self.all_cookies():
            if _under(f"https://{cookie['domain'].lstrip('.')}/", host):
                self.cdp.call("Network.deleteCookies", {k: cookie[k] for k in ("name", "domain", "path")}, session_id=self.page)

    def go(self, url: str) -> None:
        with contextlib.suppress(TimeoutError):                 # timeout=0：只发出去。它要等网页有了回应才答复，网慢的时候要好几秒
            self.cdp.call("Page.navigate", {"url": url}, timeout=0, session_id=self.page)

    def _pages(self) -> list[dict]:
        return [t for t in self.cdp.call("Target.getTargets").get("targetInfos", []) if t.get("type") == "page"]

    def _drop(self, pages: list[dict]) -> None:
        for page in pages:
            self.cdp.call("Target.closeTarget", {"targetId": page["targetId"]})

    def cookies(self) -> dict[str, str]:
        return {c["name"]: c["value"] for c in self.all_cookies()
                if _domain_matches(c.get("domain", "")) and c["name"].startswith(KEEP)}

    def all_cookies(self) -> list[dict]:
        """浏览器交出来的是所有网站的，调用方只挑自己那个网站的，别的不看也不留。"""
        return self.cdp.call("Storage.getCookies").get("cookies", [])

    def page_urls(self) -> list[str]:
        return [t.get("url", "") for t in self._pages()]

    def run(self, host: str, script: str) -> Any:
        """在停在 host（或者它下面）的那一页里跑一句 JS，返回它的值。没有这样的页面、页面正在跳转，都返回 None。"""
        for page in self._pages():
            if not _under(page.get("url", ""), host):
                continue
            session = self.cdp.call("Target.attachToTarget", {"targetId": page["targetId"], "flatten": True})["sessionId"]
            try:
                got = self.cdp.call("Runtime.evaluate", {"expression": script, "returnByValue": True}, session_id=session)
                return got.get("result", {}).get("value")
            except RuntimeError:
                return None
            finally:
                with contextlib.suppress(RuntimeError):
                    self.cdp.call("Target.detachFromTarget", {"sessionId": session})
        return None

    def remember(self) -> None:
        """登录页要是开在了另一个标签页里，watch 管不到，看见了再勾。"""
        self.run(OKTA, REMEMBER)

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
            if self.resumes and (old := self._pages()):          # 留一个空白页，下次接着来的时候不用再打开这次的
                self.cdp.call("Target.createTarget", {"url": "about:blank"})
                self._drop(old)
        except Exception:  # noqa: BLE001  窗口已经被用户关了
            pass
        try:
            self.cdp.call("Browser.close", timeout=5)
        except Exception:  # noqa: BLE001
            pass
        self._release()

    def _release(self, *, force: bool = False) -> None:
        # 启动到一半失败时，进程和连接可能只建好了一个。关掉连接后还要回收子进程。
        if (cdp := getattr(self, "cdp", None)) is not None:
            with contextlib.suppress(OSError):
                cdp.close()
        if (proc := getattr(self, "proc", None)) is None:
            return
        if not force:
            try:
                proc.wait(timeout=10)
                return
            except subprocess.TimeoutExpired:
                pass
        if proc.poll() is None:
            with contextlib.suppress(OSError):
                proc.kill()
        with contextlib.suppress(OSError, subprocess.TimeoutExpired):
            proc.wait(timeout=5)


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


def _under(url: str, host: str) -> bool:
    at = (urllib.parse.urlsplit(url).hostname or "").lower()
    return at == host or at.endswith("." + host)


def _on_okta(urls: list[str]) -> bool:
    return any(_under(u, OKTA) for u in urls)


@contextlib.contextmanager
def _one_at_a_time(interactive: bool, log):
    """专用配置目录同一时间只能给一个浏览器用。桌宠、AI 软件、终端和定时任务可能同时要登录，在这里排队。"""
    folder = BROWSER_PROFILE.parent
    with contextlib.ExitStack() as held:
        window = file_lock(folder / "login-window.lock", timeout=0.3 if interactive else 0)
        try:
            if interactive:
                held.enter_context(window)
            else:                             # 后台的只看一眼：有人正开着窗口就不试了，等多久说不准
                with window:
                    pass
        except TimeoutError:
            raise LoginBusy("登录窗口已经开着了，在那个窗口里登录就行") from None
        try:
            held.enter_context(file_lock(folder / "login-profile.lock", timeout=0 if interactive else WAIT))
        except TimeoutError:
            if not interactive:
                raise LoginBusy("另一个程序正在登录") from None
            log("后台正在试自动登录，等它结束就打开窗口…")
            try:
                held.enter_context(file_lock(folder / "login-profile.lock", timeout=60))
            except TimeoutError:
                raise LoginBusy("另一个程序正在登录，过一会儿再试") from None
        yield


def visit(url: str, look: Callable[[Browser, list[str]], Found | None], check: Callable[[Found], Result | None],
          *, interactive: bool, timeout: float, log=print, forget: str = "") -> Result:
    """在专用窗口里打开 url 登录。look 从浏览器里取要的东西，check 拿去验证；都有结果就登录好了，窗口关掉。

    interactive=False：在后台试一次，靠 Okta 还认得这个窗口。Okta 的页面停住不动就是要人来，马上放弃
    （调用方再决定要不要开窗口）。
    forget：先把这个网站的登录从窗口里拿掉再打开。登录还没过期、想提前换一份新的时候用（见 desk_services._early）。
    """
    with _one_at_a_time(interactive, log):
        browser = Browser("about:blank" if forget else url, headless=not interactive)
        if interactive:
            log("已打开登录窗口：在里面登录 Monash（Okta + MFA），登录成功后窗口会自动关闭。")
        started = settled = time.monotonic()
        seen: list[str] = []
        shown = False
        try:
            if forget:
                browser.forget(forget)
                browser.go(url)
            while time.monotonic() - started < timeout:
                time.sleep(1.5)
                try:
                    urls = browser.page_urls()
                    # Mac 上关掉最后一个窗口，Chrome 进程还在但没有页面了；这时再读 cookie 会报
                    # “Browser context management is not supported”，一样当成窗口被关掉
                    if interactive and not urls:
                        raise LoginFailed(CLOSED)
                    if interactive and not shown:
                        browser.show()
                        shown = True
                    if interactive and _on_okta(urls):
                        browser.remember()
                    found = look(browser, urls)
                except (WebSocketClosed, OSError, RuntimeError):
                    raise LoginFailed(CLOSED) from None
                if urls != seen:
                    seen, settled = urls, time.monotonic()
                if not interactive and _on_okta(urls) and time.monotonic() - settled > OKTA_SETTLE:
                    _okta_is_gone()
                    raise LoginFailed("自动登录不行（Okta 要重新输入密码或 MFA）")
                if found is not None and (result := check(found)) is not None:
                    if interactive:
                        _okta_is_back()
                    return result
            raise LoginFailed(f"等了 {timeout / 60:.0f} 分钟还没登录成功，窗口已关掉，可以再试一次" if interactive else "自动登录超时")
        finally:
            browser.close()


def _okta_is_back() -> None:
    """有人刚在专用窗口里登录过，Okta 又认得它了：别的几样要是因为登录过期停着，后台可以马上再试一次（见 okta_since）。"""
    from . import jobs
    session = jobs.read_status().get("session") or {}
    again = {"session": {**session, "state": "expired", "next_recovery_at": 0}} if session.get("state") == "needs_login" else {}
    jobs.update_status({"okta_at": time.time(), **again})


def _okta_is_gone() -> None:
    """后台试的时候 Okta 要人来：它已经不认得这个窗口了。"""
    from . import jobs
    jobs.update_status({"okta_gone_at": time.time()})


def okta_since(ts: float) -> bool:
    """这个时间以后，有没有人在专用窗口里登录过。"""
    from . import jobs
    return float(jobs.read_status().get("okta_at") or 0) > ts


def okta_hours() -> float | None:
    """Okta 还认得专用窗口的话，是几小时以前登录的。不认得了，或者还没登录过，返回 None。"""
    from . import jobs
    status = jobs.read_status()
    at, gone = (float(status.get(k) or 0) for k in ("okta_at", "okta_gone_at"))
    hours = (time.time() - at) / 3600
    return hours if at > gone and hours < OKTA_HOURS else None


def login_moodle(interactive: bool = True, timeout: float = 600, log=print) -> dict:
    """登录 Moodle 并保存 cookie。返回 {"userid", "time_remaining"}。interactive 见 visit。"""
    tried: dict[str, float] = {}     # 会话值 → 上次验证的时间；登录前的匿名会话也叫 MoodleSession

    def look(browser: Browser, urls: list[str]) -> dict[str, str] | None:
        jar = browser.cookies()
        session = jar.get("MoodleSession")
        if not session or not _on_moodle(urls) or time.monotonic() - tried.get(session, -99) < 6:
            return None
        tried[session] = time.monotonic()
        return jar

    def check(jar: dict[str, str]) -> dict | None:
        client = MoodleClient(dict(jar), persist=False)
        try:
            left = client.time_remaining()
        except MoodleAuthError:
            return None
        save_cookies(client.jar)
        _mark_valid(left)
        _save_calendar_url(client, log)
        return {"userid": client.userid, "time_remaining": left}
    return visit(f"{BASE_URL}/my/", look, check, interactive=interactive, timeout=timeout, log=log)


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

