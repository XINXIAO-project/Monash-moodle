"""本机状态的跨进程互斥和原子写入；进程退出时操作系统自动释放锁。"""
from __future__ import annotations

import contextlib
import functools
import os
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl

T = TypeVar("T")


@contextlib.contextmanager
def file_lock(path: Path, timeout: float = 10):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a+b") as f:         # 空文件也能锁，不往里写：Windows 上别人锁着的时候写会报“没有权限”
        end = time.monotonic() + timeout
        while True:
            try:
                if sys.platform == "win32":
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() >= end:
                    raise TimeoutError("本机状态正在更新，请稍后重试") from None
                time.sleep(0.05)
        try:
            yield
        finally:
            if sys.platform == "win32":
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(f, fcntl.LOCK_UN)


def atomic_write(path: Path, text: str, *, newline: str | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    tmp = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline=newline) as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())          # 先真正写进硬盘再换上去，不然正好断电的话，换上的是一个空文件
        patiently(lambda: os.replace(tmp, path))
    finally:
        tmp.unlink(missing_ok=True)


def read_text(path: Path, encoding: str = "utf-8") -> str:
    """读一份记着的东西。正被别的程序占着就等一下：当成没有的话，下次一存，原来记着的就真没了。"""
    return patiently(lambda: path.read_text(encoding=encoding))


def once(make: Callable[[], T]) -> Callable[[], T]:
    """第一次用到才做，以后一直用那一份。几个线程同时来要也只做一份，functools.cache 会让它们各做各的。"""
    lock, kept = threading.Lock(), functools.cache(make)

    @functools.wraps(make)
    def get() -> T:
        with lock:
            return kept()
    return get


def patiently(do: Callable[[], T]) -> T:
    """Windows 上杀毒、备份或同步盘正占着一个文件的时候，读它、换它、删它都会被拒绝，过一会儿就好。"""
    for wait in (0.05, 0.1, 0.2, 0.4):
        try:
            return do()
        except PermissionError:
            time.sleep(wait)
    return do()
