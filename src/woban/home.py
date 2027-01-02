"""入口和路径模块共用的目录规则；不初始化任何账号路径。"""
from __future__ import annotations

import json
import os
import re
import stat
import sys
from pathlib import Path

from .local_state import read_text


def _base() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support"
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local"))
    return Path(os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share"))


DEFAULT_HOME = _base() / "woban"
LOCATION_FILE = DEFAULT_HOME / "location.json"   # 数据放在别处时，这里记着实际位置


def resolve_home(environ=os.environ, location_file: Path = LOCATION_FILE, default: Path = DEFAULT_HOME) -> Path:
    """WOBAN_HOME > location.json 里记的位置 > 系统默认位置。location.json 坏了或写的不是绝对路径就当没有。"""
    if environ.get("WOBAN_HOME"):
        return Path(environ["WOBAN_HOME"])
    try:
        home = Path(json.loads(read_text(location_file))["home"]).expanduser()
    except (OSError, ValueError, KeyError, TypeError):
        return default
    return home if home.is_absolute() else default


def is_directory_link(path: Path) -> bool:
    """Python 3.10 还没有 Path.is_junction。只拦会重定向目录的链接，保留普通云盘占位目录。"""
    try:
        info = path.lstat()
    except (FileNotFoundError, NotADirectoryError):
        return False
    if stat.S_ISLNK(info.st_mode):
        return True
    if sys.platform == "win32":
        return info.st_reparse_tag == stat.IO_REPARSE_TAG_MOUNT_POINT
    return False


def checked_profile_path(base: Path, name: str) -> Path:
    target = base / "profiles" / validate_profile(name)
    if is_directory_link(target.parent) or is_directory_link(target):
        raise ValueError("profile 目录不能是符号链接或目录联接")
    return target


def checked_sessions(target: Path) -> list[Path]:
    """凭据、专用登录窗口、点开学校网页的窗口（见 site_window）。"""
    if is_directory_link(target):
        raise ValueError("profile 目录不能是符号链接或目录联接")
    folders = [target / "secrets", target / "browser-profile", *sorted(target.glob("pages-[0-9]*"))]
    if any(is_directory_link(folder) for folder in folders):
        raise ValueError("登录或会话目录不能是符号链接或目录联接，请先手动检查")
    return folders


def validate_profile(name: str) -> str:
    """default 保留给默认账号，命名 profile 不能使用它。"""
    if name == "default" or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,31}", name):
        raise ValueError("profile 名称只能是 1–32 位小写字母、数字、下划线或连字符，首位须为字母或数字；default 是保留名")
    return name
