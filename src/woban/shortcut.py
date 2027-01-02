"""让人找得到桌宠的图标：Windows 放在桌面和开始菜单，macOS 放在“应用程序”，Linux 放进应用列表。

双击安装的最后一步运行它（python -m woban.shortcut），放好图标就请桌宠出来。
点图标：桌宠没开就打开；已经在桌面上，就打开它的窗口。图标是桌宠现在的形象，换了形象跟着换（见 wear）。
程序改过一次名字，以前放好的图标也跟着改（见 rename）。
"""
from __future__ import annotations

import contextlib
import ctypes
import os
import re
import subprocess
import sys
import zlib
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from . import pet, pet_art
from .desk_pages import NAMES, OLD_NAMES
from .home import is_directory_link
from .keepalive_service import _platform, system_lang, windowless
from .local_state import patiently
from .paths import HOME

APP_ID = "io.github.xinxiao-project.woban"        # macOS 上认得出哪个 .app 是我们的


def command(show: bool = True) -> list[str]:
    """点图标时运行的命令。show=False 是开机时自己出现用的（见 startup.py），不打开窗口。

    -I：不理会电脑上给别的 Python 设的 PYTHONHOME、PYTHONPATH，也不从当前文件夹里找模块。Linux 是在用户的主目录里启动它的，
    那里有个练习用的 random.py 的话，桌宠就打不开了。
    """
    python, *rest = pet.command()
    # -I 也忽略 PYTHONUTF8。旧版 Windows Python 会按本地代码页误读 .pth 里的 UTF-8 路径。
    flags = ["-I", "-X", "utf8"] if _platform() == "windows" else ["-I"]
    cmd = [python, *flags, *rest]
    return windowless([*cmd, "show"], wait=False) if show else cmd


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
    return [Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "applications" / "woban.desktop"]


def _named(look: str, picture: bytes) -> str:
    """文件名跟着画面变：系统按文件名记图标，同一个文件换了画面，桌面上还是旧的，通知它也没用（2026-12 在 Windows 11 上试过）。"""
    return f"{look}-{zlib.crc32(picture):08x}"


def icon(look: str = "") -> Path:
    """图标的图片，放在数据目录里。look 不写就是桌宠现在的形象。以前的不删，用户复制到别处的快捷方式可能还在用。"""
    windows, look = _platform() == "windows", look or pet.load_state()["look"]
    picture = pet_art.ico(look=look) if windows else pet_art.png(256, look)
    path = HOME / "icons" / f"{_named(look, picture)}.{'ico' if windows else 'png'}"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() or path.read_bytes() != picture:
        path.write_bytes(picture)
    return path


def _drawn_here(icon: str) -> bool:
    """是上面画的图标吗。到 1.0.5 为止只有一张，叫 pet.ico 或者 pet.png。"""
    path = Path(os.path.expandvars(icon))
    return path.parent == HOME / "icons" or path in (HOME / "pet.ico", HOME / "pet.png")


@contextlib.contextmanager
def _shell_link() -> Iterator[tuple[Callable[..., None], Any, Any]]:
    """一个还没有内容的快捷方式：call(对象, 第几个函数, 参数…)、快捷方式、用来读写文件的那一面。

    直接用系统接口：WScript.Shell 遇到系统代码页以外的用户名会写坏路径。
    """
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
        call(link, 0, guid("{0000010B-0000-0000-C000-000000000046}"), ctypes.byref(file))       # IPersistFile
        yield call, link, file
    finally:
        for this in (file, link):
            if this:
                call(this, 2)                                              # Release
        ole.CoUninitialize()


def _link(path: Path, cmd: list[str], icon: Path) -> None:
    """写一个 .lnk。"""
    text = ctypes.c_wchar_p
    with _shell_link() as (call, link, file):
        call(link, 20, text(cmd[0]))                                       # SetPath
        call(link, 11, text(subprocess.list2cmdline(cmd[1:])))             # SetArguments
        call(link, 9, text(str(HOME)))                                     # SetWorkingDirectory
        call(link, 17, text(str(icon)), ctypes.c_int(0))                   # SetIconLocation
        call(file, 6, text(str(path)), ctypes.c_int(1))                    # Save


def _redraw_link(path: Path, look: str) -> None:
    """只换一个 .lnk 的图标，别的原样留着。"""
    if str(HOME).encode("utf-16-le") not in path.read_bytes():             # 别的软件的快捷方式，不用打开看
        return
    text, old, number = ctypes.c_wchar_p, ctypes.create_unicode_buffer(1024), ctypes.c_int()
    with _shell_link() as (call, link, file):
        call(file, 5, text(str(path)), ctypes.c_int(2))                    # Load，可读可写
        call(link, 16, old, ctypes.c_int(len(old)), ctypes.byref(number))  # GetIconLocation
        if _drawn_here(old.value) and Path(old.value) != (new := icon(look)):
            call(link, 17, text(str(new)), ctypes.c_int(0))
            call(file, 6, text(str(path)), ctypes.c_int(1))


def _app(path: Path, cmd: list[str], name: str) -> None:
    import plistlib
    import shlex
    run = path / "Contents" / "MacOS" / "monash-pet"
    run.parent.mkdir(parents=True, exist_ok=True)
    (path / "Contents" / "Info.plist").write_bytes(plistlib.dumps({
        "CFBundleName": name, "CFBundleIdentifier": APP_ID, "CFBundleExecutable": run.name,
        "CFBundlePackageType": "APPL", "LSUIElement": True}))
    run.write_text(f"#!/bin/sh\nexec {shlex.join(cmd)}\n", encoding="utf-8", newline="\n")
    run.chmod(0o755)
    _redraw_app(path, pet.load_state()["look"])


def _redraw_app(path: Path, look: str) -> None:
    """只换一个 .app 的图标，再把 .app 的时间改成现在，访达才会重新去看。"""
    import plistlib
    info, folder, picture = path / "Contents" / "Info.plist", path / "Contents" / "Resources", pet_art.icns(look)
    about, name = plistlib.loads(info.read_bytes()), _named(look, picture)
    if about.get("CFBundleIdentifier") != APP_ID or about.get("CFBundleIconFile") == name:
        return
    folder.mkdir(exist_ok=True)
    target = folder / f"{name}.icns"
    if is_directory_link(target):
        return
    target.write_bytes(picture)
    info.write_bytes(plistlib.dumps({**about, "CFBundleIconFile": name}))
    for old in folder.glob("*.icns"):
        if old.stem != name:
            old.unlink()
    os.utime(path)


def _titles(names: dict[str, str]) -> str:
    return f"\nName={names['en']}\nName[zh]={names['zh']}\n"


def entry(cmd: list[str], env: dict[str, str] | None = None) -> str:
    """一个 .desktop 文件。TryExec：程序没了的话，桌面自己会忽略它。"""
    line = [*(["env", *(f"{k}={v}" for k, v in env.items())] if env else []), *cmd]
    return (f"[Desktop Entry]\nType=Application{_titles(NAMES)}Icon={icon()}\nExec={' '.join(map(_quoted, line))}\n"
            f"TryExec={cmd[0]}\nTerminal=false\nCategories=Education;\n")


def _redraw_entry(path: Path, look: str) -> None:
    """只换一个 .desktop 文件里的图标。"""
    text = path.read_text(encoding="utf-8")
    new = re.sub(r"(?m)^Icon=(.*)$", lambda line: f"Icon={icon(look)}" if _drawn_here(line[1]) else line[0], text)
    if new != text:
        path.write_text(new, encoding="utf-8", newline="\n")


def _around() -> list[Path]:
    """图标可能在哪些文件夹里：平常放的地方、开机启动的，Windows 上还有固定在任务栏上的。"""
    from . import startup
    if _platform() == "mac" and startup._elsewhere():                      # “应用程序”里那个是平常装的那一份，不是这一份的
        return []
    found = [*(path.parent for path in places("")), startup._folder()]
    if _platform() == "windows" and (roaming := _folder(0x1a)):
        found.append(roaming / "Microsoft/Internet Explorer/Quick Launch/User Pinned/TaskBar")
    return [folder for folder in found if folder]


def wear(look: str) -> None:
    """桌宠换了形象，图标也换。用户改过名字的、固定在任务栏上的一起换；用户自己给它挑了别的图标的，不动。"""
    kind, redraw = {"windows": ("*.lnk", _redraw_link), "mac": ("*.app", _redraw_app)}.get(_platform(), ("*.desktop", _redraw_entry))
    for path in [path for folder in _around() for path in folder.glob(kind)]:
        try:
            if _ours(path):
                redraw(path, look)
        except Exception:  # noqa: BLE001  这一个不让改，或者坏了：别的照样换
            pass


def _plist_matches(path: Path, key: str, value: str) -> bool:
    import plistlib
    from xml.parsers.expat import ExpatError
    try:
        if is_directory_link(path) or not path.is_file():
            return False
        data = plistlib.loads(path.read_bytes())
        return isinstance(data, dict) and data.get(key) == value
    except (OSError, ValueError, TypeError, plistlib.InvalidFileException, ExpatError):
        return False


# 命令可能在系统的快捷方式或 pythonw 的启动参数里。模块名要完整匹配。
_RUNS_PET = re.compile(rb"""(?:^|[\s'"])-m[\s'",]+woban\.pet(?:[\s'"]|$)""")


def _ours(path: Path) -> bool:
    """只凭名字认不出是谁的图标。旧版也有相同的应用标识或启动命令，搬过位置后仍然认得。"""
    try:
        if is_directory_link(path):
            return False
        system = _platform()
        if system == "mac":
            contents = path / "Contents"
            if any(is_directory_link(contents / name) for name in ("", "Resources", "MacOS", "MacOS/monash-pet")):
                return False
            return _plist_matches(contents / "Info.plist", "CFBundleIdentifier", APP_ID)
        if not path.is_file():
            return False
        with patiently(lambda: path.open("rb")) as stream:
            data = stream.read(1024 * 1024)
        if system == "windows":
            if _RUNS_PET.search(data):            # 非 Unicode 的快捷方式
                return True
            names = ("woban.pet", str(HOME / "pet.ico"), str(HOME / "icons") + os.sep)
            if os.name != "nt" or not any(name.encode("utf-16-le") in data for name in names):
                return False
            # .lnk 用长度分隔字段，搬过数据的按启动参数认。借用了图标的别的软件，工作目录也要核对。
            text = ctypes.create_unicode_buffer(32768)
            size = ctypes.c_int(len(text))
            with _shell_link() as (call, link, file):
                call(file, 5, ctypes.c_wchar_p(str(path)), ctypes.c_int(0))  # Load，只读
                call(link, 10, text, size)                                  # GetArguments
                if _RUNS_PET.search(text.value.encode("utf-8")):
                    return True
                call(link, 8, text, size)                                   # GetWorkingDirectory
                if Path(text.value) != HOME:
                    return False
                call(link, 16, text, size, ctypes.byref(ctypes.c_int()))    # GetIconLocation
                return _drawn_here(text.value)
        return any(line.startswith(b"Exec=") and _RUNS_PET.search(line) for line in data.splitlines())
    except OSError:
        return False


def _make(path: Path, name: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if _platform() == "windows":
        _link(path, command(), icon())
    elif _platform() == "mac":
        _app(path, command(), name)
    else:
        path.write_text(entry(command()), encoding="utf-8", newline="\n")


def add() -> list[Path]:
    """放好图标，返回放在了哪里。再运行一次会更新成现在的安装位置。"""
    name = NAMES[system_lang()]
    targets = places(name)
    for path in targets:                          # 先检查全部位置，再动原来还能用的图标
        if os.path.lexists(path) and not _ours(path):
            raise FileExistsError(f"{path.name} 已被占用，保留原文件")
    remove()                                      # 换过系统语言的话，别留下两个
    for path in targets:
        _make(path, name)
    return targets


def _rename(path: Path, new: Path) -> None:
    """把一个图标从程序以前的名字换成现在的，放在哪里、打开什么、是什么样子都不变。打开的是另一份数据的，留给那一份自己换。

    Linux 上名字写在文件里面，文件名不变，path 和 new 是同一个。
    """
    if not _ours(path):
        return
    if _platform() == "windows":
        if not os.path.lexists(new) and str(HOME).encode("utf-16-le") in path.read_bytes():
            path.rename(new)
    elif _platform() == "mac":
        import plistlib

        from . import startup
        info = path / "Contents" / "Info.plist"
        about = plistlib.loads(info.read_bytes())
        if not os.path.lexists(new) and not startup._elsewhere() and about.get("CFBundleIdentifier") == APP_ID:
            info.write_bytes(plistlib.dumps({**about, "CFBundleName": new.stem}))
            path.rename(new)
            os.utime(new)
    else:
        text = path.read_text(encoding="utf-8")
        if _titles(OLD_NAMES) in text and str(HOME) in text:
            path.write_text(text.replace(_titles(OLD_NAMES), _titles(NAMES)), encoding="utf-8", newline="\n")


def rename() -> None:
    """程序改过名字：图标还叫以前的名字的，都换成现在的。

    用户自己起了名字的、删掉了的不管。固定在任务栏上的也不动，系统是按文件名记着它的。开机启动的那个见 startup.py。
    """
    for lang, old in OLD_NAMES.items():
        for path, new in zip(places(old), places(NAMES[lang])):
            try:
                _rename(path, new)
            except Exception:  # noqa: BLE001  这一个不让改，或者坏了：旧名字照样能用，下次打开再试
                pass


def _found() -> dict[Path, str]:
    """放着的图标，和它们叫的名字。程序以前的名字也认得。"""
    return {path: name for name in (*OLD_NAMES.values(), *NAMES.values()) for path in places(name) if _ours(path)}


def renew() -> None:
    """已经有的图标照现在的位置重写，用户删掉了的不再放回来。"""
    for path, name in _found().items():
        _make(path, name)


def installed() -> bool:
    """用户点得到安伴的图标吗。"""
    return bool(_found())


def _quoted(word: str) -> str:
    """.desktop 文件的 Exec 有自己的引号规则，和 shell 不一样。"""
    word = "".join("\\" + c if c in '"`$\\' else c for c in word.replace("%", "%%"))
    return f'"{word}"'.replace("\\", "\\\\")


def remove() -> bool:
    import shutil
    found = _found()
    for path in found:
        if _platform() == "mac":                 # 只有核对过标识的 .app 是目录
            shutil.rmtree(path)
        else:
            path.unlink()
    return bool(found)


def main() -> int:
    if (why := pet.problem()):
        print(why)
        return 1
    from . import startup
    try:
        add()
    except OSError as e:                          # 图标放不上不该挡住使用
        print(f"桌面图标没放成（{e}），桌宠照样能用")
    startup.refresh()                             # 以前开过“开机时出现”的，换成现在的位置
    if not pet.start():
        pet.show()
    return 0


if __name__ == "__main__":
    if os.name == "nt" and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
