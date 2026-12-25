"""网页界面共用的配色：学习面板、课件浏览页、远程授权页都从这里取。

整套界面按课表来做：每门课固定一个颜色，在哪个界面看到都一样。颜色只是帮助辨认，课号总是一起写出来。
"""
from __future__ import annotations

import html
import re
import sqlite3
from collections.abc import Iterable
from pathlib import Path

# 白字放在上面的对比度都在 5:1 以上，浅色和深色主题共用。ui/panel.html 里有同样的一份，测试会核对
UNIT_COLOURS = ("#2447d6", "#c21f5b", "#08756f", "#b8480a", "#7a35c4", "#4d7010", "#0a6ba6", "#8f2f7c")

UNIT_CODE = re.compile(r"[A-Z]{3}\d{4}")

FONT = ('system-ui,-apple-system,"Segoe UI","PingFang SC","Hiragino Sans GB","Microsoft YaHei",'
        '"Noto Sans CJK SC",sans-serif')

TOKENS = f""":root{{color-scheme:light dark;--paper:#fff;--wash:#f1f3f8;--ink:#11142a;--soft:#575e74;--rule:#d8dde8;
--late:#bf2318;--font:{FONT}}}
@media(prefers-color-scheme:dark){{:root{{--paper:#14161e;--wash:#1f222d;--ink:#eceef6;--soft:#a4abbf;--rule:#343947;--late:#ff8d7e}}}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--paper);color:var(--ink);font:16px/1.5 var(--font);font-variant-numeric:tabular-nums;-webkit-font-smoothing:antialiased}}
:focus-visible{{outline:3px solid var(--ink);outline-offset:2px}}
@media(prefers-reduced-motion:reduce){{*{{transition:none!important}}}}
"""

# 搜索框：课件页和桌宠窗口的顶栏都用
FIND = """.find{display:flex;flex:0 1 560px;min-width:min(100%,300px);border:2px solid var(--ink);border-radius:6px}
.find select,.find input,.find button{font:inherit;color:inherit;background:var(--paper);border:0;border-radius:0;padding:9px 12px;min-width:0}
.find>:first-child{border-radius:4px 0 0 4px}.find select{flex:0 1 auto;max-width:38%;border-right:1px solid var(--rule)}.find input{flex:1 1 0;width:0}
.find button{background:var(--ink);color:var(--paper);font-weight:650;padding:9px 20px;cursor:pointer}
.find :focus-visible{outline-offset:0}
"""


def page_lang(accept_language: str | None) -> str:
    """浏览器的首选语言是中文就用中文，其他都用英文。"""
    return "zh" if (accept_language or "").strip().lower().startswith("zh") else "en"


def shell(title: str, body: str, style: str = "", lang: str = "en", icon: str = "") -> str:
    """网页外壳。body 和 style 由调用方保证已经转义。icon 是图标的网址，不写就由浏览器去拿默认的。"""
    return (f'<!doctype html><html lang="{"zh-CN" if lang == "zh" else "en"}"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">'
            + (f'<link rel="icon" href="{html.escape(icon)}">' if icon else "") +
            f"<title>{html.escape(title)}</title><style>{TOKENS}{style}</style></head><body>{body}</body></html>")


def notice(title: str, text: str, lang: str = "en") -> str:
    """只有一句话的页面：链接过期、文件不在了、参数不对。"""
    return shell(title, f"<main><h1>{html.escape(title)}</h1><p>{html.escape(text)}</p></main>",
                 "main{max-width:34em;margin:16vh auto 0;padding:0 24px}h1{font-size:28px;line-height:1.2;margin:0 0 12px}"
                 "p{margin:0;color:var(--soft)}", lang)


def unit_key(course: str | None) -> str:
    """“FIT2102/FIT2109 - S2 2026” -> FIT2102；认不出课号就用原文。"""
    text = (course or "").upper()
    m = UNIT_CODE.search(text)
    return m[0] if m else text.strip()


def _tracked(db: Path) -> list[str]:
    try:
        con = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            return [r[0] for r in con.execute("SELECT code FROM courses WHERE tracked=1") if r[0]]
        finally:
            con.close()
    except (sqlite3.Error, OSError):      # 还没同步过
        return []


def unit_slots(courses: Iterable[str | None], db: Path | None = None) -> dict[str, int]:
    """课号 -> 用第几个颜色。先给跟踪的课分（和传进来哪些课无关，所以各个界面一致），再分剩下的；
    位置被占了就往后挪，8 门课以内不会撞色。"""
    if db is None:
        from .moodlelib import DATA_DIR
        db = DATA_DIR / "moodle.db"
    n = len(UNIT_COLOURS)
    slots: dict[str, int] = {}
    for group in (_tracked(db), courses):
        for key in sorted({unit_key(c) for c in group} - {""} - set(slots)):
            start = sum(map(ord, key)) % n
            taken = set(slots.values())
            slots[key] = next((s for i in range(n) if (s := (start + i) % n) not in taken), start)
    return slots


def unit_colour(slots: dict[str, int], course: str | None) -> str:
    return UNIT_COLOURS[slots.get(unit_key(course), 0)]
