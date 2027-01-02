"""开机时自动出现：三个系统各自的做法，系统自己的开关，换过位置以后的更新。全程在临时文件夹里，不碰这台电脑真正的启动项。"""
import plistlib
import sys
import time
import types
from pathlib import Path
from unittest.mock import patch

import pytest

from woban import cli, desk, pet, shortcut, startup
from woban.desk_pages import NAMES, OLD_NAMES, SAID, WORDS

FOLDER = startup._folder                      # conftest 会把它换成临时文件夹，这里留着真的


@pytest.fixture
def usual(monkeypatch, tmp_path):
    """平常装的那一份：没有用 WOBAN_HOME 指定别的数据目录。"""
    monkeypatch.delenv("WOBAN_HOME")
    monkeypatch.setattr(shortcut, "HOME", tmp_path / "data")
    monkeypatch.setattr(startup, "HOME", tmp_path / "data")
    monkeypatch.setattr(startup, "MADE", tmp_path / "data" / "startup.json")
    monkeypatch.setattr(shortcut, "places", lambda name: [tmp_path / "desktop" / name])
    return tmp_path


def _on_system(monkeypatch, system):
    for module in (shortcut, startup):
        monkeypatch.setattr(module, "_platform", lambda: system)
    monkeypatch.setattr(startup, "system_lang", lambda: "zh")


@pytest.fixture
def registry(monkeypatch):
    """假的 Windows：注册表是一个字典，快捷方式是一个文本文件。"""
    values: dict = {}

    class Key:
        def __enter__(self): return self
        def __exit__(self, *a): return False

    def missing(name):
        if name not in values:
            raise FileNotFoundError
    _on_system(monkeypatch, "windows")
    monkeypatch.setattr(startup, "_winreg", lambda: types.SimpleNamespace(
        HKEY_CURRENT_USER=1, KEY_QUERY_VALUE=1, KEY_SET_VALUE=2, OpenKey=lambda *a: Key(), SetValueEx=lambda key, name, _, kind, value: values.update({name: value}),
        QueryValueEx=lambda key, name: (missing(name), (values[name], 3))[1], DeleteValue=lambda key, name: (missing(name), values.pop(name))))
    monkeypatch.setattr(shortcut, "_link", lambda path, cmd, icon: path.write_text("\n".join(cmd), encoding="utf-8"))
    return values


def test_windows_uses_the_startup_folder_and_follows_the_task_manager(usual, registry, monkeypatch):
    link = usual / "startup" / "安伴.lnk"
    assert not startup.is_on() and startup.turn(True) == "" and startup.is_on()
    assert "woban.pet" in link.read_text(encoding="utf-8") and "WOBAN_HOME" not in link.read_text(encoding="utf-8")
    registry[link.name] = b"\x03\0\0\0" + bytes(8)                                # 在任务管理器里关掉了
    assert not startup.is_on()
    assert startup.turn(True) == "" and startup.is_on() and not registry          # 在安伴里打开，那边也跟着打开
    registry[link.name] = b"\x02" + bytes(11)
    assert startup.is_on()
    monkeypatch.setattr(startup, "system_lang", lambda: "en")                     # 换了系统语言：旧名字的也认得，不会留下两个
    assert startup.is_on() and startup.turn(True) == "" and [p.name for p in link.parent.iterdir()] == ["Anban.lnk"]
    assert startup.turn(False) == "" and startup.turn(False) == "" and not startup.is_on() and not list(link.parent.iterdir()) and not registry


def test_another_data_folder_gets_its_own_entry(registry, monkeypatch, tmp_path):
    monkeypatch.setattr(startup, "HOME", tmp_path / "my trial 试用")
    monkeypatch.setenv("WOBAN_HOME", str(startup.HOME))
    startup.turn(True)
    link, = (tmp_path / "startup").iterdir()
    assert link.name == "安伴 my-trial-试用.lnk"
    for system, name in (("mac", f"{startup.LABEL}.my-trial-试用.plist"), ("other", "woban-my-trial-试用.desktop")):
        _on_system(monkeypatch, system)
        assert [p.name for p in startup.places()] == [name]
        startup._write(startup.places()[0])
    agent = plistlib.loads((tmp_path / "startup" / f"{startup.LABEL}.my-trial-试用.plist").read_bytes())
    assert agent["Label"] == f"{startup.LABEL}.my-trial-试用" and agent["EnvironmentVariables"] == {"WOBAN_HOME": str(startup.HOME)}
    assert f'Exec="env" {shortcut._quoted(f"WOBAN_HOME={startup.HOME}")} "' in (tmp_path / "startup" / "woban-my-trial-试用.desktop").read_text(encoding="utf-8")


def test_mac_agent_shows_a_name_people_know(usual, monkeypatch):
    _on_system(monkeypatch, "mac")
    monkeypatch.setattr(startup, "_apple", lambda: 1 / 0)                         # 没有这个接口的旧系统
    monkeypatch.setattr(startup.sys, "executable", str(usual / "bin" / "python"))
    startup.turn(True)
    agent = plistlib.loads(startup.places()[0].read_bytes())
    assert agent["Label"] == startup.LABEL and agent["RunAtLoad"] and agent["ProgramArguments"] == [str(usual / "bin" / "python"), "-I", "-m", "woban.pet"]
    (usual / "bin").mkdir()
    (usual / "bin" / "woban").write_text("")
    assert startup.command() == [str(usual / "bin" / "woban"), "pet", "run"]      # “登录项”里显示的是文件名
    assert startup.is_on() and startup.turn(False) == "" and not startup.is_on()


def test_mac_asks_the_user_when_only_they_can_switch_it_on(usual, monkeypatch):
    _on_system(monkeypatch, "mac")
    opened, status = [], [2]
    monkeypatch.setattr(startup, "_apple", lambda: types.SimpleNamespace(openSystemSettingsLoginItems=lambda: opened.append(1)))
    monkeypatch.setattr(startup, "_switched_off", lambda path: status[0] == 2)
    assert startup.turn(True) == "start_allow" and opened and not startup.is_on()
    status[0] = 1
    assert startup.is_on() and startup.turn(True) == "" and len(opened) == 1


@pytest.mark.parametrize("switch", ["Hidden=true", "X-GNOME-Autostart-enabled = False"])
def test_linux_entry_and_the_switch_of_the_desktop(usual, monkeypatch, switch):
    _on_system(monkeypatch, "other")
    monkeypatch.setattr(pet, "command", lambda: ["/opt/my tools/python", "-m", "woban.pet"])
    startup.turn(True)
    entry, = startup.places()
    text = entry.read_text(encoding="utf-8")
    assert entry.name == "woban.desktop" and startup.is_on()
    assert text.startswith("[Desktop Entry]\nType=Application\nName=Anban\nName[zh]=安伴\n") and "TryExec=/opt/my tools/python\n" in text
    assert 'Exec="/opt/my tools/python" "-I" "-m" "woban.pet"\n' in text
    entry.write_text(text + switch + "\n", encoding="utf-8")
    assert not startup.is_on()
    startup.refresh()                                                             # 桌宠打开时不会偷偷改回去
    assert not startup.is_on()
    assert startup.turn(True) == "" and startup.is_on()


def test_real_folders(monkeypatch, tmp_path):
    monkeypatch.setattr(startup.Path, "home", lambda: tmp_path)
    _on_system(monkeypatch, "mac")
    assert FOLDER() == tmp_path / "Library" / "LaunchAgents"
    _on_system(monkeypatch, "other")
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    assert FOLDER() == tmp_path / ".config" / "autostart"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "settings"))
    assert FOLDER() == tmp_path / "settings" / "autostart"
    if sys.platform == "win32":
        _on_system(monkeypatch, "windows")
        assert FOLDER().parts[-2:] == ("Programs", "Startup")


def test_moved_program_or_data_is_written_again(usual, registry, monkeypatch):
    icon, link = usual / "desktop" / "安伴", usual / "startup" / "安伴.lnk"
    startup.refresh()
    assert not icon.exists() and not link.parent.exists()                         # 没有的不会添出来
    shortcut._make(icon, "安伴")
    startup.turn(True)
    before = icon.read_text(encoding="utf-8"), link.read_text(encoding="utf-8")
    marked = before[0] + "\nsame place"  # 保留模拟快捷方式的启动命令，另加一行辨认有没有重写
    icon.write_text(marked, encoding="utf-8")
    startup.refresh()
    assert icon.read_text(encoding="utf-8") == marked                       # 位置没变，不去动用户桌面上的东西
    registry[link.name] = b"\x03" + bytes(11)
    monkeypatch.setattr(pet, "command", lambda: ["/new/python", "-m", "woban.pet"])
    startup.refresh()
    for path, old in zip((icon, link), before):
        assert "/new/python" in path.read_text(encoding="utf-8") != old
    assert not startup.is_on() and registry                                       # 用户关掉了的还是关着
    monkeypatch.setenv("WOBAN_HOME", str(startup.HOME))                           # 指定了别的数据目录的，不抢平常那一份的图标
    monkeypatch.setattr(pet, "command", lambda: ["/trial/python", "-m", "woban.pet"])
    startup.refresh()
    assert "/new/python" in icon.read_text(encoding="utf-8") and "/new/python" in link.read_text(encoding="utf-8")


def test_the_entry_gets_the_new_name_and_keeps_its_switch(usual, registry, monkeypatch):
    folder = usual / "startup"

    def names():
        return sorted(p.name for p in folder.iterdir())
    with patch.dict(NAMES, OLD_NAMES):                                            # 1.0.0 放的：那时候叫窝伴
        startup.turn(True)
        monkeypatch.setattr(startup, "HOME", usual / "trial")
        monkeypatch.setenv("WOBAN_HOME", str(startup.HOME))
        startup.turn(True)
    assert names() == ["窝伴 trial.lnk", "窝伴.lnk"]
    trial = (folder / "窝伴 trial.lnk").read_bytes()
    registry["窝伴.lnk"] = off = b"\x03" + bytes(range(11))                        # 平常那一份的，在任务管理器里关掉了
    startup.refresh()
    assert names() == ["安伴 trial.lnk", "窝伴.lnk"] and (folder / "安伴 trial.lnk").read_bytes() == trial and startup.is_on()      # 只换自己那一个
    assert registry == {"窝伴.lnk": off}
    monkeypatch.delenv("WOBAN_HOME")
    monkeypatch.setattr(startup, "HOME", usual / "data")

    def refuse(path, new):
        raise PermissionError
    with monkeypatch.context() as m:
        m.setattr(startup.Path, "rename", refuse)
        startup.refresh()
    assert names() == ["安伴 trial.lnk", "窝伴.lnk"] and not startup.is_on()          # 不让改名：还是原来的样子
    startup.refresh()
    assert names() == ["安伴 trial.lnk", "安伴.lnk"] and registry == {"安伴.lnk": off} and not startup.is_on()      # 关掉了的还是关着
    assert startup.turn(True) == "" and startup.is_on() and not registry
    with patch.dict(NAMES, OLD_NAMES):
        startup.turn(True)
    assert names() == ["安伴 trial.lnk", "安伴.lnk", "窝伴.lnk"]                      # 两个名字都有：不盖掉，关的时候一起关
    startup.refresh()
    assert len(names()) == 3 and startup.turn(False) == "" and names() == ["安伴 trial.lnk"] and not startup.is_on()


def test_linux_entry_gets_the_new_name_and_stays_off(usual, monkeypatch):
    _on_system(monkeypatch, "other")
    with patch.dict(NAMES, OLD_NAMES):
        startup.turn(True)
    entry, = startup.places()
    text = entry.read_text(encoding="utf-8") + "Hidden=true\n"
    entry.write_text(text, encoding="utf-8")
    startup.refresh()
    assert entry.read_text(encoding="utf-8") == text.replace("Name=Woban\nName[zh]=窝伴\n", "Name=Anban\nName[zh]=安伴\n") != text and not startup.is_on()


def test_a_blocked_entry_is_said_in_the_window_and_the_terminal(usual, registry, monkeypatch, capsys):
    from test_desk import Browser

    write_link = shortcut._link

    def refuse(path, cmd, icon):
        raise PermissionError
    monkeypatch.setattr(shortcut, "_link", refuse)
    assert startup.turn(True) == "start_failed" and {"start_failed", "start_allow"} <= set(SAID)
    d = desk.Desk({}, lang="en", autostart=(startup.is_on, startup.turn))
    try:
        b = Browser(d)
        _, headers, _ = b.post("/do/set", csrf=d.csrf, key="autostart", value="1", back="/settings")
        assert headers["Location"] == "/settings?said=start_failed" and WORDS["en"]["start_failed"] in b.get(headers["Location"])[2]
        monkeypatch.setattr(shortcut, "_link", write_link)
        _, headers, _ = b.post("/do/set", csrf=d.csrf, key="autostart", value="1", back="/setup")
        assert headers["Location"] == "/setup" and startup.is_on()
        row = b.get("/settings")[2].split(WORDS["en"]["s_start_do"])[1]
        assert row.index('aria-checked="true"') < row.index("</form>")
    finally:
        d.close()
    monkeypatch.setattr(shortcut, "_link", refuse)
    monkeypatch.setattr(pet, "problem", lambda: None)
    monkeypatch.setattr(pet, "start", lambda: True)
    cli.main(["pet", "install"])
    assert "安全软件" in capsys.readouterr().out


def test_other_pythons_settings_do_not_reach_the_pet(monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr(pet, "problem", lambda: None)
    monkeypatch.setattr(pet, "Pet", lambda: types.SimpleNamespace(run=lambda: seen.append((dict(pet.os.environ), Path.cwd())), reopen=None))
    monkeypatch.setenv("PYTHONHOME", "C:/other")
    monkeypatch.chdir(tmp_path)
    assert cli.main(["pet", "run"]) == 0 and seen[0][0]["PYTHONHOME"] == "C:/other"
    assert seen[0][1].resolve() == pet.HOME.resolve()                                       # 子进程不会从启动它的文件夹里找模块
    monkeypatch.setattr(pet.sys, "flags", types.SimpleNamespace(isolated=1))
    assert pet.main([]) == 0 and "PYTHONHOME" not in seen[1][0]
    pet.LOCK_FILE.unlink()


@pytest.mark.skipif(sys.platform != "win32", reason=".lnk 只有 Windows 有")
def test_windows_link_starts_this_copy_without_a_console(monkeypatch, tmp_path):
    import os
    out = tmp_path / "结果.txt"
    monkeypatch.setattr(pet, "command", lambda: [
        sys.executable, "-c", "import os,ctypes,pathlib,sys;k=ctypes.windll;h=k.kernel32.GetConsoleWindow();"
        f"pathlib.Path({str(out)!r}).write_text(repr((os.environ.get('WOBAN_HOME'), bool(h and k.user32.IsWindowVisible(h)), sys.flags.isolated)), encoding='utf-8')"])
    monkeypatch.setattr(startup, "HOME", tmp_path / "别的 é")
    monkeypatch.setenv("WOBAN_HOME", str(startup.HOME))
    assert startup.turn(True) == "" and startup.is_on()
    monkeypatch.delenv("WOBAN_HOME")                                              # 系统登录后没有这个变量，要靠启动项自己带上
    link, = (tmp_path / "startup").iterdir()
    os.startfile(link)
    end = time.monotonic() + 15
    while time.monotonic() < end and not (out.exists() and out.read_text(encoding="utf-8")):
        time.sleep(0.05)
    assert out.read_text(encoding="utf-8") == repr((str(startup.HOME), False, 1))
