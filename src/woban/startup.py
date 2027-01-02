"""开机时自动出现。开关在第一次引导的最后、设置里和桌宠的右键菜单里，平时是关着的。

    Windows  “启动”文件夹里的一个快捷方式。注册表的 Run 里一条命令最多 260 个字符，我们的比这长，放不进去
    macOS    ~/Library/LaunchAgents 里的一个任务
    Linux    ~/.config/autostart 里的一个 .desktop

系统自己也有开关：任务管理器、苹果的“登录项”、Linux 桌面的“自动启动”。用户在那里关掉了，这里也显示关着；
在这里打开，就连那边一起打开。只有苹果不让程序替用户打开，要带用户去那一页。
"""
from __future__ import annotations

import contextlib
import importlib
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

from . import shortcut
from .desk_pages import NAMES, OLD_NAMES
from .keepalive_service import _platform, system_lang, windowless
from .paths import DATA_DIR, HOME

LABEL = "io.github.xinxiao-project.woban.pet"
# 用户在任务管理器里的选择，Windows 记在这里：名字是快捷方式的文件名，第一个字节是单数就是关掉了
SWITCHES = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\StartupFolder"
MADE = DATA_DIR / "startup.json"          # 图标和启动项是照着哪个位置写的（见 refresh）


def _elsewhere() -> dict[str, str]:
    """用 WOBAN_HOME 指定了别的数据目录的话，系统启动它时也要带上，不然打开的是另一份。"""
    return {"WOBAN_HOME": os.path.abspath(HOME)} if os.environ.get("WOBAN_HOME") else {}


def command() -> list[str]:
    """系统登录后运行的命令。苹果的“登录项”里显示的是程序的文件名，所以用 woban，不用让人看不懂的 python3.13。"""
    program = Path(sys.executable).with_name("woban")
    if _platform() == "mac" and program.exists():
        return [str(program), "pet", "run"]
    cmd = shortcut.command(show=False)
    return windowless(cmd, wait=False, env=_elsewhere()) if _platform() == "windows" else cmd


def _folder() -> Path | None:
    """系统登录后，从哪个文件夹里启动程序。"""
    if _platform() == "windows":
        return shortcut._folder(0x07)
    if _platform() == "mac":
        return Path.home() / "Library" / "LaunchAgents"
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "autostart"


def places() -> list[Path]:
    """这一份的启动项。第一个是现在用的；Windows 上文件名就是用户看到的名字，换过系统语言的、程序改名以前的也要认得。

    指定了别的数据目录的那一份，名字里带上目录名，不和平常装的那一份抢同一个位置。
    """
    folder, more = _folder(), re.sub(r"\W+", "-", HOME.name) if _elsewhere() else ""
    if folder is None:
        return []
    if _platform() == "windows":
        now = system_lang()
        return [folder / f"{' '.join(filter(None, (names[lang], more)))}.lnk"
                for names in (NAMES, OLD_NAMES) for lang in sorted(names, key=lambda lang: lang != now)]
    if _platform() == "mac":
        return [folder / f"{'.'.join(filter(None, (LABEL, more)))}.plist"]
    return [folder / f"{'-'.join(filter(None, ('woban', more)))}.desktop"]


def _write(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if _platform() == "windows":
        shortcut._link(path, command(), shortcut.icon())
    elif _platform() == "mac":
        import plistlib
        path.write_bytes(plistlib.dumps({
            "Label": path.stem, "ProgramArguments": command(), "RunAtLoad": True,
            "ProcessType": "Interactive",                  # 要一直动、随时能点，别当成后台任务放慢
            "AbandonProcessGroup": True,                   # 退出桌宠时，正在同步的和开着的窗口不跟着关
            **({"EnvironmentVariables": _elsewhere()} if _elsewhere() else {})}))
    else:
        path.write_text(shortcut.entry(command(), _elsewhere()), encoding="utf-8", newline="\n")


# ---------------------------------------------------------------- 系统自己的开关

def _winreg() -> Any:
    return importlib.import_module("winreg")      # 只有 Windows 有


def _apple() -> Any:
    """苹果管登录项的接口，macOS 13 起才有。"""
    from rubicon.objc import ObjCClass
    from rubicon.objc.runtime import load_library
    load_library("ServiceManagement")
    return ObjCClass("SMAppService")


def _switched_off(path: Path) -> bool:
    """启动项在，但是用户在系统里把它关掉了。"""
    if _platform() == "windows":
        reg = _winreg()
        try:
            with reg.OpenKey(reg.HKEY_CURRENT_USER, SWITCHES) as key:
                return bool(reg.QueryValueEx(key, path.name)[0][0] & 1)
        except (OSError, IndexError, TypeError):
            return False
    if _platform() == "mac":
        try:
            from rubicon.objc import ObjCClass
            return bool(_apple().statusForLegacyURL(ObjCClass("NSURL").fileURLWithPath(str(path))) == 2)       # 2：要用户自己去打开
        except Exception:  # noqa: BLE001  旧系统没有这个接口，也没有这个开关
            return False
    text = path.read_text(encoding="utf-8", errors="replace").lower().replace(" ", "")
    return "\nhidden=true" in text or "\nx-gnome-autostart-enabled=false" in text


def _forget_switch(path: Path) -> None:
    """去掉任务管理器里记着的选择，没有记着就是开。"""
    reg = _winreg()
    try:
        with reg.OpenKey(reg.HKEY_CURRENT_USER, SWITCHES, 0, reg.KEY_SET_VALUE) as key:
            reg.DeleteValue(key, path.name)
    except FileNotFoundError:
        pass


def _copy_switch(path: Path, new: Path) -> None:
    """任务管理器按文件名记着用户的选择。启动项改名以前先照抄一份，不然关掉了的会自己打开。"""
    reg = _winreg()
    try:
        with reg.OpenKey(reg.HKEY_CURRENT_USER, SWITCHES, 0, reg.KEY_QUERY_VALUE | reg.KEY_SET_VALUE) as key:
            value, kind = reg.QueryValueEx(key, path.name)
            reg.SetValueEx(key, new.name, 0, kind, value)
    except FileNotFoundError:                     # 没有记着，就是开着
        pass


def _ours(path: Path) -> bool:
    if _platform() == "mac":
        return shortcut._plist_matches(path, "Label", path.stem)
    return shortcut._ours(path)


def _rename() -> None:
    """启动项还叫程序以前的名字的，换成现在的。苹果上的文件名里没有这个名字。"""
    here = places()
    if _platform() == "windows":
        for path, new in zip(here[len(NAMES):], here):
            if _ours(path) and not os.path.lexists(new):
                _copy_switch(path, new)
                path.rename(new)
                _forget_switch(path)
    elif _platform() == "other":
        shortcut._rename(here[0], here[0])


# ---------------------------------------------------------------- 开、关

def is_on() -> bool:
    try:
        return any(_ours(path) and not _switched_off(path) for path in places())
    except OSError:
        return False


def turn(on: bool) -> str:
    """打开或者关掉。没成的话返回该告诉用户哪句话（desk_pages.SAID 里的名字）。"""
    here = places()
    try:
        for path in here:
            if os.path.lexists(path) and not _ours(path):
                if on and path == here[0]:
                    return "start_failed"
                continue
            if path != here[0] or not on:
                path.unlink(missing_ok=True)
            if _platform() == "windows":
                _forget_switch(path)
        if on and here:
            _write(here[0])
    except OSError:                               # 安全软件拦住了，或者学校、公司的电脑不让改
        return "start_failed"
    if is_on() == on:
        return ""
    if _platform() == "mac" and here[0].exists():
        _apple().openSystemSettingsLoginItems()
        return "start_allow"
    return "start_failed"


def refresh() -> None:
    """桌宠每次打开时看一眼：换过 Python、搬过数据以后，图标和启动项里写的还是旧位置，照现在的重写。程序改过的名字也在这里换。

    用户在系统里关掉了的，重写以后也还是关着；Linux 的这个开关就写在那个文件里，所以不去动它。
    """
    shortcut.rename()
    with contextlib.suppress(OSError):            # 不让改名的话，旧名字的照样能用
        _rename()
    now = json.dumps([shortcut.command(), command(), str(HOME)], ensure_ascii=False)
    try:
        if MADE.exists() and MADE.read_text(encoding="utf-8") == now:
            return
        if not _elsewhere():
            shortcut.renew()
        for path in places():
            if _ours(path) and not (_platform() == "other" and _switched_off(path)):
                _write(path)
        MADE.parent.mkdir(parents=True, exist_ok=True)
        MADE.write_text(now, encoding="utf-8")
    except OSError:                               # 下次打开再试
        pass
