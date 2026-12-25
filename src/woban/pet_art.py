"""把桌宠画出来：形象在 pet_looks.py，动作在 pet_moves.py，这里把它们合成一格画面，再做成图标和网页上用的图。

draw() 返回一格画面：每行是一串颜色（None 是透明）。窗口那边再放大成图。
"""
from __future__ import annotations

import struct
import zlib
from collections.abc import Sequence
from functools import lru_cache

from .pet_looks import BODY_H, BODY_W, DEFAULT, LEFT, LOOKS, TEAR, TOP, WHITE, H, Grid, Look, Pose, Row, W, _side
from .pet_moves import GUM, MOVES, THINGS

DARK = "#3a2a26"                                 # 描边
MOODS = ("calm", "happy", "alert", "urgent", "sleep", "lost")
Picture = list[Row]


def stand(mood: str = "calm", step: int = 0, blink: bool = False, walking: bool = False, sweat: tuple[int, int] = (0, 0)) -> Pose:
    """没在做动作时的姿势：呼吸、眨眼、走路，和现在的心情。"""
    asleep, beat = mood == "sleep", step % 4
    lift = (0, 1, 0, -1)[beat] if walking else 0
    breathe = 0 if walking else step % 2
    return Pose(eyes="shut" if asleep or blink else {"happy": "happy", "alert": "wide", "urgent": "wide"}.get(mood, "open"),
                mouth={"urgent": "o", "lost": "flat"}.get(mood, "smile"), feet=(int(lift > 0), int(lift < 0)), top=3 + breathe if asleep else breathe,
                tail=int(beat in (1, 2) and not asleep), lying=asleep, perk=mood in ("happy", "alert", "urgent"), things=(("tear", *sweat),) if mood == "urgent" else ())


def _phones(g: Grid, p: Pose, look: Look) -> None:
    left, right, y = look.ears
    left, right, y, top = left + p.head, right + p.head, y + p.top, look.crown + p.top - 2
    band, red, deep = "#3d4460", "#e2483d", "#b2302a"
    for x, inner in ((left, left + 1), (right + 1, right)):
        g.box(x, top + 2, 2, y - top - 2, band)
        g.box(inner, top + 1, 2, 2, band)
    g.box(left + 3, top, right - left - 3, 2, band)
    for x, edge in ((left - 1, left - 1), (right, right + 3)):
        g.box(x, y, 4, 6, red)
        g.box(edge, y + 1, 1, 4, deep)


def _thing(g: Grid, p: Pose, name: str, x: int, y: int) -> None:
    name, _, n = name.partition("|")
    if name == "tear":
        g.box(x, y + p.top, 1, 2, TEAR)
    elif name == "gum":                          # 泡泡糖，n 是吹到多大
        size = int(n)
        g.oval(x, y, size + 1, size + 1, DARK)
        g.oval(x, y, size, size, GUM)
        if size > 2:
            g.box(x - size // 2 - 1, y - size // 2 - 1, 2, 1, WHITE)
            g.box(x - size // 2 - 1, y - size // 2, 1, 1, WHITE)
    else:                                        # n 是咬掉了几口
        rows, colours = THINGS[name]
        gone = int(n or 0) * len(rows[0]) // 3
        g.art(x, y, [" " * gone + row[gone:] for row in rows], colours, DARK)


def _paw(g: Grid, p: Pose, look: Look, kind: str, side: int) -> None:
    """放在身前的手，盖在手里的东西上面。"""
    at, y = _side(side), next((y for name, _, y in p.things if name in ("mug", "barbell")), 0)
    where = {"hold": (at(6, 3), (y or 21) - 1, 3, 4), "tap": (at(6, 4), 22, 4, 2), "rest": (at(6, 4), 23, 4, 2), "cup": (at(9, 3), y + 1, 3, 3),
             "chin": (at(9, 4), look.mouth + 2 + p.top, 4, 3), "treat": (at(3, 4), 13, 4, 6)}.get(kind)
    if where:
        g.box(*where, look.paw)


@lru_cache(maxsize=256)
def _drawn(key: str, pose: Pose) -> tuple[tuple[str | None, ...], ...]:
    g, look = Grid(pose.x, pose.y), LOOKS[key]
    look.draw(g, pose)
    if pose.phones:
        _phones(g, pose, look)
    for thing in pose.things:
        _thing(g, pose, *thing)
    for side, kind in enumerate(pose.arms):
        _paw(g, pose, look, kind, side)
    g.outline(DARK)
    for colour, x, y in pose.dots:
        g.dot(x, y, colour)
    return tuple(map(tuple, g.px))


def draw(look: str, pose: Pose, flip: bool = False) -> Picture:
    """一格完整的画面，W×H。flip：朝左。"""
    return [list(row[::-1] if flip else row) for row in _drawn(look, pose)]


def frame(mood: str = "calm", step: int = 0, blink: bool = False, walking: bool = False, flip: bool = False, look: str = DEFAULT) -> Picture:
    return draw(look, stand(mood, step, blink, walking, LOOKS[look].sweat), flip)


def portrait(mood: str = "calm", look: str = DEFAULT) -> Picture:
    """只要形象那一块，不带四周的空地：网页和图标上用。"""
    return [row[LEFT:LEFT + BODY_W] for row in frame(mood, look=look)[TOP:TOP + BODY_H]]


def _square(size: int, look: str) -> Picture:
    """正方形的图标，像素放大整数倍，四周透明。"""
    rows, scale = portrait(look=look), max(1, size // max(BODY_W, BODY_H))
    left, top = (size - BODY_W * scale) // 2, (size - BODY_H * scale) // 2
    return [[rows[(y - top) // scale][(x - left) // scale] if 0 <= y - top < BODY_H * scale and 0 <= x - left < BODY_W * scale else None
             for x in range(size)] for y in range(size)]


def argb(size: int, look: str = DEFAULT) -> bytes:
    """Linux 面板要的图标：每个像素四个字节，透明度在前。"""
    return b"".join(b"\xff" + bytes.fromhex(colour[1:]) if colour else b"\0\0\0\0" for row in _square(size, look) for colour in row)


@lru_cache(maxsize=None)                         # 一共就几十种颜色
def _rgba(colour: str | None) -> bytes:
    return bytes.fromhex(colour[1:]) + b"\xff" if colour else b"\0\0\0\0"


def _png(width: int, rows: Sequence[bytes]) -> bytes:
    """rows：每一行的像素，一个像素四个字节。"""
    data = b"".join(b"\0" + row for row in rows)

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, len(rows), 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(data, 9)) + chunk(b"IEND", b""))


def png(size: int, look: str = DEFAULT) -> bytes:
    return _png(size, [b"".join(map(_rgba, row)) for row in _square(size, look)])


@lru_cache(maxsize=64)
def strip(look: str, move: str) -> bytes:
    """一个动作的每一格从左到右排成一长条，网页上一格一格地放。"""
    poses = [MOVES[move].pose(n, LOOKS[look]) for n in range(MOVES[move].length)]
    frames = {pose: [b"".join(map(_rgba, row)) for row in _drawn(look, pose)] for pose in dict.fromkeys(poses)}        # 一个动作里很多格是重复的
    return _png(W * len(poses), [b"".join(frames[pose][y] for pose in poses) for y in range(H)])


@lru_cache(maxsize=16)
def ico(sizes: tuple[int, ...] = (32, 64, 256), look: str = DEFAULT) -> bytes:
    """窗口和桌面快捷方式用的图标。"""
    images = [png(n, look) for n in sizes]
    head, at = struct.pack("<HHH", 0, 1, len(images)), 6 + 16 * len(images)
    for n, image in zip(sizes, images):
        head += struct.pack("<BBBBHHII", n % 256, n % 256, 0, 0, 1, 32, len(image), at)
        at += len(image)
    return head + b"".join(images)


def icns() -> bytes:
    """macOS 的图标格式，里面放的也是 PNG。"""
    body = b"".join(kind + struct.pack(">I", len(image) + 8) + image for kind, image in ((b"ic07", png(128)), (b"ic08", png(256))))
    return b"icns" + struct.pack(">I", len(body) + 8) + body
