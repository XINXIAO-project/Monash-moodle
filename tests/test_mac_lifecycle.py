"""无需桌面即可验证的资源清理。真实的 AppKit 交互由 test_tray_mac.py 检查。"""
import sys
from collections import defaultdict
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from woban import mac_shape, tray_mac


@pytest.fixture
def bridge(monkeypatch):
    classes = defaultdict(Mock)
    runtime = SimpleNamespace(load_library=Mock(), send_message=Mock())
    objc = SimpleNamespace(ObjCClass=classes.__getitem__, NSMakeSize=Mock(), SEL=str,
                           CGRect=Mock(), CGPoint=Mock(), CGSize=Mock(), runtime=runtime)
    monkeypatch.setitem(sys.modules, "rubicon", SimpleNamespace(objc=objc))
    monkeypatch.setitem(sys.modules, "rubicon.objc", objc)
    monkeypatch.setitem(sys.modules, "rubicon.objc.runtime", runtime)
    monkeypatch.setattr(tray_mac, "_target", object())
    monkeypatch.setattr(tray_mac, "_choose", lambda _: None)
    return classes, runtime


def test_closed_tray_releases_the_callback_and_ignores_late_clicks(bridge, tmp_path):
    events = []
    tray = tray_mac.Tray(tmp_path / "tray.png", "Dot", [("quit", "Quit")], events.append)
    click = tray_mac._choose
    click(0)
    assert events == ["quit"]
    tray.close()
    tray.close()
    tray.bar.removeStatusItem.assert_called_once_with(tray.item)
    assert tray_mac._choose != click
    click(0)
    assert events == ["quit"]


def test_tray_routes_clicks_to_updated_items_and_resizes_the_icon(bridge, tmp_path):
    classes, _ = bridge
    objc = sys.modules["rubicon.objc"]
    classes["NSMenu"].alloc.return_value.init.side_effect = [Mock(), Mock()]
    classes["NSImage"].alloc.return_value.initWithContentsOfFile.side_effect = [Mock(), Mock()]
    events = []
    tray = tray_mac.Tray(tmp_path / "first.png", "Dot",
                        [("update", "Update"), ("", ""), ("quit", "Quit")], events.append)
    assert tray.menu.addItem.call_count == 3
    classes["NSMenuItem"].separatorItem.assert_called_once_with()
    old_menu, old_icon = tray.menu, tray.image
    tray_mac._choose(2)
    tray.update("Biscuit", [("away", "Back"), ("quit", "Quit")])
    tray.button.setToolTip.assert_called_with("Biscuit")
    assert tray.menu is not old_menu and tray.menu.addItem.call_count == 2
    tray.dress(tmp_path / "new.png", "koala")
    assert tray.image is not old_icon
    assert objc.NSMakeSize.call_args_list == [call(18, 18), call(18, 18)]
    tray.button.setImage.assert_called_with(tray.image)
    tray_mac._choose(0)
    assert events == ["quit", "away"]
    tray.close()


def test_shape_selects_the_pet_window_and_flips_the_y_axis(bridge):
    classes, runtime = bridge
    root, window = Mock(), Mock()
    root.title.return_value = "Dot"
    window.title = "woban-shape"
    window.contentView.frame.size.height = 100
    classes["NSApplication"].sharedApplication.windows = [SimpleNamespace(title="Other"), window]
    shape = mac_shape.Shape(root)
    root.title.assert_called_with("Dot")
    window.setHasShadow_.assert_called_once_with(False)
    window.contentView.layer.setMask_.assert_called_once_with(shape.mask)
    shape.cut([(1, 2, 3, 4), (4, 96, 2, 4)])
    objc = sys.modules["rubicon.objc"]
    assert objc.CGPoint.call_args_list == [call(1, 94), call(4, 0)]
    assert objc.CGSize.call_args_list == [call(3, 4), call(2, 4)]
    runtime.send_message.assert_called_once()


def test_failed_tray_creation_removes_the_item_and_keeps_the_live_callback(bridge, tmp_path):
    classes, _ = bridge
    events = []
    first = tray_mac.Tray(tmp_path / "first.png", "Dot", [("open", "Open")], events.append)
    bar = classes["NSStatusBar"].systemStatusBar
    failed = Mock()
    bar.statusItemWithLength.return_value = failed
    failed.setMenu.side_effect = RuntimeError("menu rejected")
    with pytest.raises(RuntimeError, match="menu rejected"):
        tray_mac.Tray(tmp_path / "other.png", "Other", [("quit", "Quit")], events.append)
    bar.removeStatusItem.assert_called_once_with(failed)
    tray_mac._choose(0)
    assert events == ["open"]
    first.close()


def test_shape_restores_original_title_when_tk_cannot_update(bridge):
    root = Mock()
    root.title.return_value = "Dot"
    root.update_idletasks.side_effect = RuntimeError("window closed")
    with pytest.raises(RuntimeError, match="window closed"):
        mac_shape.Shape(root)
    root.title.assert_called_with("Dot")


@pytest.mark.parametrize("failure", ["add", "apply", None])
def test_shape_always_releases_the_path(bridge, failure):
    _, runtime = bridge
    shape = mac_shape.Shape.__new__(mac_shape.Shape)
    shape.view = Mock()
    shape.view.frame.size.height = 100
    shape.cg, shape.mask = Mock(), Mock()
    path = shape.cg.CGPathCreateMutable.return_value
    if failure:
        operation = shape.cg.CGPathAddRect if failure == "add" else runtime.send_message
        operation.side_effect = RuntimeError("drawing failed")
        with pytest.raises(RuntimeError, match="drawing failed"):
            shape.cut([(1, 2, 3, 4)])
    else:
        shape.cut([(1, 2, 3, 4)])
        assert runtime.send_message.call_args.args == (shape.mask, "setPath:", path)
    shape.cg.CGPathRelease.assert_called_once_with(path)


def test_shape_rejects_a_null_graphics_path_before_drawing(bridge):
    _, runtime = bridge
    shape = mac_shape.Shape.__new__(mac_shape.Shape)
    shape.view = Mock()
    shape.view.frame.size.height = 100
    shape.cg, shape.mask = Mock(), Mock()
    shape.cg.CGPathCreateMutable.return_value = None
    with pytest.raises(MemoryError):
        shape.cut([(1, 2, 3, 4)])
    shape.cg.CGPathAddRect.assert_not_called()
    shape.cg.CGPathRelease.assert_not_called()
    runtime.send_message.assert_not_called()
