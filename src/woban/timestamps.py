"""Moodle、Ed 等返回的 ISO 时间。Python 3.10 不认 Z 和部分长度的小数秒。"""
from __future__ import annotations

import re
from datetime import datetime


def parse_iso(value: str) -> datetime:
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        # 3.10 只收三位或六位。和较新版本一样，多于六位的截到微秒。
        fraction = re.search(r":\d{2}\.(\d+)(?:[+-]\d{2}:\d{2})?$", value)
        if not fraction:
            raise
        start, end = fraction.span(1)
        return datetime.fromisoformat(value[:start] + fraction[1][:6].ljust(6, "0") + value[end:])


def stamp(iso: str | None) -> float:
    if not isinstance(iso, str) or not iso:
        return 0.0
    try:
        return parse_iso(iso).timestamp()
    except (ValueError, OverflowError, OSError):
        return 0.0
