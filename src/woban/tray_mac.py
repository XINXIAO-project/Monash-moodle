"""macOS 屏幕顶上菜单栏里的图标。用 rubicon-objc 调系统自带的 AppKit。

Tk 已经在主线程上跑着 NSApplication，所以这里不另开线程，点菜单时由 Tk 的事件循环叫到 choose:。
"""
from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .keepalive_service import notify

ACCESSORY = 1              # 不在程序坞里占位置，只留菜单栏图标
_choose: Callable[[int], None] | None = None
_target: Any = None


def _menu_target() -> Any:
    """接菜单点击的 Objective-C 对象。类名全程序只能有一个，所以只建一次。"""
    global _target
    if _target is None:
        from rubicon.objc import NSObject, objc_method

        class WobanMenuTarget(NSObject, auto_rename=True):  # type: ignore[call-arg]
            @objc_method
            def choose_(self, sender) -> None:
                if _choose is not None:
                    _choose(int(sender.tag))
        _target = WobanMenuTarget.alloc().init()
    return _target


class Tray:
    place = "menubar"

    def __init__(self, icon: Path, tip: str, items: list[tuple[str, str]], put: Callable[[str], None]):
        global _choose
        from rubicon.objc import ObjCClass
        from rubicon.objc.runtime import load_library
        load_library("AppKit")
        self.tip, self.items, self.put = tip, items, put
        bar_class, application, item_class = (ObjCClass(name) for name in ("NSStatusBar", "NSApplication", "NSStatusItem"))
        bar_class.declare_class_property("systemStatusBar")
        application.declare_class_property("sharedApplication")
        item_class.declare_property("button")
        self.bar = bar_class.systemStatusBar
        self.item = self.bar.statusItemWithLength(-1.0)         # 宽度跟着图标
        self.shown = True
        try:
            self.button = self.item.button
            self.dress(icon)
            self.button.setToolTip(tip)
            self._build()
            application.sharedApplication.setActivationPolicy(ACCESSORY)
        except Exception:
            self.close()
            raise
        _choose = self._chosen

    def dress(self, icon: Path, look: str = "") -> None:
        """图标用这张图。"""
        from rubicon.objc import NSMakeSize, ObjCClass
        self.image = ObjCClass("NSImage").alloc().initWithContentsOfFile(str(icon))
        self.image.setSize(NSMakeSize(18, 18))                  # 图是两倍大小的，视网膜屏上才清楚
        self.button.setImage(self.image)

    def _build(self) -> None:
        from rubicon.objc import SEL, ObjCClass
        entry = ObjCClass("NSMenuItem")
        menu = ObjCClass("NSMenu").alloc().init()
        menu.setAutoenablesItems(False)
        for number, (_, label) in enumerate(self.items):
            if not label:
                menu.addItem(entry.separatorItem())
                continue
            row = entry.alloc().initWithTitle(label, action=SEL("choose:"), keyEquivalent="")
            row.setTarget(_menu_target())
            row.setTag(number)
            menu.addItem(row)
        self.menu = menu
        self.item.setMenu(menu)

    def _chosen(self, number: int) -> None:
        if self.shown and 0 <= number < len(self.items):
            self.put(self.items[number][0])

    def update(self, tip: str, items: list[tuple[str, str]]) -> None:
        if tip != self.tip:
            self.tip = tip
            self.button.setToolTip(tip)
        if items != self.items:
            self.items = items
            self._build()

    def note(self, title: str, text: str, button: str = "") -> bool:
        """系统通知。osascript 要一秒左右，别让桌宠停下来等。"""
        threading.Thread(target=notify, args=(title, text), daemon=True).start()
        return True

    def close(self) -> None:
        global _choose
        if self.shown:
            self.shown = False
            if _choose == self._chosen:
                _choose = None
            self.bar.removeStatusItem(self.item)
