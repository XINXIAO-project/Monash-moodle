"""从安伴点开的学校网页：开在安伴自己的窗口里，登录从安伴这边带过去。登录和网站都是编的。"""
import json
import os
import subprocess
import time

import pytest

from woban import attendance, attendance_auto, attendance_http, attendance_session, browser_login as B, jobs, moodlelib, ontrack, paths, site_window as W

MOODLE, SITE = moodlelib.BASE_URL, "https://ontrack.infotech.monash.edu"
prepare = W.prepare                         # conftest 把它换成了空的，免得别的测试真的去开浏览器


@pytest.fixture
def home(tmp_path, monkeypatch):
    """登录了 Moodle、别的都没接。put 里是每次往哪个目录放了哪些 cookie，started 是给用户开的窗口。"""
    class Home:
        folder, busy, put, started = tmp_path, set(), [], []
    h = Home()
    h.busy, h.put, h.started, settings = set(), [], [], {}

    class Browser:
        def __init__(self, url, headless=False, profile=None):
            assert url == "about:blank" and headless and profile is not None
            self.cdp, self.profile = self, profile
            assert (profile / "Default" / "Preferences").exists()

        def call(self, method, params):
            assert method == "Storage.setCookies"
            h.put.append((self.profile.name, params["cookies"]))

        def close(self):
            h.put.append((self.profile.name, "closed"))
    monkeypatch.setattr(W, "HOME", tmp_path)
    monkeypatch.setattr(W, "load_settings", lambda: {**paths.DEFAULTS, **settings})
    monkeypatch.setattr(W, "_running", lambda folder: folder.name in h.busy)
    monkeypatch.setattr(W, "find_browser", lambda: "browser")
    monkeypatch.setattr(W.subprocess, "Popen", lambda args, **kw: h.started.append(args))
    monkeypatch.setattr(B, "Browser", Browser)
    monkeypatch.setattr(ontrack, "load_stored_session", lambda: {"base_url": SITE, "auth_token": "never copied", "refresh_cookies": [
        {"name": n, "value": v, "domain": "ontrack.infotech.monash.edu", "path": "/", "expires": time.time() + 9999} for n, v in (("username", "someone"), ("refresh_token", "r1"))]})
    monkeypatch.setattr(attendance, "STATE_FILE", tmp_path / "attendance.json")
    monkeypatch.setattr(attendance_session, "STATUS_FILE", tmp_path / "attendance-status.json")
    monkeypatch.setattr(attendance_auto, "SESSION_FILE", tmp_path / "attendance-lifetime.json")
    monkeypatch.setattr(attendance_http, "keepalive", lambda: None)
    attendance.STATE_FILE.write_text(json.dumps({"cookies": [{"name": "StudentFedAuth", "value": "a1", "domain": "attendance.monash.edu.my"}], "origins": []}))
    h.settings = settings

    def sign_in(value):
        monkeypatch.setattr(moodlelib, "load_cookies", lambda: {"MoodleSession": value, "MOODLEID1_": "remembered name"})
    h.sign_in = sign_in
    sign_in("m1")
    return h


def names(cookies):
    return [c["name"] for c in cookies]


def test_only_the_sites_own_sign_ins_are_taken(home):
    assert list(W.logins()) == ["learning.monash.edu"]                                          # 没接上的不带
    home.settings.update(ontrack_enabled=True, attendance_enabled=True)
    got = W.logins()
    assert {site: names(c) for site, c in got.items()} == {"learning.monash.edu": ["MoodleSession"], "ontrack.infotech.monash.edu": ["username", "refresh_token"],
                                                           "attendance.monash.edu.my": ["StudentFedAuth"]}
    for cookie in (c for cookies in got.values() for c in cookies):
        assert cookie["secure"] and cookie["httpOnly"] and cookie["expires"] > time.time() and cookie["sameSite"] in ("Lax", "Strict")
        assert "domain" not in cookie and cookie["url"].startswith("https://")                 # 只给那一个网站，子域名也拿不到
    attendance_session.record("needs_login")
    assert "attendance.monash.edu.my" not in W.logins()                                         # 过期了的带过去也没用


@pytest.mark.parametrize("url, want", [
    (f"{MOODLE}/mod/assign/view.php?id=7", True), (SITE + "/home", False), ("https://edstem.org/au/dashboard", False), ("https://monashuni.okta.com/", False),
    ("http://learning.monash.edu/my/", False), ("https://learning.monash.edu.example.edu/", False), ("https://learning.monash.edu@example.edu/", False)])
def test_which_addresses_open_there(home, url, want):
    assert W.ours(url) is want
    home.settings["school_window"] = False
    assert not W.ours(url) and not W.open_page(url)


def test_the_sign_in_is_put_in_once_and_the_window_has_no_debugging_port(home):
    page = f"{MOODLE}/mod/assign/view.php?id=7"
    assert W.open_page(page) and W.open_page(page)
    assert [(where, names(what) if what != "closed" else what) for where, what in home.put] == [("pages-1", ["MoodleSession"]), ("pages-1", "closed")]        # 没变就不用再放
    assert len(home.started) == 2
    for args in home.started:
        assert args[0] == "browser" and args[-1] == page and f"--user-data-dir={home.folder / 'pages-1'}" in args
        assert not any("remote-debugging" in a or a.startswith("--headless") for a in args)
    kept = (home.folder / "pages-1" / W.KEPT).read_text(encoding="utf-8")
    assert "MoodleSession" in kept and "m1" not in kept                                         # 只记指纹，不记内容


def test_a_newer_sign_in_goes_into_the_next_window(home):
    """开着的窗口里换不了登录。安伴重新登录过以后，另开一个窗口，原来那个不去动它。"""
    page = f"{MOODLE}/my/"
    W.open_page(page)
    home.busy.add("pages-1")
    assert W.open_page(page) and len(home.put) == 2                                             # 还是那次登录：就在开着的窗口里开
    home.sign_in("m2")
    assert W.open_page(page) and home.put[2][0] == "pages-2" and home.put[2][1][0]["value"] == "m2"
    assert [next(a for a in args if "user-data-dir" in a)[-7:] for args in home.started] == ["pages-1", "pages-1", "pages-2"]
    prepare()
    assert (home.folder / "pages-2").exists()
    home.busy.clear()                                                                           # 都关掉了：回到第一个，多出来的目录删掉
    prepare()
    assert home.put[-2][0] == "pages-1" and home.put[-2][1][0]["value"] == "m2" and not (home.folder / "pages-2").exists()
    before = len(home.put)
    prepare()
    assert len(home.put) == before
    home.busy = {f"pages-{n}" for n in range(1, W.MOST + 1)}
    home.sign_in("m3")
    assert not W.open_page(page)                                                                # 太多都没关：用平时的浏览器


def test_a_disconnected_site_is_taken_out_again(home):
    home.settings["ontrack_enabled"] = True
    assert W.open_page(SITE + "/home") and names(home.put[0][1]) == ["MoodleSession", "username", "refresh_token"]
    home.settings["ontrack_enabled"] = False
    prepare()
    gone = [c for c in home.put[2][1] if c["expires"] < time.time()]
    assert names(gone) == ["username", "refresh_token"] and not any(c["value"] for c in gone) and all(c["url"] == SITE + "/" for c in gone)
    assert not W.open_page(SITE + "/home")


@pytest.mark.parametrize("why", ["usual browser", "signed out"])
def test_nothing_is_kept_when_the_window_is_not_used(home, monkeypatch, why):
    assert W.open_page(f"{MOODLE}/my/")
    home.busy.add("pages-1")
    if why == "signed out":
        monkeypatch.setattr(moodlelib, "load_cookies", lambda: (_ for _ in ()).throw(moodlelib.MoodleAuthError("not signed in")))
    else:
        home.settings["school_window"] = False
    prepare()
    assert (home.folder / "pages-1").exists()                                                   # 还开着，等用户自己关
    home.busy.clear()
    prepare()
    assert not (home.folder / "pages-1").exists() and len(home.put) == 2


def test_attendance_is_woken_up_first(home, monkeypatch):
    """考勤的登录几小时就过期：打开之前先看一眼，过期了在后台登回去；要本人登录的话用平时的浏览器。"""
    home.settings["attendance_enabled"] = True
    page, woken = attendance.ORIGIN + "/student/Units.aspx", []

    def expired():
        raise attendance.AttendanceAuthError("expired")

    def maintain(force):
        woken.append(force)
        attendance_session.record("needs_login" if len(woken) > 1 else "recovered")
    monkeypatch.setattr(attendance_session, "maintain", maintain)
    assert W.open_page(page) and not woken
    monkeypatch.setattr(attendance_http, "keepalive", expired)
    assert W.open_page(page) and woken == [True] and len(home.started) == 2
    assert not W.open_page(page) and len(home.started) == 2
    # 网站用着用着会换一份新的 cookie，还是同一次登录：开着的窗口接着用
    attendance_session.record("recovered")
    monkeypatch.setattr(attendance_http, "keepalive", lambda: None)
    home.busy.add("pages-1")
    attendance.STATE_FILE.write_text(json.dumps({"cookies": [{"name": "StudentFedAuth", "value": "a2", "domain": "attendance.monash.edu.my"}], "origins": []}))
    assert W.open_page(page) and "pages-1" in " ".join(home.started[-1])


def test_any_trouble_falls_back_to_the_usual_browser(home, monkeypatch):
    page = f"{MOODLE}/my/"

    def broken(*a, **k):
        raise B.LoginFailed("did not start")
    monkeypatch.setattr(B, "Browser", broken)
    assert not W.open_page(page) and not home.started and not (home.folder / "pages-1" / W.KEPT).exists()
    prepare()                                                                                   # 在后台准备也不出声
    monkeypatch.setattr(W, "find_browser", lambda: None)
    assert not W.open_page(page)
    monkeypatch.setattr(moodlelib, "load_cookies", lambda: (_ for _ in ()).throw(moodlelib.MoodleAuthError("not signed in")))
    assert W.logins() == {} and not W.ours(page)


def test_knowing_whether_a_window_is_open(tmp_path):
    assert not W._running(tmp_path)
    if os.name == "nt":
        (tmp_path / "lockfile").touch()
        assert W._running(tmp_path)
        return
    lock = tmp_path / "SingletonLock"
    lock.symlink_to(f"some-host.local-{os.getpid()}")
    assert W._running(tmp_path)
    lock.unlink()
    gone = subprocess.Popen(["true"])
    gone.wait()
    lock.symlink_to(f"some-host.local-{gone.pid}")                                              # 浏览器意外退出，锁还留着
    assert not W._running(tmp_path)


# ---------------------------------------------------------------- 真的浏览器

@pytest.fixture
def real(monkeypatch, tmp_path):
    """这台电脑上真的浏览器，用临时目录，不联网。CI 上第一次启动可能很慢，起不来就跳过。"""
    from test_security import _real_chromium
    exe = B.find_browser() if os.name == "nt" else _real_chromium()
    if not exe:
        pytest.skip("no browser here")
    if os.name != "nt":
        pipe = B.PipeCDP
        extra = ["--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage", "--use-mock-keychain", "--password-store=basic"]
        monkeypatch.setattr(B, "PipeCDP", lambda argv: pipe([argv[0], *extra, *argv[1:]]))
    monkeypatch.setattr(B, "find_browser", lambda: exe)
    monkeypatch.setattr(B, "BROWSER_PROFILE", tmp_path / "browser-profile")

    started = []

    def start(url="about:blank", profile=None):
        for _ in range(3):
            try:
                started.append(B.Browser(url, headless=True, profile=profile))
                return started[-1]
            except B.LoginFailed:
                time.sleep(1)
        pytest.skip("the browser did not start")
    yield start
    for b in started:                                                                           # 测试中途失败了，也不能留一个浏览器开着
        if b.proc.poll() is None:
            b.close()


def test_a_session_sign_in_survives_closing_the_login_window(real, tmp_path):
    """Okta 的登录是“关掉浏览器就作废”的 cookie。登录窗口每次用完就关，下次打开它得还在，不然每次都要 Okta Verify。"""
    cookie = {"name": "idx", "value": "made up", "url": "https://okta.example.edu/", "secure": True, "httpOnly": True}
    for profile, stays in ((None, True), (tmp_path / "other", False)):                          # 对照：不接着上次的来，它就没了
        b = real(profile=profile)
        b.cdp.call("Storage.setCookies", {"cookies": [cookie]})
        assert [c["session"] for c in b.all_cookies()] == [True]
        b.close()
        b = real(profile=profile)
        assert [c["name"] for c in b.all_cookies()] == (["idx"] if stays else [])
        # 旧标签关闭后，新标签的网址可能还没从空字符串变成 about:blank。
        for _ in range(100):
            urls = b.page_urls()
            if urls == ["about:blank"]:
                break
            time.sleep(0.05)
        assert urls == ["about:blank"]
        b.close()


@pytest.fixture
def site(monkeypatch):
    """这台电脑上的一个网页，当成学校的登录页。site(html) 返回它的网址。"""
    import http.server
    import threading
    monkeypatch.setattr(B, "OKTA", "127.0.0.1")
    servers = []

    def serve(html):
        class Page(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(html.encode())

            def log_message(self, *a):
                pass
        servers.append(http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page))
        threading.Thread(target=servers[-1].serve_forever, daemon=True).start()
        return f"http://127.0.0.1:{servers[-1].server_port}/"
    yield serve
    for server in servers:
        server.shutdown()


@pytest.mark.parametrize("watched", [True, False])
def test_keep_me_signed_in_is_ticked_until_the_user_unticks_it(real, site, watched):
    page = site("<form><input type=password><input type=checkbox name=rememberMe><input type=checkbox name=other></form>")
    b, ticked = real(), "[...document.querySelectorAll('[type=checkbox]')].map(x => x.checked)"
    if watched:                                                                                 # 给用户看的窗口：不用等谁来看一眼
        b.watch()
    b.go(page)
    for _ in range(50):
        if b.run("127.0.0.1", ticked):
            break
        time.sleep(0.1)
    assert b.run("127.0.0.1", ticked) == [watched, False] and b.run("okta.com", ticked) is None
    for _ in range(3):
        b.remember()
        assert b.run("127.0.0.1", ticked) == [True, False]
    b.run("127.0.0.1", "document.querySelector('[name=rememberMe]').click()")                   # 用户自己取消
    b.remember()
    assert b.run("127.0.0.1", ticked) == [False, False]
    b.run("127.0.0.1", "document.querySelector('form').innerHTML = document.querySelector('form').innerHTML")            # 登录页换到下一步，框重新画了
    b.remember()
    assert b.run("127.0.0.1", ticked) == [False, False]


# 和学校的登录页一样：框过一会儿才出来，用户名是浏览器填好的，马上就交上去了。交的是页面自己记着的，不是框看上去的样子
SIGN_IN = """<body><script>
const show = (html, then) => setTimeout(() => { document.body.innerHTML = html; then() }, 300);
show('<input name=identifier value="made up"><input type=checkbox name=rememberMe>', () => {
  let kept = false;
  document.querySelector('[name=rememberMe]').addEventListener('change', e => { kept = e.target.checked });
  show('<input type=password>', () => { document.title = 'sent ' + kept });
});</script>"""


def test_keep_me_signed_in_is_ticked_before_the_form_is_sent(real, site, monkeypatch, tmp_path):
    """没勾着交上去，学校就不会记住这台电脑，下次登录又要 Okta Verify。"""
    class Unseen(B.Browser):                                                                    # 给用户看的那种窗口，只是不显示出来
        def _start(self, exe, folder, flags):
            super()._start(exe, folder, ["--headless=new", *flags])

        def show(self):
            pass
    real().close()                                                                              # 这台电脑的浏览器起不来的话，在这里跳过
    monkeypatch.setattr(B, "Browser", Unseen)
    monkeypatch.setattr(jobs, "STATUS_FILE", tmp_path / "status.json")
    assert B.visit(site(SIGN_IN), lambda b, urls: b.run("127.0.0.1", "document.title") or None, lambda title: title,
                   interactive=True, timeout=60, log=lambda *_: None) == "sent true"


def test_forgetting_one_site_leaves_the_others_alone(real):
    """提前换一份新的登录之前，先把那个网站的旧登录从窗口里拿掉。Okta 的要留着，不然就要用户本人登录了。"""
    b = real()
    b.cdp.call("Storage.setCookies", {"cookies": [
        {"name": "app", "value": "made up", "url": "https://classes.example.edu/"}, {"name": "wide", "value": "made up", "domain": ".classes.example.edu", "path": "/student"},
        {"name": "app", "value": "made up", "url": "https://other-classes.example.edu/"}, {"name": "idx", "value": "made up", "url": "https://okta.example.edu/"}]})
    assert len(b.all_cookies()) == 4
    b.forget("classes.example.edu")
    assert sorted(c["domain"] for c in b.all_cookies()) == ["okta.example.edu", "other-classes.example.edu"]


def test_the_sign_in_really_gets_into_the_window(real, monkeypatch, tmp_path):
    """放进去以后关掉再开，还在；网站断开以后，真的拿掉了。"""
    monkeypatch.setattr(W, "HOME", tmp_path)
    monkeypatch.setattr(W, "load_settings", lambda: paths.DEFAULTS)
    have = {"learning.monash.edu": [W._cookie(MOODLE, "MoodleSession", "m1")], "ontrack.infotech.monash.edu": [W._cookie(SITE, "refresh_token", "r1", sameSite="Strict")]}
    monkeypatch.setattr(W, "logins", lambda: have)
    assert W._ready("learning.monash.edu") == tmp_path / "pages-1" and not W._running(tmp_path / "pages-1")
    b = real(profile=tmp_path / "pages-1")
    assert W._running(tmp_path / "pages-1") or os.name != "nt"                                  # 后台的浏览器在别的系统上不一定留锁
    got = {c["name"]: c for c in b.all_cookies()}
    b.close()
    assert {n: (c["value"], c["domain"], c["path"], c["secure"], c["httpOnly"], c["sameSite"], c["session"]) for n, c in got.items()} == {
        "MoodleSession": ("m1", "learning.monash.edu", "/", True, True, "Lax", False), "refresh_token": ("r1", "ontrack.infotech.monash.edu", "/", True, True, "Strict", False)}
    del have["ontrack.infotech.monash.edu"]
    W._ready("learning.monash.edu")
    b = real(profile=tmp_path / "pages-1")
    assert [c["name"] for c in b.all_cookies()] == ["MoodleSession"]
    b.close()
    prefs = json.loads((tmp_path / "pages-1" / "Default" / "Preferences").read_text(encoding="utf-8"))
    assert prefs["translate_blocked_languages"] == ["en"]                                       # 浏览器认得，没有当成坏文件扔掉
