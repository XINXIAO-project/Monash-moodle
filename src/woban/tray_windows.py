"""Windows 任务栏右下角的图标（收在“显示隐藏的图标”里）：看得到桌宠开着，能最小化到这里，随时能退出。

只用系统自带的接口，不装别的包。图标有自己的线程和一个看不见的窗口。
"""
from __future__ import annotations

import ctypes
import threading
from collections.abc import Callable
from ctypes import wintypes
from pathlib import Path
from typing import Any

WM_DESTROY, WM_CLOSE, WM_NULL, WM_TIMER, WM_CONTEXTMENU, WM_ICON = 0x02, 0x10, 0x00, 0x113, 0x7B, 0x8001
SELECT, KEY_SELECT, NOTE_CLICK = 0x400, 0x401, 0x405              # 点了图标、用键盘选了图标、点了通知
ADD, MODIFY, DELETE, SET_VERSION = 0, 1, 2, 4
MESSAGE, ICON, TIP, INFO, SHOW_TIP = 0x01, 0x02, 0x04, 0x10, 0x80
RETRY_MS = 3000

Result = ctypes.c_ssize_t


class _Data(ctypes.Structure):
    """NOTIFYICONDATAW"""
    _fields_ = [("cbSize", wintypes.DWORD), ("hWnd", wintypes.HWND), ("uID", wintypes.UINT), ("uFlags", wintypes.UINT),
                ("uCallbackMessage", wintypes.UINT), ("hIcon", wintypes.HICON), ("szTip", wintypes.WCHAR * 128),
                ("dwState", wintypes.DWORD), ("dwStateMask", wintypes.DWORD), ("szInfo", wintypes.WCHAR * 256),
                ("uVersion", wintypes.UINT), ("szInfoTitle", wintypes.WCHAR * 64), ("dwInfoFlags", wintypes.DWORD),
                ("guidItem", ctypes.c_byte * 16), ("hBalloonIcon", wintypes.HICON)]


class _Class(ctypes.Structure):
    """WNDCLASSW"""
    _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", ctypes.c_void_p), ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON), ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HANDLE),
                ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR)]


def _libraries() -> tuple[Any, Any, Any]:
    """自己加载一份，参数类型写全：句柄是 64 位的，不写会被截断。"""
    load: Any = getattr(ctypes, "WinDLL")
    user, shell, kernel = load("user32"), load("shell32"), load("kernel32")
    H, U, W, L = wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
    for function, result, arguments in (
            (user.DefWindowProcW, Result, (H, U, W, L)),
            (user.CreateWindowExW, H, (wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, *[ctypes.c_int] * 4,
                                       H, wintypes.HMENU, wintypes.HINSTANCE, ctypes.c_void_p)),
            (user.RegisterClassW, wintypes.ATOM, (ctypes.POINTER(_Class),)),
            (user.UnregisterClassW, wintypes.BOOL, (wintypes.LPCWSTR, wintypes.HINSTANCE)),
            (user.RegisterWindowMessageW, U, (wintypes.LPCWSTR,)),
            (user.PostMessageW, wintypes.BOOL, (H, U, W, L)),
            (user.DestroyWindow, wintypes.BOOL, (H,)),
            (user.GetMessageW, ctypes.c_int, (ctypes.POINTER(wintypes.MSG), H, U, U)),
            (user.DispatchMessageW, Result, (ctypes.POINTER(wintypes.MSG),)),
            (user.SetTimer, ctypes.c_size_t, (H, ctypes.c_size_t, U, ctypes.c_void_p)),
            (user.KillTimer, wintypes.BOOL, (H, ctypes.c_size_t)),
            (user.LoadImageW, wintypes.HANDLE, (wintypes.HINSTANCE, wintypes.LPCWSTR, U, ctypes.c_int, ctypes.c_int, U)),
            (user.DestroyIcon, wintypes.BOOL, (wintypes.HICON,)),
            (user.SetForegroundWindow, wintypes.BOOL, (H,)),
            (user.GetCursorPos, wintypes.BOOL, (ctypes.POINTER(wintypes.POINT),)),
            (user.CreatePopupMenu, wintypes.HMENU, ()),
            (user.AppendMenuW, wintypes.BOOL, (wintypes.HMENU, U, ctypes.c_size_t, wintypes.LPCWSTR)),
            (user.TrackPopupMenu, ctypes.c_int, (wintypes.HMENU, U, ctypes.c_int, ctypes.c_int, ctypes.c_int, H, ctypes.c_void_p)),
            (user.DestroyMenu, wintypes.BOOL, (wintypes.HMENU,)),
            (shell.Shell_NotifyIconW, wintypes.BOOL, (wintypes.DWORD, ctypes.POINTER(_Data))),
            (kernel.GetModuleHandleW, wintypes.HMODULE, (wintypes.LPCWSTR,))):
        function.restype, function.argtypes = result, arguments
    return user, shell, kernel


class Tray:
    place = "tray"

    def __init__(self, icon: Path, tip: str, items: list[tuple[str, str]], put: Callable[[str], None]):
        self.icon, self.tip, self.items, self.put = icon, tip, items, put
        self.shown = False                          # 图标真的在那里了，才能把桌宠藏起来
        self.window: int | None = None
        self.image: int | None = None
        self.user, self.shell, self.kernel = _libraries()
        self.ready = threading.Event()
        self.thread = threading.Thread(target=self._run, name="woban-tray", daemon=True)
        self.thread.start()
        self.ready.wait(5)

    # ---- 桌宠的线程来叫

    def update(self, tip: str, items: list[tuple[str, str]]) -> None:
        """换了名字、语言，或者藏起来、回来以后，提示和菜单跟着变。"""
        self.items = items
        if tip != self.tip:
            self.tip = tip
            if self.shown:
                self._notify(MODIFY, TIP | SHOW_TIP)

    def dress(self, icon: Path, look: str) -> None:
        """换图标。换好了才能扔掉旧的。"""
        self.icon, old = icon, self.image
        self.image = self._load()
        if self.shown:
            self._notify(MODIFY, ICON)
        if old:
            self.user.DestroyIcon(old)

    def note(self, title: str, text: str, button: str = "") -> bool:
        """桌宠藏着的时候，用系统通知来提醒。"""
        return self.shown and self._notify(MODIFY, INFO, title=title, text=text)

    def close(self) -> None:
        if self.window:
            self.user.PostMessageW(self.window, WM_CLOSE, 0, 0)
        self.thread.join(3)

    # ---- 图标自己的线程

    def _load(self):
        return self.user.LoadImageW(None, str(self.icon), 1, self.user.GetSystemMetrics(49), self.user.GetSystemMetrics(50), 0x10)

    def _notify(self, what: int, flags: int, title: str = "", text: str = "") -> bool:
        data = _Data(cbSize=ctypes.sizeof(_Data), hWnd=self.window, uID=1, uFlags=flags, uCallbackMessage=WM_ICON, hIcon=self.image,
                     szTip=self.tip[:127], szInfo=text[:255], szInfoTitle=title[:63], uVersion=4)
        return bool(self.shell.Shell_NotifyIconW(what, ctypes.byref(data)))

    def _add(self) -> None:
        """刚开机时任务栏可能还没好，过几秒再试。"""
        self.shown = self._notify(ADD, MESSAGE | ICON | TIP | SHOW_TIP)
        if self.shown:
            self._notify(SET_VERSION, 0)
            self.user.KillTimer(self.window, 1)
        else:
            self.user.SetTimer(self.window, 1, RETRY_MS, None)

    def _menu(self) -> None:
        menu, items = self.user.CreatePopupMenu(), list(self.items)
        for number, (_, label) in enumerate(items, 1):
            self.user.AppendMenuW(menu, 0 if label else 0x800, number, label.replace("&", "&&") or None)       # 空的是分隔线
        at = wintypes.POINT()
        self.user.GetCursorPos(ctypes.byref(at))
        self.user.SetForegroundWindow(self.window)                # 不然点别处时菜单不会收起来
        chosen = self.user.TrackPopupMenu(menu, 0x0100 | 0x0080 | 0x0002, at.x, at.y, 0, self.window, None)
        self.user.PostMessageW(self.window, WM_NULL, 0, 0)
        self.user.DestroyMenu(menu)
        if chosen:
            self.put(items[chosen - 1][0])

    def _handle(self, window, message, w, l):  # noqa: E741
        if message == WM_ICON:
            event = l & 0xFFFF
            if event in (SELECT, KEY_SELECT):
                self.put("open")
            elif event == NOTE_CLICK:
                self.put("note")
            elif event == WM_CONTEXTMENU:
                self._menu()
            return 0
        if message == self.restarted or message == WM_TIMER:      # 任务栏重开过，图标要重新放
            self._add()
            return 0
        if message == WM_CLOSE:
            self.user.DestroyWindow(window)
            return 0
        if message == WM_DESTROY:
            self._notify(DELETE, 0)
            self.shown = False
            self.user.PostQuitMessage(0)
            return 0
        return self.user.DefWindowProcW(window, message, w, l)

    def _run(self) -> None:
        user, instance, name = self.user, self.kernel.GetModuleHandleW(None), f"WobanTray{id(self):x}"
        procedure = getattr(ctypes, "WINFUNCTYPE")(Result, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)(self._handle)
        self.restarted = user.RegisterWindowMessageW("TaskbarCreated")
        self.image = self._load()
        kind = _Class(lpfnWndProc=ctypes.cast(procedure, ctypes.c_void_p), hInstance=instance, lpszClassName=name)
        user.RegisterClassW(ctypes.byref(kind))
        self.window = user.CreateWindowExW(0, name, "Woban", 0, 0, 0, 0, 0, None, None, instance, None)
        if self.window:
            self._add()
        self.ready.set()
        message = wintypes.MSG()
        while self.window and user.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            user.DispatchMessageW(ctypes.byref(message))
        self.window = None
        user.UnregisterClassW(name, instance)
        if self.image:
            user.DestroyIcon(self.image)
