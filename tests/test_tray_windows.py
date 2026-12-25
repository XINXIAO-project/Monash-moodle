"""Windows 任务栏右下角的图标：放得上、点了有反应、退出时收走。"""
import queue
import sys
import time

import pytest

from woban import pet_art

if sys.platform != "win32":
    pytest.skip("Windows only", allow_module_level=True)

from woban import tray_windows as T  # noqa: E402


@pytest.fixture
def icon(tmp_path):
    path, said = tmp_path / "tray.ico", queue.Queue()
    path.write_bytes(pet_art.ico((16, 20, 24, 32, 48)))
    t = T.Tray(path, "测试图标", [("away", "Hide"), ("", ""), ("quit", "Quit & close")], said.put)
    if not t.shown:
        t.close()
        pytest.skip("No taskbar")
    yield t, said
    t.close()


def test_the_icon_changes_with_the_look(icon):
    t, _ = icon
    before = t.image
    t.icon.write_bytes(pet_art.ico((16, 20, 24, 32, 48), "cat"))
    t.dress(t.icon, "cat")
    assert t.image and t.image != before and t.shown and t._notify(T.MODIFY, T.ICON)


def _send(t, event):
    t.user.PostMessageW(t.window, T.WM_ICON, 0, event)


def test_clicks_reach_the_pet(icon):
    t, said = icon
    assert t.image                                             # 图标文件系统认得
    for event, word in ((T.SELECT, "open"), (T.KEY_SELECT, "open"), (T.NOTE_CLICK, "note")):
        _send(t, event)
        assert said.get(timeout=3) == word
    shown = []
    t.user.TrackPopupMenu = lambda *a: shown.append(a) or 3    # 用户选了第三项
    _send(t, T.WM_CONTEXTMENU)
    assert said.get(timeout=3) == "quit" and len(shown) == 1
    t.user.TrackPopupMenu = lambda *a: 0                       # 点了别处
    _send(t, T.WM_CONTEXTMENU)
    time.sleep(0.2)
    assert said.empty()


def test_the_icon_comes_back_when_the_taskbar_restarts_and_goes_away_on_quit(icon):
    t, _ = icon
    t.shown = False
    t._notify(T.DELETE, 0)
    t.user.PostMessageW(t.window, t.restarted, 0, 0)
    end = time.monotonic() + 3
    while not t.shown and time.monotonic() < end:
        time.sleep(0.02)
    assert t.shown
    t.update("新名字", [("quit", "Quit")])
    assert t.tip == "新名字" and t.items == [("quit", "Quit")]
    t.close()
    assert not t.shown and t.window is None and not t.thread.is_alive()
    assert t.note("x", "y") is False
