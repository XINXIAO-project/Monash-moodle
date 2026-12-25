"""每门课有哪些课号、叫什么名字。

两个课号合开的课（“FIT2102-FIT2109 …”）在 Moodle 上是一门，数据里只记第一个课号。这里把另一个也认回来：
显示时两个都写，用哪一个找都能找到。
"""
from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from typing import NamedTuple

from .theme import UNIT_CODE

LEADING = re.compile(r"^(?:[A-Z]{3}\d{4}\s*(?:[-/+&,:]\s*)*)+")
# 名字后面的学期：“… (S2 2026)”“… - MUM S2 2026”
TERM = re.compile(r"\s*(?:\([^()]*\b20\d\d\b[^()]*\)|[-–]\s[^-–()]*\b20\d\d\b.*|^(?:MUM\s+)?(?:S[12]|Sem(?:ester)?\s\d|Summer|Winter)\s+20\d\d.*)\s*$")


class Unit(NamedTuple):
    key: str                    # 别的数据里记的那个课号，颜色和筛选都按它
    codes: tuple[str, ...]
    name: str = ""
    moodle: int | None = None   # Moodle 上的课程编号；只在 Ed 上有的课是 None

    @property
    def label(self) -> str:
        return " / ".join(self.codes) or self.key


def codes(text: str | None) -> tuple[str, ...]:
    """文字里的课号，按出现的顺序，不重复。"""
    return tuple(dict.fromkeys(UNIT_CODE.findall((text or "").upper())))


def name(text: str | None) -> str:
    """“FIT2102/FIT2109 Programming paradigms (S2 2026)” -> “Programming paradigms”。"""
    return TERM.sub("", LEADING.sub("", (text or "").strip())).strip()


def _leading(text: str | None) -> tuple[str, ...]:
    """只认开头那几个课号。课名后面提到的别的课（“… (replaces FIT1008)”）不算。"""
    m = LEADING.match((text or "").strip())
    return codes(m[0]) if m else ()


def of(text: str | None, moodle: int | None = None, code: str | None = None) -> Unit:
    """从课程全名看出是哪门课。code：数据里记的课号，有的话以它为准。"""
    found = _leading(text) or codes(text)[:1]
    if code and code not in found:
        found = (code, *found)
    return Unit(code or (found[0] if found else (text or "").strip()), found, name(text), moodle)


def _rows(db: Path, sql: str) -> list[tuple]:
    try:
        con = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            return con.execute(sql).fetchall()
        finally:
            con.close()
    except (sqlite3.Error, OSError):      # 还没同步过
        return []


MOODLE = "SELECT id, code, folder, fullname FROM courses ORDER BY tracked DESC, id DESC"        # 跟踪的课、新的课优先


def _moodle(rows: list[tuple]) -> dict[str, Unit]:
    out: dict[str, Unit] = {}
    for cid, code, folder, full in rows:
        unit = of(full or folder, cid, code)
        for c in unit.codes:
            out.setdefault(c, unit)
    return out


def known(moodle_db: Path, ed_db: Path) -> dict[str, Unit]:
    """每个课号 -> 那门课。Moodle 上有的以 Moodle 为准，Ed 只补 Moodle 上没有的。"""
    moodle = _moodle(_rows(moodle_db, MOODLE))
    out = dict(moodle)
    for code, title in _rows(ed_db, "SELECT code, name FROM courses ORDER BY tracked DESC, id DESC"):
        found = codes(code)
        same = next((moodle[c] for c in found if c in moodle), None)
        for c in found:
            out.setdefault(c, same or Unit(found[0], found, name(title) if title != code else ""))
    return out


def same(con: sqlite3.Connection, course: str) -> tuple[str, ...]:
    """和这个课号是同一门课的全部课号，按这个找才不会漏。con 是 moodle.db。"""
    code = course.strip().upper()
    try:
        unit = _moodle(con.execute(MOODLE).fetchall()).get(code)
    except sqlite3.OperationalError:
        unit = None
    return unit.codes if unit else (code,)
