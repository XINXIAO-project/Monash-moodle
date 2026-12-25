"""macOS 菜单栏的图标、桌宠窗口的形状。只有在苹果电脑上才能真的放上去。"""
import sys

import pytest

if sys.platform != "darwin":
    pytest.skip("macOS only", allow_module_level=True)

from woban import mac_shape, pet_art, tray_mac, x11_shape  # noqa: E402


@pytest.fixture
def icon(tmp_path, monkeypatch):
    import tkinter
    try:
        root = tkinter.Tk()
    except tkinter.TclError as e:
        pytest.skip(f"No desktop: {e}")
    root.withdraw()
    path, said = tmp_path / "tray.png", []
    path.write_bytes(pet_art.png(36))
    tray = tray_mac.Tray(path, "Dot", [("update", "Update"), ("", ""), ("quit", "Quit")], said.append)
    tray.icon_file = path
    root.update()
    yield tray, said
    tray.close()
    root.destroy()


def test_menu_bar_icon_answers_and_goes_away(icon, monkeypatch):
    tray, said = icon
    assert tray.shown and tray.image.size.width == 18 and tray.menu.numberOfItems == 3
    tray.menu.performActionForItemAtIndex(2)
    assert said == ["quit"]
    tray.update("Biscuit", [("away", "Back"), ("quit", "Quit")])
    assert str(tray.button.toolTip) == "Biscuit" and tray.menu.numberOfItems == 2
    before = tray.image
    tray.icon_file.write_bytes(pet_art.png(36, "koala"))
    tray.dress(tray.icon_file, "koala")
    assert tray.image is not before and tray.image.size.width == 18
    tray.menu.performActionForItemAtIndex(0)
    assert said == ["quit", "away"]
    sent = []
    monkeypatch.setattr(tray_mac, "notify", lambda *words: sent.append(words))
    assert tray.note("Due soon", "Quiz")
    tray.close()
    assert not tray.shown


def test_the_window_is_cut_to_the_shape_of_the_pet():
    import tkinter
    try:
        root = tkinter.Tk()
    except tkinter.TclError as e:
        pytest.skip(f"No desktop: {e}")
    try:
        root.title("Biscuit")
        root.geometry(f"{pet_art.W * 3}x{pet_art.H * 3}+100+100")
        root.update()
        shape = mac_shape.Shape(root)
        shape.cut(x11_shape.rows_of(pet_art.frame(), 3))
        assert root.title() == "Biscuit" and shape.mask.path and not shape.window.hasShadow
    finally:
        root.destroy()
