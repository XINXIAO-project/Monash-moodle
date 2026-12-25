"""一键更新：先下载打包再换，出了错旧版本照常能用，只在装好的那种上出现按钮。全程不联网。"""
import io
import subprocess
import sys
import types
import urllib.error
import zipfile

import pytest

from woban import cli, desk, jobs, pet, update_check, updater as U


@pytest.fixture
def installed(tmp_path, monkeypatch):
    """一份装好的 1.0.0，外加一个假的 uv：build 吐出安装包，pip install 换掉文件。"""
    site = tmp_path / "site"
    for name, text in {"woban/updater.py": "old", "woban/gone.py": "old", "woban-1.0.0.dist-info/METADATA": "1.0.0"}.items():
        (site / name).parent.mkdir(parents=True, exist_ok=True)
        (site / name).write_text(text, encoding="utf-8")
    env = types.SimpleNamespace(site=site, calls=[], built="2.1.0", fail="", data=tmp_path / "data")

    def run(command, **k):
        env.calls.append(command)
        step = "build" if "build" in command else "install" if "pip" in command else "check"
        if step == "build":
            out = U.Path(command[command.index("--out-dir") + 1])
            out.mkdir()
            (out / f"woban-{env.built}-py3-none-any.whl").write_bytes(b"")
        elif step == "install":                      # uv 先删旧的再放新的
            U.shutil.rmtree(site / "woban")
            U.shutil.rmtree(site / "woban-1.0.0.dist-info")
            if env.fail != "install":
                for name in ("woban", "woban-2.1.0.dist-info"):
                    (site / name).mkdir()
                    (site / name / "new").write_text("new", encoding="utf-8")
        return types.SimpleNamespace(returncode=int(step == env.fail), stdout="", stderr="boom" if step == env.fail else "")
    monkeypatch.setattr(U, "__file__", str(site / "woban" / "updater.py"))
    monkeypatch.setattr(U.subprocess, "run", run)
    monkeypatch.setattr(U, "find_uv", lambda: "uv")
    monkeypatch.setattr(U, "_step_aside", lambda: [])
    monkeypatch.setattr(U.cli_manage, "installed_extras", lambda: ["gmail"])
    monkeypatch.setattr(U, "DATA_DIR", env.data)
    monkeypatch.setattr(U, "LOG", env.data / "update.log")
    monkeypatch.setattr(U, "LOCK", env.data / "update.lock")
    monkeypatch.setattr(jobs, "syncing", lambda: False)
    monkeypatch.setattr(update_check, "fetch_release", lambda timeout: {"latest": "99.0.0", "tag": "v99.0.0", "text": ""})
    monkeypatch.setattr(U, "download", lambda tag, to: to / "source")
    return env


def _files(site):
    return {p.relative_to(site).as_posix(): p.read_text(encoding="utf-8") for p in site.rglob("*") if p.is_file()}


def test_installs_the_published_version_with_the_same_extras(installed):
    installed.built = "99.0.0"
    said = []
    assert U.run(said.append) == 0 and said == ["正在下载 99.0.0", "正在安装"]
    build, install, check = installed.calls
    assert install[install.index("--python") + 1] == sys.executable and install[-1].startswith("woban[gmail] @ file://")
    assert install[install.index("--reinstall-package") + 1] == "woban" and "99.0.0" in check[-1]
    assert set(_files(installed.site)) == {"woban/new", "woban-2.1.0.dist-info/new"}


@pytest.mark.parametrize("step", ["build", "install", "check"])
def test_a_failed_update_leaves_the_old_version_working(installed, step):
    before = _files(installed.site)
    installed.built, installed.fail = "99.0.0", step
    assert U.run() == desk.FAILED
    assert _files(installed.site) == before and "boom" in U.LOG.read_text(encoding="utf-8")


def test_a_release_with_the_wrong_version_inside_is_not_installed(installed):
    before = _files(installed.site)
    assert U.run() == desk.FAILED and len(installed.calls) == 1 and _files(installed.site) == before


def test_says_why_nothing_was_installed(installed, monkeypatch):
    def offline(*a, **k):
        raise urllib.error.URLError("no network")
    monkeypatch.setattr(U, "download", offline)
    assert U.run() == desk.OFFLINE
    monkeypatch.setattr(update_check, "fetch_release", offline)
    assert U.run() == desk.OFFLINE
    for found in (None, {"latest": "0.0.1", "tag": "v0.0.1", "text": ""}):
        monkeypatch.setattr(update_check, "fetch_release", lambda timeout, found=found: found)
        assert U.run() == U.NOTHING_NEW
    from woban.local_state import file_lock
    with file_lock(U.LOCK, timeout=0):
        assert U.run() == desk.BUSY
    monkeypatch.setattr(jobs, "syncing", lambda: True)
    assert U.run() == desk.BUSY and not installed.calls


def test_download_unpacks_the_source_of_that_tag(tmp_path, monkeypatch):
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w") as z:
        z.writestr("Monash-moodle-2.1.0/pyproject.toml", "")
    asked = []
    monkeypatch.setattr(U.urllib.request, "urlopen", lambda r, timeout: asked.append(r) or io.BytesIO(packed.getvalue()))
    assert U.download("v2.1.0", tmp_path) == tmp_path / "source" / "Monash-moodle-2.1.0"
    assert asked[0].full_url == "https://github.com/XINXIAO-project/Monash-moodle/archive/refs/tags/v2.1.0.zip" and list(asked[0].headers) == ["User-agent"]
    monkeypatch.setattr(U, "LIMIT", 10)
    with pytest.raises(U.UpdateError):
        U.download("v2.1.0", tmp_path)


def test_private_repository_is_fetched_with_git_when_there_is_one(tmp_path, monkeypatch):
    def hidden(r, timeout):
        raise urllib.error.HTTPError(r.full_url, 404, "", {}, None)
    calls = []
    monkeypatch.setattr(U.urllib.request, "urlopen", hidden)
    monkeypatch.setattr(U, "_call", lambda command, **env: calls.append((command, env)))
    monkeypatch.setattr(U.shutil, "which", lambda name: "git")
    assert U.download("v2.1.0", tmp_path) == tmp_path / "source"
    [(command, env)] = calls
    assert "v2.1.0" in command and command[-2].startswith("https://") and env["GIT_TERMINAL_PROMPT"] == "0"
    monkeypatch.setattr(U.shutil, "which", lambda name: None)
    with pytest.raises(U.UpdateError):
        U.download("v2.1.0", tmp_path)


def test_only_an_installed_copy_can_update_itself(tmp_path, monkeypatch):
    monkeypatch.setattr(U, "find_uv", lambda: "uv")
    monkeypatch.setattr(U.sys, "prefix", str(tmp_path))
    assert not U.can_update()                                       # 从源码文件夹直接运行的
    (tmp_path / "uv-receipt.toml").write_text("", encoding="utf-8")
    assert U.can_update()
    monkeypatch.setattr(U, "find_uv", lambda: None)
    assert not U.can_update()


def test_uv_is_found_right_after_it_was_installed(tmp_path, monkeypatch):
    monkeypatch.setattr(U.shutil, "which", lambda name: None)
    monkeypatch.setenv("UV_INSTALL_DIR", str(tmp_path))
    uv = tmp_path / ("uv.exe" if U.os.name == "nt" else "uv")
    uv.write_bytes(b"")
    assert U.find_uv() == str(uv)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_running_programs_step_aside(tmp_path, monkeypatch):
    monkeypatch.setattr(U.sys, "executable", str(tmp_path / "python.exe"))
    for name in ("python.exe", "monash.exe", "woban.exe", "woban.old"):
        (tmp_path / name).write_bytes(b"")
    assert {old.name for _, old in U._step_aside()} == {"monash.old", "woban.old"}
    assert {p.name for p in tmp_path.iterdir()} == {"python.exe", "monash.old", "woban.old"}


def test_monash_update_uses_the_same_way_and_reopens_the_pet(monkeypatch, capsys):
    did = []
    monkeypatch.setattr(U, "can_update", lambda: True)
    monkeypatch.setattr(pet, "stop", lambda: did.append("stop") or True)
    monkeypatch.setattr(pet, "start", lambda: did.append("start"))
    monkeypatch.setattr(subprocess, "run", None)
    for code, result, words in ((0, 0, "已更新"), (U.NOTHING_NEW, 0, "没有发现新版本"), (desk.OFFLINE, 1, "照常能用"), (desk.FAILED, 1, "update.log")):
        monkeypatch.setattr(U, "run", lambda say, code=code: did.append("run") or code)
        assert cli.cmd_update(None) == result and words in capsys.readouterr().out
    assert did == ["stop", "run", "start"] * 4
