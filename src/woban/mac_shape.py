"""macOS 上把桌宠的窗口裁成它自己的形状。Tk 9 在苹果上画不出透明，不裁的话它会站在一块黑底上。

用法和 Linux 的 x11_shape.py 一样。窗口要先出现过，系统里才有它。
"""
from __future__ import annotations

from ctypes import c_void_p
from typing import Any


class Shape:
    def __init__(self, root: Any):
        from rubicon.objc import CGRect, ObjCClass
        from rubicon.objc.runtime import load_library
        load_library("AppKit")
        load_library("QuartzCore")
        application = ObjCClass("NSApplication")
        application.declare_class_property("sharedApplication")
        name, root_name = "woban-shape", root.title()            # 靠标题认出哪个是它
        root.title(name)
        try:
            root.update_idletasks()
            self.window = next(w for w in application.sharedApplication.windows if str(w.title) == name)
        finally:
            root.title(root_name)
        self.cg = load_library("CoreGraphics")
        self.cg.CGPathCreateMutable.restype, self.cg.CGPathCreateMutable.argtypes = c_void_p, []
        self.cg.CGPathAddRect.restype, self.cg.CGPathAddRect.argtypes = None, [c_void_p, c_void_p, CGRect]
        self.cg.CGPathRelease.restype, self.cg.CGPathRelease.argtypes = None, [c_void_p]
        self.view = self.window.contentView
        self.view.setWantsLayer_(True)
        self.mask = ObjCClass("CAShapeLayer").alloc().init()
        self.view.layer.setMask_(self.mask)
        self.plain()

    def plain(self) -> None:
        """不要阴影：它是按一开始的方块算的。窗口每次重新出现，Tk 都会把阴影加回来。"""
        self.window.setHasShadow_(False)

    def cut(self, rows: list[tuple[int, int, int, int]]) -> None:
        from rubicon.objc import CGPoint, CGRect, CGSize
        from rubicon.objc.runtime import send_message
        height = self.view.frame.size.height                     # 苹果的纵坐标从下往上数
        path = self.cg.CGPathCreateMutable()
        if not path:
            raise MemoryError("无法分配桌宠窗口的裁剪路径")
        try:
            for x, y, wide, high in rows:
                self.cg.CGPathAddRect(path, None, CGRect(CGPoint(x, height - y - high), CGSize(wide, high)))
            send_message(self.mask, "setPath:", path, restype=None, argtypes=[c_void_p])
        finally:
            self.cg.CGPathRelease(path)
