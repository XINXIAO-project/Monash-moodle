"""桌宠在系统里的图标：看得到它开着，能最小化到那里，随时能退出。每个系统一个文件，用法一样。

    Windows  任务栏右下角，收在“显示隐藏的图标”里（tray_windows.py）
    macOS    屏幕顶上的菜单栏（tray_mac.py）
    Linux    面板里；桌面不支持的话（比如没装扩展的 GNOME），从应用列表里点窝伴也能叫回来（tray_linux.py）

用户点了什么，只往 put 里放一个词：点图标是 "open"，点通知是 "note"，菜单里是那一项自己的词。
由桌宠的线程去做，图标那边不碰 tkinter。
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import pet_art
from .keepalive_service import _platform

Items = list[tuple[str, str]]         # (词, 显示的字)；("", "") 是分隔线


def _picture(folder: Path, look: str) -> Path:
    """画好图标文件，和桌面上的是同一个形象。"""
    folder.mkdir(parents=True, exist_ok=True)
    system = _platform()
    icon = folder / ("tray.ico" if system == "windows" else "tray.png")
    icon.write_bytes(pet_art.ico((16, 20, 24, 32, 48), look) if system == "windows" else pet_art.png(36 if system == "mac" else 64, look))
    return icon


def open_tray(folder: Path, tip: str, items: Items, put: Callable[[str], None], launcher: Callable[[], bool], look: str) -> Any:
    """放好图标。返回的东西有：
    shown   现在藏起来，用户找得回来吗；place 藏到了哪里：tray / menubar / panel / apps
    update(tip, items)、dress(图标文件, 形象)、note(标题, 内容, 点开哪一页的名字) -> 发出去没有、close()
    """
    icon = _picture(folder, look)
    if _platform() == "windows":
        from .tray_windows import Tray as WindowsTray
        return WindowsTray(icon, tip, items, put)
    if _platform() == "mac":
        from .tray_mac import Tray as MacTray
        return MacTray(icon, tip, items, put)
    from .tray_linux import Tray as LinuxTray
    return LinuxTray(icon, tip, items, put, launcher, look=look)


def dress(tray: Any, folder: Path, look: str) -> None:
    """桌宠换了形象，图标也换。换不成就还是原来的，不影响别的。"""
    try:
        tray.dress(_picture(folder, look), look)
    except Exception:  # noqa: BLE001
        pass
