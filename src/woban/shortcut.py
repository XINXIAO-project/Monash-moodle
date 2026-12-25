"""让人找得到桌宠的图标：Windows 放在桌面和开始菜单，macOS 放在“应用程序”，Linux 放进应用列表。

双击安装的最后一步运行它（python -m woban.shortcut），放好图标就请桌宠出来。
点图标：桌宠没开就打开；已经在桌面上，就打开它的窗口。
"""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from . import pet, pet_art
from .desk_pages import NAMES
from .keepalive_service import _platform, system_lang, windowless
from .paths import HOME



def command() -> list[str]:
    return windowless([*pet.command(), "show"], wait=False)


def _folder(number: int) -> Path | None:
    """Windows 的系统文件夹。桌面可能被 OneDrive 挪走，所以要问系统。"""
    text = ctypes.create_unicode_buffer(260)
    windll: Any = getattr(ctypes, "windll")
    return Path(text.value) if windll.shell32.SHGetFolderPathW(None, number, None, 0, text) == 0 and text.value else None


def places(name: str) -> list[Path]:
    if _platform() == "windows":
        return [folder / f"{name}.lnk" for folder in (_folder(0x10), _folder(0x02)) if folder]      # 桌面、开始菜单的“程序”
    if _platform() == "mac":
        return [Path.home() / "Applications" / f"{name}.app"]
    return [Path.home() / ".local" / "share" / "applications" / "woban.desktop"]


def _link(path: Path, cmd: list[str], icon: Path) -> None:
    """写一个 .lnk。直接用系统接口：WScript.Shell 遇到系统代码页以外的用户名会写坏路径。"""
    ole: Any = getattr(ctypes, "windll").ole32

    def guid(text: str) -> Any:
        raw = (ctypes.c_byte * 16)()
        ole.CLSIDFromString(ctypes.c_wchar_p(text), raw)
        return raw

    def call(this: Any, index: int, *args: Any) -> None:
        table = ctypes.cast(ctypes.cast(this, ctypes.POINTER(ctypes.c_void_p))[0] or 0, ctypes.POINTER(ctypes.c_void_p))
        kinds = [type(a) if isinstance(a, ctypes._SimpleCData) else ctypes.c_void_p for a in args]
        code = getattr(ctypes, "WINFUNCTYPE")(ctypes.c_long, ctypes.c_void_p, *kinds)(table[index] or 0)(this, *args)
        if code < 0:
            raise OSError(f"0x{code & 0xffffffff:08x}")

    ole.CoInitialize(None)
    link, file = ctypes.c_void_p(), ctypes.c_void_p()
    try:
        code = ole.CoCreateInstance(guid("{00021401-0000-0000-C000-000000000046}"), None, 1,
                                    guid("{000214F9-0000-0000-C000-000000000046}"), ctypes.byref(link))
        if code < 0 or not link:
            raise OSError(f"0x{code & 0xffffffff:08x}")
        text = ctypes.c_wchar_p
        call(link, 20, text(cmd[0]))                                       # SetPath
        call(link, 11, text(subprocess.list2cmdline(cmd[1:])))             # SetArguments
        call(link, 9, text(str(HOME)))                                     # SetWorkingDirectory
        call(link, 17, text(str(icon)), ctypes.c_int(0))                   # SetIconLocation
        call(link, 0, guid("{0000010B-0000-0000-C000-000000000046}"), ctypes.byref(file))       # 换成 IPersistFile
        call(file, 6, text(str(path)), ctypes.c_int(1))                    # Save
    finally:
        for this in (file, link):
            if this:
                call(this, 2)                                              # Release
        ole.CoUninitialize()


def _app(path: Path, cmd: list[str], name: str) -> None:
    import plistlib
    import shlex
    run = path / "Contents" / "MacOS" / "monash-pet"
    run.parent.mkdir(parents=True, exist_ok=True)
    (path / "Contents" / "Resources").mkdir(exist_ok=True)
    (path / "Contents" / "Resources" / "icon.icns").write_bytes(pet_art.icns())
    (path / "Contents" / "Info.plist").write_bytes(plistlib.dumps({
        "CFBundleName": name, "CFBundleIdentifier": "io.github.xinxiao-project.woban", "CFBundleExecutable": run.name,
        "CFBundleIconFile": "icon", "CFBundlePackageType": "APPL", "LSUIElement": True}))
    run.write_text(f"#!/bin/sh\nexec {shlex.join(cmd)}\n", encoding="utf-8", newline="\n")
    run.chmod(0o755)


def add() -> list[Path]:
    """放好图标，返回放在了哪里。再运行一次会更新成现在的安装位置。"""
    done, name = [], NAMES[system_lang()]
    HOME.mkdir(parents=True, exist_ok=True)
    remove()                                      # 换过系统语言的话，别留下两个
    for path in places(name):
        path.parent.mkdir(parents=True, exist_ok=True)
        if _platform() == "windows":
            icon = HOME / "pet.ico"
            icon.write_bytes(pet_art.ico())
            _link(path, command(), icon)
        elif _platform() == "mac":
            _app(path, command(), name)
        else:
            icon = HOME / "pet.png"
            icon.write_bytes(pet_art.png(256))
            path.write_text(f"[Desktop Entry]\nType=Application\nName={name}\nIcon={icon}\nExec={' '.join(map(_quoted, command()))}\n"
                            "Terminal=false\nCategories=Education;\n", encoding="utf-8", newline="\n")
        done.append(path)
    return done


def installed() -> bool:
    """用户点得到窝伴的图标吗。"""
    return any(p.exists() for name in NAMES.values() for p in places(name))


def _quoted(word: str) -> str:
    """.desktop 文件的 Exec 有自己的引号规则，和 shell 不一样。"""
    word = "".join("\\" + c if c in '"`$\\' else c for c in word.replace("%", "%%"))
    return f'"{word}"'.replace("\\", "\\\\")


def remove() -> bool:
    import shutil
    found = [p for p in {p: 0 for name in NAMES.values() for p in places(name)} if p.exists()]
    for path in found:
        shutil.rmtree(path) if path.is_dir() else path.unlink()
    return bool(found)


def main() -> int:
    if (why := pet.problem()):
        print(why)
        return 1
    try:
        add()
    except OSError as e:                          # 图标放不上不该挡住使用
        print(f"桌面图标没放成（{e}），桌宠照样能用")
    if not pet.start():
        pet.show()
    return 0


if __name__ == "__main__":
    if os.name == "nt" and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
