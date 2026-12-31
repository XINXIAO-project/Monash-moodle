"""窗口里另外接的三样：学校邮箱（mail）、OnTrack（ontrack）、考勤（attendance）。不接就什么都不多出来。

  * 装组件、登录、取数据、签到都要等，放在子进程里做（python -m woban.desk connect / refresh / codes / check-in）。
    上半部分是子进程做的事，下半部分是网页和桌宠要显示的，只读这台电脑上存好的，不联网。
  * 邮件是例外：不存，子进程直接从 Gmail 读最新的几封，从管道交给桌宠，只在内存里（MAILBOX）。
  * 邮箱和 OnTrack 只读。回信、交任务、看反馈都去原来的网站，这里不再做一份。
  * 会改学校那边的只有考勤签到：先核对，用户自己点了确认才执行一次（ADR 0004）。
"""
from __future__ import annotations

import contextlib
import json
import os
import sys
import time
import urllib.error
import urllib.parse
from datetime import date, datetime, timedelta
from email.utils import parseaddr
from pathlib import Path
from typing import Any

from . import theme
from .browser_login import OKTA_HOURS, okta_hours, okta_since
from .local_state import atomic_write
from .paths import DATA_DIR, SECRETS_DIR, load_settings, page_timezone, save_settings
from .timestamps import stamp

SERVICES = ("mail", "ontrack", "attendance")
# 接上了没有，和 AI 能不能准备改动。窗口只开前一个；断开时两个都关
SETTING = {"mail": ("gmail_enabled", "gmail_manage_enabled"), "ontrack": ("ontrack_enabled", "ontrack_write_enabled"),
           "attendance": ("attendance_enabled", "attendance_submit_enabled")}
STEP = DATA_DIR / "desk-connect.json"            # 正在连接的那一样做到哪一步
CODES = DATA_DIR / "attendance" / "codes.json"   # 上次在帖子和邮件里找到的签到码
OWNER = "desk"                                   # 确认单（service_actions）上写谁开的
MINUTES = {"mail": 25, "ontrack": 55}        # 桌宠半小时看一次到没到点，都少算 5 分钟
MAILBOX: dict | None = None                      # 收件箱里最新的几封（look_at_mail 给的那样）。只在桌宠的内存里，不写到电脑上
RETRY_MINUTES = 25                               # 没取到的话，过这么久再试
MALAYSIA = "Asia/Kuala_Lumpur"

# 子进程的退出码，接着 desk.py 和 updater.py 里的
FAILED, OFFLINE, BUSY, NO_BROWSER = 1, 3, 4, 5
NOT_INSTALLED, SIGNED_OUT, NOT_SENT = 7, 8, 9


# ---------------------------------------------------------------- 记下的状态

def _read(path: Path) -> dict:
    try:
        got = json.loads(path.read_text(encoding="utf-8"))
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(path: Path, got: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(path, json.dumps(got, ensure_ascii=False))


def _status(name: str) -> Path:
    """这一样上次什么时候取的、成了没有。各放一个文件，几个子进程同时写也不会互相盖掉。"""
    return DATA_DIR / f"desk-{name}.json"


def note(name: str, problem: str = "") -> None:
    """problem：空的是好的，out 是要重新登录，offline 是没连上，failed 是别的原因没取到。"""
    _write(_status(name), {"at": time.time(), "problem": problem})


def problem(name: str) -> str:
    return _read(_status(name)).get("problem") or ""


def last(name: str) -> float:
    return float(_read(_status(name)).get("at") or 0)


def say_step(name: str, word: str) -> None:
    _write(STEP, {"service": name, "step": word})


def step() -> tuple[str, str]:
    """最近连接的是哪一样、做到哪一步。"""
    got = _read(STEP)
    return got.get("service") or "", got.get("step") or ""


def connected(name: str) -> bool:
    from . import service_setup
    settings = load_settings()
    if settings.get("materials_only") or not settings.get(SETTING[name][0]):
        return False
    if name == "ontrack":
        return True
    kept = {"mail": "gmail-token.json", "attendance": "attendance-state.json"}[name]
    return (SECRETS_DIR / kept).is_file() and not service_setup.missing({"mail": "gmail"}.get(name, name))


def offered(name: str) -> bool:
    """设置里要不要列出来。考勤现在认得的是马来西亚校区的网站，别的校区不用看到它。"""
    if name != "attendance" or connected(name) or os.environ.get("MONASH_ATTENDANCE_ORIGIN"):
        return True
    settings = load_settings()
    return (settings.get("timezone") or (MALAYSIA if settings.get("tz_offset") == 8 else "")) == MALAYSIA


# ---------------------------------------------------------------- 子进程里跑的事：连接

def _offline(e: BaseException | None) -> bool:
    while e is not None:
        if isinstance(e, urllib.error.URLError) and not isinstance(e, urllib.error.HTTPError):
            return True
        if any(sign in str(e) for sign in ("ERR_INTERNET_DISCONNECTED", "ERR_NAME_NOT_RESOLVED")):        # 浏览器说的没网
            return True
        e = e.__cause__
    return False


def connect(name: str) -> int:
    """装上缺的组件，打开登录窗口，等用户登录好，再取第一批内容。"""
    from . import service_setup
    from .browser_login import LoginBusy, find_browser
    if name not in SERVICES:
        return FAILED

    def say(word: str, _: str = "") -> None:
        say_step(name, word)
    if name != "mail" and not find_browser():
        return NO_BROWSER
    try:
        if name != "ontrack":
            service_setup.prepare({"mail": "gmail"}.get(name, name), say)
    except Exception:  # noqa: BLE001  没网、磁盘满、没有权限，对用户来说都是没装上
        return NOT_INSTALLED
    say("sign")
    try:
        {"mail": _join_mail, "ontrack": _join_ontrack, "attendance": _join_attendance}[name]()
    except LoginBusy:
        return BUSY
    except Exception as e:  # noqa: BLE001  窗口关了、没点同意、等太久，都可以再试一次
        return OFFLINE if _offline(e) else FAILED
    if name != "mail":                                   # 邮件不存，由桌宠自己去读（见 desk.Reader）
        say("first")
        refresh(name)
    return 0


def _join_mail() -> None:
    from . import gmail
    from .cli_gmail import BUNDLED_CLIENT
    manage = bool(load_settings().get("gmail_manage_enabled"))       # 窗口只要读的权限；以前给过别的，重新登录时照旧
    gmail.login(BUNDLED_CLIENT, manage=manage)
    save_settings({"gmail_enabled": True, "gmail_manage_enabled": manage})


def _join_ontrack() -> None:
    from . import ontrack
    base = ontrack.configured_base_url()
    ontrack.login(base, log=lambda *_: None)
    ontrack.enable_after_login(base)


def _join_attendance() -> None:
    from . import attendance
    attendance.login()
    save_settings({"attendance_enabled": True})


def leave(name: str) -> None:
    """断开：删掉这台电脑上的登录和取下来的内容。学校那边的东西不动。"""
    global MAILBOX
    save_settings(dict.fromkeys(SETTING[name], False))
    if name == "mail":
        from . import gmail, google_export
        MAILBOX = None
        gmail.forget_mirror()
        if not google_export.TOKEN_FILE.is_file():                   # 告诉 Google 不用了会连导出到 Drive 的授权一起收回，还在用就不动它
            try:
                google_export.revoke_token(gmail.TOKEN_FILE)
            except google_export.GoogleError:                        # 没网就只删这台电脑上的
                pass
        gmail.TOKEN_FILE.unlink(missing_ok=True)
    elif name == "ontrack":
        from . import ontrack
        ontrack.clear_session()
        ontrack.CACHE_FILE.unlink(missing_ok=True)
    else:
        from . import attendance
        for path in (attendance.STATE_FILE, attendance.CACHE_FILE, CODES):
            path.unlink(missing_ok=True)
    _status(name).unlink(missing_ok=True)


# ---------------------------------------------------------------- 子进程里跑的事：取数据

def due(name: str) -> bool:
    """离上次取够久了没有。考勤按课表来：工作日早上一次，每节没签到的课开始 15 分钟后再一次。"""
    if not connected(name):
        return False
    since = time.time() - last(name)
    if name != "mail" and problem(name) == "out" and okta_since(last(name)):       # 刚在别处登录过学校，这一样也能自己登回去了
        return True
    if name == "mail" and MAILBOX is None and not problem(name):          # 桌宠刚打开，内存里还没有
        return since > 60
    if problem(name) in ("offline", "failed"):
        return since > RETRY_MINUTES * 60
    if name != "attendance":
        return since > MINUTES[name] * 60
    from . import attendance, attendance_auto
    return bool(load_settings().get("attendance_auto_sync", True)
                and (attendance_auto.due(attendance._load()["records"], attendance_auto.last_auto_run(), datetime.now(attendance.TZ))
                     or since > RETRY_MINUTES * 60 and _early(name)))


def _early(name: str) -> bool:
    """这一样还登录着，但是该趁 Okta 还认得登录窗口，在后台先换一份新的了。等到过期再换，多半就要用户本人登录。

    OnTrack 的登录管 7 天，一天换一次，就总有 6 天以上。考勤的管不到一天，在 Okta 快到头的时候换，能多用几个小时。
    """
    hours = okta_hours()
    if hours is None or not load_settings().get("auto_relogin", True):
        return False
    if name == "ontrack":
        from . import ontrack
        ends = ontrack.login_ends()
        return ends is not None and ends - time.time() < 6 * 86400
    from . import attendance_auto
    return hours > OKTA_HOURS - 1 and attendance_auto.hours_since_login() > 1


def refresh(name: str) -> int:
    """取这一样新的内容，成没成记在 _status 里。"""
    work = {"attendance": _get_classes, "ontrack": _get_tasks, "mail": _get_mail}[name]
    note(name, problem(name))                            # 先记下时间，中途断了也不会马上又来一遍
    try:
        note(name, work())
    except Exception as e:  # noqa: BLE001  取不到就留着上次的，过一会儿再试
        note(name, "offline" if _offline(e) else "failed")
    return 0


def _get_mail() -> str:
    """读到的写给 stdout，那头是桌宠（见 desk.Reader）。"""
    from . import gmail
    try:
        box = look_at_mail(gmail.Client())
    except gmail.GmailAuthError as e:
        return "offline" if type(e.__cause__).__name__ == "TransportError" else "out"
    except gmail.GmailError:
        return "offline"
    sys.stdout.buffer.write(json.dumps(box).encode())
    sys.stdout.flush()
    return ""


def look_at_mail(client: Any) -> dict:
    """直接从 Gmail 读收件箱里最新的几封，每封都说短了：讲什么、要你做什么、哪天之前（见 mail_digest.digest）。什么都不存。"""
    from . import gmail, mail_digest
    store = gmail.fill(client, gmail.Store(None))
    try:
        account, out = store.state("account"), []
        for row in store.inbox_latest():
            about, body = store.summary(row), row["body"] or ""
            name, address = parseaddr(row["sender"] or "")
            headers = (json.loads(row["payload"]).get("payload") or {}).get("headers") or []
            files = store.con.execute("SELECT filename FROM attachment_meta WHERE message_id=? AND filename!='' AND mime_type NOT LIKE 'image/%'", (row["id"],))
            told = mail_digest.digest(row["subject"] or "", body, datetime.fromtimestamp(row["internal_date"] / 1000), mail_digest.bulk(headers, body))
            if told["when"]:
                told["when"]["day"] = told["when"]["day"].isoformat()
            out.append({"id": row["id"], "title": row["subject"] or "", "from": name or address, "time": about["date"], "url": mail_url(account, row["thread_id"]),
                        "unread": about["unread"], "files": [f[0] for f in files], "text": body[:20000], **told})
        return {"url": mail_url(account), "items": out}
    finally:
        store.close()


def keep_mail(said: bytes) -> None:
    """子进程读到的，放进内存。没读到就留着上次的。"""
    global MAILBOX
    try:
        box = json.loads(said)
        for x in box["items"]:
            if x["when"]:
                x["when"]["day"] = date.fromisoformat(x["when"]["day"])
        MAILBOX = box if connected("mail") else None          # 读的时候用户断开了
    except (ValueError, KeyError, TypeError):
        pass


def _get_tasks() -> str:
    from . import ontrack
    try:
        ontrack.sync()
    except ontrack.OnTrackAuthError:
        return "out"
    except ontrack.OnTrackError:
        return "offline"
    if _early("ontrack"):
        with contextlib.suppress(Exception):             # 没换成也不要紧，现在这份还没过期
            ontrack.renew()
    return ""


def _get_classes() -> str:
    from . import attendance, attendance_auto, attendance_session
    attendance_auto.mark_auto_run()
    try:
        attendance.sync(7)
    except attendance.AttendanceAuthError:               # 先用记住的登录在后台续一次，不行再请用户登录
        if not attendance_session.maintain(force=True).get("authenticated"):
            return "out"
        attendance.sync(7)
    if _early("attendance"):
        with contextlib.suppress(Exception):
            attendance_session.renew(fresh=True)
    return ""


def codes() -> int:
    """在 Moodle、Ed 和邮件里找签到码。没认出码的，记下可能写在哪（code 是空的）。"""
    from . import attendance
    got = attendance.find_codes(7, gmail_allowed=connected("mail"))
    _write(CODES, {r["id"]: [{k: c.get(k, "") for k in ("code", "source", "kind", "title")} for c in r["candidates"]] + [{"code": "", **x} for x in r["places"]]
                   for r in got["records"]} | {"missed": got["coverage"]["missed"]})
    return 0


def check_in(ticket: str, digest: str) -> int:
    """用户核对过、点了确认的那一次签到。结果记在确认单上，网页照着它说。"""
    from . import attendance, service_actions, student_services
    try:
        got = service_actions.execute(OWNER, ticket, digest, True, lambda kind, payload: student_services.perform(kind, payload, {"attendance.submit"}))
    except service_actions.Rejected as e:
        if isinstance(e.__cause__, attendance.AttendanceAuthError):
            note("attendance", "out")
            return SIGNED_OUT
        return NOT_SENT
    except Exception:  # noqa: BLE001  已经点了提交但没能确认：确认单上记着 unknown
        return FAILED
    if (got.get("result") or {}).get("already_completed"):                     # 在别处签过了，这里的记录还是旧的
        refresh("attendance")
    return 0


# ---------------------------------------------------------------- 给网页和桌宠看的

def mail_url(account: str | None, thread: str = "") -> str:
    """Gmail 上的那封信。带上是哪个账号，浏览器里先登录的是私人邮箱也不会打开错。"""
    who = "?" + urllib.parse.urlencode({"authuser": account}) if account else ""
    return f"https://mail.google.com/mail/{who}#{'all/' + thread if thread else 'inbox'}"


def mailbox() -> dict:
    return MAILBOX if MAILBOX and connected("mail") else {"url": mail_url(None), "items": []}


def mail() -> dict:
    """最新的几封里没读的。"""
    new = [x for x in mailbox()["items"] if x["unread"]]
    return {"url": mailbox()["url"], "items": new}


def find_mail(query: str) -> list[dict]:
    """在最新的几封里找，每个词都要有。"""
    words = query.casefold().split()
    return [x for x in mailbox()["items"] if words and all(w in f'{x["title"]} {x["from"]} {x["text"]}'.casefold() for w in words)]


def tasks() -> list[dict]:
    """每门课的 OnTrack 任务。wants：要用户做点什么，值是原因；late 是过期没交，status 是导师的意见，reply 是有新留言。"""
    from . import ontrack
    from .ontrack_parser import ACTION_REQUIRED_STATUSES, STATUS_META, _parse_civil_date
    cache = ontrack.load_cache() or {}
    base, today, out = cache.get("base_url") or ontrack.DEFAULT_BASE_URL, datetime.now(page_timezone()).date(), []
    for p in cache.get("projects") or []:
        rows, aim = [], p.get("target_grade")
        for t in p.get("tasks") or []:
            status, day = t.get("status") or "", _parse_civil_date(t.get("deadline") or t.get("due_date"))
            meta = STATUS_META.get(status) or {}
            extra = aim is not None and t.get("target_grade") is not None and t["target_grade"] > aim          # 比目标等级高的任务，可以不做
            open_ = not (meta.get("final") or meta.get("submitted") or extra)
            unread = int(t.get("unread_comments") or 0)
            wants = "status" if status in ACTION_REQUIRED_STATUSES else "late" if open_ and day and day < today else "reply" if unread else ""
            rows.append({"id": f"{p.get('project_id')}:{t.get('abbreviation')}", "title": f"{t.get('abbreviation') or ''} {t.get('name') or ''}".strip(),
                         "status": status, "done": status == "complete", "final": bool(meta.get("final")), "open": open_, "extra": extra, "wants": wants, "unread": unread,
                         "due_ts": datetime(day.year, day.month, day.day, 23, 59, tzinfo=page_timezone()).timestamp() if day else None,
                         "url": f"{base}/projects/{p.get('project_id')}/dashboard/{urllib.parse.quote(t.get('abbreviation') or '')}"})
        out.append({"course": theme.unit_key(p.get("unit_code")), "name": p.get("unit_name") or "", "url": f"{base}/projects/{p.get('project_id')}/dashboard", "tasks": rows})
    return sorted(out, key=lambda u: u["course"])


def classes() -> list[dict]:
    """最近 7 天和这周剩下的课。state：done 签过了，todo 上过了还没签，closed 是网站上已经没有签到入口，later 还没上。"""
    from . import attendance, attendance_auto
    now, found, out = datetime.now(attendance.TZ), _read(CODES), []
    for r in attendance.overview(7)["records"]:
        start = attendance_auto._start(r, attendance.TZ)
        if start is None:
            continue
        try:
            seen = datetime.fromisoformat(r["observed_at"]) >= start
        except (KeyError, ValueError):
            seen = False
        state = "done" if r["completed"] else "later" if start > now else "todo" if (r.get("entryUrl") or "").startswith(attendance.ORIGIN + "/student/") else "closed"
        out.append({"id": r["id"], "course": r["course"], "session": r["session"], "start": start.timestamp(), "state": state,
                    "fresh": seen,                       # 上课以后又查过一次，“还没签”才作数
                    "codes": [x for x in found.get(r["id"]) or [] if x["code"]], "places": [x for x in found.get(r["id"]) or [] if not x["code"]]})
    return sorted(out, key=lambda c: c["start"])


def missed() -> list[str]:
    """上次找签到码时没看成的地方：没网，或者登录过期。"""
    return _read(CODES).get("missed") or []


def portal() -> str:
    from . import attendance
    return attendance.ORIGIN + "/student/Default.aspx"


def _asks(name: str) -> bool:
    """登录过期了，要不要在待办里请用户重新登录。

    考勤网站上这几天一节课都没有（放假）的话先不说：为它登录没有用，下次登录 Moodle 时它自己就回来了。
    一周没读到过了还是要说，不然开学了也不知道。
    """
    if not connected(name) or problem(name) != "out":
        return False
    if name == "attendance":
        from . import attendance
        with contextlib.suppress(Exception):                 # 存的东西坏了：照常说
            return bool(classes()) or time.time() - stamp(attendance._load().get("last_success")) > 7 * 86400
    return True


def add(data: dict) -> dict:
    """把接上的这几样并进待办那份数据：OnTrack 快到期的算进 due，别的放在 services 里。"""
    extra: dict[str, Any] = {"out": [n for n in SERVICES if _asks(n)]}
    now = time.time()
    data["due"] = [d for d in data.get("due") or [] if not str(d.get("id")).startswith("ontrack:")]        # 再并一次时不会重复
    for name in SERVICES:
        if not connected(name):
            continue
        try:
            if name == "mail":
                extra["mail"] = mail()
            elif name == "attendance":
                extra["attendance"] = [c for c in classes() if c["state"] == "todo" and c["fresh"]]
            else:
                every = [{**t, "course": u["course"]} for u in tasks() for t in u["tasks"]]
                extra["ontrack"] = [t for t in every if t["wants"]]
                week = now + timedelta(days=data.get("days") or 7).total_seconds()
                data["due"] = [*data["due"], *({"id": f"ontrack:{t['id']}", "course": t["course"], "activity": t["title"], "kind": "due", "due_ts": t["due_ts"],
                                                            "url": t["url"], "where": "OnTrack"} for t in every if t["open"] and t["due_ts"] and now < t["due_ts"] <= week)]
        except Exception:  # noqa: BLE001  存的东西坏了或者正被占用，待办照样要能看
            continue
    data["services"] = extra
    return data
