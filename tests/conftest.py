"""测试一律用临时数据目录：paths 在导入时就定下位置，所以要在导入包之前设好。"""
import os
import tempfile
import socket

import pytest

for key in tuple(os.environ):
    if key.startswith("WOBAN_"):
        os.environ.pop(key)

os.environ["WOBAN_HOME"] = tempfile.mkdtemp(prefix="woban-test-")
os.environ.pop("ED_TOKEN", None)
for key in ("ONTRACK_BASE_URL", "ONTRACK_USERNAME", "ONTRACK_AUTH_TOKEN"):
    os.environ.pop(key, None)
os.environ["WOBAN_NO_UPDATE_CHECK"] = "1"   # 测试不联网查新版本；update_check 的测试自己打开


@pytest.fixture(autouse=True)
def offline_sockets(monkeypatch):
    connect = socket.socket.connect
    def local_only(sock, address):
        if isinstance(address, tuple) and address[0] not in {"127.0.0.1", "localhost", "::1"}:
            raise AssertionError("Tests must not connect to real Moodle, Ed or other external services")
        return connect(sock, address)
    monkeypatch.setattr(socket.socket, "connect", local_only)


@pytest.fixture(autouse=True)
def no_real_window(monkeypatch):
    """桌宠每次查完都会把登录放进开学校网页的窗口。测试里不真的去开浏览器；site_window 自己的测试直接叫 _ready。"""
    from woban import site_window
    monkeypatch.setattr(site_window, "prepare", lambda: None)


@pytest.fixture
def pages(monkeypatch):
    """网页上的文字也存成 md（默认不存）。"""
    monkeypatch.setenv("WOBAN_SAVE_PAGES", "1")


@pytest.fixture(autouse=True)
def no_real_autostart(monkeypatch, tmp_path):
    """测试不能动这台电脑真正的开机启动项。"""
    from woban import pet
    monkeypatch.setattr(pet, "RUN_KEY", r"Software\woban-test")
    monkeypatch.setattr(pet, "_autostart_file", lambda: tmp_path / "autostart" / "pet.plist")
