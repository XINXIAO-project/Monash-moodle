"""一键更新：下载 GitHub 上发布的版本，打成安装包，原地换掉装着的这一份。

  * 不用 `uv tool install --force`：Claude 正连着旧程序时，它会先删掉整个环境，再因为文件占用而失败，
    程序就坏了（Windows 上实测过）。这里用 `uv pip install` 只换窝伴自己的文件，正在运行的 python.exe 不动。
  * 要联网的都在前面：下载、打包、取依赖都成了才动手换。换之前留一份旧的，没装成或者新版本打不开就放回去。
  * 只装这个项目自己仓库里发布的版本，而且只在用户点了“更新”之后。
  * 仓库是私有的时候别人下载不到；这台电脑上的 git 有权限的话就用 git 取（见 update_check 开头）。
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from collections.abc import Callable
from pathlib import Path

from . import __version__, cli_manage, update_check
from .desk import BUSY, FAILED, OFFLINE
from .keepalive_service import NO_WINDOW
from .paths import DATA_DIR

NOTHING_NEW = 6                    # 退出码，接着 desk.py 里的那几个
LOG = DATA_DIR / "update.log"
LOCK = DATA_DIR / "update.lock"
LIMIT = 200_000_000


class UpdateError(Exception):
    pass


def find_uv() -> str | None:
    """从桌面图标打开时，PATH 里可能还没有刚装的 uv。"""
    if found := shutil.which("uv"):
        return found
    name = "uv.exe" if os.name == "nt" else "uv"
    home = Path.home()
    places = [os.environ.get("UV_INSTALL_DIR"), os.environ.get("XDG_BIN_HOME"), home / ".local" / "bin", home / ".cargo" / "bin", "/opt/homebrew/bin"]
    return next((str(Path(p) / name) for p in places if p and (Path(p) / name).is_file()), None)


def can_update() -> bool:
    """是安装好的（双击安装，或者 uv tool install）才能自己更新；从源码文件夹里直接运行的不行。"""
    return (Path(sys.prefix) / "uv-receipt.toml").is_file() and find_uv() is not None


def _call(command: list[str], **env: str) -> None:
    """跑一条命令，说了什么记进日志。"""
    flags = {"creationflags": NO_WINDOW} if os.name == "nt" else {}
    r = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", errors="replace",
                       env={**os.environ, "UV_PYTHON_PREFERENCE": "only-managed", **env}, timeout=900, **flags)       # type: ignore[call-overload]
    with LOG.open("a", encoding="utf-8") as log:
        log.write(f"$ {' '.join(command)}\n{r.stdout}{r.stderr}\n")
    if r.returncode:
        raise UpdateError(f"{Path(command[0]).stem} {r.returncode}")


def download(tag: str, to: Path) -> Path:
    """把发布的源码放进 to，返回项目文件夹。"""
    request = urllib.request.Request(f"https://github.com/{update_check.REPO}/archive/refs/tags/{tag}.zip", headers={"User-Agent": f"woban/{__version__}"})
    try:
        with urllib.request.urlopen(request, timeout=30) as r, (to / "source.zip").open("wb") as f:
            while block := r.read(1 << 16):
                f.write(block)
                if f.tell() > LIMIT:
                    raise UpdateError("too large")
    except urllib.error.HTTPError as e:
        if e.code != 404 or not (git := update_check.find_git()):
            raise UpdateError(f"HTTP {e.code}") from None
        _call([git, "clone", "--quiet", "--depth", "1", "--branch", tag, update_check.GIT_URL.removeprefix("git+"), str(to / "source")], **update_check.NO_PROMPT)
        return to / "source"
    with zipfile.ZipFile(to / "source.zip") as z:
        z.extractall(to / "source")
    found = next((p.parent for p in (to / "source").glob("*/pyproject.toml")), None)
    if found is None:
        raise UpdateError("no project in the archive")
    return found


def _step_aside() -> list[tuple[Path, Path]]:
    """正在运行的 .exe 删不掉，但可以改名。改了名新的才放得进来。"""
    moved = []
    for exe in Path(sys.executable).parent.glob("*.exe") if os.name == "nt" else ():
        if exe.stem in ("monash", "woban"):
            old = exe.with_suffix(".old")
            try:
                old.unlink(missing_ok=True)
                exe.rename(old)
                moved.append((exe, old))
            except OSError:              # 上次改了名的还开着，或者没有权限：照常试着装
                pass
    return moved


def _program() -> list[Path]:
    """装着的窝伴自己的文件：程序文件夹，和 uv 记它装了什么的那个。"""
    site = Path(__file__).parent.parent
    return [site / update_check.PACKAGE, *site.glob(f"{update_check.PACKAGE}-*.dist-info")]


def _put_back(kept: Path) -> None:
    for p in _program():
        shutil.rmtree(p, ignore_errors=True)
    shutil.copytree(kept, Path(__file__).parent.parent, dirs_exist_ok=True)


def install(project: Path, version: str, out: Path) -> None:
    uv, extras = find_uv(), cli_manage.installed_extras()
    if uv is None:
        raise UpdateError("no uv")
    _call([uv, "build", "--quiet", "--wheel", "--python", sys.executable, "--out-dir", str(out), str(project)])
    wheel = next(out.glob("*.whl"), None)
    if wheel is None or wheel.name.split("-")[1] != version:         # 发布时忘了改版本号的话，装上去还会一直提醒
        raise UpdateError(f"expected {version}, built {wheel and wheel.name}")
    target = f"{update_check.PACKAGE}{'[' + ','.join(extras) + ']' if extras else ''} @ {wheel.as_uri()}"
    for p in _program():
        shutil.copytree(p, out / "kept" / p.name)
    moved = _step_aside()
    try:
        _call([uv, "pip", "install", "--quiet", "--python", sys.executable, "--reinstall-package", update_check.PACKAGE, target])
        _call([sys.executable, "-c", f"import woban, woban.pet; assert woban.__version__ == {version!r}"])
    except Exception:
        _put_back(out / "kept")
        raise
    finally:
        for exe, old in moved:
            try:
                old.unlink() if exe.exists() else old.rename(exe)
            except OSError:              # 还在运行，下次更新再清
                pass


def run(say: Callable[[str], None] = lambda _: None) -> int:
    """返回退出码。0 是换好了，重新打开就是新版本。"""
    from . import jobs
    from .local_state import file_lock
    if jobs.syncing():                   # 同步到一半换掉程序，它后面要用的文件就对不上了
        return BUSY
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    try:
        with file_lock(LOCK, timeout=0):
            return _run(say)
    except TimeoutError:
        return BUSY


def _run(say: Callable[[str], None]) -> int:
    LOG.write_text("", encoding="utf-8")
    try:
        found = update_check.fetch_release(timeout=20)
        if not found or not update_check.is_newer(found["latest"]):
            return NOTHING_NEW
        with tempfile.TemporaryDirectory(prefix="woban-", ignore_cleanup_errors=True) as folder:
            here = Path(folder)
            say(f"正在下载 {found['latest']}")
            project = download(found["tag"], here)
            say("正在安装")
            install(project, found["latest"], here / "out")
        return 0
    except UpdateError as e:
        problem, code = str(e), FAILED
    except (OSError, subprocess.SubprocessError, zipfile.BadZipFile) as e:
        problem, code = f"{type(e).__name__}: {e}", OFFLINE if isinstance(e, (urllib.error.URLError, TimeoutError, ConnectionError)) else FAILED
    with LOG.open("a", encoding="utf-8") as log:
        log.write(problem + "\n")
    return code
