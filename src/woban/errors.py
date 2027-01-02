"""出错的经过。桌宠在后台运行，没有终端，出了错谁也看不见，用户只知道“点了没反应”。

这里记进 data/errors.log，只留在这台电脑上；检查页的详细报告里带上最近几条。
用户会把它贴到公开的 Issues 里，所以写进去以前就把令牌和电脑的用户名遮掉。
"""
from __future__ import annotations

import subprocess
import sys
import threading
import time
import traceback
from types import TracebackType

from . import __version__
from .paths import DATA_DIR

LOG = DATA_DIR / "errors.log"
LIMIT = 200_000                   # 字节，写满了只留后一半
MARK = "== "
WORDS = {"zh": "安伴没能打开。双击安装文件重新装一次多半就好，数据都会留着。\n还不行的话，把这个文件发到 GitHub 的 Issues：\n{path}",
         "en": "Anban could not open. Running the installer again usually fixes it and keeps your data.\nIf not, please attach this file to an issue on GitHub:\n{path}"}
_seen: set[tuple] = set()


def note(kind: type[BaseException], value: BaseException | None, trace: TracebackType | None) -> None:
    """记一条。同一个地方的同一种错，这次运行里只记一次：有的事一秒钟做十几遍。"""
    if issubclass(kind, KeyboardInterrupt):
        return
    try:
        last = traceback.extract_tb(trace)[-1:]
        where = (kind.__name__, *((f.filename, f.lineno) for f in last))
        if where in _seen:
            return
        _seen.add(where)
        from .doctor import scrub, without_home
        text = without_home(scrub("".join(traceback.format_exception(kind, value, trace))))
        LOG.parent.mkdir(parents=True, exist_ok=True)
        if LOG.exists() and LOG.stat().st_size > LIMIT:
            LOG.write_bytes(LOG.read_bytes()[-LIMIT // 2:])
        with LOG.open("a", encoding="utf-8", newline="\n") as f:
            f.write(f"{MARK}{time.strftime('%Y-%m-%d %H:%M:%S')} Anban {__version__} {sys.platform} {' '.join(sys.argv[1:2])}\n{text}\n")
    except Exception:  # noqa: BLE001, S110  记不下来（磁盘满了、没有权限）就算了，不能再出一次错
        pass


def catch() -> None:
    """这个进程里没人接的错误都记下来，后台线程里的也算。

    后台进程打印的话没人看，但是英文 Windows 的编码里没有中文，打印一句就会出错停下，所以打不出的字换成问号。
    """
    if hasattr(sys.stdout, "reconfigure"):        # 没有控制台时它是 None
        sys.stdout.reconfigure(errors="replace")
    sys.excepthook = note
    threading.excepthook = lambda args: note(args.exc_type, args.exc_value or args.exc_type(), args.exc_traceback)


def recent(count: int = 3) -> str:
    """最近几条，新的在后面。"""
    try:
        text = LOG.read_bytes()[-LIMIT:].decode("utf-8", "replace").replace("\r\n", "\n")
    except OSError:
        return ""
    from .doctor import scrub, without_home
    text = without_home(scrub(text))              # 以前的版本记下的，那时遮得没有现在全
    return "\n\n".join([MARK + x.strip() for x in ("\n" + text).split("\n" + MARK)[1:]][-count:])


def tell(lang: str) -> None:
    """桌宠没能打开时弹一句话。这时候自己的窗口多半也出不来，所以用系统的。"""
    words = WORDS[lang].format(path=LOG)
    try:
        if sys.platform == "win32":
            import ctypes
            getattr(ctypes, "windll").user32.MessageBoxW(None, words, "安伴 Anban", 0x10 | 0x10000)          # 红叉图标，放到最前面
        elif sys.platform == "darwin":
            script = "on run argv\ndisplay alert (item 1 of argv) message (item 2 of argv)\nend run"
            subprocess.run(["osascript", "-e", script, "安伴 Anban", words], timeout=600, capture_output=True)
        else:
            subprocess.run(["notify-send", "--expire-time=0", "安伴 Anban", words], timeout=60, capture_output=True)
    except Exception:  # noqa: BLE001, S110
        pass
