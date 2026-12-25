"""桌宠的动作。没有要提醒的事时，隔一会儿做一个；在网页上点名字也会做一次。

动作按“模组”分，每个模组能单独开关（见 PACKS）。想再加一个动作：写一个函数，收第几格和是哪个形象，
返回这一格的姿势（pet_looks.Pose），在 MOVES 里登记，再到 desk_pages.WORDS 里给它写中英文名字。
手里的东西也是用字符画的，在 THINGS 里。
"""
from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

from .pet_looks import BLUE, GOLD, INK, LATE, WHITE, Look, Pose, Thing

RED, STEEL, LEAF, WOOD, PAPER, PALE = "#e2483d", "#8f9ab0", "#4fae54", "#7a4a22", "#e9edf5", "#7fc4ff"

# 名字 -> (一行行字符, 每个字符是什么颜色)
THINGS: dict[str, tuple[tuple[str, ...], dict[str, str]]] = {
    "book": (("ppppppddpppppp", "bbbbbbddbbbbbb", "bbbbbbddbbbbbb", "bbyybbddbbbbbb", "bbyybbddbbbbbb", "bbbbbbddbbbbbb", "bbbbbbddbbbbbb"),
             {"b": BLUE, "d": "#1a34a3", "p": WHITE, "y": GOLD}),
    "page-right": (("..pp", ".ppp", ".ppp"), {"p": PAPER}),
    "page-up": (("pp", "pp", "pp", "pp"), {"p": PAPER}),
    "page-left": (("pp..", "ppp.", "ppp."), {"p": PAPER}),
    "laptop": (("ssssssssssssss", "sttttttttttttS", "sttttttttttttS", "sttttttttttttS", "sttttttttiittS", "sttttttttttttS", "SSSSSSSSSSSSSS"),
               {"s": "#e6eaf2", "t": "#cdd4e0", "S": "#a6b0c3", "i": BLUE}),
    "keys": (("k" * 18,), {"k": STEEL}),
    "mug": (("lwwwwl..", "rrrrrrrr", "rLrrrr.r", "rLrrrrrr", "rrrrrr..", ".rrrr..."), {"w": "#6b4226", "r": RED, "l": "#ff8d80", "L": "#ff8d80"}),
    "barbell": (("rr" + "." * 26 + "rr", "rrb" + "." * 24 + "brr", "rrb" + "k" * 24 + "brr", "rrb" + "." * 24 + "brr", "rr" + "." * 26 + "rr"),
                {"r": RED, "b": BLUE, "k": STEEL}),
    "note-blue": (("..aaaa", "..a..a", "..a..a", "aaa...", "aaa..."), {"a": PALE}),
    "note-gold": ((".aaaaa", ".a...a", ".a...a", "aa..aa", "aa..aa"), {"a": "#ffd84a"}),
    "heart": (("aa.aa", "aaaaa", ".aaa.", "..a.."), {"a": "#ff5d7a"}),
    "heart-small": (("a.a", "aaa", ".a."), {"a": "#ff8fa3"}),
    "z": (("aaaa", "..a.", ".a..", "aaaa"), {"a": PALE}),
    "zz": (("aaaaa", "...a.", "..a..", ".a...", "aaaaa"), {"a": PALE}),
    "butterfly-open": (("aa...aa", "aca.aca", "aaabaaa", ".aabaa.", ".ca.ac."), {"a": "#ff9a3d", "b": INK, "c": "#ffe08a"}),
    "butterfly-shut": (("a...a", "aa.aa", ".aba.", ".aba.", ".a.a."), {"a": "#ff9a3d", "b": INK}),
    "question": ((".wwwwwww.", "wwwbbbwww", "wwbwwwbww", "wwwwwbwww", "wwwwbwwww", "wwwwwwwww", ".wwwbwww.", "ww......."), {"w": WHITE, "b": BLUE}),
    "idea": (("..aaa..", ".aabba.", "aaaabba", "aaaaaaa", ".aaaaa.", "..ccc..", "..ccc.."), {"a": "#ffd84a", "b": WHITE, "c": STEEL}),
    "carrot": ((".g.g.", "..g..", ".ooo.", ".oOo.", ".ooo.", "..o.."), {"g": LEAF, "o": "#ff8a2b", "O": "#d96c14"}),
    "leaf": (("...gg", "..ggG", ".ggGg", "ggGg.", "gGg..", "G...."), {"g": "#6fbf5f", "G": "#3f8f45"}),
    "fish": (("..aaa.c", "wkaaacc", "aaaaacc", "..aaa.c"), {"a": "#7fb8e6", "c": "#4f8dc4", "w": WHITE, "k": INK}),
    "sunflower": ((".y.y.", "yybyy", ".bbb.", "yybyy", ".y.y."), {"y": "#ffc933", "b": WOOD}),
    "apple": (("..kg.", ".aka.", "awaaa", "aaaaa", ".aaa."), {"a": LATE, "w": "#ffb3b0", "k": WOOD, "g": LEAF}),
    "berry": ((".ggg.", "aagaa", "ayaya", ".aya.", "..a.."), {"a": "#e8364f", "g": LEAF, "y": "#ffe08a"}),
    "biscuit": (("..aaa.a", "akaaaaa", "aaaaaaa", "..aaa.a"), {"a": "#e8b45a", "k": INK}),
}


@dataclass(frozen=True)
class Move:
    pack: str
    length: int                                  # 一共几格
    ms: int                                      # 一格多久
    still: int                                   # 网页上不动的时候停在哪一格
    pose: Callable[[int, Look], Pose]


def _notes(n: int, x: int = 0) -> tuple[Thing, ...]:
    """一左一右往上飘的音符。x 是身子挪了几格，音符不跟着挪。"""
    a, b = n % 12, (n + 6) % 12
    return (*([("note-blue", 25 - x + a // 3 % 2, 3 - a)] if a < 9 else []), *([("note-gold", -1 - x - b // 3 % 2, 3 - b)] if b < 9 else []))


def _hearts(n: int) -> tuple[Thing, ...]:
    a, b = n % 14, (n + 7) % 14
    return (*([("heart", 27 - a // 4 % 2, 4 - a * 2 // 3)] if a < 11 else []), *([("heart-small", b // 4 % 2, 5 - b * 2 // 3)] if b < 11 else []))


# ---- 学习

def _read(n: int, look: Look) -> Pose:
    turn = n % 13
    page: tuple[Thing, ...] = {10: (("page-right", 17, 15),), 11: (("page-up", 14, 14),), 12: (("page-left", 9, 15),)}.get(turn, ())
    eyes = "happy" if n >= 39 else ("dl", "down", "dr")[min(turn // 4, 2)]
    return Pose(eyes, arms=("hold", "hold"), busy=True, things=(*page, ("book", 8, 18)))


def _type(n: int, look: Look) -> Pose:
    if n >= 34:                                  # 写完了
        return Pose("happy", busy=True, perk=True, arms=("hold", "hold"), things=(("keys", 6, 24), ("laptop", 8, 17)))
    eyes = "open" if 16 <= n < 20 else "down"
    return Pose(eyes, busy=True, arms=("rest", "rest") if eyes == "open" else ("tap", "rest") if n % 2 else ("rest", "tap"), things=(("keys", 6, 24), ("laptop", 8, 17)))


def _think(n: int, look: Look) -> Pose:
    if n >= 26:                                  # 想出来了
        return Pose("wide" if n < 29 else "happy", "o" if n < 29 else "smile", perk=True, things=(("idea", 24, -5 - (n % 4 < 2)),))
    return Pose("ul" if n % 13 < 7 else "ur", "flat", ("", "chin"), head=-1 if n % 13 < 7 else 0, things=(("question", 23, -5 - n // 4 % 2),))


# ---- 运动

def _jump(n: int, look: Look) -> Pose:
    beat = n % 8
    up = (0, 0, 2, 5, 6, 5, 2, 0)[beat]
    if up:
        return Pose("happy", "o" if beat < 5 else "smile", ("up", "up"), y=-up, perk=True)
    return Pose("open", top=(1, 2)[beat % 2] if beat else 1)


def _exercise(n: int, look: Look) -> Pose:
    left, right, lean = (("out", "out", 0), ("up", "up", 0), ("out", "out", 0), ("", "", 0),
                         ("up", "out", 1), ("", "", 0), ("out", "up", -1), ("", "", 0))[n // 4 % 8]
    return Pose("happy" if left == right == "up" else "open", arms=(left, right), x=lean, head=lean, top=int(not left), perk=left == right == "up")


def _lift(n: int, look: Look) -> Pose:
    if n < 8:                                    # 蹲下去握住
        return Pose("down" if n < 5 else "wide", "flat", ("hold", "hold"), busy=True, top=1 if n < 5 else 2, things=(("barbell", 0, 20),))
    if n < 11:
        return Pose("shut", "o", ("hold", "hold"), busy=True, things=(("barbell", 0, 20 - (n - 7) * 2),))
    if n < 30:                                   # 举过头顶，有点抖
        drop: tuple[Thing, ...] = (("tear", *look.sweat),) if n % 6 < 4 else ()
        return Pose("shut" if n < 22 else "happy", "flat" if n < 22 else "smile", ("reach", "reach"), x=n // 2 % 2 if n < 22 else 0, things=(("barbell", 0, -4), *drop))
    if n < 33:
        return Pose("wide", "o", ("hold", "hold"), busy=True, things=(("barbell", 0, 20 - (32 - n) * 2),))
    return Pose("happy", arms=("up", "up") if n % 4 < 2 else ("wave", "wave"), perk=True)


# ---- 音乐

def _listen(n: int, look: Look) -> Pose:
    return Pose("shut" if n // 8 % 2 else "happy", head=(0, 1, 0, -1)[n // 2 % 4], top=n // 2 % 2, phones=True, things=_notes(n))


def _dance(n: int, look: Look) -> Pose:
    beat = n // 2 % 8
    side = (-1, 0, 1, 1, 1, 0, -1, -1)[beat]
    arms = ("up", "out") if beat < 4 else ("out", "up")
    return Pose("happy", "smile" if beat % 4 else "o", arms, (beat % 2, 1 - beat % 2), x=side, head=side, top=beat % 2, tail=beat % 2, perk=True, things=_notes(n, side))


# ---- 吃喝

def _coffee(n: int, look: Look) -> Pose:
    if 16 <= n < 26:                             # 喝一口
        return Pose("shut", arms=("cup", "cup"), busy=True, things=(("mug", 12, max(look.mouth - 1, 13)),))
    steam: tuple[Thing, ...] = () if n >= 26 else tuple((STEAM, x, y - n // 3 % 2) for x, y in ((13, 17), (13, 16), (16, 18), (16, 17)))
    return Pose("happy" if n >= 26 else "down" if n < 8 else "open", arms=("cup", "cup"), busy=True, things=(("mug", 12, 19), *(_hearts(n - 26)[:1] if n >= 28 else ())), dots=steam)


STEAM = "#9fb0cc"


def _snack(n: int, look: Look) -> Pose:
    if n >= 30:
        return Pose("happy", perk=True, things=_hearts(n - 30))
    if n < 6:                                    # 先看一眼
        return Pose("wide", "o", ("", "treat"), perk=True, things=((look.food, 22, 9),))
    bite = (n - 6) // 8
    return Pose("happy", "chew" if n % 4 < 2 else "smile", ("", "chin"), top=n // 2 % 2, things=((f"{look.food}|{bite}", 13, look.mouth),))


# ---- 玩耍

def _butterfly(n: int, look: Look) -> Pose:
    wings = "butterfly-open" if n // 2 % 2 else "butterfly-shut"
    if n >= 42:                                  # 停在头上了
        return Pose("up" if n < 50 else "happy", "o" if n < 46 else "smile", things=((wings if n % 8 < 4 else "butterfly-open", 12, look.crown - 9),))
    turn = n / 42 * 4 * math.pi
    x, y = round(12 + 13 * math.sin(turn)), round(1 - 5 * math.cos(turn * 1.5))
    eyes = ("ul" if x < 7 else "ur" if x > 19 else "up") if y < 6 else "left" if x < 13 else "right"
    return Pose(eyes, head=-1 if x < 5 else 1 if x > 21 else 0, perk=True, things=((wings, x, y),))


def _bubble(n: int, look: Look) -> Pose:
    at = (15, min(look.mouth + 3, 18))
    if n >= 30:                                  # 啪
        bits: tuple[Thing, ...] = tuple((GUM, at[0] + dx, at[1] + dy) for dx, dy in ((-7, -3), (6, -4), (-6, 3), (7, 2), (0, 6), (-1, -6)))
        return Pose("wide" if n < 34 else "happy", "o" if n < 34 else "smile", perk=True, dots=bits if n < 32 else ())
    size = (0, 0, 1, 1, 2, 2, 3, 3, 3, 4, 4, 4, 5, 5, 5, 5, 6, 6, 6, 6, 5, 6, 6, 6, 5, 6, 6, 7, 7, 7)[n]
    if not size:
        return Pose("open", "chew")
    return Pose("open" if size < 4 else "wide" if size > 6 else "down", "chew", things=((f"gum|{size}", *at),))


GUM = "#ff8fb8"


# ---- 休息

def _yawn(n: int, look: Look) -> Pose:
    if n < 5:
        return Pose("open" if n % 4 < 2 else "shut", top=1)
    if n < 17:
        return Pose("shut", "yawn", ("up", "up"), top=-1 if n < 14 else 0)
    return Pose("shut" if n < 19 else "open", top=n % 2)


def _nap(n: int, look: Look) -> Pose:
    a, b = n % 14, (n + 7) % 14
    snore: tuple[Thing, ...] = tuple(("z" if k < 5 else "zz", 21 + k * 2 // 3, 5 - k) for k in (a, b) if k < 11)
    return Pose("shut", top=3 + n // 4 % 2, lying=True, things=snore)


# ---- 打招呼

def _wave(n: int, look: Look) -> Pose:
    return Pose("happy", arms=("", "wave" if n // 2 % 2 else "up"), perk=True, tail=n // 4 % 2)


def _love(n: int, look: Look) -> Pose:
    return Pose("happy", top=n // 3 % 2, head=(0, 1, 0, -1)[n // 3 % 4], perk=True, tail=n // 3 % 2, things=_hearts(n))


# ---- 走动。在桌面上走的时候挪的是整个窗口（见 pet.Pet.act），这里只是网页上看的样子

def _walk(n: int, look: Look) -> Pose:
    beat = n % 4
    return Pose(feet=(int(beat == 1), int(beat == 3)), x=(0, 1, 2, 2, 1, 0, -1, -2, -2, -1)[n // 2 % 10], tail=int(beat in (1, 2)))


# 顺序就是网页上排的顺序
MOVES: dict[str, Move] = {
    "read": Move("study", 44, 150, 5, _read),
    "type": Move("study", 42, 110, 3, _type),
    "think": Move("study", 40, 150, 4, _think),
    "jump": Move("sport", 24, 90, 4, _jump),
    "exercise": Move("sport", 48, 120, 5, _exercise),
    "lift": Move("sport", 44, 120, 16, _lift),
    "listen": Move("music", 48, 130, 4, _listen),
    "dance": Move("music", 48, 100, 4, _dance),
    "coffee": Move("snack", 42, 150, 10, _coffee),
    "snack": Move("snack", 44, 130, 8, _snack),
    "butterfly": Move("play", 58, 110, 4, _butterfly),
    "bubble": Move("play", 40, 120, 18, _bubble),
    "yawn": Move("rest", 22, 170, 9, _yawn),
    "nap": Move("rest", 42, 240, 6, _nap),
    "wave": Move("hello", 20, 130, 2, _wave),
    "love": Move("hello", 36, 130, 6, _love),
    "walk": Move("walk", 20, 180, 1, _walk),
}
# 模组，也是网页上排的顺序
PACKS = tuple(dict.fromkeys(move.pack for move in MOVES.values()))


def of(pack: str) -> list[str]:
    """这个模组里有哪几个动作。"""
    return [key for key, move in MOVES.items() if move.pack == pack]
