"""发布页上给人下载的压缩包和那一版的说明（scripts/release_files.py）。"""
import importlib.util
import re
import zipfile
from pathlib import Path

import pytest

from woban import __version__, update_check

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("release_files", ROOT / "scripts" / "release_files.py")
release_files = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release_files)


@pytest.fixture(scope="module")
def names(tmp_path_factory):
    if not (ROOT / ".git").exists():
        pytest.skip("不是 git 仓库")
    out = tmp_path_factory.mktemp("zip") / "Anban.zip"
    release_files.pack(out)
    with zipfile.ZipFile(out) as z:
        return {i.filename: (i.external_attr >> 16, z.read(i)) for i in z.infolist() if not i.is_dir()}


def test_the_download_holds_what_installing_needs_and_nothing_else(names):
    assert {n.split("/")[0] for n in names} == {f.split("/")[0] for f in release_files.FILES}
    assert {n for n in names if n.startswith("scripts/")} == {"scripts/install.ps1", "scripts/install.sh"}
    package = {p.relative_to(ROOT).as_posix() for p in (ROOT / "src" / "woban").rglob("*.json")}
    assert package <= set(names) and "src/woban/pet.py" in names and "src/woban/ui/panel.html" in names


def test_it_can_be_opened_with_a_double_click(names):
    for name, (mode, text) in names.items():
        if name.endswith((".command", ".sh")) and "/" not in name:
            assert mode & 0o111 and b"\r" not in text                      # 苹果和 Linux：能运行，换行不能是 Windows 的
        if name.endswith((".cmd", ".ps1")):
            assert text.count(b"\n") == text.count(b"\r\n") > 0


def test_the_notes_have_links_that_open_and_say_how_to_install():
    said = release_files.notes(__version__)
    assert f"## {__version__}" not in said and "docs/adr/0008-the-pet-is-the-app.md" in said
    assert all(link.startswith("https://") for link in re.findall(r"\]\(([^)]+)\)", said))
    assert "Anban.zip" in said and "第一次安装" in said
    with pytest.raises(SystemExit):
        release_files.notes("0.0.1")


def test_desktop_update_recognises_the_pet_launch_and_restart(tmp_path, monkeypatch):
    import sys
    from unittest.mock import patch
    from woban import pet

    monkeypatch.delenv("WOBAN_CHECK_HUB", raising=False)
    spec = importlib.util.spec_from_file_location("desktop_check", ROOT / "scripts" / "desktop_check.py")
    check = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(check)
    check.HUB = str(tmp_path)

    def presses_update(command, args):
        with patch.object(sys, "orig_argv", command), patch.object(sys, "argv", args), \
                patch.object(check.urllib.request, "urlopen"), patch.object(check.threading, "Thread") as thread:
            check.pretend_to_be_github()
            return thread.return_value.start.called

    for extra in ([], ["show", "/settings"]):
        with patch.object(pet.subprocess, "Popen") as launch:
            pet.launch(*extra)
        assert presses_update(launch.call_args.args[0], ["-m", *extra])
    assert presses_update([sys.executable, "-m", "woban.pet"], ["-m"])
    assert not presses_update([sys.executable, "-m", "woban.desk", "update"], ["-m", "update"])
    assert not presses_update([sys.executable, "-c", "pass", "-m", "woban.pet"], ["-c", "-m", "woban.pet"])


def test_the_readmes_link_to_that_download():
    link = f"https://github.com/{update_check.REPO}/releases/latest/download/Anban.zip"
    assert release_files.REPO == update_check.REPO
    for name in ("README.md", "README.zh-CN.md"):
        assert link in (ROOT / name).read_text(encoding="utf-8")
    release = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "release_files.py zip dist/Anban.zip" in release and "release_files.py notes" in release
