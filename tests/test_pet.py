"""桌宠：提醒规则、画面；有图形桌面时再真的开一次窗口。"""
import sys
import time
import types
from datetime import datetime, timezone

import pytest

from woban import cli, desk, pet, pet_alerts as A, pet_art, todo
from woban.keepalive_service import windowless
from woban.pet_moves import PACKS

NOON = datetime(2026, 9, 14, 12).timestamp()
H = 3600


@pytest.fixture(autouse=True)
def no_lock_left_behind():
    yield
    pet.LOCK_FILE.unlink(missing_ok=True)


def due(hours, kind="due", **extra):
    return {"id": 1, "course": "FIT2102", "activity": "Assignment 1", "kind": kind, "due_ts": NOON + hours * H, **extra}


def test_each_deadline_is_announced_once_per_stage():
    seen: dict = {}
    data = {"due": [due(60)]}
    said = [bool(A.pick(A.alerts(data, NOON + h * H), seen, NOON + h * H)[0]) for h in (0, 1, 46, 47, 57.5, 58, 61)]
    assert said == [True, False, True, False, True, False, False]


def test_only_work_to_hand_in_counts_as_a_deadline():
    for kind in ("opens", "grading due", "event", "course"):
        assert A.alerts({"due": [due(2, kind)]}, NOON) == [] and A.mood({"due": [due(2, kind)]}, NOON) == "calm"
    for kind in ("due", "closes", "cut-off date", None):
        assert A.alerts({"due": [due(2, kind)]}, NOON)


def test_a_draft_is_chased_more_often_as_the_due_date_comes_closer():
    a = {"cmid": 7, "course": "FIT2102", "name": "Essay", "due_ts": NOON + 100 * H, "url": "https://example.edu/a"}
    data, seen, said = {"drafts": [a], "due": [{**due(100), "state": "draft"}], "possibly_missing": [a]}, {}, []
    for half in range(0, 2 * (100 + 24 * 9)):
        at = NOON + half * H / 2
        item, more = A.pick(A.alerts(data, at, "en"), seen, at, muted=False)
        if item:
            assert item["key"].startswith("draft:") and item["action"] == "submit" and not more        # 不再另外报截止和漏交
            said.append(half / 2 - 100)
    before = [-x for x in said if x < 0]
    assert before[0] == 100 and {24, 3, 2, 1, .5} <= set(before) and len(before) >= 6
    after = [x for x in said if x >= 0]
    assert after[:2] == [0, 1]                                               # 夜里只说头三个小时的
    assert 6 <= len(after) <= len(A.LATE) and max(after) < 24 * 7             # 一周以后不再催
    assert A.mood(data, NOON) == "alert" and A.mood(data, NOON + 90 * H) == "urgent" and A.mood(data, NOON + 110 * H) == "urgent"
    assert A.alerts({"drafts": [{**a, "due_ts": None}]}, NOON, "en")[0]["note"] == "Still a draft, not submitted"
    assert "3 h left" in A.alerts({"drafts": [a]}, NOON + 97 * H, "en")[0]["note"] and "Past due" in A.alerts({"drafts": [a]}, NOON + 101 * H, "en")[0]["note"]


def test_submitted_work_is_not_announced():
    data = {"due": [{**due(2), "state": "submitted"}]}
    assert A.alerts(data, NOON) == [] and A.mood(data, NOON) == "calm" and A.to_do(data, NOON) == []


def test_old_replies_to_posts_of_others_are_not_counted():
    stamp = lambda days: datetime.fromtimestamp(NOON - days * 24 * H, timezone.utc).isoformat()  # noqa: E731
    r = [{"ref": "1", "last": stamp(1)}, {"ref": "2", "last": stamp(60)}, {"ref": "3", "last": stamp(60), "mine_or_watched": True}, {"ref": "4"}]
    new, old = A.replies({"ed_unread_replies": r}, NOON)
    assert [x["ref"] for x in new] == ["1", "3", "4"] and [x["ref"] for x in old] == ["2"]


def test_most_urgent_comes_first_and_the_rest_are_counted():
    data = {"due": [due(60, id=1), due(2, id=2, activity="Quiz")], "possibly_missing": [{"cmid": 5, "course": "ENG1014", "name": "Lab", "due_ts": NOON - H}],
            "ed_unread_replies": [{"ref": "FIT2102#4", "title": "mine", "new": 2, "mine_or_watched": True},
                                  {"ref": "FIT2102#5", "title": "other", "new": 9, "mine_or_watched": False}],
            "changes": [{"kind": "deadline_changed", "at": "x", "course": "ETW1001", "title": "Essay"}, {"kind": "file_added", "title": "f"}],
            "update": {"version": "9", "important": True}}
    found = A.alerts(data, NOON, "en")
    assert [f["title"] for f in found] == ["Quiz", "Lab", "Assignment 1", "Essay", "Important update 9", "mine"]
    assert found[4]["action"] == "settings"                 # 不能自己装的那种，去设置里看怎么更新
    seen: dict = {}
    assert A.pick(found, seen, NOON)[1] == 5 and A.pick(found, seen, NOON) == (None, 0)


def test_night_and_mute_keep_only_the_last_three_hours_and_tell_the_rest_later():
    night = datetime(2026, 9, 14, 23, 30).timestamp()
    later = {"due": [{**due(0), "due_ts": night + 20 * H}]}
    seen: dict = {}
    assert A.pick(A.alerts(later, night), seen, night) == (None, 0) and not seen
    assert A.pick(A.alerts(later, night + 9 * H), seen, night + 9 * H)[0]
    assert A.pick(A.alerts({"due": [{**due(0), "due_ts": night + H}]}, night), {}, night)[0]
    assert A.pick(A.alerts({"due": [due(20)]}, NOON), {}, NOON, muted=True) == (None, 0)
    assert A.mood({"due": []}, night) == "sleep"


def test_expired_login_is_recognised_from_the_real_todo_notes(monkeypatch):
    from woban import features
    monkeypatch.setattr(features, "load_calendar_url", lambda: None)
    data = todo.build(None, [])
    assert A.signed_out(data) and A.mood(data, NOON) == "lost"
    seen: dict = {}
    assert A.pick(A.alerts(data, NOON), seen, NOON)[0]["key"] == "login"
    A.pick([], seen, NOON)                                  # 登录好了
    assert A.pick(A.alerts(data, NOON), seen, NOON)[0]["key"] == "login"


def test_moods_and_time_left():
    assert A.mood(None, NOON) == "calm" and A.mood({"due": [due(20)]}, NOON) == "urgent"
    assert A.mood({"due": [due(70)]}, NOON) == "alert" and A.mood({"possibly_missing": [{}]}, NOON) == "alert"
    assert [A.left(s, "en") for s in (90, 2.9 * H, 47 * H, 50 * H)] == ["1 min", "2 h", "47 h", "2 days"]
    assert set(A.WORDS["zh"]) == set(A.WORDS["en"]) and set(pet.TEXT["zh"]) == set(pet.TEXT["en"])
    assert set(pet.SIZE_LABELS) == set(pet.TEXT)
    assert all(len(labels) == len(pet.SIZES) for labels in pet.SIZE_LABELS.values())
    assert pet.when(NOON + 24 * H, NOON, "zh") == "明天 12:00" and pet.when(NOON + 72 * H, NOON, "en") == "17 Sep 12:00"


def test_state_survives_damage():
    pet.STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    for text in ("not json", "[]", '{"size": 99, "seen": 3, "other": 1}'):
        pet.STATE_FILE.write_text(text, encoding="utf-8")
        state = pet.load_state()
        assert state["size"] == 3 and state["seen"] == {} and "other" not in state
    pet.STATE_FILE.unlink()


def test_materials_only_has_no_pet(monkeypatch, capsys):
    monkeypatch.setattr(pet, "load_settings", lambda: {"materials_only": True})
    assert pet.problem() and pet.main([]) == 1
    monkeypatch.setattr(cli, "load_settings", lambda: {"materials_only": True})
    assert cli.main(["pet"]) == 1 and "只导课程资料模式" in capsys.readouterr().err


def test_stop_when_not_running(capsys):
    assert cli.main(["pet", "stop"]) == 0 and "没开" in capsys.readouterr().out
    assert not pet.STOP_FILE.exists()


@pytest.fixture
def window(monkeypatch):
    if pet.problem():
        pytest.skip("No desktop")
    pet.DATA_DIR.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(pet, "presenting", lambda: False)
    monkeypatch.setattr(pet, "idle", lambda: 0.0)
    monkeypatch.setattr(A, "quiet_now", lambda now: False)

    def failed(kind, value, trace):
        raise value
    monkeypatch.setattr(pet.errors, "note", failed)              # 桌宠自己记下来就接着走，测试里要看得见
    now = time.time()
    data = {"due": [{"id": 1, "course": "FIT2102", "activity": "Quiz", "kind": "due", "due_ts": now + 2 * H, "url": "https://example.edu"}],
            "possibly_missing": [{"cmid": 2, "course": None, "name": "Lab", "due_ts": None}], "notes": ["Moodle 会话失效"]}
    try:
        p = pet.Pet(lambda: data, lang="en", dark=False)
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"No desktop: {type(e).__name__} {e}")
    monkeypatch.setattr(pet, "never_synced", lambda: False)      # 除了讲第一次用的那几条，都当作已经用起来了
    p.new = False
    p.place(200, 400)
    yield p
    try:
        p.root.destroy()
    except Exception:  # noqa: BLE001
        pass
    pet.STATE_FILE.unlink(missing_ok=True)


def test_window_releases_images_and_menu_variables_before_tk_goes_away(window, monkeypatch):
    import weakref
    p = window
    monkeypatch.setattr(p.tk.Menu, "tk_popup", lambda *args: None)
    p.menu(types.SimpleNamespace(x_root=210, y_root=410))
    variables = [weakref.ref(var) for var in [*p.vars, p.size_var]]
    p.draw()
    images = [weakref.ref(image) for image in p.images.values()]
    assert images and p.label.image is not None
    p.root.destroy()
    assert all(ref() is None for ref in images)
    assert all(ref() is None for ref in variables)


def test_opening_the_menu_again_releases_the_previous_one(window, monkeypatch):
    p = window
    monkeypatch.setattr(p.tk.Menu, "tk_popup", lambda *args: None)
    for _ in range(4):
        p.menu(types.SimpleNamespace(x_root=210, y_root=410))
    assert len([item for item in p.root.winfo_children() if isinstance(item, p.tk.Menu)]) == 1


def test_window_start_is_retried(monkeypatch):
    monkeypatch.setattr(pet.time, "sleep", lambda s: None)
    calls = []

    def flaky():
        calls.append(1)
        if len(calls) < 3:
            raise RuntimeError
        return "window"
    assert pet.open_window(types.SimpleNamespace(Tk=flaky, TclError=RuntimeError)) == "window"
    with pytest.raises(RuntimeError):
        pet.open_window(types.SimpleNamespace(Tk=lambda: (_ for _ in ()).throw(RuntimeError()), TclError=RuntimeError))


def _texts(widget):
    out = [widget.cget("text")] if "text" in widget.keys() else []
    return out + [t for child in widget.winfo_children() for t in _texts(child)]


def test_pet_tells_then_shows_the_list_and_remembers_where_it_was(window):
    p = window
    p.inbox.put(p.fetcher())
    p.receive()
    assert "Quiz" in _texts(p.bubble) and "2 more, click me to see them" in _texts(p.bubble)
    click = types.SimpleNamespace(x_root=210, y_root=410)
    p.press(click)
    p.release(click)
    assert p.bubble is None and {"Quiz", "Lab", "May not be in"} <= set(_texts(p.card)) and p.mood() == "happy"
    p.press(click)
    p.pull(types.SimpleNamespace(x_root=250, y_root=440))
    p.release(click)
    assert p.card and (p.x, p.y) == (240, 430) and pet.load_state()["x"] == 240      # 拖动不算点击
    p.press(click)
    p.release(click)
    assert p.card is None


def test_failed_check_keeps_the_last_list_and_the_pet(window):
    p = window
    p.data, p.checked = p.fetcher(), time.time()
    p.busy = True
    p.inbox.put(OSError("offline"))
    p.receive()
    assert p.failed and not p.busy and p.data
    p.close("bubble")
    p.show_card()
    assert any(t.startswith("Checked at") for t in _texts(p.card))


def test_a_failed_check_is_tried_again_soon(window, monkeypatch):
    p, waits = window, []
    monkeypatch.setattr(p, "later", lambda name, ms, fn: waits.append(ms // 1000) if name == "refresh" else None)

    def check(got):
        p.inbox.put(got)
        p.receive()
    for _ in range(6):                                                            # 电脑刚开机，网络还没通
        check(OSError("offline"))
    assert waits == [20, 40, 80, 160, 300, 300]
    check({"due": []})
    check(OSError("offline"))
    assert waits[6:] == [20]


def test_a_check_cut_off_halfway_is_not_a_quiet_week(monkeypatch):
    from woban import features, mcp_server
    from woban.moodlelib import MoodleError

    def broken(*a, **k):
        raise MoodleError("reset")
    monkeypatch.setattr(features, "due", broken)
    monkeypatch.setattr(features, "assignments", lambda c, course: [])
    monkeypatch.setattr(features, "headlines", lambda c, course, since: [])
    monkeypatch.setattr(mcp_server, "study_todo", lambda: todo.build(object(), []))
    monkeypatch.setattr(pet, "read_ed", lambda: None)
    with pytest.raises(ConnectionError):
        pet.fetch()
    monkeypatch.setattr(features, "due", lambda *a, **k: [])
    assert pet.fetch()["due"] == []


def test_pet_stays_on_screen_and_hides_while_presenting(window):
    p = window
    p.place(10 ** 6, -10 ** 6)
    left, top, right, bottom = p.area()
    assert p.x == right - p.w and p.y == top
    p.show_card()
    p.hide(True)
    assert p.card is None and p.root.state() == "withdrawn"
    p.hide(False)
    assert p.root.state() == "normal"
    pet.STOP_FILE.write_text("", encoding="utf-8")
    p.tick()
    assert not pet.STOP_FILE.exists()


def test_the_place_survives_a_screen_that_comes_and_goes(window, monkeypatch):
    p, screens = window, [(0, 0, 4000, 2000)]
    monkeypatch.setattr(p, "area", lambda: screens[0])
    monkeypatch.setattr(pet, "screen_at", lambda x, y: None)

    def look():
        p.step = 3
        p.tick()
        return p.x, p.y
    look()
    p.place(3000, 900)
    p.remember()
    screens[0] = (0, 0, 1000, 800)                                                # 拔掉了右边的显示器，或者开机时它还没亮
    assert look() == (1000 - p.w, 800 - p.h)
    screens[0] = (0, 0, 4000, 2000)
    assert look() == (3000, 900)
    screens[0] = (0, 0, 1000, 800)
    look()
    p.quit()
    assert (pet.load_state()["x"], pet.load_state()["y"]) == (3000, 900)


def test_right_click_menu(window, monkeypatch):
    p, shown = window, []
    monkeypatch.setattr(p.tk.Menu, "tk_popup", lambda self, x, y: shown.append(self))
    p.menu(types.SimpleNamespace(x_root=210, y_root=410))
    m = shown[0]
    items = {m.entrycget(i, "label"): i for i in range(m.index("end") + 1) if m.type(i) != "separator"}
    assert list(items) == ["Check now", "Sync files", "Do not disturb today", "Stay on top", "Start with the computer", "Size", "Looks and moves", "Rename", "Quit"]
    m.invoke(items["Start with the computer"])
    assert p.startup.is_on()
    m.invoke(items["Start with the computer"])
    assert not p.startup.is_on()
    pages = []
    monkeypatch.setattr(p, "go", pages.append)
    monkeypatch.setattr(p.startup, "turn", lambda on: "start_failed")
    m.invoke(items["Start with the computer"])
    assert pages == ["/settings?said=start_failed"]
    m.invoke(items["Do not disturb today"])
    m.invoke(items["Stay on top"])
    saved = pet.load_state()
    assert saved["mute_until"] > time.time() and saved["top"] is False
    feet = p.y + p.h
    p.size_var.set(5)
    p.set_size()
    assert pet.load_state()["size"] == 5 and p.y + p.h == feet
    assert "Minimise to the hidden icons" not in items                               # 没有图标的系统上，藏起来就找不到了
    m.invoke(items["Quit"])
    with pytest.raises(p.tk.TclError):
        p.root.state()


def test_pet_walks_and_stops_at_the_edge(window):
    p = window
    p.data = {"due": []}
    p.state["still"], p.next_move = [pack for pack in PACKS if pack != "walk"], 0
    p.tick()
    assert p.x != 200 and p.walk_until > time.time() and p.move is None
    p.direction, p.walk_until = 1, time.time() + 9
    p.place(p.area()[2], 400)
    p.tick()
    assert p.walk_until == 0


@pytest.mark.skipif(sys.platform != "win32", reason="Windows 才有控制台窗口")
def test_pet_never_opens_a_console_window(tmp_path, monkeypatch):
    # uv 环境里的 pythonw.exe 也带黑窗口；关掉那个窗口桌宠就会退出
    import ctypes
    import subprocess
    out = tmp_path / "window.txt"
    probe = [sys.executable, "-c", "import ctypes,pathlib;k=ctypes.windll;h=k.kernel32.GetConsoleWindow();"
             f"pathlib.Path({str(out)!r}).write_text(str(bool(h and k.user32.IsWindowVisible(h))))"]
    monkeypatch.setattr(pet, "command", lambda: probe)
    monkeypatch.setattr(pet, "running", lambda: False)

    def result():
        end = time.monotonic() + 15
        while time.monotonic() < end:
            if out.exists() and out.read_text():
                text = out.read_text()
                out.unlink()
                return text
            time.sleep(0.05)
    assert ctypes.windll and pet.start() and result() == "False"
    subprocess.run(windowless(probe, wait=False), check=True, timeout=15)
    assert result() == "False"


def test_expired_login_is_noticed_even_when_the_calendar_link_is_empty(monkeypatch):
    from woban import features
    monkeypatch.setattr(features, "load_calendar_url", lambda: "https://example.edu/calendar")
    monkeypatch.setattr(features, "fetch_ical", lambda url: "BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n")
    data = todo.build(None, [])
    assert data["due"] == [] and A.signed_out(data)


class FakeTask:
    """代替登录、同步的子进程：code 是 None 表示还没做完。"""

    def __init__(self):
        self.code, self.on, self.started = None, False, 0.0

    def running(self):
        return self.on

    def start(self, gently=False):
        if self.on:
            return False
        self.on, self.code = True, None
        return True

    def finish(self, code):
        self.on, self.code = False, code


def test_sign_in_from_the_pet(window, monkeypatch):
    p, fetched = window, []
    p.desk.login = task = FakeTask()
    monkeypatch.setattr(p, "refresh", lambda: fetched.append(1))
    p.data, p.checked = {"due": [], "notes": ["Moodle 会话失效"]}, time.time()
    p.show_card()
    shown = _texts(p.card)
    assert "Sign in to Moodle" in shown and pet.TEXT["en"]["none"] not in shown      # 没登录时不能说没有要交的
    p.sign_in()
    p.check_tasks()
    assert task.on and "Opening the sign-in window" in _texts(p.bubble)
    p.sign_in()
    assert "Already signing in" in _texts(p.bubble)                                   # 不会开两个窗口
    p.show_card()
    assert "Sign in to Moodle" not in _texts(p.card)
    assert not fetched
    task.finish(desk.FAILED)
    p.check_tasks()
    assert {"Not signed in", "Sign in to Moodle"} <= set(_texts(p.bubble)) and not fetched
    p.sign_in()
    p.check_tasks()
    task.finish(0)
    p.check_tasks()
    assert "Signed in" in _texts(p.bubble) and fetched == [1] and p.mood() == "happy"


def test_sync_from_the_pet(window, monkeypatch):
    p, opened = window, []
    p.desk.syncing = task = FakeTask()
    monkeypatch.setattr(p.desk, "open", opened.append)
    monkeypatch.setattr(p, "refresh", lambda: None)
    p.sync()
    p.check_tasks()
    assert task.on and "Syncing your files" in _texts(p.bubble)
    p.sync()
    assert opened == ["/sync"]                                                        # 已经在同步，就给他看进度
    task.finish(desk.PARTIAL)
    p.check_tasks()
    assert "Some things did not sync" in _texts(p.bubble)
    p.sync()
    p.check_tasks()
    task.finish(0)
    p.check_tasks()
    assert "Sync finished" in _texts(p.bubble) and p.mood() == "happy"


def test_every_part_opens_from_the_card(window, monkeypatch):
    p, opened = window, []
    monkeypatch.setattr(p.desk, "open", opened.append)
    p.data = {"due": []}
    p.show_card()
    assert {"To do", "Files", "Search", "Ed ↗", "Grades", "Settings"} <= set(_texts(p.card))
    import webbrowser
    sites = []
    monkeypatch.setattr(webbrowser, "open", sites.append)
    for _, path in pet.PAGES:
        if path != "grades":
            p.go(path)
    assert opened == ["/todo", "/", "/search", "/settings"] and p.card is None
    assert sites == ["https://edstem.org/au/dashboard"]                               # 直接去原来的网站


def _click(p, inside, words):
    """点一下卡片上写着这几个字的地方。"""
    found = [w for w in _every(inside) if "text" in w.keys() and w.cget("text") == words]
    assert found, words
    p.root.update()
    found[0].event_generate("<Button-1>")
    p.root.update()


def _every(widget):
    return [widget, *(w for child in widget.winfo_children() for w in _every(child))]


def test_the_numbers_on_the_card_can_be_clicked(window, monkeypatch):
    import webbrowser
    p, opened = window, []
    monkeypatch.setattr(p.desk, "open", opened.append)
    monkeypatch.setattr(webbrowser, "open", opened.append)
    post = {"ref": "FIT2102#1", "title": "Post", "new": 1, "mine_or_watched": True, "url": "https://edstem.org/1"}
    old = {**post, "mine_or_watched": False, "last": "2020-01-01T00:00:00+00:00"}
    p.data = {"due": [], "ed_unread_replies": [post, old], "new_files": [{"path": "a"}], "announcements": []}
    for words, there in (("New replies 1", "https://edstem.org/1"), ("New files 1", "/todo#files")):
        p.show_card()
        _click(p, p.card, words)
        assert opened[-1] == there and p.card is None
    p.data = {**p.data, "ed_unread_replies": [post, post, old]}
    p.show_card()
    _click(p, p.card, "New replies 2")
    assert opened[-1] == "/todo#replies" and len(opened) == 3
    p.show_card()
    _click(p, p.card, "News 0")
    assert opened[-1] == "/todo#news" and len(opened) == 4 and p.card is None               # 0 也能点：看过了还想再看一眼
    p.data = {**p.data, "ed_unread_replies": [post]}                                         # 看过的那一条不再算，有了新回复再算
    p.desk.update(p.data)
    p.show_card()
    _click(p, p.card, "New replies 1")
    p.show_card()
    _click(p, p.card, "New replies 0")
    assert opened[-1] == "/todo#replies"
    p.data = {**p.data, "ed_unread_replies": [{**post, "new": 2}]}
    p.show_card()
    assert any("New replies 1" in w for w in _texts(p.card))


def test_the_card_follows_what_was_seen_in_the_window(window, monkeypatch):
    p, asked = window, []
    monkeypatch.setattr(p.desk, "look_again", lambda: asked.append("ed"))
    monkeypatch.setattr(p.desk, "look_at_mail", lambda: asked.append("mail"))
    news = [{"course": "FIT2102", "title": f"Notice {n}", "url": f"https://example.edu/n{n}"} for n in (1, 2)]
    p.data = {"due": [], "announcements": news, "new_files": [{"path": "a", "synced_at": "x"}]}
    p.desk.update(p.data)
    p.open_card()
    assert asked == ["ed", "mail"] and any("News 2" in w for w in _texts(p.card))              # 可能刚在网页或 Gmail 里读过
    drawn = p.card
    p.check_tasks()
    assert p.card is drawn                                                                     # 没变就不重画
    p.desk.saw(p.desk.list_page(p.desk.data), "news")                                          # 窗口那边看到了公告，卡片还开着
    p.check_tasks()
    assert any("News 0" in w for w in _texts(p.card)) and any("New files 1" in w for w in _texts(p.card))
    assert pet.load_state()["read"] == p.state["read"] and len(p.state["read"]) == 2           # 已经存好，重开也记得


def test_an_expired_sign_in_is_said_again_after_the_pet_was_reopened(window):
    """登录好了，存着的“请登录”也要划掉。不然重开以后它以为已经提醒过了，再过期就不出声。"""
    p, out = window, {"due": [], "notes": ["Moodle 会话失效"]}

    def look(data):
        p.close("bubble")
        p.inbox.put(data)
        p.receive()
        return "login" in pet.load_state()["seen"], p.bubble is not None
    assert look(out) == (True, True) and look(out) == (True, False)                            # 一次过期只说一次
    assert look({"due": []}) == (False, False)
    p.state = pet.load_state()                                                                 # 关掉再打开
    assert look(out) == (True, True)


def test_the_pet_makes_sure_before_chasing_a_draft(window, monkeypatch):
    import webbrowser
    p, checks, opened = window, [], []
    monkeypatch.setattr(p, "refresh", lambda: checks.append(1))
    monkeypatch.setattr(webbrowser, "open", opened.append)
    essay = {"cmid": 7, "course": "FIT2102", "name": "Essay", "due_ts": time.time() + 2.5 * H, "url": "https://example.edu/a"}
    p.data, p.checked, p.busy = {"due": [], "drafts": [essay]}, time.time() - 900, False
    p.receive()
    assert checks == [1] and p.bubble is None and not any(k.startswith("draft:") for k in p.state["seen"])      # 可能刚交掉，先查一次
    p.checked = time.time()
    p.receive()
    assert p.bubble and any("Still a draft, not submitted" in t for t in _texts(p.bubble))
    p.show_card()
    assert any(t.startswith("Not submitted") for t in _texts(p.card)) and "Nothing due on these days" not in _texts(p.card)
    p.close("card")
    p.state["seen"].clear()
    p.receive()
    button = next(w for w in _every(p.bubble) if "text" in w.keys() and w.cget("text").startswith("Go and submit"))
    p.root.update()
    button.event_generate("<Button-1>")
    p.root.update()
    assert opened == ["https://example.edu/a"] and p.bubble is None


def test_connected_services_are_on_the_card(window, monkeypatch):
    p = window
    p.data = {"due": [], "services": {"out": [], "mail": {"items": [{"id": str(n)} for n in range(7)], "url": "https://mail.google.com/mail/"}}}
    p.show_card()
    assert not {"OnTrack", "Attendance", "Mail ↗"} & set(_texts(p.card))                      # 没接上的不占地方
    monkeypatch.setattr(p.desk, "more", lambda: (("ontrack", "/ontrack"), ("attendance", "/attendance"), ("mail", "https://mail.google.com/mail/")))
    p.show_card()
    words = _texts(p.card)
    assert {"OnTrack", "Attendance", "Mail ↗"} <= set(words) and any("New mail 7" in w for w in words)


def test_pet_asks_for_the_check_in_and_takes_in_what_the_services_found(window, monkeypatch):
    p, opened, asked = window, [], []
    monkeypatch.setattr(p.desk, "open", opened.append)
    monkeypatch.setattr(p.desk, "auto_refresh", lambda: asked.append(1))
    p.inbox.put({"due": []})
    p.receive()
    assert asked == [1] and p.bubble is None                                                  # 查完待办，顺便看接上的几样该不该取
    p.desk.data = {"due": [], "services": {"attendance": [{"id": "r1", "course": "FIT2102", "session": "Workshop 01", "start": time.time() - 1800}]}}
    p.check_tasks()
    p.receive()
    assert "Not checked in" in _texts(p.bubble)
    p.root.update()
    _find(p.bubble, "Check in").event_generate("<Button-1>")
    assert opened == ["/attendance"]


def _wait_for_marks(p):
    end = time.time() + 5
    while p.marks is None and time.time() < end:
        p.receive_marks()
        time.sleep(0.01)


def _find(widget, words):
    if "text" in widget.keys() and widget.cget("text") == words:
        return widget
    return next((w for child in widget.winfo_children() if (w := _find(child, words))), None)


def test_grades_show_marks_on_the_card_then_details_on_moodle(window, monkeypatch):
    from woban.units import Unit
    p, reads, sites = window, [], []
    got = [{"unit": Unit("ENG1014", ("ENG1014", "ENG5014"), "Numerical analysis"), "url": "https://example.edu/grades/1",
            "items": [{"item": f"Quiz {n}", "mark": f"{n} / 10"} for n in range(1, 9)]},
           {"unit": Unit("FIT2102", ("FIT2102",), "Programming paradigms"), "url": "https://example.edu/grades/2", "items": []}]
    monkeypatch.setattr(pet, "marks", lambda: reads.append(1) or got)
    monkeypatch.setattr(p.desk, "open", lambda path: pytest.fail("no window needed"))
    p.go("grades")
    assert "Reading your marks from Moodle" in _texts(p.card)
    _wait_for_marks(p)
    words = _texts(p.card)
    assert {"ENG1014\nENG5014", "Numerical analysis", "8 / 10", "4 more", "Programming paradigms", "No marks released yet"} <= set(words)
    assert "Quiz 4" not in words and words.count("View details ↗") == 2 and "Next 7 days" not in words
    import webbrowser
    monkeypatch.setattr(webbrowser, "open", sites.append)
    link = _find(p.card, "View details ↗")
    p.root.update()
    link.event_generate("<Button-1>")
    assert sites == ["https://example.edu/grades/1"] and p.card is None               # 去了网页，卡片不再挡着
    p.go("grades")
    p.root.update()
    _find(p.card, "Final results are in the Student Portal ↗").event_generate("<Button-1>")
    assert sites.pop() == pet.RESULTS and p.card is None
    p.go("grades")
    p.inbox.put(p.fetcher())
    p.receive()
    assert "8 / 10" in _texts(p.card)                                                 # 半小时一次的更新不会把成绩换掉
    p.go("grades")
    assert len(reads) == 1 and "8 / 10" in _texts(p.card)                             # 刚读过，不重复读
    p.marks_at -= 60 * pet.MARKS_MINUTES + 1
    p.go("grades")
    _wait_for_marks(p)
    assert len(reads) == 2


def test_grades_without_a_sign_in_or_a_connection(window, monkeypatch):
    from woban.moodlelib import MoodleAuthError
    p, errors = window, [MoodleAuthError("signed out"), OSError("offline")]

    def fail():
        raise errors.pop(0)
    monkeypatch.setattr(pet, "marks", fail)
    p.go("grades")
    _wait_for_marks(p)
    assert {"Sign in to Moodle first", "Sign in to Moodle"} <= set(_texts(p.card)) and len(errors) == 1       # 读不到不会自己一直重试
    p.go("grades")
    _wait_for_marks(p)
    assert {"Cannot reach Moodle. Check your connection.", "Try again"} <= set(_texts(p.card))
    monkeypatch.setattr(pet, "marks", lambda: [])
    p.open_marks()
    _wait_for_marks(p)
    assert "No units chosen yet" in _texts(p.card)


def test_first_run_asks_for_a_name_and_opens_the_guide_once(window, monkeypatch):
    p, opened = window, []
    monkeypatch.setattr(p.desk, "open", opened.append)
    p.new = True
    p.data = {"due": [], "notes": ["Moodle 会话失效"]}
    p.receive()
    assert p.bubble is None and p.mood() == "calm"                                    # 还没开始用，不提醒登录过期
    p.welcome()
    assert opened == ["/setup"] and {"Hi! Please give me a name", "Start"} <= set(_texts(p.bubble))
    p.welcome()
    assert opened == ["/setup"] and pet.load_state()["welcomed"]
    p.go("/search")
    assert opened == ["/setup", "/setup"]                                             # 别的页面都还是空的
    assert not any("Anban" in t for t in _texts(p.root))                              # 不替用户取名


def test_someone_who_already_synced_is_asked_for_a_name_once(window, monkeypatch):
    p, opened = window, []
    monkeypatch.setattr(p.desk, "open", opened.append)
    p.state.update(welcomed=False, name="")
    for name in ("refresh", "tick"):
        monkeypatch.setattr(p, name, lambda: None)
    monkeypatch.setattr(p.root, "mainloop", lambda: None)
    waiting = []
    monkeypatch.setattr(p, "later", lambda name, ms, fn: waiting.append(name) if name == "welcome" else None)
    p.run()
    assert waiting == ["welcome"]
    p.welcome()
    assert {"Hi! Please give me a name", "Name me"} <= set(_texts(p.bubble)) and not opened       # 课都接好了，不用再走引导
    p.close("bubble")
    p.run()
    p.welcome()
    assert waiting == ["welcome"] and p.bubble is None                                            # 只问一次


def test_the_name_the_user_chose(window):
    p = window
    p.state["name"] = "Biscuit"                                                       # 设置页改了
    p.tick()
    assert "I am Biscuit!" in _texts(p.bubble) and p.mood() == "happy" and p.root.title() == "Biscuit"
    p.say({"course": "FIT2102", "title": "Quiz", "note": "2 h left", "url": None})
    assert _texts(p.bubble).count("Biscuit") == 1
    p.new = True
    p.hello()
    assert "Hi, I am Biscuit" in _texts(p.bubble)
    p.state["name"] = ""
    p.close("bubble")
    p.tick()
    assert p.bubble is None and p.name == ""


def test_saved_name_is_cleaned(monkeypatch):
    pet.save_state({"name": "a\nb" + "x" * 99})
    assert pet.load_state()["name"] == "a b" + "x" * 13
    pet.save_state({"name": 5})
    assert pet.load_state()["name"] == "5"
    pet.STATE_FILE.unlink()


def test_clicking_the_icon_again_opens_the_window(window, monkeypatch):
    p, opened = window, []
    monkeypatch.setattr(p.desk, "open", opened.append)
    monkeypatch.setattr(pet, "problem", lambda: None)
    from woban.local_state import file_lock
    with file_lock(pet.LOCK_FILE, timeout=0):
        assert pet.main(["show"]) == 0                                                # 已经有一只：请它打开窗口
    p.tick()
    assert opened == ["/todo"] and not pet.SHOW_FILE.exists()
    p.tick()
    assert opened == ["/todo"]


def test_expired_login_bubble_has_the_button(window):
    p = window
    p.data = {"due": [], "notes": ["Moodle 会话失效"]}
    p.receive()
    assert "Sign in to Moodle" in _texts(p.bubble)


def test_refresh_during_a_check_runs_again_afterwards(window):
    p = window
    p.busy = True
    p.refresh()
    p.inbox.put({"due": []})
    p.receive()
    assert p.busy and not p.again                    # 登录前开始的那次查完，又查了一次


def test_pet_notices_a_sign_in_made_elsewhere(monkeypatch):
    from woban import jobs
    now = datetime.now().astimezone()
    monkeypatch.setattr(jobs, "read_status", lambda: {"session": {"state": "valid", "checked_at": now.isoformat()}})
    assert pet.signed_in_since(now.timestamp() - 5) and not pet.signed_in_since(now.timestamp() + 5)
    for session in (None, {}, {"state": "needs_login", "checked_at": now.isoformat()}, {"state": "valid", "checked_at": "?"}):
        monkeypatch.setattr(jobs, "read_status", lambda: {"session": session})
        assert not pet.signed_in_since(0)


def test_pet_renews_in_the_background_only_when_nobody_is_needed(monkeypatch):
    from woban import jobs, mcp_server, session_recovery
    answers, tries, state = [], [], {}
    monkeypatch.setattr(mcp_server, "study_todo", lambda: answers.pop(0))
    monkeypatch.setattr(jobs, "read_status", lambda: {"session": state})
    monkeypatch.setattr(session_recovery, "recover_now", lambda log: tries.append(1) or "valid")
    expired, fresh = {"notes": ["Moodle 会话失效"]}, {"notes": []}
    answers[:] = [fresh]
    assert pet.fetch() is fresh and not tries
    answers[:] = [expired, fresh]
    assert pet.fetch() is fresh and tries == [1]
    state["state"] = "needs_login"
    answers[:] = [expired]
    assert pet.fetch() is expired and tries == [1]
    state.clear()
    monkeypatch.setattr(pet, "load_settings", lambda: {"auto_relogin": False})
    answers[:] = [expired]
    assert pet.fetch() is expired and tries == [1]


def test_the_pet_is_never_in_a_corner_that_no_screen_shows(window, monkeypatch):
    """两个显示器不一样高的时候，围着它们的那个长方形里有一角是谁也照不到的。"""
    p, big, small, where = window, (0, 0, 2500, 2000), (2500, 0, 4000, 800), []
    monkeypatch.setattr(p, "area", lambda: (0, 0, 4000, 2000))
    monkeypatch.setattr(pet, "screen_at", lambda x, y: big if x < 2500 else small)
    p.place(3000, 1500)
    assert (p.x, p.y) == (3000, 800 - p.h)
    for seen in ((3000, 300), (1000, 1500)):
        p.place(*seen)
        assert (p.x, p.y) == seen
    p.place(2510, 300)                                                            # 刚好站在小的那个的左边，卡片不能有一半伸到大的那个上
    p.data = {"due": []}
    p.show_card()
    monkeypatch.setattr(p.card, "geometry", where.append)
    p.beside(p.card)
    assert int(where[0].split("+")[1]) >= 2500
    p.close("card")
    p.place(2490 - p.w // 2, 1500)                                                # 走到照不到的地方就停下
    p.act("walk")
    p.direction = 1
    for _ in range(20):
        p.wander()
        assert p.x + p.w // 2 < 2500 or p.y + p.h <= 800
    assert not p.walk_until


@pytest.mark.skipif(sys.platform != "win32", reason="Windows")
def test_windows_knows_the_nearest_screen():
    left, top, right, bottom = pet.screen_at(10, 10)                              # 主屏的左上角是 (0, 0)
    assert (left, top) == (0, 0) and right >= 640 and bottom >= 480
    far = pet.screen_at(10 ** 6, 10 ** 6)
    assert far[2] > far[0] and far[3] > far[1]


def test_the_computer_knows_how_long_nobody_touched_it():
    assert 0 <= pet.idle() < 30 * 24 * 3600


def test_one_bad_moment_does_not_stop_the_pet(window, monkeypatch):
    """第二次点图标的那个程序还没写完，这边就去删它的文件，Windows 会拒绝。以前从这一刻起它就再也不动了，请它退出也不听。"""
    p, noted = window, []
    monkeypatch.setattr(pet.errors, "note", lambda kind, *_: noted.append(kind.__name__))

    class Taken:
        def __getattr__(self, name):
            return lambda *a, **k: (_ for _ in ()).throw(PermissionError("in use")) if name != "exists" else True
    monkeypatch.setattr(pet, "SHOW_FILE", Taken())
    monkeypatch.setattr(p.desk, "open", lambda path: None)
    drawn = []
    monkeypatch.setattr(p, "draw", lambda: drawn.append(1))
    p.tick()
    assert p.jobs["tick"] in p.root.tk.splitlist(p.root.tk.call("after", "info")) and drawn                    # 别的照做，下一轮也排好了
    monkeypatch.setattr(pet, "SHOW_FILE", pet.DATA_DIR / "pet.show")
    for broken in ("receive", "check_tasks", "draw"):
        monkeypatch.setattr(p, broken, lambda: 1 / 0)
    pet.STOP_FILE.write_text("", encoding="utf-8")
    monkeypatch.setattr(p.desk, "close", lambda: 1 / 0)                                                        # 收尾时出错也要退出
    p.tick()
    with pytest.raises(p.tk.TclError):
        p.root.state()


def test_a_broken_part_does_not_keep_the_others_from_working(window, monkeypatch):
    p, noted = window, []
    monkeypatch.setattr(pet.errors, "note", lambda kind, *_: noted.append(kind.__name__))
    p.data = {"due": [{"id": 1, "due_ts": "not a number"}]}                                                     # 谁也没想到的数据
    monkeypatch.setattr(p.desk.updating, "running", lambda: False)
    p.updating, p.desk.updating.code = True, 0                                                                   # 正好更新好了
    p.tick()
    assert noted and p.reopen is not None                                                                        # 换成新版本才修得好它
    with pytest.raises(p.tk.TclError):
        p.root.state()


def test_a_card_that_could_not_be_finished_does_not_silence_the_pet(window, monkeypatch):
    """卡片搭到一半出了错：窗口还藏着，谁也看不见、关不掉。以前它就一直占着位置，提醒再也不出来。"""
    p, noted = window, []
    monkeypatch.setattr(pet.errors, "note", lambda kind, *_: noted.append(kind.__name__))
    monkeypatch.setattr(p, "foot", lambda body: 1 / 0)
    p.safely(p.open_card)
    assert noted == ["ZeroDivisionError"] and p.card is None
    monkeypatch.undo()
    _hear_reminder(p)


def test_the_round_goes_on_even_if_nothing_can_be_asked(window, monkeypatch):
    """正被删掉的字条，Windows 连“在不在”都不让问；收拾没搭完的气泡时也可能再出一次错。哪一种都不能让它停住。"""
    p = window
    monkeypatch.setattr(pet.errors, "note", lambda *_: None)

    class Broken:
        def __getattr__(self, name):
            return lambda *a, **k: (_ for _ in ()).throw(PermissionError("being deleted") if name == "exists" else p.tk.TclError("no such window"))

    def goes_on():
        if "tick" in p.jobs:
            p.root.after_cancel(p.jobs.pop("tick"))
        p.tick()
        return p.jobs.get("tick") in p.root.tk.splitlist(p.root.tk.call("after", "info"))
    with monkeypatch.context() as m:
        m.setattr(pet, "STOP_FILE", Broken())
        assert goes_on()
    monkeypatch.setattr(p, "receive", lambda: 1 / 0)
    p.card = Broken()
    assert goes_on() and p.card is None


def test_a_reminder_that_could_not_be_shown_is_tried_again_later(window, monkeypatch):
    """以前先记成说过了才去画气泡。画不出来的话，这件事就再也没人说了。"""
    p, clock, tries = window, [time.time()], []
    monkeypatch.setattr(pet.time, "time", lambda: clock[0])
    monkeypatch.setattr(pet.errors, "note", lambda *_: None)
    with monkeypatch.context() as m:
        m.setattr(p, "beside", lambda window: tries.append(1) or 1 / 0)
        p.inbox.put(p.fetcher())
        for _ in range(5):
            p.safely(p.receive)
        assert tries == [1]                                                       # 画不出来的时候不会半秒试一次
        assert p.bubble is None and p.state["seen"] == {} == pet.load_state()["seen"]
    clock[0] += 61
    p.receive()
    assert _said(p)


def test_a_click_that_comes_while_another_is_read_is_not_lost(window, monkeypatch):
    p, opened, real = window, [], pet.local
    monkeypatch.setattr(p.desk, "open", opened.append)

    def reading(path):
        if path == "/todo":
            pet.show("/settings")                                                 # 正在看第一张字条，又来了一张
        return real(path)
    monkeypatch.setattr(pet, "local", reading)
    pet.show("/todo")
    for _ in range(3):
        p.asked()
    assert opened == ["/todo", "/settings"]
    assert not [f.name for f in pet.DATA_DIR.glob("pet.*") if f.suffix in (".show", ".taken")]


def _said(p):
    return p.bubble is not None and "Quiz" in _texts(p.bubble)


def _hear_reminder(p):
    p.inbox.put(p.fetcher())
    p.receive()
    assert _said(p)


def test_a_reminder_that_was_cut_short_is_said_again(window, monkeypatch):
    p = window
    _hear_reminder(p)
    p.tell("synced", n=0)                                                         # 刚冒出来，就被“同步好了”盖掉
    assert not _said(p) and p.state["seen"] == {} == pet.load_state()["seen"]
    p.close("bubble")
    p.receive()
    assert _said(p)
    monkeypatch.setattr(pet, "presenting", lambda: True)                          # 开始全屏放映
    p.step = 3
    p.tick()
    assert p.hidden and p.bubble is None and p.state["seen"] == {}
    monkeypatch.setattr(pet, "presenting", lambda: False)
    p.step = 3
    p.tick()
    p.receive()
    assert _said(p)
    p.minimise()                                                                  # 自己收起来的，就是看见了
    assert p.state["seen"]


def test_a_reminder_the_user_acted_on_is_not_said_again(window, monkeypatch):
    p = window
    monkeypatch.setattr(p.desk.login, "start", lambda *a: True)
    p.data = {"due": [], "notes": ["Moodle 会话失效"]}
    p.receive()
    p.root.update()
    _find(p.bubble, "Sign in to Moodle").event_generate("<Button-1>")             # 点了气泡里的按钮，接着它自己说了一句话
    assert "Opening the sign-in window" in _texts(p.bubble)
    p.close("bubble")
    p.receive()
    assert p.bubble is None and p.state["seen"]


def test_a_reminder_nobody_was_there_for_is_said_again_when_they_are_back(window, monkeypatch):
    p, clock, touched = window, [time.time()], [time.time() - 600]
    monkeypatch.setattr(pet.time, "time", lambda: clock[0])
    monkeypatch.setattr(pet, "idle", lambda: clock[0] - touched[0])
    p.fetcher = lambda: {"due": [{"id": 1, "course": "FIT2102", "activity": "Quiz", "kind": "due", "due_ts": clock[0] + 2 * H, "url": "https://example.edu"}], "notes": []}

    def after(seconds):
        clock[0] += seconds
        p.receive()
    _hear_reminder(p)
    clock[0] += 20
    p.fade()
    after(3000)
    assert p.bubble is None                                                       # 还没人回来，不用对着空房间再说
    touched[0] = clock[0]
    after(1)
    assert _said(p)                                                               # 一回来就再说一遍
    clock[0] += 20
    p.fade()
    touched[0] = clock[0] + 5
    after(6)
    assert p.bubble is None                                                       # 人在，只是十几秒没动：看见了


def test_a_reminder_still_on_screen_when_they_come_back_counts(window, monkeypatch):
    p, clock, touched = window, [time.time()], [time.time() - 600]
    monkeypatch.setattr(pet.time, "time", lambda: clock[0])
    monkeypatch.setattr(pet, "idle", lambda: clock[0] - touched[0])
    _hear_reminder(p)
    clock[0] += 15
    touched[0] = clock[0]
    clock[0] += 5
    p.fade()
    clock[0] += 1
    p.receive()
    assert p.bubble is None and p.state["seen"]


@pytest.fixture
def tray(window):
    notes = []
    window.tray = types.SimpleNamespace(shown=True, place="tray", notes=notes, note=lambda title, text, button: notes.append((title, text)), update=lambda *a: None, close=lambda: None)
    return window, notes


def test_minimised_pet_waits_in_the_hidden_icons(tray):
    p, notes = tray
    p.data = {"due": []}
    p.show_card()
    p.root.update()
    _find(p.card, "–").event_generate("<Button-1>")
    assert p.card is None and p.root.state() == "withdrawn" and pet.load_state()["away"] is True
    assert notes == [("I am in the hidden icons", pet.AWAY["en"]["tray"][2])]                    # 第一次说一声去了哪里
    p.step = 3
    p.tick()
    assert p.hidden and p.tray_items() == [("away", "Back to the desktop"), ("quit", "Quit")]
    p.clicks.put("open")
    p.hear()
    assert p.root.state() == "normal" and "Next 7 days" in _texts(p.card) and pet.load_state()["away"] is False
    p.clicks.put("open")
    p.hear()
    assert p.card is None and not p.hidden                                            # 再点一次只收卡片，和点桌宠一样
    for hidden in (True, False):
        p.clicks.put("away")
        p.hear()
        assert p.hidden is hidden
    assert len(notes) == 1
    p.clicks.put("quit")
    p.hear()
    with pytest.raises(p.tk.TclError):
        p.root.state()


def test_minimised_pet_reminds_with_a_notification(tray, monkeypatch):
    p, notes = tray
    opened = []
    monkeypatch.setattr(p.desk, "open", opened.append)
    p.state["seen"]["tray"] = time.time()
    p.minimise()
    monkeypatch.setattr(pet, "presenting", lambda: True)
    p.inbox.put(p.fetcher())
    p.receive()
    assert not notes and set(p.state["seen"]) == {"tray"}                             # 正在放映，先不说，也不算说过
    monkeypatch.setattr(pet, "presenting", lambda: False)
    p.receive()
    title, text = notes.pop()
    assert title.endswith("left") and "FIT2102 Quiz" in text and "2 more" in text and p.bubble is None
    p.clicks.put("note")
    p.hear()
    assert opened == ["/todo"] and p.hidden


def test_pet_is_never_hidden_without_an_icon_to_bring_it_back(tray):
    p, _ = tray
    p.minimise()
    p.tray.shown = False                                                              # 任务栏重开时图标没了
    p.step = 3
    p.tick()
    assert p.root.state() == "normal"


def test_opening_it_again_brings_a_minimised_pet_back(tray, monkeypatch):
    p, _ = tray
    monkeypatch.setattr(p.desk, "open", lambda path: None)
    p.minimise()
    pet.show()
    p.tick()
    assert p.root.state() == "normal" and pet.load_state()["away"] is False
    p.minimise()
    monkeypatch.setattr(pet, "running", lambda: False)
    monkeypatch.setattr(pet.subprocess, "Popen", lambda *a, **k: None)
    assert pet.start() and pet.load_state()["away"] is False


NEWS = {"version": "99.0.0", "current": "1.0.0", "one_click": True, "important": False, "notes": {"en": "Faster", "zh": "更快了"}}


def test_a_new_version_is_told_once_with_its_notes():
    data = {"update": {**NEWS, "notes": {"en": "x" * 500}}}
    [item] = A.alerts(data, NOON, "en")
    assert item["title"] == "Version 99.0.0 is out" and item["action"] == "update" and len(item["note"]) < 250
    seen: dict = {}
    assert A.pick([item], seen, NOON)[0] and A.pick([item], seen, NOON) == (None, 0)
    assert A.alerts({"update": {**NEWS, "version": "99.1.0"}}, NOON, "en")[0]["key"] not in seen


class Work:
    """代替在子进程里跑的更新。"""

    def __init__(self):
        self.code, self.on, self.started = None, False, 0

    def running(self):
        return self.on

    def start(self):
        self.on, self.started = True, self.started + 1
        return True


@pytest.fixture
def updating(window, monkeypatch):
    from woban import jobs
    monkeypatch.setattr(jobs, "syncing", lambda: False)
    monkeypatch.setattr(pet.update_check, "info", lambda: NEWS)
    monkeypatch.setattr(pet, "app_windows", lambda: [])
    window.data, window.news, window.desk.updating = {"due": []}, NEWS, Work()
    return window, window.desk.updating


def test_one_click_updates_and_opens_the_new_version(updating, monkeypatch):
    p, work = updating
    p.receive()
    assert {"Version 99.0.0 is out", "Update"} <= set(_texts(p.bubble)) and any("Faster" in t for t in _texts(p.bubble))
    p.show_card()
    assert "Version 99.0.0 is out" in _texts(p.card)                                  # 气泡没看到，卡片上还有
    p.root.update()
    _find(p.card, "Update").event_generate("<Button-1>")
    assert work.started == 1 and p.card is None and "Updating" in _texts(p.bubble)
    p.show_card()
    assert "Updating" in _texts(p.card) and "Update" not in _texts(p.card)            # 不能再点一次
    work.on, work.code = False, 0
    p.tick()
    with pytest.raises(p.tk.TclError):
        p.root.state()
    assert p.reopen == []


def test_the_window_comes_back_after_an_update(updating, monkeypatch):
    p, work = updating
    closed = []
    monkeypatch.setattr(pet, "app_windows", lambda: [7])
    monkeypatch.setattr(pet, "close_window", closed.append)
    p.restart()
    assert closed == [7] and p.reopen == ["show", "/settings"]
    monkeypatch.setattr(pet, "app_windows", lambda: [])
    p.desk.updating_page = True                                                       # 用的是普通浏览器，找不到那个窗口
    p.restart()
    assert p.reopen == ["show", "/settings"]


def test_a_failed_update_says_so_and_offers_to_try_again(updating):
    p, work = updating
    for code, words, again in ((desk.FAILED, "The update did not work", True), (desk.OFFLINE, "No connection, so nothing changed", True),
                               (pet.NOTHING_NEW, "No new version found", False)):
        p.update()
        work.on, work.code = False, code
        p.check_tasks()
        assert words in _texts(p.bubble) and ("Update" in _texts(p.bubble)) is again and p.reopen is None


def test_no_update_while_files_are_syncing(updating, monkeypatch):
    from woban import jobs
    p, work = updating
    monkeypatch.setattr(jobs, "syncing", lambda: True)
    p.update()
    assert not work.started and "Your files are syncing" in _texts(p.bubble)


def test_a_copy_that_cannot_update_itself_points_to_settings(updating, monkeypatch):
    p, _ = updating
    opened = []
    monkeypatch.setattr(p.desk, "open", opened.append)
    p.news = {**NEWS, "one_click": False}
    p.state["seen"]["update:99.0.0"] = time.time()
    p.show_card()
    p.root.update()
    line = _find(p.card, "Version 99.0.0 is out").master
    assert "Update" not in _texts(p.card)
    _find(line, "Settings").event_generate("<Button-1>")
    assert opened == ["/settings"]


def test_minimised_pet_offers_the_update_in_the_hidden_icons(updating, tray):
    (p, work), (_, notes) = updating, tray
    p.state["seen"]["tray"] = time.time()
    p.minimise()
    p.receive()
    assert notes.pop()[0] == "Version 99.0.0 is out" and p.note_page == "/settings"
    assert p.tray_items()[0] == ("update", "Update to 99.0.0")
    p.clicks.put("update")
    p.hear()
    assert work.started == 1 and notes.pop()[0] == "Updating" and "update" not in dict(p.tray_items())


def test_the_new_version_says_hello_once(window):
    p = window
    p.note_version()                                                                  # 第一次装，不算更新
    assert pet.load_state()["version"] == pet.__version__ and "updated" not in p.jobs
    p.state["version"] = "0.0.1"
    p.note_version()
    assert "updated" in p.jobs
    p.tell("updated", v="9")
    assert "Updated to 9" in _texts(p.bubble)
    p.root.after_cancel(p.jobs.pop("updated"))
    p.note_version()
    assert "updated" not in p.jobs


def test_the_update_says_that_the_name_changed(window, monkeypatch):
    p, said = window, []
    monkeypatch.setattr(pet, "__version__", "1.2.0")
    monkeypatch.setattr(p, "later", lambda name, ms, fn: fn())
    monkeypatch.setattr(p, "say", lambda item: said.append(item["title"]))
    for before in ("1.0.0", "1.0.6"):                                                 # 1.0.6 起叫安伴，从更早的版本来的才要说
        p.state["version"] = before
        p.note_version()
    assert said == ["Updated: Woban is now Anban", "Updated to 1.2.0"]


def test_the_old_pet_starts_the_new_one_after_letting_go(monkeypatch):
    if pet.problem():
        pytest.skip("No desktop")
    started = []
    monkeypatch.setattr(pet, "Pet", lambda: types.SimpleNamespace(run=lambda: None, reopen=["show", "/settings"]))
    monkeypatch.setattr(pet, "launch", lambda *a: started.append((a, pet.running())))
    assert pet.main([]) == 0 and started == [(("show", "/settings"), False)]
    assert pet.main(["show", "/settings"]) == 0 and pet.SHOW_FILE.read_text(encoding="utf-8") == "/settings"
    pet.SHOW_FILE.unlink()


def test_the_words_fit_where_the_icon_is(tray):
    p, notes = tray
    for place, words in (("menubar", "menu bar"), ("panel", "panel"), ("apps", "list of apps")):
        p.tray.place, p.state["away"] = place, False
        p.state["seen"].pop("tray", None)
        assert any(words in label for label in (dict(p.tray_items())["away"], *p.away_words()))
        p.minimise()
        assert words in " ".join(notes.pop())
        p.come_back()
    assert {k: set(v) for k, v in pet.AWAY.items()} == {lang: {"tray", "menubar", "panel", "apps"} for lang in ("zh", "en")}


def test_linux_window_takes_the_shape_of_the_pet():
    from woban.x11_shape import rows_of
    rows = rows_of([[None, "#1", "#2", None], [None] * 4, ["#1", None, None, "#1"]], 3)
    assert rows == [(3, 0, 6, 3), (0, 6, 3, 3), (9, 6, 3, 3)]
    picture = pet_art.frame()
    assert sum(w * h for _, _, w, h in rows_of(picture, 2)) == 4 * sum(c is not None for row in picture for c in row)


def test_mac_windows_come_in_front_and_leave_the_screen(window, monkeypatch):
    """苹果的 Tk：没出现过的窗口记不住要在最前面；刚出现就销毁的窗口会一直留在屏幕上。"""
    p = window
    p.data = {"due": []}
    monkeypatch.setattr(pet, "_platform", lambda: "mac")
    asked, attributes = [], p.tk.Toplevel.attributes
    monkeypatch.setattr(p.tk.Toplevel, "attributes", lambda self, *a: asked.append((bool(self.winfo_ismapped()), *a)) or attributes(self, *a))
    p.show_card()
    card = p.card
    assert asked[-1] == (True, "-topmost", True)                                       # 出现以后又说了一遍
    p.close("card")
    assert p.card is None and card.winfo_exists() and card.state() == "withdrawn"
    end = time.monotonic() + 5
    while card.winfo_exists() and time.monotonic() < end:
        p.root.update()
        time.sleep(0.02)
    assert not card.winfo_exists()
