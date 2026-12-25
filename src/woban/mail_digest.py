"""把一封学校邮件说短：讲什么、要你做什么、哪天之前、有没有在问你。

只按规则从信里挑原句，在这台电脑上完成，不联网，也不改写，所以不会说出信里没有的话。会有漏的，页面上要让人能打开原信。
"""
from __future__ import annotations

import html
import re
from datetime import date, datetime, timedelta

MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
DAYS = {d: i for i, d in enumerate("mon tue wed thu fri sat sun".split())}
ZH_DAYS = {d: i for i, d in enumerate("一二三四五六日")} | {"天": 6}
LONG = 260                       # 一句最多显示这么长

_MONTH = r"(?P<{0}>jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
_YEAR = r"(?:,?\s+(?P<{0}>20\d\d))?"
DATE = re.compile("|".join((
    r"\b(?P<y1>20\d\d)[-/.](?P<m1>\d{1,2})[-/.](?P<d1>\d{1,2})\b",
    r"(?:(?P<y2>20\d\d)\s*年\s*)?(?P<m2>\d{1,2})\s*月\s*(?P<d2>\d{1,2})\s*[日号]",
    r"\b(?P<d3>\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?" + _MONTH.format("m3") + r"\b\.?" + _YEAR.format("y3"),
    r"\b" + _MONTH.format("m4") + r"\.?\s+(?P<d4>\d{1,2})(?:st|nd|rd|th)?\b(?!\s*[:.]\d)" + _YEAR.format("y4"),
    r"\b(?P<d5>\d{1,2})/(?P<m5>\d{1,2})(?:/(?P<y5>(?:20)?\d\d))?\b(?!\s*(?:%|marks?|points?))",       # 澳洲和马来西亚都是日在前
    r"\b(?P<word>today|tonight|tomorrow)\b",
    r"(?P<zhword>今天|今晚|明天|后天)",
    r"(?P<zhweek>本|这|下)(?:周|星期)(?P<zhday>[一二三四五六日天])",
    r"(?<!next )\b(?P<day>mon|tues?|wed(?:nes)?|thu(?:rs)?|fri|sat(?:ur)?|sun)(?:day)?\b(?=[\s,.;:)!]|$)",       # “next Friday”说不准是哪一个，不猜
)), re.I)
TIME = re.compile(r"\b(?P<h>\d{1,2})(?:[:.](?P<m>\d\d))?\s*(?P<ap>[ap])\.?m\b\.?|\b(?P<h2>[01]?\d|2[0-3]):(?P<m2>[0-5]\d)\b|\b(?P<noon>noon|midday|midnight)\b"
                  r"|(?P<zh>上午|中午|下午|晚上)?\s*(?P<h3>\d{1,2})\s*点(?P<half>半)?", re.I)

_DAY = r"(?:mon|tues?|wed(?:nes)?|thu(?:rs)?|fri|sat(?:ur)?|sun)(?:day)?"
# 日期前面紧挨着“by”这类词，或者不远处有“截止”这类词，才算截止；“by 某老师 - 星期五”不算
BY = re.compile(r"\b(?:by|before|until|till|no later than|prior to)\s+(?:(?:the|end of|close of business|cob|midnight|noon|midday|on|at|this|" + _DAY + r"|aedt|aest|myt|\d{1,2}(?:[:.]\d\d)?\s*(?:[ap]\.?m\.?)?|\([^)]*\))[\s,]+)*$"
                r"|\b(?:due|deadlines?|clos(?:es?|ing)|expir(?:es?|y|ing)|last day)\b.{0,40}$|(?:截止|截至|最晚|最迟).{0,12}$", re.I)
LATER = re.compile(r"\s*(?:\([^)]*\)|(?:上午|中午|下午|晚上)?\s*\d{1,2}(?::\d\d|\s*点半?))?\s*(?:之前|以前|前|截止)")
DUE = re.compile(r"\b(?:due|deadline|no later than|last day|expir(?:es?|y|ing)|(?:applications?|submissions?|registrations?|enrolments?|nominations?|quiz|survey|poll)\b.{0,30}\bclos(?:es?|ing))\b|截止|最晚|最迟", re.I)
MUST = re.compile(r"\b(?:you(?:'ll| will)? (?:must|need to|have to|should|are required to|are asked to|are expected to)|(?:is|are) required to|action (?:is )?required|please|kindly|"
                  r"make sure|be sure to|(?:do not|don't) forget|remember to|rsvp|reply by|respond by)\b|请|务必|需要你|需要您|你需要|您需要|必须|记得", re.I)
START = re.compile(r"^(?:submit|complete|register|confirm|update|apply|book|collect|return|renew|pay|attend|fill (?:in|out)|enrol|sign (?:up|in)|upload|review|verify|reset|vote|bring|"
                   r"download|check|choose|select|reply|email|log in|respond|提交|填写|完成|报名|确认|缴|交|回复|归还|续借|领取|参加)(?=\b|[\u4e00-\u9fff])", re.I)
# 客套话、页脚和按钮上的字，不算内容，也不算要做的事
POLITE = re.compile(r"please (?:do not|don't) (?:reply|respond|hesitate)|(?:do not|don't) (?:need to )?reply|(?:any|have|further) (?:other |further )?(?:questions?|quer(?:y|ies)|concerns?|enquir)|"
                    r"feel free|(?:do not|don't) hesitate|get in touch|(?:need|for) (?:more|further|additional) (?:help|assistance|support|information|details)\b|need help|"
                    r"hope (?:this|you|that|all|everyone)|(?:please )?consider the environment|如有(?:任何)?(?:疑问|问题)|请勿(?:直接)?回复|不要(?:直接)?回复|祝(?:好|您|你|大家)", re.I)
THANKS = re.compile(r"^(?:many |with )?thank(?:s| you)\b|^(?:感谢|谢谢)", re.I)
FOOTER = re.compile(r"unsubscribe|view (?:this |it )?(?:email |message )?(?:in|online)|in your browser|cricos|teqsa|you(?:'re| are)? (?:are )?receiv(?:ing|ed) this|this (?:e-?mail|message).{0,60}(?:confidential|automat|intended|"
                    r"generated|sent to)|automatically generated|all rights reserved|privacy (?:policy|statement|collection)|manage (?:your )?(?:preferences|subscriptions?|notifications?)|copyright|©|"
                    r"(?:acknowledge|pay (?:our )?respects?).{0,80}(?:elders|custodians|owners|country)|follow us|退订|版权所有|自动发送|系统邮件|"
                    r"^by .{2,60} - \w+day, |\S -> \S|to reply,? (?:click|see|visit)|see this post in context|(?:forum|email) digest|^(?:read|learn|view|find out|see|click) (?:more|here|now|online)\b.{0,20}$", re.I)
HELLO = re.compile(r"^(?:dear|hi|hello|hey|good (?:morning|afternoon|evening|day)|greetings|to whom)\b[^,.!?。:]{0,40}(?:[,.!:]\s*|$)|^(?:亲爱的|尊敬的|各位|同学们|大家好|你好|您好)[^，。！？：]{0,16}(?:[，。！：]\s*|$)", re.I)
BYE = re.compile(r"^(?:--\s*|(?:kind(?:est)?|best|warm(?:est)?|many)? ?regards|best(?: wishes)?|(?:yours )?(?:sincerely|faithfully|truly)|cheers|many thanks|thanks|thank you|with thanks|此致(?:敬礼)?|祝好|敬上)"
                 r"\s*[,.!，。！]?$", re.I)
QUOTED = re.compile(r"^(?:on .{6,120}wrote:|-{2,} ?original message ?-{2,}|_{10,}|发件人[:：].*|在.{4,80}写道[:：])$", re.I)
FORWARDED = re.compile(r"^-{2,} ?(?:forwarded message|转发的?邮件) ?-{2,}$|^begin forwarded message:?$|^(?:from|sent|date|to|cc|subject|发件人|发送时间|收件人|主题|抄送)[:：].*$", re.I)
SHORT = re.compile(r"(?:\b(?:mr|mrs|ms|dr|prof|e\.g|i\.e|etc|vs|no|st)\.)$", re.I)
HALF = re.compile(r"\b[ap]\.m\.$", re.I)
RULE = re.compile(r"^[\W_]{3,}$")
BULLET = re.compile(r"^\s*(?:[-*•·▪●◦‣–]|\d{1,2}[.)、])\s+")


# ---------------------------------------------------------------- 正文

def paragraphs(body: str) -> list[str]:
    """正文分成一段一段：去掉网址、引用的旧信、签名和页脚，纯文本里硬折的行接回去。"""
    text = re.sub(r"[\u200b-\u200f\u2060\ufeff\u00ad\u034f]", "", body or "").replace("\xa0", " ").replace("\r\n", "\n").replace("\r", "\n")
    if re.search(r"</?(?:p|br|div|span|li|b|a)\b[^>]*>", text, re.I):            # 有的群发系统把网页代码塞进纯文本那一份
        text = re.sub(r"<(style|script|head)\b.*?</\1>", " ", text, flags=re.I | re.S)
        text = re.sub(r"</?(?:p|br|div|li|ul|ol|tr|h\d|table)\b[^>]*>", "\n", text, flags=re.I)
        text = re.sub(r"</?[a-z][^<>]*>", "", text, flags=re.I)
    text = re.sub(r"[.#@\w][^\n{}]*\{[^{}]*:[^{}]*\}", " ", html.unescape(text)).replace("\xa0", " ")
    text = re.sub(r"\[(?:image|cid|图片)[^\]\n]*\]|[<(\[]\s*(?:https?://|mailto:)[^\s>)\]]*\s*[>)\]]|https?://\S+", " ", text, flags=re.I)
    text = re.sub(r"(?<!\w)[*_]{1,2}(?=\S)([^*_\n]+)(?<=\S)[*_]{1,2}(?!\w)", r"\1", text)
    out: list[str] = []
    glue = False                                     # 上一行是不是写满了才折下来的
    for raw in text.split("\n"):
        line = re.sub(r"\s+", " ", raw).strip()
        if not line or line.startswith(">") or RULE.match(line):
            glue = False
            continue
        if QUOTED.match(line) and out:
            break                                    # 下面是以前的信
        if FORWARDED.match(line):
            glue = False
            continue
        if BYE.match(line) and out:
            break                                    # 下面是签名
        bullet = bool(BULLET.match(raw))
        if glue and out and not bullet:
            out[-1] += ("" if re.search(r"[\u4e00-\u9fff，。]$", out[-1]) else " ") + line
        else:
            out.append(re.sub(r"^[^\w\"“'‘(（《「$#]+", "", BULLET.sub("", line) if bullet else line))
        glue = 60 <= len(line) <= 100 and line[-1] not in ".!?:;。！？：；"
    return out


def sentences(body: str) -> list[str]:
    out: list[str] = []
    for part in paragraphs(body):
        whole = ""
        for piece in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9“\"'(])|(?<=[。！？])\s*", part):
            whole = f"{whole} {piece}".strip()
            if SHORT.search(whole):
                continue
            out.append(whole)
            whole = ""
        if whole:
            out.append(whole)
    joined: list[str] = []
    for s in out:                                    # “by 5 p.m. Friday”里的点不是句号
        if joined and HALF.search(joined[-1]) and DATE.match(s):
            joined[-1] += " " + s
        else:
            joined.append(s)
    return joined


# ---------------------------------------------------------------- 日期

def _year(month: int, day: int, year: str | None, sent: date) -> date | None:
    try:
        if year:
            return date(int(year) + (2000 if len(year) == 2 else 0), month, day)
        found = date(sent.year, month, day)
        return date(sent.year + 1, month, day) if (sent - found).days > 180 else found        # 12 月的信里说 1 月，是明年
    except ValueError:
        return None


def _date(m: re.Match, sent: date) -> date | None:
    g = m.groupdict()
    for i in "12345":
        if g[f"d{i}"]:
            month = g[f"m{i}"]
            return _year(MONTHS[month[:3].lower()] if not month.isdigit() else int(month), int(g[f"d{i}"]), g[f"y{i}"], sent)
    if g["word"]:
        return sent + timedelta(days=g["word"].lower() == "tomorrow")
    if g["zhword"]:
        return sent + timedelta(days={"明天": 1, "后天": 2}.get(g["zhword"], 0))
    if g["zhweek"]:
        return sent + timedelta(days=ZH_DAYS[g["zhday"]] - sent.weekday() + 7 * (g["zhweek"] == "下"))
    return sent + timedelta(days=(DAYS[g["day"][:3].lower()] - sent.weekday()) % 7)


def _time(text: str) -> str:
    m = TIME.search(text)
    if not m:
        return ""
    g = m.groupdict()
    if g["noon"]:
        return "23:59" if g["noon"].lower() == "midnight" else "12:00"
    hour, minute = int(g["h"] or g["h2"] or g["h3"]), int(g["m"] or g["m2"] or (30 if g["half"] else 0))
    if g["ap"]:
        hour = hour % 12 + (12 if g["ap"].lower() == "p" else 0)
    elif g["zh"] in ("下午", "晚上") and hour < 12:
        hour += 12
    return f"{hour:02d}:{minute:02d}" if hour < 24 and minute < 60 else ""


def dates(sentence: str, sent: date) -> list[dict]:
    """一句话里说到的日子。due：是截止，不只是提到。"""
    out, found = [], list(DATE.finditer(sentence))
    clocks = [(m.start(), m.end(), _time(m[0])) for m in TIME.finditer(sentence)]
    for i, m in enumerate(found):
        head, tail = sentence[:m.start()], sentence[m.end():]
        if m["day"]:
            beside = [n for n in (*found[max(0, i - 1):i], *found[i + 1:i + 2]) if not n["day"] and 0 <= max(n.start() - m.end(), m.start() - n.end()) <= 3]
            if beside or m[0].islower() and not m[0].endswith("day"):          # “Friday 8 January”以写全的为准；小写的 sat、sun 多半不是星期
                continue
        if m["d5"] and not m["y5"] and not re.search(r"(?:\b(?:by|on|before|until|till|due|from|at)|day,?|[:：（(]|截止|于|在)\s*$", head, re.I):
            continue                                 # 8/10 更可能是分数
        day = _date(m, sent)
        if day is None:
            continue
        time = next((c for a, _, c in clocks if 0 <= a - m.end() <= 22), "") or next((c for _, b, c in reversed(clocks) if 0 <= m.start() - b <= 12), "")
        out.append({"day": day, "time": time, "due": bool(BY.search(head) or LATER.match(tail)), "loose": bool(m["word"] or m["zhword"])})
    return out


# ---------------------------------------------------------------- 一封信

def bulk(headers: list[dict], body: str) -> bool:
    """群发的信。"""
    got = {str(h.get("name", "")).lower(): str(h.get("value", "")).lower() for h in headers}
    return bool("list-unsubscribe" in got or "list-id" in got or got.get("precedence") in ("bulk", "list", "junk") or got.get("auto-submitted", "no") != "no"
                or re.search(r"no-?reply|do-?not-?reply", got.get("from", "")) or re.search(r"unsubscribe|退订", body, re.I))


def _cut(text: str) -> str:
    return text if len(text) <= LONG else text[:LONG].rsplit(" ", 1)[0].rstrip(" ,;，；") + "…"


def _same(a: str, b: str) -> bool:
    def bare(x: str) -> str:
        return re.sub(r"\W+", "", re.sub(r"^(?:(?:re|fwd?|回复|转发)[:：]\s*)+", "", x, flags=re.I)).casefold()
    return bare(a) == bare(b)


def digest(subject: str, body: str, sent: datetime, bulk: bool = False) -> dict:
    """gist 讲什么（最多两句），do 要做的（最多三句），ask 对方在问的（最多两句），when 最要紧的那个日子或 None。bulk：群发的信，里面的问句不是在问你。"""
    said: dict[str, list[str]] = {"gist": [], "do": [], "ask": []}
    days: list[dict] = []
    for s in sentences(body):
        s = re.sub(HELLO, "", s)
        s, chinese = s[:1].upper() + s[1:], bool(re.search(r"[\u4e00-\u9fff]", s))
        words = len(s) / 2 if chinese else len(s.split())
        if words < 3 or FOOTER.search(s) or _same(s, subject) or words <= 12 and THANKS.match(s):
            continue
        when, question = dates(s, sent.date()), s.endswith(("?", "？"))
        wants = bool(MUST.search(re.sub(r"please note(?: that)?|请注意", "", s, flags=re.I)) or START.match(s))
        if POLITE.search(s) and not (wants and any(d["due"] for d in when)) or question and bulk:
            continue
        kind = "ask" if question else "do" if wants or any(d["due"] for d in when) and DUE.search(s) else "gist"
        said[kind].append(_cut(s))
        days += [{**d, "do": kind != "gist"} for d in when if kind != "gist" or not d["loose"]]        # “今天 10:41 有新的登录”不是要记的日子
    for d in dates(subject, sent.date()):
        days.append({**d, "do": d["due"]})
    ahead = [d for d in days if d["day"] >= sent.date()]
    first = min(ahead, key=lambda d: (not d["due"], not d["do"], d["day"], not d["time"]), default=None)
    return {"gist": said["gist"][:2], "do": list(dict.fromkeys(said["do"]))[:3], "ask": said["ask"][:2],
            "when": {k: first[k] for k in ("day", "time", "due")} if first else None}
