"""双击安装：图标、安装文件，以及改名后还找得到原来的数据。"""
import re
import struct
import sys
import zlib
from pathlib import Path

import pytest

from woban import desk_pages, home, pet, pet_art, shortcut

ROOT = Path(__file__).resolve().parent.parent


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
    icns = pet_art.icns()
    assert icns[:4] == b"icns" and struct.unpack(">I", icns[4:8])[0] == len(icns)


@pytest.fixture
def places(tmp_path, monkeypatch):
    monkeypatch.setattr(shortcut, "HOME", tmp_path / "数据")
    monkeypatch.setattr(shortcut, "places", lambda name: [tmp_path / f"桌面 é/{name}.lnk", tmp_path / f"开始/{name}.lnk"])
    monkeypatch.setattr(shortcut, "system_lang", lambda: "zh")
    return tmp_path


@pytest.mark.skipif(sys.platform != "win32", reason=".lnk 只有 Windows 有")
def test_windows_shortcut_starts_the_pet_without_a_console(places, monkeypatch):
    import os
    import time
    out = places / "结果.txt"
    monkeypatch.setattr(shortcut.pet, "command", lambda: [
        sys.executable, "-c", "import sys,ctypes,pathlib;k=ctypes.windll;h=k.kernel32.GetConsoleWindow();"
        f"pathlib.Path({str(out)!r}).write_text(sys.argv[1]+str(bool(h and k.user32.IsWindowVisible(h))))"])
    made = shortcut.add()
    assert [p.name for p in made] == ["窝伴.lnk"] * 2 and all(p.stat().st_size for p in made) and (places / "数据" / "pet.ico").exists()
    os.startfile(made[0])
    end = time.monotonic() + 15
    while time.monotonic() < end and not (out.exists() and out.read_text()):
        time.sleep(0.05)
    assert out.read_text() == "showFalse"
    monkeypatch.setattr(shortcut, "system_lang", lambda: "en")                     # 换了系统语言再装一次，不留下两个
    assert [p.name for p in shortcut.add()] == ["Woban.lnk"] * 2 and not made[0].exists()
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
    assert app == tmp_path / "Applications" / "Woban.app" and info["CFBundleName"] == "Woban"
    assert script == "#!/bin/sh\nexec '/opt/my tools/python' -m woban.pet show\n" and (app / "Contents" / "Resources" / "icon.icns").exists()
    assert shortcut.remove() and not app.exists()
    monkeypatch.setattr(shortcut, "_platform", lambda: "other")
    entry = shortcut.add()[0].read_text(encoding="utf-8")
    assert "Name=Woban\nName[zh]=窝伴\n" in entry and 'Exec="/opt/my tools/python" "-m" "woban.pet" "show"\n' in entry and shortcut.installed()
    assert shortcut._quoted('100% $a"b') == r'"100%% \\$a\\"b"'                    # .desktop 自己的规则
    assert shortcut.remove() and not shortcut.installed()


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


def test_the_data_folder_has_our_name():
    assert home.DEFAULT_HOME == home._base() / "woban"


def test_the_old_name_is_gone():
    for f in (ROOT / "src" / "woban").rglob("*.py"):
        text = f.read_text(encoding="utf-8")
        assert not re.search(r"monash[-_ ]?study[-_ ]?kit", text, re.I), f.name
    assert desk_pages.NAMES == {"zh": "窝伴", "en": "Woban"}
