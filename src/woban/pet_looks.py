"""桌宠的几个形象。每一个都是我们自己画的像素动物，全部用代码画，没有图片文件，也不用别人的角色。

想再加一个：写一个画它的函数，在 LOOKS 里登记，再到 desk_pages.WORDS 里给它写中英文名字。
坐标按形象自己占的那一块算（30×27，脚踩在最下面一行）；四周多出来的留给动作，见 W、H。
函数只管画身体，描边、手里的东西和耳机由 pet_art.draw 统一加。
"""
from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass

W, H = 36, 34                                    # 一格画面：跳起来、举高、头顶上飞的都要在里面
LEFT, TOP, BODY_W, BODY_H = 3, 7, 30, 27         # 站着不动时形象占的那一块
ROW = (1 << W) - 1                               # 一整行
HOLE = 8                                         # 围出来的空洞不超过这么多格就补上；举高的手和头之间那种大的留着

INK, WHITE, PINK, GOLD, BLUE, SKY, LATE, TEAR = "#2a1f22", "#ffffff", "#e79a9a", "#f2b632", "#2447d6", "#4a6af0", "#d8322a", "#6db7f2"
Row = list[str | None]
Thing = tuple[str, int, int]                     # 画什么，左上角在哪一格


@dataclass(frozen=True)
class Pose:
    """一个姿势。同一个姿势换哪个形象都能做。"""
    eyes: str = "open"                           # open / shut / happy / wide，或者看着哪边：left right up down ul ur dl dr
    mouth: str = "smile"                         # smile / o / flat / yawn / chew
    arms: tuple[str, str] = ("", "")             # 左右手，见 _arm 和 pet_art._paw
    feet: tuple[int, int] = (0, 0)               # 左右脚抬起来几格
    x: int = 0                                   # 整个身子挪几格
    y: int = 0
    top: int = 0                                 # 头和身子往下几格：吸气是 1，趴着是 3
    head: int = 0                                # 只有头往旁边歪几格
    tail: int = 0                                # 尾巴、流苏甩过去一格
    lying: bool = False
    perk: bool = False                           # 冠、耳朵、刺竖起来
    busy: bool = False                           # 身前拿着东西，口袋里的就先不画
    phones: bool = False                         # 戴着耳机，帽子先摘掉
    things: tuple[Thing, ...] = ()               # 手里的、头顶上的
    dots: tuple[Thing, ...] = ()                 # 描完边再点上去的：(颜色, x, y)


class Grid:
    """一格画面。坐标从形象那一块的左上角数，画到外面的就不要了。"""

    def __init__(self, dx: int = 0, dy: int = 0):
        self.px: list[Row] = [[None] * W for _ in range(H)]
        self.dx, self.dy = LEFT + dx, TOP + dy

    def dot(self, x: int, y: int, colour: str) -> None:
        self.box(x, y, 1, 1, colour)

    def box(self, x: int, y: int, w: int, h: int, colour: str) -> None:
        x, y = x + self.dx, y + self.dy
        left, right = max(x, 0), min(x + w, W)
        if left < right:
            for row in self.px[max(y, 0):max(y + h, 0)]:
                row[left:right] = [colour] * (right - left)

    def oval(self, cx: float, cy: float, rx: float, ry: float, colour: str) -> None:
        for y in range(int(cy - ry) - 1, int(cy + ry) + 2):
            inside = 1 - ((y + .5 - cy) / ry) ** 2
            if inside >= 0:
                half = rx * math.sqrt(inside) + 1e-9
                left, right = math.ceil(cx - half - .5), math.floor(cx + half - .5)
                self.box(left, y, right - left + 1, 1, colour)

    def art(self, x: int, y: int, rows: Sequence[str], colours: dict[str, str], edge: str = "") -> None:
        """照着字符画。edge：先在四周描一圈，放在身前也看得清。"""
        spots = [(x + i, y + j, colours[c]) for j, row in enumerate(rows) for i, c in enumerate(row) if c in colours]
        if edge:
            for i, j, _ in spots:
                self.box(i - 1, j, 3, 1, edge)
                self.box(i, j - 1, 1, 3, edge)
        for i, j, colour in spots:
            self.dot(i, j, colour)

    def outline(self, colour: str) -> None:
        """给整个身子描一圈边，放在任何壁纸上都看得清。帽子和头之间围出来的小空洞也补上，不然会透出壁纸。

        一行是一个整数，一格是一位：网页上换一个形象要画几百格画面，一格一格地看太慢。"""
        full = [sum(1 << x for x, c in enumerate(row) if c is not None) for row in self.px]
        edge = [(m << 1 | m >> 1 | (full[y - 1] if y else 0) | (full[y + 1] if y < H - 1 else 0)) & ~m & ROW for y, m in enumerate(full)]
        free = [~(m | e) & ROW for m, e in zip(full, edge)]
        for y, holes in enumerate(_enclosed(free)):
            edge[y] |= holes
        for row, m in zip(self.px, edge):
            for x in range(W):
                if m >> x & 1:
                    row[x] = colour


def _spread(inside: list[int], free: list[int]) -> list[int]:
    """从 inside 那几格开始，把连着的空格都占满。"""
    changed = True
    while changed:
        changed = False
        for y in (*range(H), *range(H - 2, -1, -1)):
            m = (inside[y] | (inside[y - 1] if y else 0) | (inside[y + 1] if y < H - 1 else 0)) & free[y]
            while (wider := (m | m << 1 | m >> 1) & free[y]) != m:
                m = wider
            if m != inside[y]:
                inside[y], changed = m, True
    return inside


def _enclosed(free: list[int]) -> list[int]:
    """四面都围住的、不超过 HOLE 格的空洞。"""
    sides = 1 | 1 << W - 1
    outside = _spread([m if y in (0, H - 1) else m & sides for y, m in enumerate(free)], free)
    left, small = [m & ~o for m, o in zip(free, outside)], [0] * H
    for y in range(H):
        while left[y]:
            hole = _spread([left[y] & -left[y] if row == y else 0 for row in range(H)], left)
            if sum(m.bit_count() for m in hole) <= HOLE:
                small = [s | m for s, m in zip(small, hole)]
            left = [m & ~h for m, h in zip(left, hole)]
    return small


# ---------------------------------------------------------------- 每个形象都用得到的

LOOKING = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1), "ul": (-1, -1), "ur": (1, -1), "dl": (-1, 1), "dr": (1, 1)}


def _side(side: int) -> Callable[[int, int], int]:
    """画左手的横坐标，换成右手就是照镜子：(离边几格, 多宽) -> 左边在哪。"""
    return (lambda at, wide: at) if side == 0 else (lambda at, wide: BODY_W - at - wide)


def _eyes(g: Grid, p: Pose, left: int, right: int, y: int) -> None:
    dx, dy = LOOKING.get(p.eyes, (0, 0))
    y += p.top
    for x in (left + p.head, right + p.head):
        if p.eyes == "shut":
            g.box(x, y + 1, 3, 1, INK)
        elif p.eyes == "happy":
            g.dot(x, y + 1, INK)
            g.dot(x + 1, y, INK)
            g.dot(x + 2, y + 1, INK)
        elif p.eyes == "wide":
            g.box(x, y - 1, 3, 3, INK)
            g.dot(x, y - 1, WHITE)
        else:
            g.box(x + dx, y + dy, 2, 2, INK)
            g.dot(x + dx, y + dy, WHITE)


def _brows(g: Grid, p: Pose, left: int, right: int, y: int) -> None:
    """嘴上看不出高不高兴的，发愁时画眉毛：外头低，里头高。"""
    if p.mouth == "flat":
        for x, y0 in ((left - 1, -1), (left, -2), (left + 1, -2), (right, -2), (right + 1, -2), (right + 2, -1)):
            g.dot(x + p.head, y + y0 + p.top, INK)


def _mouth(g: Grid, p: Pose, y: int) -> None:
    """有毛的动物的嘴。鸟的嘴各画各的。趴着睡的时候嘴埋起来了。"""
    if p.lying:
        return
    x, y = 14 + p.head, y + p.top
    if p.mouth == "o":
        g.box(x, y + 1, 2, 2, INK)
    elif p.mouth == "flat":
        g.box(x - 1, y + 2, 4, 1, INK)
    elif p.mouth == "yawn":
        g.box(x - 1, y, 4, 3, INK)
        g.box(x, y + 2, 2, 1, PINK)
    elif p.mouth == "chew":
        g.box(x, y + 1, 2, 1, INK)
    else:
        g.box(x, y + 1, 2, 1, INK)
        g.dot(x - 1, y, INK)
        g.dot(x + 2, y, INK)


def _arm(g: Grid, kind: str, side: int, limb: str, paw: str, x: int = 0, y: int = 0) -> None:
    """举起来、伸出去的手，画在身子后面。放在身前的由 pet_art 最后画。x、y：身子宽的、耳朵大的要挪开一点。"""
    at = _side(side)
    if kind in ("up", "wave"):
        out = 1 if kind == "wave" else 0
        g.box(at(3 + x - out, 3), 11 + y, 3, 6, limb)
        g.box(at(2 + x - 2 * out, 4), 8 + y, 4, 4, paw)
    elif kind == "out":
        g.box(at(max(x, 0), 5), 16, 5, 3, limb)
        g.box(at(max(x, 0) - 1, 3), 15, 3, 4, paw)
    elif kind == "reach":
        g.box(at(4, 3), 0, 3, 14, limb)
        g.box(at(3, 4), -2, 4, 3, paw)


def _wing(g: Grid, kind: str, side: int, wing: str, tip: str, top: int) -> None:
    """鸟的翅膀。"""
    at = _side(side)
    if kind in ("up", "wave"):
        out = 1 if kind == "wave" else 0
        g.box(at(4, 3), 12, 3, 6, wing)
        g.box(at(3 - out, 3), 9, 3, 4, wing)
        g.box(at(2 - 2 * out, 3), 7, 3, 3, tip)
    elif kind == "out":
        g.box(at(1, 6), 14, 6, 4, wing)
        g.box(at(-1, 3), 15, 3, 3, tip)
    elif kind == "reach":
        g.box(at(4, 3), 0, 3, 14, wing)
        g.box(at(3, 4), -2, 4, 3, tip)
    elif not kind:
        g.box(at(4, 3), 14 + top // 2, 3, 7, wing)
        g.box(at(3, 3), 18 + top // 2, 3, 3, wing)


def _arms(g: Grid, p: Pose, limb: str, paw: str, x: int = 0, y: int = 0) -> None:
    for side, kind in enumerate(p.arms):
        _arm(g, kind, side, limb, paw, x, y)


def _feet(g: Grid, p: Pose, spots: tuple[int, ...], colour: str, y: int = 23, h: int = 3, w: int = 4) -> None:
    for i, x in enumerate(() if p.lying else spots):
        g.box(x, y - p.feet[i % 2], w, h, colour)


# ---------------------------------------------------------------- 形象

def wombat(g: Grid, p: Pose) -> None:
    """袋熊，戴学士帽。窝伴的名字就是从它来的，第一次打开的是它。"""
    fur, shade, light, ear = "#a07a63", "#80604e", "#c7a58c", "#d98b8b"
    t, x0 = p.top, p.head
    _arms(g, p, fur, shade, -1)
    g.oval(15, 18 + t / 2, 12, 7.6, fur)
    _feet(g, p, (6, 10, 17, 21), shade)
    if p.lying:
        g.box(6, 24, 18, 2, shade)
    for x in (6, 24):
        g.oval(x + x0, 9 + t, 2.6, 2.8, fur)
        g.oval(x + x0, 9.5 + t, 1.3, 1.5, ear)
    g.oval(15 + x0, 14 + t, 10.4, 7.2, fur)
    g.oval(15 + x0, 17 + t, 6.2, 3.8, light)
    g.box(13 + x0, 14 + t, 4, 2, INK)
    g.dot(13 + x0, 14 + t, WHITE)
    g.box(12 + x0, 13 + t, 6, 1, light)
    _eyes(g, p, 8, 20, 12)
    _mouth(g, p, 17)
    if p.phones:
        return
    g.box(10 + x0, 5 + t, 10, 3, BLUE)
    for i, (x, w) in enumerate(((11, 8), (6, 18), (11, 8))):
        g.box(x + x0, 2 + t + i, w, 1, SKY if i < 2 else BLUE)
    g.box(22 + x0, 4 + t, 1, 3, GOLD)
    g.box(22 + x0 + p.tail, 7 + t, 1, 2, GOLD)


def koala(g: Grid, p: Pose) -> None:
    """考拉，头上落了一片桉树叶。"""
    fur, shade, light, ear = "#93a0b3", "#6f7c90", "#eef1f6", "#f6d9dc"
    t, x0 = p.top, p.head
    _arms(g, p, fur, shade, -1, 4)
    g.oval(15, 19.5 + t / 2, 9.6, 6.8, fur)
    g.oval(15, 21 + t / 2, 5.6, 5, light)
    _feet(g, p, (6, 18), shade, w=6)
    if p.lying:
        g.box(6, 24, 18, 2, shade)
    for x in (6, 24):
        g.oval(x + x0, 8.5 + t, 4.9, 4.7, fur)
        g.oval(x + x0, 9 + t, 3, 2.9, light)
        g.oval(x + x0, 9.6 + t, 1.7, 1.7, ear)
    g.oval(15 + x0, 12.6 + t, 9.8, 7.8, fur)
    for x in (5, 22):
        g.box(x + x0, 15 + t, 3, 1, PINK)
    g.oval(15 + x0, 13.4 + t, 2.4, 3.5, INK)
    g.box(14 + x0, 11 + t, 1, 2, "#6b6470")
    _eyes(g, p, 8, 20, 11)
    _mouth(g, p, 17)
    if not p.phones:
        g.art(13 + x0, 1 + t, ("...aa.", "..aab.", "aa.b..", "baab..", ".bab.."), {"a": "#6fbf5f", "b": "#3f8f45"})


def penguin(g: Grid, p: Pose) -> None:
    """小企鹅，戴毛线帽。"""
    coat, shade, belly, bill, deep, red, dark, wool = "#35559a", "#263f78", "#ffffff", "#ff9a2e", "#d8741a", "#e2483d", "#b9332b", "#f6efe6"
    t, x0 = p.top, p.head
    _feet(g, p, (8, 16), bill, y=24, h=2, w=6)
    if p.lying:
        g.box(8, 24, 14, 2, bill)
    for side, kind in enumerate(p.arms):
        _wing(g, kind, side, shade, shade, t)
    g.oval(15, 17.5 + t / 2, 9.4, 8, coat)
    g.oval(15 + x0, 12.4 + t, 9.2, 7.6, coat)
    g.oval(15, 19 + t / 2, 6.6, 6.4, belly)
    for x in (11.4, 18.6):
        g.oval(x + x0, 12.4 + t, 3.7, 3.6, belly)
    _eyes(g, p, 10, 18, 11)
    _brows(g, p, 10, 18, 11)
    for x in (7, 21):
        g.box(x + x0, 14 + t, 2, 1, PINK)
    y = 13 + t
    if p.mouth in ("o", "yawn"):
        wide = p.mouth == "yawn"
        g.box(13 + x0, y, 4, 1, bill)
        g.box(14 + x0, y + 1, 2, 1 + wide, INK)
        g.box(13 + x0, y + 2 + wide, 4, 1, deep)
    else:
        g.box(13 + x0, y, 4, 2, bill)
        g.box(14 + x0, y + 2, 2, 1, deep)
    if p.phones:
        return
    g.box(8 + x0, 5 + t, 14, 3, red)
    g.box(10 + x0, 3 + t, 10, 2, red)
    for x in (10, 13, 16, 19):
        g.box(x + x0, 4 + t, 1, 3, dark)
    g.box(7 + x0, 7 + t, 16, 2, wool)
    g.box(13 + x0, 1 + t, 4, 2, wool)


def cockatoo(g: Grid, p: Pose) -> None:
    """凤头鹦鹉，系领巾。高兴或者着急的时候冠会竖起来。"""
    coat, shade, crest, deep, bill, claw, blush = "#fdfdf8", "#d5dbe6", "#ffd23f", "#eba91c", "#4a4f5e", "#8b93a5", "#ffe9a8"
    t, x0 = p.top, p.head
    tufts: tuple[tuple[int, int, int], ...]
    if p.phones:
        tufts, wide = ((14, 3, 3), (17, 2, 3)), 2                  # 压在耳机下面，只露出一点
    elif p.perk:
        tufts, wide = ((8, 4, 4), (11, 2, 6), (14, 1, 7), (17, 2, 6), (20, 4, 4)), 2
    else:
        tufts, wide = ((11, 3, 3), (14, 1, 5), (17, 1, 4), (20, 2, 3), (22, 3, 2)), 3
    for x, y, h in tufts:
        g.box(x + x0, y + t, wide, h, crest)
        g.box(x + x0 + (0 if wide == 2 else 2), y + t, 1, 2, deep)
    _feet(g, p, (10, 17), claw, y=25, h=1, w=3)
    for side, kind in enumerate(p.arms):
        if kind:
            _wing(g, kind, side, shade, coat, t)
        else:
            g.oval(_side(side)(6, 1) + .5, 19 + t / 2, 2.6, 5.4, shade)
    g.oval(15, 18.4 + t / 2, 8.4, 7.6, coat)
    g.oval(15 + x0, 11.6 + t, 8, 7, coat)
    for x in (7, 21):
        g.box(x + x0, 13 + t, 2, 2, blush)
    _eyes(g, p, 9, 19, 10)
    _brows(g, p, 9, 19, 10)
    y = 11 + t
    if p.mouth in ("o", "yawn"):
        g.box(13 + x0, y, 4, 2, bill)
        g.box(14 + x0, y + 2, 2, 2, INK)
        g.box(14 + x0, y + 4, 2, 1, bill)
    else:
        g.box(13 + x0, y, 4, 3, bill)
        g.box(14 + x0, y + 3, 2, 1, bill)
    g.dot(13 + x0, y, claw)
    y = 17 + t // 2
    for x, w, colour in ((9, 12, BLUE), (10, 10, BLUE), (12, 6, SKY), (14, 2, SKY)):
        g.box(x, y, w, 1, colour)
        y += 1


def kangaroo(g: Grid, p: Pose) -> None:
    """袋鼠，口袋里带着一只小的。"""
    fur, shade, light, ear, joey = "#d99a63", "#a9693c", "#f8e3c6", "#f0b3a0", "#e8b07c"
    t, x0, lean = p.top, p.head, 0 if p.perk else 1
    g.box(22, 22, 4, 3, shade)
    g.box(25, 20 - p.tail, 3, 4, shade)
    _arms(g, p, fur, shade, 3)
    g.oval(15, 19.5 + t / 2, 8.6, 6.8, fur)
    _feet(g, p, (5, 18), shade, y=24, h=2, w=7)
    if p.lying:
        g.box(6, 24, 18, 2, shade)
    for x in (9.5 - lean * .9, 20.5 + lean * .9):
        g.oval(x + x0, 5.6 + t + lean * .4, 2, 4.6, fur)
        g.oval(x + x0, 6 + t + lean * .4, .9, 3.1, ear)
    g.oval(15 + x0, 11 + t, 6.9, 5.4, fur)
    g.oval(15 + x0, 13.4 + t, 4.4, 3, light)
    g.box(13 + x0, 11 + t, 4, 2, INK)
    g.dot(13 + x0, 11 + t, WHITE)
    _eyes(g, p, 10, 18, 9)
    _mouth(g, p, 14)
    if p.lying or p.busy:
        g.oval(15, 21.5 + t / 2, 5.6, 3.6, light)
        return
    g.oval(15, 21.5, 6.4, 4, light)
    for x in (11, 17):
        g.box(x, 16, 2, 3, shade)
    g.box(11, 18, 8, 5, shade)
    g.box(12, 18, 6, 4, joey)
    for x in (12, 17):
        g.dot(x, 19, INK)
    g.box(14, 20, 2, 1, INK)
    g.box(9, 22, 12, 1, shade)
    g.box(10, 23, 10, 2, light)


SPINES = ((15, 2), (11, 3), (19, 3), (8, 5), (22, 5), (5, 8), (25, 8), (4, 12), (26, 12), (3, 16), (27, 16), (3, 20), (27, 20))
QUILLS = ((10, 6), (13, 5), (17, 5), (20, 6), (7, 10), (11, 9), (15, 8), (19, 9), (23, 10), (5, 14), (9, 12), (21, 12), (25, 14), (5, 19), (25, 19))


def echidna(g: Grid, p: Pose) -> None:
    """针鼹，刺上别着一朵花。"""
    quill, dark, tip, skin, snout = "#7a5a4c", "#553d35", "#ffe3a3", "#e2b48f", "#5a4a4e"
    t, x0, down, out = p.top, p.head, round(p.top / 2), 1 if p.perk else 0
    for x, y in SPINES:
        dx, dy = (x > 15) - (x < 15), 1 if y < 12 else 0
        x, y = x + out * dx, y - out * dy + down
        g.box(x - 1 - dx, y + 2 * dy, 2, 3, dark)
        g.box(x - 1, y, 2, 2, tip)
    g.oval(15, 15 + down, 11.2, 11, quill)
    for x, y in QUILLS:
        g.box(x - 1, y + down, 1, 2, tip)
        g.box(x - 1, y + 2 + down, 1, 2, dark)
    _arms(g, p, skin, snout, 1)
    _feet(g, p, (8, 17), snout, y=24, h=2, w=5)
    if p.lying:
        g.box(6, 24, 18, 2, dark)
    g.oval(15 + x0, 17 + t, 7.4, 5.4, skin)
    _eyes(g, p, 9, 19, 14)
    _brows(g, p, 9, 19, 14)
    for x in (8, 19):
        g.box(x + x0, 18 + t, 3, 1, PINK)
    g.box(13 + x0, 15 + t, 4, 4, snout)
    g.box(14 + x0, 19 + t, 2, 3, snout)
    g.box(14 + x0, 21 + t, 2, 1, INK)
    g.dot(13 + x0, 15 + t, "#8a787c")
    if p.mouth in ("o", "yawn"):
        g.box(14 + x0, 22 + t, 2, 1, "#e0606a")
    if not p.phones:
        g.art(20, 5 + down, (".a.a.", "aabaa", ".bcb.", "aabaa", ".a.a."), {"a": "#ff9ec4", "b": "#ff6fa5", "c": GOLD})


def cat(g: Grid, p: Pose) -> None:
    """橘猫，项圈上有个铃铛。"""
    fur, stripe, light, ear = "#f3a64f", "#d27c2b", "#fff3e2", "#f0b0a4"
    t, x0, tail = p.top, p.head, p.tail
    g.box(23, 20, 3, 4, fur)
    g.box(25 + tail, 15, 3, 6, fur)
    g.box(25 + tail, 14, 3, 2, stripe)
    g.box(25 + tail, 18, 3, 1, stripe)
    _arms(g, p, fur, light, 1)
    g.oval(15, 19 + t / 2, 9.4, 7, fur)
    g.oval(15, 21 + t / 2, 5.4, 5, light)
    for y in (17, 20):
        for x in (6, 21):
            g.box(x, y, 3, 1, stripe)
    _feet(g, p, (7, 18), light, y=24, h=2, w=5)
    if p.lying:
        g.box(6, 24, 18, 2, fur)
    for i in range(5):
        g.box(6 + x0, 2 + t + i, i + 1, 1, fur)
        g.box(23 - i + x0, 2 + t + i, i + 1, 1, fur)
    for x in (7, 21):
        g.box(x + x0, 5 + t, 2, 2, ear)
    g.oval(15 + x0, 12.4 + t, 10, 7.2, fur)
    for x in (12, 14, 16):
        g.box(x + x0, 5 + t, 1, 3, stripe)
    for y in (11, 14):
        for x in (5, 23):
            g.box(x + x0, y + t, 2, 1, stripe)
    for around in (12.8, 17.2):
        g.oval(around + x0, 15.4 + t, 3, 2.6, light)
    g.box(14 + x0, 13 + t, 2, 1, "#e0606a")
    _eyes(g, p, 8, 20, 11)
    if p.mouth == "smile" and not p.lying:
        for x, y in ((12, 14), (13, 15), (14, 14), (15, 14), (16, 15), (17, 14)):
            g.dot(x + x0, y + t, INK)
    else:
        _mouth(g, p, 14)
    y = 19 + t // 2
    g.box(9, y, 12, 1, BLUE)
    g.box(14, y, 2, 2, GOLD)


@dataclass(frozen=True)
class Look:
    """一个形象：怎么画，手里的东西、耳机这些该放在它的哪里。"""
    draw: Callable[[Grid, Pose], None]
    paw: str                                     # 放在身前的手是什么颜色
    mouth: int                                   # 嘴在第几行
    crown: int                                   # 不戴帽子时头顶在第几行
    ears: tuple[int, int, int]                   # 耳机扣在哪：左边、右边、第几行
    sweat: tuple[int, int]                       # 着急时的汗挂在哪
    food: str                                    # 爱吃什么，见 pet_moves.THINGS


# 顺序就是网页上排的顺序。第一个是默认的
LOOKS: dict[str, Look] = {
    "wombat": Look(wombat, "#80604e", 17, 7, (4, 23, 11), (25, 11), "carrot"),
    "koala": Look(koala, "#5f6d82", 17, 5, (3, 24, 10), (26, 14), "leaf"),
    "penguin": Look(penguin, "#263f78", 14, 5, (5, 22, 10), (25, 10), "fish"),
    "cockatoo": Look(cockatoo, "#c3cbda", 13, 5, (6, 21, 9), (24, 8), "sunflower"),
    "kangaroo": Look(kangaroo, "#a9693c", 14, 6, (7, 20, 8), (23, 9), "apple"),
    "echidna": Look(echidna, "#5a4a4e", 21, 4, (6, 21, 13), (25, 13), "berry"),
    "cat": Look(cat, "#d9862f", 14, 5, (3, 24, 9), (26, 9), "biscuit"),
}
DEFAULT = "wombat"
