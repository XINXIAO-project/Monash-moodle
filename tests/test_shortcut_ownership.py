"""图标或启动项的名字撞上了别的文件时，不动别人的东西。"""
import os
import plistlib
from pathlib import Path

import pytest

from woban import shortcut, startup

RENAME = shortcut.rename


@pytest.fixture
def desktop(tmp_path, monkeypatch):
    def select(system):
        for mod in (shortcut, startup):
            monkeypatch.setattr(mod, "_platform", lambda: system)
            monkeypatch.setattr(mod, "system_lang", lambda: "en")
            monkeypatch.setattr(mod, "HOME", tmp_path / "data")
        monkeypatch.delenv("WOBAN_HOME", raising=False)
        monkeypatch.setattr(startup, "MADE", tmp_path / "data" / "startup.json")
        monkeypatch.setattr(shortcut, "_folder", lambda number: tmp_path / str(number))
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
        monkeypatch.setattr(startup, "_switched_off", lambda path: False)
        icon = shortcut.places(shortcut.NAMES["en"])[0]
        icon.parent.mkdir(parents=True)
        return icon
    return select


def foreign_app(path, metadata):
    contents = path / "Contents"
    contents.mkdir(parents=True)
    (contents / "Info.plist").write_bytes(metadata)
    (contents / "notes").write_bytes(b"keep this")


def snapshot(folder):
    return {p.relative_to(folder): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


@pytest.mark.parametrize("system", ["windows", "mac", "other"])
def test_same_named_folder_is_never_an_icon(desktop, system):
    folder = desktop(system)
    folder.mkdir()
    data = folder / "important"
    data.write_bytes(b"keep this")
    assert not shortcut.remove()
    assert not shortcut.installed()
    with pytest.raises(FileExistsError):
        shortcut.add()
    assert data.read_bytes() == b"keep this"


@pytest.mark.parametrize("metadata", [
    plistlib.dumps({"CFBundleIdentifier": "org.example.other"}), b"broken", plistlib.dumps([]),
])
def test_an_unrelated_mac_app_survives_refresh_reinstall_and_removal(desktop, metadata):
    app = desktop("mac")
    foreign_app(app, metadata)
    before = snapshot(app)
    shortcut.renew()
    assert snapshot(app) == before
    assert not shortcut.installed()
    with pytest.raises(FileExistsError):
        shortcut.add()
    assert not shortcut.remove() and snapshot(app) == before


def test_conflict_keeps_the_working_old_icon(desktop):
    app = desktop("mac")
    name = shortcut.OLD_NAMES["en"]
    old = shortcut.places(name)[0]
    shortcut._make(old, name)
    foreign_app(app, plistlib.dumps({"CFBundleIdentifier": "org.example.other"}))
    before = snapshot(app.parent)
    RENAME()
    with pytest.raises(FileExistsError):
        shortcut.add()
    assert snapshot(app.parent) == before
    assert shortcut.remove() and not old.exists() and (app / "Contents" / "notes").is_file()


@pytest.mark.parametrize("part", ["app", "Contents", "Resources", "MacOS"])
def test_mac_shortcut_does_not_follow_directory_links(desktop, tmp_path, part):
    app = desktop("mac")
    outside = tmp_path / "outside"
    outside.mkdir()
    link = {"app": app, "Contents": app / "Contents"}.get(part, app / "Contents" / part)
    link.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(outside), str(link))
    else:
        link.symlink_to(outside, target_is_directory=True)
    try:
        info = app / "Contents" / "Info.plist"
        info.parent.mkdir(exist_ok=True)
        info.write_bytes(plistlib.dumps({"CFBundleIdentifier": shortcut.APP_ID}))
        before = snapshot(outside)
        shortcut.renew()
        assert not shortcut.remove() and link.is_dir()
        with pytest.raises(FileExistsError):
            shortcut.add()
        assert snapshot(outside) == before
    finally:
        if link.is_dir():
            link.rmdir() if os.name == "nt" else link.unlink()


@pytest.mark.parametrize("system", ["windows", "other"])
def test_an_unrelated_shortcut_is_not_replaced(desktop, system):
    path = desktop(system)
    other = b"[Desktop Entry]\nName=Other app\nExec=another-app\n"
    path.write_bytes(other)
    assert not shortcut.installed()
    assert not shortcut.remove()
    shortcut.renew()
    with pytest.raises(FileExistsError):
        shortcut.add()
    assert path.read_bytes() == other


@pytest.mark.parametrize("system", ["windows", "mac", "other"])
def test_leave_unrelated_startup_entry_alone(desktop, monkeypatch, system):
    desktop(system)
    path = startup.places()[0]
    path.parent.mkdir(parents=True, exist_ok=True)
    other = plistlib.dumps({"Label": "org.example.other"}) if system == "mac" else b"some other program"
    path.write_bytes(other)
    forgotten = []
    monkeypatch.setattr(startup, "_forget_switch", forgotten.append)
    assert not startup.is_on()
    startup.refresh()
    assert startup.turn(True) == "start_failed"
    assert startup.turn(False) == "" and path not in forgotten
    assert path.read_bytes() == other


@pytest.mark.parametrize("system", ["windows", "other"])
def test_a_similar_command_or_data_path_is_not_enough(desktop, system):
    path = desktop(system)
    data = (b'Exec="python" "-m" "woban.pet.extra"\n'
            + str(shortcut.HOME / "notes.txt").encode("utf-16-le"))
    path.write_bytes(data)
    assert not shortcut.remove() and path.read_bytes() == data


@pytest.mark.skipif(os.name != "nt", reason="Windows 快捷方式")
def test_borrowing_the_icon_does_not_make_a_link_ours(desktop, tmp_path, monkeypatch):
    link = desktop("windows")
    picture = shortcut.icon()
    with monkeypatch.context() as m:
        m.setattr(shortcut, "HOME", tmp_path / "another-program")
        shortcut.HOME.mkdir()
        shortcut._link(link, ["python", "-m", "another"], picture)
    before = link.read_bytes()
    assert not shortcut.remove() and link.read_bytes() == before
