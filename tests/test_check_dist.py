"""用微型 wheel 和源码包验证发版检查，全程不需要构建工具或网络。"""
import importlib.util
import io
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("check_dist", ROOT / "scripts" / "check_dist.py")
assert spec is not None and spec.loader is not None
check_dist = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_dist)

VERSION = "1.2.3"
STEM = f"woban-{VERSION}"
INFO = f"{STEM}.dist-info/"
META = (
    f"Metadata-Version: 2.4\nName: woban\nVersion: {VERSION}\nLicense-File: LICENSE\n"
    "Description-Content-Type: text/markdown\n\n## Installation\n"
).encode()
TEST = "tests/test_example.py"


@pytest.fixture
def packages(tmp_path, monkeypatch):
    src = tmp_path / "src" / "woban"
    src.mkdir(parents=True)
    (src / "__init__.py").touch()
    monkeypatch.setattr(check_dist, "PKG", src)
    wheel = {
        "woban/__init__.py": b"",
        "woban/ui/panel.html": b"panel",
        INFO + "METADATA": META,
        INFO + "licenses/LICENSE": b"MIT",
        INFO + "entry_points.txt": b"[console_scripts]\nmonash = woban.entry:main\n",
    }
    sdist = {"LICENSE": b"MIT", "PKG-INFO": META, "notice.json": b"{}", TEST: b""}

    def check(wheel_name=STEM, sdist_name=STEM):
        whl = tmp_path / f"{wheel_name}-py3-none-any.whl"
        tar = tmp_path / f"{sdist_name}.tar.gz"
        with zipfile.ZipFile(whl, "w") as z:
            for name, data in wheel.items():
                z.writestr(name, data)
        with tarfile.open(tar, "w:gz") as t:
            for name, data in sdist.items():
                member = tarfile.TarInfo(f"{STEM}/{name}")
                member.size = len(data)
                t.addfile(member, io.BytesIO(data))
        assert check_dist.check_dir(tmp_path, VERSION) == (whl, tar)

    return wheel, sdist, check


def test_source_can_include_tests_and_update_notice(packages):
    _, _, check = packages
    check()


def test_same_test_in_source_does_not_allow_it_in_wheel(packages):
    wheel, sdist, check = packages
    wheel[TEST] = sdist[TEST]
    with pytest.raises(SystemExit):
        check()


@pytest.mark.parametrize("name", ["wheel_name", "sdist_name"])
def test_package_version_cannot_be_a_prefix(packages, name):
    _, _, check = packages
    with pytest.raises(SystemExit):
        check(**{name: STEM + "0"})


@pytest.mark.parametrize("key", [INFO + "METADATA", "PKG-INFO"])
@pytest.mark.parametrize("incorrect", [
    META.replace(b"1.2.3", b"1.2.30") + b"Version: 1.2.3\n",
    META.replace(b"Name: woban", b"Name: another"),
    META.replace(b"License-File: LICENSE", b"License-File: LICENSE\nLicense-File: notice.json"),
])
def test_only_package_headers_count(packages, key, incorrect):
    wheel, sdist, check = packages
    (wheel if key in wheel else sdist)[key] = incorrect
    with pytest.raises(SystemExit):
        check()


def test_announcement_is_not_a_license(packages):
    wheel, _, check = packages
    wheel[INFO + "licenses/notice.json"] = b"{}"
    with pytest.raises(SystemExit):
        check()


@pytest.mark.parametrize("key", [INFO + "licenses/LICENSE", "LICENSE"])
def test_both_packages_ship_the_license(packages, key):
    wheel, sdist, check = packages
    del (wheel if key in wheel else sdist)[key]
    with pytest.raises(SystemExit):
        check()


def test_cli_supports_captured_output(packages, tmp_path, monkeypatch):
    _, _, check = packages
    check()
    output = io.StringIO()
    monkeypatch.setattr(sys, "stdout", output)
    monkeypatch.setattr(sys, "stderr", io.StringIO())
    monkeypatch.setattr(sys, "argv", ["check_dist.py", str(tmp_path), VERSION])
    check_dist.main()
    assert f"{STEM}.tar.gz" in output.getvalue()
