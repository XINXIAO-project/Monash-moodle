"""登录流程：不白等、不重复开窗口、登录后状态马上正确。浏览器和 Moodle 都是假的。"""
import pytest

from woban import browser_login as B, cli, jobs, session_recovery as SR
from woban.local_state import file_lock
from woban.moodlelib import MoodleAuthError

OKTA = "https://monashuni.okta.com/app/x/sso/saml"
HOME = "https://learning.monash.edu/my/"


@pytest.fixture
def world(tmp_path, monkeypatch):
    """可以拨的钟、假浏览器和假 Moodle。"""
    class World:
        now, pages, opened, valid, shown, ticked = 0.0, [OKTA], [], False, 0, 0
        log: list[str] = []
    w = World()
    w.opened, w.log = [], []
    profile = tmp_path / "browser-profile"
    (profile / "Default").mkdir(parents=True)

    class Browser:
        def __init__(self, url, headless=False):
            w.opened.append("headless" if headless else "window")

        def page_urls(self):
            return w.pages(w.now) if callable(w.pages) else w.pages

        def cookies(self):
            return {"MoodleSession": "s"}

        def show(self):
            w.shown += 1

        def remember(self):
            w.ticked += 1

        def close(self):
            pass

    class Client:
        userid, jar = 1, {}

        def __init__(self, *a, **k):
            pass

        def time_remaining(self):
            if a_person_or_okta_is_needed():
                raise MoodleAuthError("expired")
            return 14400
        touch = time_remaining

    def a_person_or_okta_is_needed():
        return not w.valid and not (w.opened and HOME in Browser.page_urls(None))

    def sleep(s):
        w.now += s
    monkeypatch.setattr(B, "BROWSER_PROFILE", profile)
    monkeypatch.setattr(SR, "BROWSER_PROFILE", profile)
    monkeypatch.setattr(B, "Browser", Browser)
    monkeypatch.setattr(B, "MoodleClient", Client)
    monkeypatch.setattr(jobs, "MoodleClient", Client)
    monkeypatch.setattr(B, "save_cookies", lambda jar: None)
    monkeypatch.setattr(B, "_save_calendar_url", lambda c, log: None)
    monkeypatch.setattr(B.time, "sleep", sleep)
    monkeypatch.setattr(B.time, "monotonic", lambda: w.now)
    monkeypatch.setattr(jobs, "STATUS_FILE", tmp_path / "status.json")
    w.profile = profile
    return w


def test_background_try_gives_up_soon_after_okta_stops(world):
    with pytest.raises(B.LoginFailed, match="Okta"):
        B.login_moodle(interactive=False, timeout=45, log=world.log.append)
    assert B.OKTA_SETTLE < world.now < 15


def test_background_try_keeps_waiting_while_okta_is_still_moving(world):
    world.pages = lambda now: [HOME] if now > 30 else [f"{OKTA}?step={int(now // 6)}"]
    assert B.login_moodle(interactive=False, timeout=45, log=world.log.append)["time_remaining"] == 14400


def test_window_opens_at_once_when_okta_is_known_to_need_a_person(world):
    jobs.update_status({"session": {"state": "needs_login", "next_recovery_at": 9e9}})
    world.pages = lambda now: [HOME] if now > 5 else [OKTA]
    B.sign_in(log=world.log.append)
    assert world.opened == ["window"] and world.shown == 1
    session = jobs.read_status()["session"]
    assert session["state"] == "valid" and session["alive"] and "next_recovery_at" not in session


def test_automatic_sign_in_is_tried_first_otherwise(world):
    world.pages = lambda now: [HOME] if now > 20 else [OKTA]
    B.sign_in(log=world.log.append)
    assert world.opened == ["headless", "window"]


def test_keep_me_signed_in_is_ticked_only_in_a_window_the_user_sees(world):
    world.pages = lambda now: [HOME] if now > 20 else [OKTA]
    B.login_moodle(interactive=True, log=world.log.append)
    assert world.ticked > 1                                                         # 登录页是分几步出来的，每次都看一眼
    world.ticked, world.now = 0, 0.0
    with pytest.raises(B.LoginFailed):
        world.pages = [OKTA]
        B.login_moodle(interactive=False, log=world.log.append)
    assert world.ticked == 0


def test_one_sign_in_brings_the_others_back(world):
    """在专用窗口里登录过一次，Okta 就又认得它了：因为过期停着的那几样马上可以在后台再试，不用等冷却。"""
    jobs.update_status({"session": {"state": "needs_login", "next_recovery_at": 9e9}})
    before = B.time.time() - 1
    assert not B.okta_since(before)
    world.pages = ["https://ontrack.example.edu/home"]
    assert B.visit("https://ontrack.example.edu", lambda b, urls: urls, lambda found: "in", interactive=True, timeout=60, log=world.log.append) == "in"
    status = jobs.read_status()
    assert B.okta_since(before) and not B.okta_since(B.time.time() + 1)
    assert status["session"]["state"] == "expired" and status["session"]["next_recovery_at"] == 0
    world.pages, world.opened = [HOME], []
    assert SR.recover_now(world.log.append) == "valid" and world.opened == ["headless"]
    at = jobs.read_status()["okta_at"]
    B.login_moodle(interactive=False, log=world.log.append)                          # 后台自己登回去的不算，Okta 的时间没有变长
    assert jobs.read_status()["okta_at"] == at


def test_knowing_whether_okta_still_remembers_the_window(world):
    """还认得的时候，别的几样可以在后台先换一份新的登录。碰过壁，或者过了 6 小时，就不用再试了。"""
    assert B.okta_hours() is None                                                    # 从没登录过
    world.pages = [HOME]
    B.login_moodle(interactive=True, log=world.log.append)
    assert 0 <= B.okta_hours() < 0.1
    world.pages = [OKTA]
    with pytest.raises(B.LoginFailed):
        B.login_moodle(interactive=False, log=world.log.append)
    assert B.okta_hours() is None
    for hours, want in ((5.5, 5.5), (6.5, None)):
        jobs.update_status({"okta_at": B.time.time() - hours * 3600, "okta_gone_at": B.time.time() - 7 * 3600})
        assert B.okta_hours() == (want and pytest.approx(want, abs=0.01))


def test_background_tries_take_turns(world, monkeypatch):
    held = file_lock(world.profile.parent / "login-profile.lock", timeout=0)
    held.__enter__()
    world.pages, sleep = [HOME], B.time.sleep

    def wait(seconds):
        if world.now > 5:
            held.__exit__(None, None, None)
            monkeypatch.setattr(B.time, "sleep", sleep)
        sleep(seconds)
    monkeypatch.setattr(B.time, "sleep", wait)
    assert B.login_moodle(interactive=False, log=world.log.append)["time_remaining"] == 14400 and world.opened == ["headless"]


def test_already_signed_in_opens_nothing(world, capsys):
    world.valid = True
    assert cli.main(["login"]) == 0
    assert world.opened == [] and "本来就登录着" in capsys.readouterr().out
    world.pages = [HOME]
    assert cli.main(["login", "--window"]) == 0 and world.opened == ["window"]      # 明确要窗口时照开


def test_offline_says_so_instead_of_opening_a_blank_window(world, monkeypatch, capsys):
    import urllib.error

    def offline(self):
        raise urllib.error.URLError("no network")
    monkeypatch.setattr(B.MoodleClient, "touch", offline)
    assert cli.main(["login"]) == cli.EXIT_NETWORK
    assert world.opened == []


def test_second_window_is_refused_and_background_try_stays_out_of_the_way(world):
    folder = world.profile.parent
    jobs.update_status({"session": {"state": "expired"}})
    with file_lock(folder / "login-window.lock", timeout=0), file_lock(folder / "login-profile.lock", timeout=0):
        with pytest.raises(B.LoginBusy, match="已经开着"):
            B.login_moodle(interactive=True, log=world.log.append)
        assert SR.recover_now(world.log.append) == "busy"
    assert world.opened == [] and jobs.read_status()["session"] == {"state": "expired"}     # 没被改成“要登录”


def test_window_waits_for_a_background_try_to_finish(world, monkeypatch):
    held = file_lock(world.profile.parent / "login-profile.lock", timeout=0)
    held.__enter__()

    def say(text):
        world.log.append(text)
        if "等它结束" in text:
            held.__exit__(None, None, None)
    world.pages = [HOME]
    B.login_moodle(interactive=True, log=say)
    assert world.opened == ["window"] and any("等它结束" in t for t in world.log)
