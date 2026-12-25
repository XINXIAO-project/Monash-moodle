"""桌宠该提醒什么、什么时候提醒。只算不画，输入就是 monash todo 的那份数据。"""
from __future__ import annotations

from datetime import datetime

HOUR = 3600
STAGES = {3: 0, 24: 5, 72: 15}   # 离截止还剩这么多小时时各提醒一次 -> 排在第几位
DRAFT = (0.5, 1, 2, 3, 6, 12, 24, 72)                    # 作业还在草稿里：离截止还剩这么多小时时各提醒一次，越近越勤
LATE = (0, 1, 3, 6, 12, 24, 48, 72, 96, 120, 144)        # 过了截止还在草稿里：晚一天扣一天的分，一直提醒到第七天
QUIET = (23, 7)                  # 夜里不冒泡，除非 3 小时内就截止
KEEP_SEEN = 90 * 24 * HOUR
LETTER = "mail"                  # 看过的记录里，这一条是个时间：比它早的信都不算新的
STAY = 600                       # 公告和课件在窗口里看过以后，再留这么久才收起来，免得正看着就没了
CHECK_IN = 12                    # 上课以后这么多小时之内，提醒还没签到
NOTES = 140                      # 更新说明在气泡里最多写这么多字

WORDS = {
    "zh": {"missing": "可能没交", "draft": "还在草稿里，没提交", "draft_left": "还在草稿里，没提交。还剩 {left}", "draft_late": "截止已过，还在草稿里没提交", "due": "还剩 {left}", "changed": "截止时间改了", "reply": "{n} 条新回复",
           "update": "有新版本 {v}", "update_big": "有重要更新 {v}", "update_do": "点“更新”就好，一两分钟", "update_how": "在设置里看怎么更新", "login": "Moodle 登录过期了",
           "login_do": "登录后才能看到最新的截止日期", "check_in": "还没签到", "resubmit": "OnTrack 上要改了重交", "tutor": "导师有 {n} 条新留言", "hours": "{n} 小时", "minutes": "{n} 分钟", "days": "{n} 天",
           "more": "还有 {n} 条，点我看"},
    "en": {"missing": "May not be handed in", "draft": "Still a draft, not submitted", "draft_left": "Still a draft, not submitted. {left} left", "draft_late": "Past due and still a draft", "due": "{left} left", "changed": "Due date changed", "reply": "{n} new replies",
           "update": "Version {v} is out", "update_big": "Important update {v}", "update_do": "Press Update. It takes a minute or two.", "update_how": "See how to update in Settings", "login": "Moodle sign-in has expired",
           "login_do": "Sign in to see the latest due dates", "check_in": "Not checked in", "resubmit": "Resubmit on OnTrack", "tutor": "New messages from your tutor: {n}", "hours": "{n} h", "minutes": "{n} min", "days": "{n} days",
           "more": "{n} more, click me to see them"},
}


def left(seconds: float, lang: str) -> str:
    w = WORDS[lang]
    if seconds < HOUR:
        return w["minutes"].format(n=max(1, int(seconds // 60)))
    if seconds < 48 * HOUR:
        return w["hours"].format(n=int(seconds // HOUR))
    return w["days"].format(n=int(seconds // (24 * HOUR)))


def is_deadline(item: dict) -> bool:
    """开放时间、老师批改的时间和一般日历事件不算要交的东西。"""
    kind = str(item.get("kind") or "due").lower()
    return any(k in kind for k in ("due", "close", "cut")) and "grading" not in kind


def upcoming(data: dict, now: float) -> list[dict]:
    items = [d for d in data.get("due") or [] if d.get("due_ts") and d["due_ts"] > now]
    return sorted(items, key=lambda d: d["due_ts"])


def missing(data: dict) -> list[dict]:
    """可能没交的。确定还在草稿里的另外说，不在这里再列一遍。"""
    drafts = {a.get("cmid") or a.get("name") for a in data.get("drafts") or []}
    return [a for a in data.get("possibly_missing") or [] if (a.get("cmid") or a.get("name")) not in drafts]


def to_do(data: dict, now: float) -> list[dict]:
    """接下来要做的：已经提交的不算，还在草稿里的另外列。"""
    return [d for d in upcoming(data, now) if not (is_deadline(d) and d.get("state") in ("draft", "submitted"))]


def draft_stage(due_ts: float | None, now: float) -> tuple[str, int]:
    """草稿提醒到了哪一档、排在第几位。刚发现时说一次，离截止 3 天起越来越勤。"""
    if not due_ts or due_ts - now > DRAFT[-1] * HOUR:
        return "new", 14
    if due_ts > now:
        stage = next(s for s in DRAFT if due_ts - now <= s * HOUR)
        return str(stage), STAGES[3] if stage <= 3 else 4
    late = max(h for h in LATE if h * HOUR <= now - due_ts)
    return f"late{late}", STAGES[3] if late < 3 else 4


def replies(data: dict, now: float) -> tuple[list[dict], list[dict]]:
    """（算进未读数的，旧的）。

    看过的帖子后来又有人回复，Ed 会一直算未读，几个月前的也算。自己发的和关注的一直算；别人的帖子和公告、新课件一样，
    只算这几天有新回复的，再早的收在一边。
    """
    since = now - (data.get("days") or 7) * 24 * HOUR

    def counts(r: dict) -> bool:
        try:
            return bool(r.get("mine_or_watched")) or not r.get("last") or datetime.fromisoformat(r["last"]).timestamp() >= since
        except ValueError:
            return True
    every = data.get("ed_unread_replies") or []
    return [r for r in every if counts(r)], [r for r in every if not counts(r)]


def reply_key(r: dict) -> str:
    return f"reply:{r['ref']}:{r.get('mark') or r.get('last') or r['new']}"


def arrivals(data: dict, now: float) -> dict[str, list[tuple[str, dict]]]:
    """这几天新来的四样，每条带一个记号。帖子又有新回复、课件换了新版本，记号就变，所以会重新算新的；别的时候记号不能变，不然看过的又会冒出来。"""
    post = (data.get("services") or {}).get("mail") or {}
    return {"replies": [(reply_key(r), r) for r in replies(data, now)[0]],
            "files": [(f"file:{f.get('id') or f['path']}:{f.get('synced_at')}", f) for f in data.get("new_files") or [] if f.get("path")],
            "news": [(f"news:{n.get('url')}:{n.get('title')}", n) for n in data.get("announcements") or []],
            "mails": [(f"mail:{x.get('id')}", x) for x in post.get("items") or []]}


def stamp(iso: str | None) -> float:
    try:
        return datetime.fromisoformat(iso).timestamp() if iso else 0.0
    except ValueError:
        return 0.0


def unseen(data: dict, read: dict[str, float], now: float, stay: float = 0) -> dict[str, list[dict]]:
    """上面那些里还没看过的。read：记号 -> 什么时候看的（Desk._mark 记的）。stay：看过以后这么久之内也算。

    在 Ed 上读过的公告带着 seen。邮箱只看最新几封，删掉一封，下面就会补上来一封更早的，那不是新来的，所以还看信的时间（LETTER）。
    """
    def new(kind: str, key: str, x: dict) -> bool:
        if x.get("seen") or kind == "mails" and key not in read and stamp(x.get("time")) < read.get(LETTER, 0):
            return False
        return key not in read or now - read[key] < stay
    return {kind: [x for key, x in items if new(kind, key, x)] for kind, items in arrivals(data, now).items()}


def signed_out(data: dict) -> bool:
    return any("Moodle 没登录" in n or "Moodle 会话失效" in n for n in data.get("notes") or [])


def alerts(data: dict, now: float, lang: str = "zh") -> list[dict]:
    """现在值得说的事，最要紧的在前。key 相同的只说一次；截止日期每进入一个新阶段会换 key。"""
    w, out = WORDS[lang], []

    def add(rank, key, course, title, note, url=None, action=None):
        out.append({"rank": rank, "key": key, "course": course or "", "title": title or "", "note": note, "url": url, "action": action})

    for a in data.get("drafts") or []:
        step, place = draft_stage(a.get("due_ts"), now)
        say = "draft_late" if step.startswith("late") else "draft" if step == "new" else "draft_left"
        add((place, a.get("due_ts") or 0), f"draft:{a.get('cmid') or a.get('name')}:{a.get('due_ts')}:{step}", a.get("course"), a.get("name"),
            w[say].format(left=left((a.get("due_ts") or 0) - now, lang)), a.get("url"), action="submit")
    for d in to_do(data, now):
        stage = next((s for s in STAGES if d["due_ts"] - now <= s * HOUR), None)
        if stage and is_deadline(d):
            title = d.get("activity") or d.get("name")
            add((STAGES[stage], d["due_ts"]), f"due:{d.get('id') or title}:{d['due_ts']}:{stage}", d.get("course"), title,
                w["due"].format(left=left(d["due_ts"] - now, lang)), d.get("url"))
    for a in missing(data):
        add((10, -(a.get("due_ts") or 0)), f"missing:{a.get('cmid') or a.get('name')}:{a.get('due_ts')}",
            a.get("course"), a.get("name"), w["missing"], a.get("url"))
    if signed_out(data):
        add((20, 0), "login", "", w["login"], w["login_do"], action="login")
    more = data.get("services") or {}
    for c in more.get("attendance") or []:              # 只提醒刚上过的，几天前的不翻出来
        if 0 <= now - c["start"] <= CHECK_IN * HOUR:
            add((25, -c["start"]), f"attend:{c['id']}", c["course"], f"{c['session']} {datetime.fromtimestamp(c['start']):%H:%M}", w["check_in"], action="attendance")
    for x in more.get("ontrack") or []:
        if x["status"] in ("fix_and_resubmit", "redo"):
            add((28, 0), f"ontrack:{x['id']}:{x['status']}", x["course"], x["title"], w["resubmit"], x["url"])
        elif x["unread"]:
            add((50, 0), f"tutor:{x['id']}:{x['unread']}", x["course"], x["title"], w["tutor"].format(n=x["unread"]), x["url"])
    for c in data.get("changes") or []:
        if c.get("kind") == "deadline_changed":
            add((30, 0), f"changed:{c.get('at')}:{c.get('title')}", c.get("course"), c.get("title"), w["changed"], c.get("url"))
    update = data.get("update") or {}
    if update.get("version"):
        click, notes = update.get("one_click"), update.get("notes") or {}
        about = notes.get(lang) or next(iter(notes.values()), "")
        add((40, 0), f"update:{update['version']}", "", w["update_big" if update.get("important") else "update"].format(v=update["version"]),
            (about[:NOTES] + ("…" if len(about) > NOTES else "") + "\n" if about else "") + w["update_do" if click else "update_how"],
            action="update" if click else "settings")
    for r in data.get("ed_unread_replies") or []:
        if r.get("mine_or_watched"):          # 别人的帖子不打扰
            add((50, 0), reply_key(r), str(r["ref"]).split("#")[0], r.get("title"),
                w["reply"].format(n=r["new"]), r.get("url"))
    return sorted(out, key=lambda a: a["rank"])


def quiet_now(now: float) -> bool:
    hour = datetime.fromtimestamp(now).hour
    return hour >= QUIET[0] or hour < QUIET[1]


def pick(found: list[dict], seen: dict, now: float, muted: bool = False) -> tuple[dict | None, int]:
    """这一次冒泡说哪条、另外还有几条没说过。说出来的和被并进“还有 N 条”的都记进 seen。

    夜里和“今天别打扰”时只放行 3 小时内截止的，其余留到之后再说。
    """
    for key in [k for k, at in seen.items() if now - at > KEEP_SEEN]:
        del seen[key]
    if not any(a["key"] == "login" for a in found):
        seen.pop("login", None)               # 登录好了；下次再过期要重新提醒
    new = [a for a in found if a["key"] not in seen]
    if muted or quiet_now(now):
        new = [a for a in new if a["rank"][0] == STAGES[3]]
    for a in new:
        seen[a["key"]] = now
    return (new[0], len(new) - 1) if new else (None, 0)


def mood(data: dict | None, now: float) -> str:
    if data is None:
        return "calm"
    gaps = sorted([d["due_ts"] - now for d in to_do(data, now) if is_deadline(d)] + [a["due_ts"] - now for a in data.get("drafts") or [] if a.get("due_ts")])
    if gaps and gaps[0] <= 24 * HOUR:
        return "urgent"
    if quiet_now(now):
        return "sleep"
    if signed_out(data):
        return "lost"
    if data.get("possibly_missing") or data.get("drafts") or gaps and gaps[0] <= 72 * HOUR:
        return "alert"
    return "calm"
