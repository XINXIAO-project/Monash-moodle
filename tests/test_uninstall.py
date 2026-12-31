"""卸载：AI 软件里的、图标、开机启动都收掉；删数据前先吊销 Google 授权；没删干净要照实说。"""
import json
import types

import pytest

from woban import claude_setup, cli, cli_manage, clients, google_export as G, home as H, jobs, keepalive_service, paths, pet, shortcut, site_window, startup


@pytest.fixture(autouse=True)
def quick(monkeypatch, tmp_path):
    monkeypatch.setattr(keepalive_service, "system_lang", lambda: "zh")
    for name in ("FILES_DIR", "DATA_DIR", "ED_FILES_DIR"):
        monkeypatch.setattr(paths, name, tmp_path / "kit" / name)
    settles = cli_manage._settles
    monkeypatch.setattr(cli_manage, "_settles", lambda done, seconds=0: settles(done, 0))


@pytest.fixture
def home(tmp_path):
    home = tmp_path / "kit"
    for folder in (home / "secrets", home / "profiles" / "alice" / "secrets"):
        folder.mkdir(parents=True)
        (folder / "gmail-token.json").write_text("{}")
    (home / "files").mkdir()
    return home


def test_delete_all_data_revokes_every_google_token_first(home, monkeypatch, capsys):
    seen = []
    monkeypatch.setattr(G, "revoke_token", lambda path: seen.append(path))
    (home / "secrets" / "ed-token").write_text("made up")
    assert cli.delete_all_data(home, home / "secrets") is True
    assert not home.exists()
    names = {(p.parent.parent.name, p.name) for p in seen}
    assert ("kit", "gmail-token.json") in names and ("alice", "google-drive-token.json") in names
    assert "edstem.org" in capsys.readouterr().out            # Ed 的令牌只能自己到网站上删


def test_delete_all_data_keeps_everything_when_revoking_fails(home, monkeypatch, capsys):
    def fail(path):
        raise G.GoogleError("made up")
    monkeypatch.setattr(G, "revoke_token", fail)
    assert cli.delete_all_data(home, home / "secrets") is False
    assert (home / "secrets" / "gmail-token.json").exists() and (home / "files").exists()
    assert "数据都还没有删" in capsys.readouterr().out


@pytest.mark.parametrize("folder", ["pages-1", "browser-profile", "profiles/alice/pages-2"])
def test_an_open_window_stops_it_before_anything_is_deleted(home, monkeypatch, capsys, folder):
    """开着的浏览器占着它自己的登录信息：Windows 上删不掉，别的系统上退出时会再写一遍。"""
    (home / folder).mkdir(parents=True)
    monkeypatch.setattr(site_window, "_running", lambda f: f == home / folder)
    monkeypatch.setattr(G, "revoke_token", lambda path: pytest.fail("the sign-in is still needed"))
    assert cli.delete_all_data(home, home / "secrets") is False
    assert (home / "secrets" / "gmail-token.json").exists() and "先把它们关掉" in capsys.readouterr().out


@pytest.mark.parametrize("folder", ["pages-2", "profiles/new/pages-2"])
def test_new_window_during_uninstall_is_detected_before_revocation(home, monkeypatch, folder):
    first, second = home / "pages-1", home / folder
    first.mkdir()
    active = {first}

    def check_twice(done):
        assert not done()
        active.remove(first)
        second.mkdir(parents=True)
        active.add(second)
        return done()

    monkeypatch.setattr(cli_manage, "_settles", check_twice)
    monkeypatch.setattr(site_window, "_running", active.__contains__)
    monkeypatch.setattr(G, "revoke_token", lambda _: pytest.fail("the new window is still active"))
    assert not cli.delete_all_data(home, home / "secrets")
    assert (home / "secrets" / "gmail-token.json").exists()


def test_uninstall_includes_profiles_created_while_waiting(home, monkeypatch):
    token = home / "profiles/new/secrets/gmail-token.json"
    revoked = []

    def running(folder):
        if folder == home / "browser-profile" and not token.exists():
            token.parent.mkdir(parents=True)
            token.write_text("{}")
            return True
        return False

    monkeypatch.setattr(cli_manage, "_settles", lambda done: done() or done())
    monkeypatch.setattr(site_window, "_running", running)
    monkeypatch.setattr(G, "revoke_token", revoked.append)
    assert cli.delete_all_data(home, home / "secrets")
    assert token in revoked and not home.exists()


def test_files_in_use_are_not_called_deleted(home, monkeypatch, capsys):
    monkeypatch.setattr(G, "revoke_token", lambda path: None)
    (home / "secrets" / "ed-token").write_text("made up")
    monkeypatch.setattr("shutil.rmtree", lambda path, ignore_errors: (home / "secrets" / "ed-token").unlink())          # 有程序占着别的，删不掉
    assert cli.delete_all_data(home, home / "secrets") is False
    said = capsys.readouterr().out
    assert str(home) in said and "没有删干净" in said and "都删掉了" not in said
    assert "edstem.org" in said                               # 下次再卸时令牌的文件已经没了，所以现在就要说


def test_the_note_of_where_the_data_was_goes_too(home, tmp_path, monkeypatch, capsys):
    default = tmp_path / "default"
    default.mkdir()
    pointer = default / "location.json"
    monkeypatch.setattr(G, "revoke_token", lambda path: None)
    monkeypatch.setattr(paths, "DEFAULT_HOME", default)
    monkeypatch.setattr(paths, "LOCATION_FILE", pointer)
    find = H.resolve_home
    monkeypatch.setattr(H, "resolve_home", lambda env: find(env, pointer, default))
    pointer.write_text(json.dumps({"home": str(tmp_path / "another copy")}), encoding="utf-8")
    monkeypatch.setattr(paths, "FILES_DIR", tmp_path / "my folder")
    paths.FILES_DIR.mkdir()
    assert cli.delete_all_data(home, home / "secrets") and pointer.exists()          # 那是另一份的
    said = capsys.readouterr().out
    assert f"没有动：{paths.FILES_DIR}" in said and paths.FILES_DIR.exists() and said.count("没有动") == 1          # 自己选的文件夹里可能还有别的东西
    home.mkdir()
    pointer.write_text(json.dumps({"home": str(home)}), encoding="utf-8")
    assert cli.delete_all_data(home, home / "secrets") and not default.exists()


@pytest.fixture
def machine(tmp_path, monkeypatch):
    """一台装着各种 AI 软件的电脑，都是假的。log 里是真正做了的事。"""
    m = types.SimpleNamespace(log=[], running=False, syncing=False, desktop=tmp_path / "claude_desktop_config.json", code=tmp_path / ".claude.json")
    monkeypatch.setattr(claude_setup, "desktop_config_path", lambda: m.desktop)
    monkeypatch.setattr(claude_setup, "desktop_running", lambda: m.running)
    monkeypatch.setattr(jobs, "syncing", lambda: m.syncing)
    monkeypatch.setattr(cli_manage.Path, "home", lambda: tmp_path)
    monkeypatch.setattr("shutil.which", lambda name: f"/npm/{name}.cmd" if name == "claude" else None)
    monkeypatch.setattr(cli_manage.subprocess, "run", lambda cmd, **k: m.log.append(cmd[0]) or types.SimpleNamespace(returncode=0))
    monkeypatch.setattr(clients, "disconnect", lambda key: (_ for _ in ()).throw(ValueError("broken")) if key == "cursor" else m.log.append(key))
    monkeypatch.setattr(startup, "turn", lambda on: m.log.append(f"startup {on}") or "")
    monkeypatch.setattr(pet, "stop", lambda: m.log.append("pet") or True)
    monkeypatch.setattr(shortcut, "remove", lambda: m.log.append("icon") or True)
    monkeypatch.setattr(keepalive_service, "uninstall", lambda: m.log.append("keepalive") or True)
    monkeypatch.setattr(cli, "delete_all_data", lambda home, secrets: m.log.append("data") or True)
    return m


US = json.dumps({"mcpServers": {"monash": {"command": "monash"}, "other": {}}})


def test_everything_is_put_away(machine, capsys):
    machine.desktop.write_text(US, encoding="utf-8")
    machine.code.write_text(US, encoding="utf-8")
    assert not cli_manage.cmd_uninstall(types.SimpleNamespace(data="delete"))
    assert list(json.loads(machine.desktop.read_text(encoding="utf-8"))["mcpServers"]) == ["other"]
    assert machine.log[0] == "/npm/claude.cmd"                                       # npm 装的只写名字运行不了
    assert machine.log[-5:] == ["startup False", "pet", "icon", "keepalive", "data"] and "codex" in machine.log
    assert capsys.readouterr().out == ""                                             # 双击卸载：没有要他做的事，就什么都不说
    assert not cli_manage.cmd_uninstall(types.SimpleNamespace(data="keep")) and machine.log[-1] == "keepalive"


def test_claude_only_has_to_be_closed_when_it_is_connected(machine, monkeypatch, capsys):
    machine.running = True
    machine.desktop.write_text('{"mcpServers": {"other": {}}}', encoding="utf-8")
    assert not cli_manage.cmd_uninstall(types.SimpleNamespace(data="keep")) and "pet" in machine.log
    assert "/npm/claude.cmd" not in machine.log                                      # Claude Code 里没有我们，不去动它
    machine.log.clear()
    machine.desktop.write_text(US, encoding="utf-8")
    monkeypatch.setattr(keepalive_service, "system_lang", lambda: "en")
    assert cli_manage.cmd_uninstall(types.SimpleNamespace(data="delete")) == 1 and machine.log == []
    said = capsys.readouterr().out
    assert "Quit Claude Desktop" in said and said.isascii()                          # 英文的电脑上看得懂


def test_a_running_sync_is_waited_for(machine, capsys):
    """桌宠退出后同步还会跑完，这时删掉的文件会被它写回来。"""
    machine.syncing = True
    machine.desktop.write_text(US, encoding="utf-8")
    assert cli_manage.cmd_uninstall(types.SimpleNamespace(data="delete")) == 1
    assert machine.log == [] and "正在同步课件" in capsys.readouterr().out
    assert machine.desktop.read_text(encoding="utf-8") == US


def test_what_the_user_has_to_do_is_in_both_languages():
    import string
    for words in cli_manage.GOODBYE.values():
        fields = [{f for _, f, _, _ in string.Formatter().parse(words[lang]) if f} for lang in ("zh", "en")]
        assert fields[0] == fields[1] and words["en"].isascii()
