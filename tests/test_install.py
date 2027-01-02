"""双击安装：图标、安装文件，以及改名后还找得到原来的数据。"""
import os
import re
import shutil
import struct
import subprocess
import sys
import zlib
from pathlib import Path
from unittest.mock import patch

import pytest

from woban import desk_pages, home, pet, pet_art, shortcut, startup

ROOT = Path(__file__).resolve().parent.parent
AROUND, RENAME = shortcut._around, shortcut.rename      # conftest 让它们什么都不做，这里留着真的


def test_icon_files_are_valid():
    data = pet_art.ico((32, 256))
    kind, count = struct.unpack("<HH", data[2:6])
    assert (kind, count) == (1, 2)
    for i, size in enumerate((32, 256)):
        w, h, _, _, _, bits, length, at = struct.unpack("<BBBBHHII", data[6 + 16 * i:22 + 16 * i])
        image = data[at:at + length]
        assert (w, h, bits) == (size % 256, size % 256, 32) and struct.unpack(">II", image[16:24]) == (size, size)
        body = image[image.index(b"IDAT") + 4:image.index(b"IEND") - 8]
        pixels = zlib.decompress(body)
        assert len(pixels) == size * (size * 4 + 1) and pixels[1:5] == b"\0\0\0\0" and b"\xff" in pixels
    assert at + length == len(data)
    whole = pet_art.ico()                                                            # 每种缩放比例要的大小都在里面，不用 Windows 自己去缩
    assert {16, 20, 24, 30, 32, 36, 40, 48, 60, 64, 72, 96, 0} == {whole[6 + 16 * i] for i in range(struct.unpack("<H", whole[4:6])[0])}
    icns = pet_art.icns()
    assert icns[:4] == b"icns" and struct.unpack(">I", icns[4:8])[0] == len(icns) and icns != pet_art.icns("cat")


@pytest.fixture
def places(tmp_path, monkeypatch):
    monkeypatch.setattr(shortcut, "HOME", tmp_path / "数据")
    monkeypatch.setattr(shortcut, "places", lambda name: [tmp_path / f"桌面 é/{name}.lnk", tmp_path / f"开始/{name}.lnk"])
    monkeypatch.setattr(shortcut, "system_lang", lambda: "zh")
    return tmp_path


def test_windows_shortcut_uses_utf8_even_in_isolated_mode(monkeypatch):
    # Python 3.10 的 -I 会忽略 PYTHONUTF8，中文开发路径写进 .pth 后按系统代码页读就起不来。
    monkeypatch.setattr(shortcut, "_platform", lambda: "windows")
    monkeypatch.setattr(shortcut.pet, "command", lambda: [
        sys.executable, "-c", "import sys; print(sys.flags.isolated, sys.flags.utf8_mode)"])
    result = subprocess.run(shortcut.command(show=False), capture_output=True, timeout=30, check=True)
    assert result.stdout.strip() == b"1 1"


@pytest.mark.skipif(sys.platform != "win32", reason=".lnk 只有 Windows 有")
def test_windows_shortcut_starts_the_pet_without_a_console(places, monkeypatch):
    import os
    import time
    out = places / "结果.txt"
    monkeypatch.setattr(shortcut.pet, "command", lambda: [
        sys.executable, "-c", "import sys,ctypes,pathlib;k=ctypes.windll;h=k.kernel32.GetConsoleWindow();"
        f"pathlib.Path({str(out)!r}).write_text(sys.argv[1]+str(bool(h and k.user32.IsWindowVisible(h))))"])
    made = shortcut.add()
    assert [p.name for p in made] == ["安伴.lnk"] * 2 and all(p.stat().st_size for p in made)
    assert [p.name for p in (places / "数据" / "icons").iterdir()] == [shortcut.icon().name] and shortcut.icon().name.startswith("wombat-")
    os.startfile(made[0])
    end = time.monotonic() + 15
    while time.monotonic() < end and not (out.exists() and out.read_text()):
        time.sleep(0.05)
    assert out.read_text() == "showFalse"
    monkeypatch.setattr(shortcut, "system_lang", lambda: "en")                     # 换了系统语言再装一次，不留下两个
    assert [p.name for p in shortcut.add()] == ["Anban.lnk"] * 2 and not made[0].exists()
    assert shortcut.remove() and not shortcut.remove()


def test_mac_app_and_linux_entry(tmp_path, monkeypatch):
    import plistlib
    monkeypatch.setattr(shortcut, "HOME", tmp_path / "data")
    monkeypatch.setattr(shortcut.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(shortcut, "command", lambda: ["/opt/my tools/python", "-m", "woban.pet", "show"])
    monkeypatch.setattr(shortcut, "system_lang", lambda: "en")
    monkeypatch.setattr(shortcut, "_platform", lambda: "mac")
    app = shortcut.add()[0]
    info = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
    script = (app / "Contents" / "MacOS" / info["CFBundleExecutable"]).read_text(encoding="utf-8")
    assert app == tmp_path / "Applications" / "Anban.app" and info["CFBundleName"] == "Anban"
    assert script == "#!/bin/sh\nexec '/opt/my tools/python' -m woban.pet show\n"
    assert (app / "Contents" / "Resources" / f"{info['CFBundleIconFile']}.icns").read_bytes() == pet_art.icns()
    assert shortcut.remove() and not app.exists()
    monkeypatch.setattr(shortcut, "_platform", lambda: "other")
    entry = shortcut.add()[0].read_text(encoding="utf-8")
    assert "Name=Anban\nName[zh]=安伴\n" in entry and 'Exec="/opt/my tools/python" "-m" "woban.pet" "show"\n' in entry and shortcut.installed()
    assert shortcut._quoted('100% $a"b') == r'"100%% \\$a\\"b"'                    # .desktop 自己的规则
    assert shortcut.remove() and not shortcut.installed()


def test_a_new_picture_gets_a_new_file_name(places, monkeypatch):
    # Windows 按文件名记图标：同一个文件换了画面，桌面上还是旧的。
    monkeypatch.setattr(shortcut, "_platform", lambda: "windows")
    monkeypatch.setattr(pet, "load_state", lambda: {"look": "cat"})
    cat = shortcut.icon()
    assert cat == shortcut.icon("cat") != shortcut.icon("koala") and cat.name.startswith("cat-") and cat.read_bytes() == pet_art.ico(look="cat")
    monkeypatch.setattr(pet_art, "ico", lambda look: b"drawn again " + look.encode())
    assert shortcut.icon() != cat and shortcut.icon().read_bytes() == b"drawn again cat" and cat.exists()


def _icon(link):
    import ctypes
    text, number = ctypes.create_unicode_buffer(1024), ctypes.c_int()
    with shortcut._shell_link() as (call, it, file):
        call(file, 5, ctypes.c_wchar_p(str(link)), ctypes.c_int(0))
        call(it, 16, text, ctypes.c_int(len(text)), ctypes.byref(number))
    return Path(text.value)


@pytest.mark.skipif(sys.platform != "win32", reason=".lnk 只有 Windows 有")
def test_windows_icons_follow_the_look_and_nothing_else_changes(places, monkeypatch):
    monkeypatch.setattr(shortcut, "_around", AROUND)
    monkeypatch.setattr(shortcut, "_folder", lambda number: places / "Roaming")
    monkeypatch.setattr(startup, "HOME", shortcut.HOME)
    desktop, menu = shortcut.add()
    pinned = places / "Roaming/Microsoft/Internet Explorer/Quick Launch/User Pinned/TaskBar/我的小熊.lnk"
    pinned.parent.mkdir(parents=True)
    shutil.copyfile(desktop, pinned)                                                # 固定在任务栏上的，用户还改了名字
    assert startup.turn(True) == ""
    mine = [desktop, pinned, *(places / "startup").iterdir()]
    old, chosen, foreign, broken = (desktop.with_name(f"{name}.lnk") for name in ("从旧版本来的", "自己挑了图标的", "另一份数据的", "坏的"))
    shortcut._link(old, ["python"], shortcut.HOME / "pet.ico")
    shortcut._link(chosen, ["python"], places / "my own.ico")
    broken.write_bytes(str(shortcut.HOME).encode("utf-16-le"))
    with monkeypatch.context() as m:
        m.setattr(shortcut, "HOME", places / "trial")
        shortcut._link(foreign, ["python"], places / "trial" / "pet.ico")
    menu.unlink()                                                                   # 用户删掉了的，不放回来
    before = {p: p.read_bytes() for p in (*mine, old, chosen, foreign, broken)}
    shortcut.wear("koala")
    assert {_icon(p) for p in (*mine, old)} == {shortcut.icon("koala")} and len(mine) == 3 and not menu.exists()
    assert all(p.read_bytes() == before[p] for p in (chosen, foreign, broken))
    shortcut.wear("wombat")
    assert {_icon(p) for p in (*mine, old)} == {shortcut.icon("wombat")}
    mine.remove(pinned)                                                             # 复制到别处的，Windows 存的时候会顺手改对它的相对路径
    assert all(p.read_bytes() == before[p] for p in mine) and len(mine) == 2         # 换回来一个字节都不差：别的都没动过
    monkeypatch.setattr(shortcut, "icon", lambda look="": (_ for _ in ()).throw(OSError("disk full")))
    shortcut.wear("koala")
    assert all(p.read_bytes() == before[p] for p in mine)


def test_mac_and_linux_icons_follow_the_look(tmp_path, monkeypatch):
    import plistlib
    monkeypatch.setattr(shortcut, "HOME", tmp_path / "data")
    monkeypatch.setattr(shortcut.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(shortcut, "_around", AROUND)
    monkeypatch.delenv("WOBAN_HOME")
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.setattr(shortcut, "_platform", lambda: "mac")
    app, pictures = shortcut.add()[0], []
    others = {app.with_name(f"{name}.app") / "Contents" / "Info.plist": data for name, data in (
        ("Other", plistlib.dumps({"CFBundleIdentifier": "com.example.other", "CFBundleIconFile": "icon"})), ("Broken", b"no plist"))}
    for path, data in others.items():
        path.parent.mkdir(parents=True)
        path.write_bytes(data)

    def about():
        info = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
        picture = info.pop("CFBundleIconFile")
        assert [p.stem for p in (app / "Contents" / "Resources").iterdir()] == [picture]           # 不留着旧的
        pictures.append(picture.partition("-")[0])
        return info
    before = about()
    os.utime(app, (0, 0))
    shortcut.wear("cat")
    assert about() == before and app.stat().st_mtime > 0                            # 时间变了，访达才会重新去看
    monkeypatch.setenv("WOBAN_HOME", str(tmp_path / "trial"))                       # 指定了别的数据目录的，“应用程序”里那个不是它的
    shortcut.wear("koala")
    assert about() == before and pictures == ["wombat", "cat", "cat"] and all(path.read_bytes() == data for path, data in others.items())

    monkeypatch.setattr(shortcut, "_platform", lambda: "other")
    entry = shortcut.add()[0]
    text = entry.read_text(encoding="utf-8")
    off, other = tmp_path / "startup" / "woban.desktop", entry.with_name("other.desktop")
    off.parent.mkdir()
    off.write_text(text.replace(str(shortcut.icon()), str(shortcut.HOME / "pet.png")) + "Hidden=true\n", encoding="utf-8")      # 从旧版本来的，关着
    other.write_text("[Desktop Entry]\nIcon=other\n", encoding="utf-8")
    shortcut.wear("cat")
    now = text.replace(str(shortcut.icon()), str(shortcut.icon("cat")))
    assert now != text and entry.read_text(encoding="utf-8") == now and off.read_text(encoding="utf-8") == now + "Hidden=true\n"
    assert other.read_text(encoding="utf-8") == "[Desktop Entry]\nIcon=other\n"


def before_the_new_name():
    """像 1.0.0 那样放图标：那时候叫窝伴。"""
    return patch.dict(desk_pages.NAMES, desk_pages.OLD_NAMES)


@pytest.mark.skipif(sys.platform != "win32", reason=".lnk 只有 Windows 有")
def test_windows_icons_get_the_new_name(places, monkeypatch):
    with before_the_new_name():
        desktop, menu = shortcut.add()
    assert desktop.name == "窝伴.lnk" and shortcut.installed()
    english, own, other = (desktop.with_name(f"{name}.lnk") for name in ("Woban", "我的小熊", "安伴 旧的"))
    own.write_bytes(desktop.read_bytes())
    other.write_bytes(desktop.read_bytes())
    with monkeypatch.context() as m:                                                # 同名的，但打开的是另一份数据
        m.setattr(shortcut, "HOME", places / "trial")
        shortcut._link(english, ["python", "-m", "woban.pet"], places / "trial" / "pet.ico")
    before = {p.name: p.read_bytes() for p in desktop.parent.iterdir()}
    menu.unlink()                                                                   # 用户删掉了的，不放回来
    RENAME()
    after = {p.name: p.read_bytes() for p in desktop.parent.iterdir()}
    assert after == {name.replace("窝伴", "安伴"): data for name, data in before.items()} and "安伴.lnk" in after      # 里面一个字节都没动
    assert not list(menu.parent.iterdir())
    RENAME()
    assert {p.name: p.read_bytes() for p in desktop.parent.iterdir()} == after
    new = desktop.with_name("安伴.lnk")
    shortcut._link(desktop, ["python", "-m", "woban.pet"], shortcut.HOME / "pet.ico")  # 两个名字都有，谁也不盖掉谁
    older = desktop.read_bytes()
    RENAME()
    assert new.read_bytes() == after["安伴.lnk"] and desktop.read_bytes() == older
    with monkeypatch.context() as m:
        written = []
        m.setattr(shortcut, "_link", lambda path, cmd, icon: written.append(path))
        shortcut.renew()                                                            # 换过位置的，叫哪个名字的都照现在的写
    assert sorted(written) == sorted((new, desktop, english))
    assert [p.name for p in shortcut.add()] == ["安伴.lnk"] * 2 and not desktop.exists()      # 重新安装也只留新名字的
    with before_the_new_name():
        shortcut.add()
    assert shortcut.remove() and not desktop.exists() and not shortcut.installed() and own.exists()      # 卸载时旧名字的也认得


def test_mac_and_linux_icons_get_the_new_name(tmp_path, monkeypatch):
    import plistlib
    monkeypatch.setattr(shortcut, "HOME", tmp_path / "data")
    monkeypatch.setattr(shortcut.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(shortcut, "system_lang", lambda: "zh")
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.setattr(shortcut, "_platform", lambda: "mac")

    def inside(app):
        files = {p.relative_to(app).as_posix(): p.read_bytes() for p in app.rglob("*") if p.is_file()}
        return plistlib.loads(files.pop("Contents/Info.plist")), files
    with before_the_new_name():
        app = shortcut.add()[0]
    foreign = app.with_name("Woban.app") / "Contents" / "Info.plist"
    foreign.parent.mkdir(parents=True)
    foreign.write_bytes(plistlib.dumps({"CFBundleIdentifier": "com.example.other"}))
    about, files = inside(app)
    assert app.name == "窝伴.app" and about["CFBundleName"] == "窝伴"
    RENAME()
    assert app.exists()                                                             # 指定了别的数据目录的，“应用程序”里那个不是它的
    monkeypatch.delenv("WOBAN_HOME")
    os.utime(app, (0, 0))
    RENAME()
    new = app.with_name("安伴.app")
    assert not app.exists() and inside(new) == (about | {"CFBundleName": "安伴"}, files) and new.stat().st_mtime > 0
    assert plistlib.loads(foreign.read_bytes()) == {"CFBundleIdentifier": "com.example.other"}
    assert shortcut.remove() and not new.exists()
    assert plistlib.loads(foreign.read_bytes()) == {"CFBundleIdentifier": "com.example.other"}

    monkeypatch.setattr(shortcut, "_platform", lambda: "other")
    with before_the_new_name():
        entry = shortcut.add()[0]
    text = entry.read_text(encoding="utf-8")
    assert "\nName=Woban\nName[zh]=窝伴\n" in text
    with monkeypatch.context() as m:
        m.setattr(shortcut, "HOME", tmp_path / "trial")                             # 打开的是另一份数据
        RENAME()
    assert entry.read_text(encoding="utf-8") == text
    RENAME()
    assert entry.read_text(encoding="utf-8") == text.replace("Name=Woban\nName[zh]=窝伴\n", "Name=Anban\nName[zh]=安伴\n")
    entry.write_text(text.replace("Name=Woban", "Name=My pet"), encoding="utf-8")   # 用户自己起了名字
    RENAME()
    assert "Name=My pet\nName[zh]=窝伴\n" in entry.read_text(encoding="utf-8")


def test_a_failed_icon_does_not_stop_the_pet(monkeypatch, capsys):
    started = []
    monkeypatch.setattr(shortcut, "add", lambda: (_ for _ in ()).throw(OSError("no desktop")))
    monkeypatch.setattr(pet, "problem", lambda: None)
    monkeypatch.setattr(pet, "start", lambda: started.append(1) or True)
    assert shortcut.main() == 0 and started
    monkeypatch.setattr(pet, "problem", lambda: "没有图形桌面")
    assert shortcut.main() == 1 and "没有图形桌面" in capsys.readouterr().out


def test_installer_files_fit_their_systems():
    for name in ("Install-Windows.cmd", "Uninstall-Windows.cmd"):
        text = (ROOT / name).read_bytes().decode("ascii")                           # 批处理里有中文会乱码
        assert "scripts\\install.ps1" in text and "goto" not in text
        assert text.index("powershell") < text.index("exit /b %errorlevel%")         # 没装成的话，自动检查要看得出来
    script = (ROOT / "scripts" / "install.ps1").read_bytes()
    assert script.startswith(b"\xef\xbb\xbf")                                       # 没有 BOM，PowerShell 5.1 认不出中文
    body = script.decode("utf-8-sig")
    for code in re.findall(r"-c '([^']*)'", body):
        assert '"' not in code                                                      # PowerShell 5.1 传参时会丢掉双引号
        compile(code, "install", "exec")
    assert "--python $version" in body and "'cpython-3.13-windows-x86_64-none'" in body          # ARM 的电脑上要 x64 的 Python
    mac = (ROOT / "Install-Mac.command").read_bytes()
    assert mac.startswith(b"#!/bin/bash\n") and b"\r" not in mac
    rules = (ROOT / ".gitattributes").read_text(encoding="utf-8")
    assert "*.cmd text eol=crlf" in rules and "*.command text eol=lf" in rules


def test_installer_handles_a_hash_in_the_extracted_folder(tmp_path):
    # 只让替身 uv 记录安装参数，故意让它报错退出，不能安装软件或启动桌宠。
    windows = sys.platform == "win32"
    source = tmp_path / "安伴 #1"
    scripts = source / "scripts"
    scripts.mkdir(parents=True)
    (source / "pyproject.toml").touch()
    name = "install.ps1" if windows else "install.sh"
    script = scripts / name
    shutil.copyfile(ROOT / "scripts" / name, script)
    stub = tmp_path / "fake_uv.py"
    stub.write_text("""
from pathlib import Path
import sys
args = sys.argv[1:]
home = Path(__file__).parent
if args[:2] == ["tool", "dir"]:
    print(home / "empty")
elif args[0] == "build":
    folder = Path(args[args.index("--out-dir") + 1])
    (folder / "woban-1.0.1-py3-none-any.whl").touch()
elif args[:2] == ["tool", "install"]:
    (home / "argument").write_text(args[-1], encoding="utf-8")
    sys.exit(1)
else:
    sys.exit(2)
""", encoding="utf-8")
    env = {**os.environ, "WOBAN_NO_PAUSE": "1", "UV_OFFLINE": "1", "UV_TOOL_DIR": str(tmp_path / "empty"),
           "UV_TOOL_BIN_DIR": str(tmp_path / "bin"), "TEST_PYTHON": sys.executable, "TEST_UV": str(stub)}
    if windows:
        command = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)]
        (tmp_path / "uv.cmd").write_text('@echo off\n"%TEST_PYTHON%" -X utf8 "%TEST_UV%" %*\n', encoding="ascii")
    else:
        command = ["bash", str(script)]
        shim = tmp_path / "uv"
        shim.write_text('#!/bin/sh\nexec "$TEST_PYTHON" "$TEST_UV" "$@"\n', encoding="ascii")
        shim.chmod(0o700)
    env["PATH"] = str(tmp_path) + os.pathsep + env["PATH"]
    result = subprocess.run(command, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=40)
    assert result.returncode == 1, result.stderr
    wheel = Path((tmp_path / "argument").read_text(encoding="utf-8"))
    assert wheel.suffix == ".whl" and "#" not in str(wheel)
    assert not wheel.exists()


def test_the_data_folder_has_our_name():
    assert home.DEFAULT_HOME == home._base() / "woban"


def test_the_old_name_is_gone():
    for f in (ROOT / "src" / "woban").rglob("*.py"):
        text = f.read_text(encoding="utf-8")
        assert not re.search(r"monash[-_ ]?study[-_ ]?kit", text, re.I), f.name
    assert desk_pages.NAMES == {"zh": "安伴", "en": "Anban"} and desk_pages.OLD_NAMES == {"zh": "窝伴", "en": "Woban"}


def test_the_name_before_this_one_only_stays_where_it_must():
    """从 1.0.6 起叫安伴。看得见的地方不能再冒出窝伴，除了：认旧图标、更新后说一声、Google 页面上登记的名字、旧的下载链接、系统内部的标识。"""
    must = re.compile(r'^OLD_NAMES = |^NAMED = |"updated_name"|窝伴 Woban|-//Woban//|-Namespace Woban|Woban\.zip|1\.0\.5.*(called Woban|叫窝伴)')
    places = [*(ROOT / "src").rglob("*"), *(ROOT / "scripts").glob("*"), *(ROOT / "skills").rglob("*.md"), *ROOT.glob("*nstall-*"),
              *(ROOT / f"{name}.md" for name in ("README", "README.zh-CN", "PRIVACY", "SECURITY", "CONTRIBUTING", "AGENTS"))]
    texts = {p.relative_to(ROOT).as_posix(): p.read_text(encoding="utf-8-sig") for p in places if p.is_file() and "__pycache__" not in p.parts}
    left = [f"{name}: {line.strip()[:120]}" for name, text in texts.items() for line in text.splitlines()
            if re.search(r"窝伴|\bWoban\b", line) and not must.search(line)]
    assert left == [] and len(texts) > 60
