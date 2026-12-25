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
        now, pages, opened, valid, shown = 0.0, [OKTA], [], False, 0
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
