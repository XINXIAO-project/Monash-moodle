"""Linux 上把桌宠的窗口裁成它自己的形状。Tk 在 X11 上没有透明色，不裁的话它会站在一块方底上。

用系统自带的 libX11 和 libXext；没有它们，或者是不支持的显示服务，就照旧是方的。
"""
from __future__ import annotations

import ctypes
from ctypes.util import find_library

Row = tuple[int, int, int, int]                # x, y, 宽, 高


class _Rectangle(ctypes.Structure):
    _fields_ = [("x", ctypes.c_short), ("y", ctypes.c_short), ("width", ctypes.c_ushort), ("height", ctypes.c_ushort)]


def rows_of(picture: list[list[str | None]], scale: int) -> list[Row]:
    """一格画面里不透明的地方，一段一段地列出来。"""
    out: list[Row] = []
    for y, row in enumerate(picture):
        start = None
        for x, colour in enumerate([*row, None]):
            if colour and start is None:
                start = x
            elif not colour and start is not None:
                out.append((start * scale, y * scale, (x - start) * scale, scale))
                start = None
    return out


class Shape:
    def __init__(self, window: int):
        self.window = window
        self.x11, self.ext = (ctypes.CDLL(find_library(name) or f"lib{name}.so.6") for name in ("X11", "Xext"))
        self.x11.XOpenDisplay.restype, self.x11.XOpenDisplay.argtypes = ctypes.c_void_p, (ctypes.c_char_p,)
        self.x11.XFlush.argtypes = self.x11.XCloseDisplay.argtypes = self.x11.XFree.argtypes = (ctypes.c_void_p,)
        one = ctypes.POINTER(ctypes.c_ulong)
        self.x11.XQueryTree.argtypes = (ctypes.c_void_p, ctypes.c_ulong, one, one, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_uint))
        self.ext.XShapeQueryExtension.argtypes = (ctypes.c_void_p, ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int))
        self.ext.XShapeCombineRectangles.argtypes = (ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                                     ctypes.POINTER(_Rectangle), ctypes.c_int, ctypes.c_int, ctypes.c_int)
        # Xlib 默认一出错就结束整个程序；窗口刚好关掉这种小事不该让桌宠消失
        self.ignore = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)(lambda display, event: 0)
        self.x11.XSetErrorHandler(self.ignore)
        self.display = self.x11.XOpenDisplay(None)
        a, b = ctypes.c_int(), ctypes.c_int()
        if not self.display or not self.ext.XShapeQueryExtension(self.display, ctypes.byref(a), ctypes.byref(b)):
            raise OSError("no shape extension")

    def outer(self) -> int:
        """最外面那层窗口。窗口出现时 Tk 会在外面再套一层，只裁里面的话，桌宠四周会一直留着身后以前的画面。"""
        window = self.window
        while True:
            root, parent, children, count = ctypes.c_ulong(), ctypes.c_ulong(), ctypes.c_void_p(), ctypes.c_uint()
            if not self.x11.XQueryTree(self.display, window, ctypes.byref(root), ctypes.byref(parent), ctypes.byref(children), ctypes.byref(count)):
                return window
            if children:
                self.x11.XFree(children)
            if parent.value in (0, root.value):
                return window
            window = parent.value

    def cut(self, rows: list[Row]) -> None:
        self.ext.XShapeCombineRectangles(self.display, self.outer(), 0, 0, 0, (_Rectangle * len(rows))(*(_Rectangle(*row) for row in rows)), len(rows), 0, 0)
        self.x11.XFlush(self.display)
