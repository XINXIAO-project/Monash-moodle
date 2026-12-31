"""窗口里另外接的三样：没接就看不到，接上了只读，签到一定先核对再确认。全部用编造的数据，不联网。"""
import base64
import contextlib
import html
import json
import re
import shutil
import sys
import time
import urllib.error
import urllib.parse
from datetime import datetime, timedelta

import pytest
from test_desk import home, window  # noqa: F401  同一个编造的窗口
from test_pet import FakeTask

from woban import (attendance, attendance_auto, attendance_http, attendance_session, browser_login, desk, desk_pages, desk_service_pages, desk_services as DS, gmail,
                   google_export, jobs, ontrack, paths, pet_alerts, service_actions, service_setup)

SITE = "https://ontrack.infotech.monash.edu"


@pytest.fixture(autouse=True)
def clean(monkeypatch, tmp_path):
    monkeypatch.setattr(service_setup, "missing", lambda s: [])
    monkeypatch.delenv("MONASH_ATTENDANCE_ORIGIN", raising=False)
    monkeypatch.setattr(DS, "DATA_DIR", tmp_path / "state")
    monkeypatch.setattr(DS, "STEP", tmp_path / "state" / "connect.json")
    monkeypatch.setattr(DS, "CODES", tmp_path / "state" / "codes.json")
    monkeypatch.setattr(DS, "MAILBOX", None)
    for name in ("STATE_FILE", "CACHE_FILE"):
        monkeypatch.setattr(attendance, name, DS.SECRETS_DIR / "attendance-state.json" if name == "STATE_FILE" else tmp_path / "attendance" / "cache.json")
    monkeypatch.setattr(ontrack, "CACHE_FILE", tmp_path / "ontrack.json")
    yield
    for path in (paths.SETTINGS_FILE, DS.SECRETS_DIR / "attendance-state.json", gmail.TOKEN_FILE):
        path.unlink(missing_ok=True)
    shutil.rmtree(gmail.DB_FILE.parent, ignore_errors=True)


def day(n):
    return (datetime.now(attendance.TZ) + timedelta(days=n)).strftime("%Y-%m-%d")


def klass(i, n, at="9:00 AM", done=False, link=True, seen=None):
    return {"id": f"r{i}", "date": day(n), "course": "FIT2102", "session": f"Workshop 0{i}", "time": at, "completed": done,
            "entryUrl": attendance.ORIGIN + "/student/Entry.aspx?id=1" if link and not done else "",
            "observed_at": seen or datetime.now(attendance.TZ).isoformat(), "attendanceDate": {"iso": day(n), "key": "k"}}


def task(name, status, n, unread=0, grade=0):
    return {"abbreviation": name, "name": "Made up", "status": status, "deadline": day(n), "due_date": day(n), "unread_comments": unread, "target_grade": grade}


def letter(i, subject, labels=("INBOX", "UNREAD"), body="Made up body about zebras", files=()):
    text = {"mimeType": "text/plain", "partId": "1", "body": {"data": base64.urlsafe_b64encode(body.encode()).decode()}}
    parts = [text, *({"mimeType": kind, "filename": name, "partId": str(n), "body": {"attachmentId": name, "size": 9}} for n, (name, kind) in enumerate(files, 2))]
    return {"id": f"m{i}", "threadId": f"t{i}", "internalDate": str(int((time.time() - i * 3600) * 1000)), "labelIds": list(labels),
            "payload": {"mimeType": "multipart/mixed", "parts": parts, "body": {},
                        "headers": [{"name": "From", "value": "Library <library@example.edu>"}, {"name": "Subject", "value": subject}]}}


class Mailbox:
    """假的 Gmail，和真的一样只列收件箱里不是推广的，新的在前。"""
    def __init__(self, *letters):
        self.all = {m["id"]: m for m in letters}

    def get(self, path, **params):
        if path == "profile":
            return {"emailAddress": "me+1@example.edu"}
        if path == "messages":
            assert params["q"] == gmail.LATEST_QUERY
            shown = [i for i, m in self.all.items() if "INBOX" in m["labelIds"] and "CATEGORY_PROMOTIONS" not in m["labelIds"]]
            return {"messages": [{"id": i} for i in shown[:params["maxResults"]]]}
        return self.all[path.removeprefix("messages/")]


LETTERS = letter(1, "<script>alert</script> Loan due"), letter(2, "Read already", ["INBOX"]), letter(3, "Shop now", ["INBOX", "UNREAD", "CATEGORY_PROMOTIONS"])


def inbox(*letters):
    """像桌宠那样读一次：子进程写成 JSON，桌宠收进内存。"""
    DS.keep_mail(json.dumps(DS.look_at_mail(Mailbox(*letters))).encode())


@pytest.fixture
def joined():
    """三样都接上了。"""
    paths.save_settings({"timezone": DS.MALAYSIA, "gmail_enabled": True, "ontrack_enabled": True, "attendance_enabled": True})
    DS.SECRETS_DIR.mkdir(parents=True, exist_ok=True)
    gmail.TOKEN_FILE.write_text("{}")
    attendance.STATE_FILE.write_text("{}")
    attendance.CACHE_FILE.parent.mkdir(parents=True)
    attendance.CACHE_FILE.write_text(json.dumps({"last_success": None, "scanned_dates": [], "records": [
        klass(1, -1), klass(2, -2, done=True), klass(3, -3, link=False), klass(4, 1), klass(5, -1, "8:00 AM", seen="2026-01-01T00:00:00+08:00")]}))
    ontrack.CACHE_FILE.write_text(json.dumps({"base_url": SITE, "projects": [{"project_id": 7, "unit_code": "FIT2102", "unit_name": "<b>Unit</b>", "target_grade": 1, "tasks": [
        task("P1", "complete", -9), task("P2", "fix_and_resubmit", 3, 2), task("P3", "working_on_it", 4), task("P4", "ready_for_feedback", 2),
        task("P5", "not_started", -1), task("D1", "not_started", 5, 0, 2), task("P6", "complete", -9, 1)]}]}))
    inbox(*LETTERS)


# ---------------------------------------------------------------- 没接上的时候

def test_nothing_extra_shows_until_it_is_connected(window):  # noqa: F811
    d, b = window
    d.data = DS.add(dict(d.data))
    assert d.data["services"] == {"out": []} and d.more() == () and not d.auto_refresh()
    text = b.get("/todo")[2]
    assert "/ontrack" not in text and "/attendance" not in text and "mail.google.com" not in text
    for path in ("/ontrack", "/attendance", "/mail"):
        assert b.get(path)[0] == 303
    paths.save_settings({"timezone": DS.MALAYSIA})
    assert all(f"/connect?to={n}" in b.get("/settings")[2] for n in DS.SERVICES)
    paths.save_settings({"timezone": "Australia/Melbourne"})                                  # 考勤网站只有马来西亚校区用
    settings = b.get("/settings")[2]
    assert "/connect?to=mail" in settings and "/connect?to=ontrack" in settings and "/connect?to=attendance" not in settings
    assert b.post("/do/join", csrf=d.csrf, to="attendance")[0] == 404


def test_materials_only_profiles_never_see_personal_services(joined):
    assert all(DS.connected(n) for n in DS.SERVICES)
    paths.save_settings({"materials_only": True})
    assert not any(DS.connected(n) for n in DS.SERVICES)
    assert DS.add({"due": []}) == {"due": [], "services": {"out": []}} and DS.find_mail("zebras") == []


def test_both_languages_have_the_same_words():
    words = desk_service_pages.WORDS
    assert set(words["zh"]) == set(words["en"]) and not set(words["zh"]) & set(desk_pages.WORDS["zh"])
    for key in words["zh"]:
        assert set(re.findall(r"{\w+}", words["zh"][key])) == set(re.findall(r"{\w+}", words["en"][key])), key
    assert set(desk_service_pages.STATUS["zh"]) == set(desk_service_pages.STATUS["en"])
    assert all(key in desk_service_pages.Pages.words["zh"] for key in desk_service_pages.Pages.said_words)


# ---------------------------------------------------------------- 看

def test_every_page_opens_in_every_state(window, joined):  # noqa: F811
    d, b = window
    d.data = DS.add(dict(d.data))
    for lang in ("en", "zh"):
        d.state["lang"] = lang
        for wrong in ("", "out", "offline"):
            for name in DS.SERVICES:
                DS.note(name, wrong)
            for path in ("/todo", "/ontrack", "/attendance", "/settings", "/search?q=zebras", *(f"/connect?to={n}" for n in DS.SERVICES)):
                status, _, text = b.get(path)
                assert status == 200 and "<script>alert" not in text and "<b>Unit</b>" not in text, path
    assert b.get("/connect?to=nothing")[0] == 404 and b.get("/attend?id=nothing")[0] == 404


def test_ontrack_tasks_say_what_to_do_and_open_the_real_site(window, joined):  # noqa: F811
    d, b = window
    by = {t["title"].split()[0]: t for t in DS.tasks()[0]["tasks"]}
    assert {k: t["wants"] for k, t in by.items() if t["wants"]} == {"P2": "status", "P5": "late", "P6": "reply"}
    assert [k for k, t in by.items() if t["open"]] == ["P2", "P3", "P5"]                      # 交了的、比目标等级高的，不催
    assert by["D1"]["extra"] and by["P2"]["url"] == f"{SITE}/projects/7/dashboard/P2"
    data = DS.add({"due": [{"id": 1, "due_ts": 1}]})
    assert [x["id"] for x in data["due"]] == [1, "ontrack:7:P2", "ontrack:7:P3"]
    assert [x["id"] for x in DS.add(data)["due"]] == [1, "ontrack:7:P2", "ontrack:7:P3"]      # 再并一次也不会重复
    text = b.get("/ontrack")[2]
    assert f'href="{SITE}/projects/7/dashboard/P2"' in text and "2 of 6 complete" in text
    assert not re.findall(r'action="/do/(?!refresh|open)[^"]*ontrack', text)


def test_unread_mail_opens_in_gmail_with_the_right_account(window, joined):  # noqa: F811
    d, b = window
    got = DS.mail()
    assert len(got["items"]) == 1 and got["items"][0]["from"] == "Library"
    assert got["items"][0]["url"] == "https://mail.google.com/mail/?authuser=me%2B1%40example.edu#all/t1"
    assert len(DS.find_mail("zebras")) == 2 and "University mail" in b.get("/search?q=zebras")[2]
    d.data = DS.add(dict(d.data))
    assert dict(d.more())["mail"] == "/mail" and '<a href="/mail">See what they say</a>' in b.get("/todo")[2]


def _quiet(d, monkeypatch, apps=()):
    d.fetching = {n: FakeTask() for n in DS.SERVICES}
    for t in d.fetching.values():
        t.start = lambda name, t=t: not t.on and (t.__dict__.update(on=True) or True)
    d.fetching["mail"].started = time.time()
    monkeypatch.setattr(desk, "ai_apps", lambda: [{"key": k, "name": k.title(), "on": on} for k, on in apps])
    DS.note("mail")


def test_the_mail_page_says_what_each_one_wants(window, joined, monkeypatch):  # noqa: F811
    d, b = window
    _quiet(d, monkeypatch)
    soon, later = datetime.now() + timedelta(days=2), datetime.now() + timedelta(days=30)
    inbox(*LETTERS, letter(4, "Enrolment <b>check", body=f"Your unit list is ready.\nPlease confirm it by {soon:%d/%m/%Y}.<script>alert(1)</script>",
                           files=[("Form.pdf", "application/pdf"), ("logo.png", "image/png")]),
          letter(5, "Meeting", ["INBOX"], f"Can we meet on {later:%d/%m/%Y} at 3pm?"), letter(6, "Scan", ["INBOX"], ""), letter(7, "Not in the inbox", ["SENT"]))
    status, headers, text = b.get("/mail")
    assert status == 200 and not headers.get("Refresh") and "<script>alert" not in text
    folds = {m[1]: m[0] for m in re.finditer(r'<details class="fold" id="mail-(\w+)".*?</details>', text, re.S)}
    assert list(folds) == ["m1", "m2", "m4", "m5", "m6"]                                       # 新的在前，推广和发出去的不算
    assert "Needs something from you: 2." in text and " open>" in folds["m4"] and " open>" in folds["m5"] and " open>" not in folds["m1"]
    assert "Enrolment &lt;b&gt;check" in folds["m4"] and re.search(r'verdict late">To do · by \w+ \d+ \w+<', folds["m4"])
    assert "Form.pdf" in folds["m4"] and "logo.png" not in folds["m4"] and "authuser=me%2B1%40example.edu#all/t4" in folds["m4"]
    assert "Asks you · " in folds["m5"] and "15:00" in folds["m5"] and "no text to read" in folds["m6"] and "For information" in folds["m2"]
    assert not re.findall(r'action="/do/(?!refresh|open|out)', text) and 'href="/settings">Connect an AI app' in text      # 只读；没接 AI 软件就先去接
    d.state["lang"] = "zh"
    assert "最新 5 封" in b.get("/mail")[2]


def test_a_failed_mail_connection_names_the_limit_of_google(window):  # noqa: F811
    p = window[0].pages()
    s = {"step": "", "failed": "c_failed", "on": False, "problem": "", "at": "", "manage": False}
    assert "100" in p.connect("mail", s) and "100 people" not in p.connect("ontrack", s) and p.t("c_failed") in p.connect("ontrack", s)


def test_waiting_is_said_once(window, joined):  # noqa: F811
    """第一次读的时候页面还是空的：“正在查”写一遍就够了，也不能说“没有邮件”。"""
    p = window[0].pages()
    s = {"busy": True, "problem": "", "at": "", "apps": []}
    for page, empty in ((p.mail({"items": [], "url": "https://mail.google.com/"}, s), p.t("l_empty")), (p.ontrack([], s), p.t("o_empty"))):
        assert page.count(p.t("looking")) == 1 and empty not in page
    assert p.t("l_empty") in p.mail({"items": [], "url": "https://mail.google.com/"}, s | {"busy": False})


def test_opening_the_mail_page_looks_for_new_mail(window, joined, monkeypatch):  # noqa: F811
    d, b = window
    _quiet(d, monkeypatch)
    b.get("/mail")
    assert not d.fetching["mail"].on                                                          # 刚取过
    d.fetching["mail"].started -= desk.MAIL_FRESH + 1
    text = b.get("/mail")
    assert text[1]["Refresh"] and "Loan due" in text[2] and d.fetching["mail"].on              # 先看上次的，不用干等
    DS.MAILBOX = None
    assert "Checking" in b.get("/mail")[2]
    d.fetching["mail"].on, d.fetching["mail"].started = False, time.time()
    inbox()
    assert "Your inbox is empty" in b.get("/mail")[2]
    assert said(b.post("/do/refresh", csrf=d.csrf, to="mail")) == (303, "/mail") and d.fetching["mail"].on


def test_asking_the_ai_app_never_puts_mail_in_the_link(window, joined, monkeypatch):  # noqa: F811
    d, b = window
    opened = []
    monkeypatch.setattr(desk, "open_app", opened.append)
    _quiet(d, monkeypatch, [("claude", True), ("codex", True)])
    assert "/do/ai-open" in b.get("/mail")[2]
    assert b.post("/do/ai-open", csrf=d.csrf)[0] == 204
    link = urllib.parse.unquote(opened[0])
    assert opened[0].startswith("claude://claude.ai/new?q=Use%20Anban") and "newest 5 messages" in link and "Loan due" not in link and "example.edu" not in link

    def gone(link):
        raise OSError(link)
    monkeypatch.setattr(desk, "open_app", gone)
    assert said(b.post("/do/ai-open", csrf=d.csrf)) == (303, "/mail?said=l_no_ai")
    _quiet(d, monkeypatch, [("claude", False), ("codex", True)])                              # 别的软件：把话给用户自己发
    text = html.unescape(b.get("/mail")[2])
    assert "/do/ai-open" not in text and "Send this to Codex:" in text and "newest 5 messages" in text
    DS.leave("mail")
    assert b.post("/do/ai-open", csrf=d.csrf)[0] == 404


def test_classes_are_sorted_into_what_can_still_be_done(joined):
    got = {c["id"]: (c["state"], c["fresh"]) for c in DS.classes()}
    assert got == {"r1": ("todo", True), "r2": ("done", True), "r3": ("closed", True), "r4": ("later", False), "r5": ("todo", False)}
    assert [c["id"] for c in DS.add({})["services"]["attendance"]] == ["r1"]                  # 上课以后没再查过的，不说它没签


def test_broken_files_do_not_take_the_to_do_list_down(joined):
    ontrack.CACHE_FILE.write_text(json.dumps({"projects": [{"tasks": [{"deadline": 5}]}]}))
    attendance.CACHE_FILE.write_text("[]")
    data = DS.add({"due": [{"id": 1}]})
    assert data["due"] == [{"id": 1}] and "ontrack" not in data["services"] and len(data["services"]["mail"]["items"]) == 1


def test_what_the_pet_says():
    now = datetime(2026, 9, 14, 15).timestamp()
    task_ = {"id": "7:P2", "course": "FIT2102", "title": "P2 Made up", "url": SITE, "status": "fix_and_resubmit", "unread": 2}
    more = {"out": [], "ontrack": [task_, {**task_, "id": "7:P6", "status": "complete", "unread": 1}, {**task_, "id": "7:P5", "status": "not_started", "unread": 0}],
            "attendance": [{"id": "r1", "course": "FIT2102", "session": "Workshop 01", "start": now - 3600}, {"id": "r0", "course": "FIT2102", "session": "Old", "start": now - 90000}]}
    got = pet_alerts.alerts({"due": [], "services": more}, now, "en")
    assert [(a["key"], a["note"], a["action"]) for a in got] == [
        ("attend:r1", "Not checked in", "attendance"), ("ontrack:7:P2:fix_and_resubmit", "Resubmit on OnTrack", None), ("tutor:7:P6:1", "New messages from your tutor: 1", None)]


# ---------------------------------------------------------------- 签到：先核对，确认了才做，只做一次

@pytest.fixture
def portal(window, joined):  # noqa: F811
    d, b = window
    d.attending = FakeTask()
    d.attending.start = lambda *args: d.attending.__dict__.update(on=True, args=args) or True
    return d, b


def said(answer):
    return answer[0], answer[1]["Location"]


def test_check_in_needs_a_code_and_the_students_word(portal):
    d, b = portal
    assert said(b.post("/do/attend", csrf=d.csrf, record="r1", code="k7q2m")) == (303, "/attendance?said=att_went")
    assert said(b.post("/do/attend", csrf=d.csrf, record="r1", code="nope", went="1")) == (303, "/attendance?said=att_code")
    for record in ("r2", "r3", "r4", "nothing"):                                              # 签过了、没入口、还没上的
        assert said(b.post("/do/attend", csrf=d.csrf, record=record, code="k7q2m", went="1")) == (303, "/attendance?said=att_changed")
    assert not d.attending.on


def test_check_in_shows_everything_then_runs_once(portal, monkeypatch):
    d, b = portal
    _, where = said(b.post("/do/attend", csrf=d.csrf, record="r1", code=" k7q2m ", went="1"))
    text = b.get(where)[2]
    assert "K7Q2M" in text and "Workshop 01" in text and "I went to this class" in text and not d.attending.on       # 只是给用户看，还没做
    form = dict(re.findall(r'name="(id|digest)" value="([^"]+)"', text))
    assert b.post("/do/attend-go", {"Origin": "https://example.edu"}, csrf=d.csrf, **form)[0] == 403 and not d.attending.on
    assert said(b.post("/do/attend-go", csrf=d.csrf, **form)) == (303, where)
    assert d.attending.args == (form["id"], form["digest"]) and "Confirm" not in b.get(where)[2] and b.get(where)[1]["Refresh"]

    calls = []
    monkeypatch.setattr(attendance, "submit", lambda payload: calls.append(payload) or {"verified": True})
    assert DS.check_in(form["id"], "0" * 64) == DS.FAILED and calls == []                      # 内容对不上就不做
    assert DS.check_in(*d.attending.args) == 0 and DS.check_in(*d.attending.args) == 0
    assert len(calls) == 1 and calls[0]["code"] == "K7Q2M" and calls[0]["actually_attended"] is True
    d.attending.on, d.attending.args = False, None
    assert "Checked in" in b.get(where)[2]
    b.post("/do/attend-go", csrf=d.csrf, **form)
    assert d.attending.args is None


@pytest.mark.parametrize("error, code, words", [
    (service_actions.Rejected("no"), DS.NOT_SENT, "nothing changed"), (RuntimeError("?"), DS.FAILED, "Could not confirm")])
def test_check_in_that_fails_says_whether_it_was_sent(portal, monkeypatch, error, code, words):
    d, b = portal
    _, where = said(b.post("/do/attend", csrf=d.csrf, record="r1", code="k7q2m", went="1"))
    ticket = service_actions.look(DS.OWNER, where.split("=")[1])

    def submit(payload):
        raise error
    monkeypatch.setattr(attendance, "submit", submit)
    assert DS.check_in(where.split("=")[1], ticket["digest"]) == code
    assert words in b.get(where)[2]


def test_an_old_review_is_not_carried_out(portal, monkeypatch):
    d, b = portal
    _, where = said(b.post("/do/attend", csrf=d.csrf, record="r1", code="k7q2m", went="1"))
    digest = service_actions.look(DS.OWNER, where.split("=")[1])["digest"]
    later = time.time() + 3600
    monkeypatch.setattr(service_actions.time, "time", lambda: later)
    assert "only kept for 10 minutes" in b.get(where)[2]
    b.post("/do/attend-go", csrf=d.csrf, id=where.split("=")[1], digest=digest)
    assert not d.attending.on
    assert service_actions.look("someone else", where.split("=")[1]) is None


def test_the_window_can_only_check_in(joined):
    """窗口开的单子只带签到这一个权限，发信、交任务这些它做不了。"""
    for kind in ("gmail.send", "ontrack.submit"):
        ticket = service_actions.prepare(DS.OWNER, kind, {})
        assert DS.check_in(ticket["action_id"], ticket["review_digest"]) != 0


@pytest.mark.parametrize("presses", [False, True])
def test_submit_tells_a_stop_before_the_button_from_one_after(joined, monkeypatch, presses):
    row = json.loads(attendance.CACHE_FILE.read_text())["records"][0]

    class Found:
        def count(self):
            return 1

        def fill(self, code):
            if not presses:
                raise attendance.AttendanceAuthError("signed out")

        def click(self):
            pass

    class Page:
        def __getattr__(self, name):
            return lambda *a, **k: Found() if name in ("locator", "get_by_role") else {"sessions": [row]}

    class Context:
        def new_page(self):
            return Page()

        def storage_state(self, **k):
            return {}
    monkeypatch.setattr(attendance, "browser", lambda: contextlib.nullcontext(Context()))
    monkeypatch.setattr(attendance, "_open_day", lambda *a: True)
    monkeypatch.setattr(attendance, "_check_page", lambda *a: None)
    monkeypatch.setattr(attendance, "_save_state", lambda *a: None)
    with pytest.raises(RuntimeError if presses else service_actions.Rejected) as e:
        attendance.submit({"record": row, "code": "K7Q2M", "actually_attended": True})
    assert presses or isinstance(e.value.__cause__, attendance.AttendanceAuthError)


# ---------------------------------------------------------------- 连接、取数据、断开

def test_connecting_only_asks_for_what_the_window_needs(monkeypatch):
    asked, steps = [], []
    monkeypatch.setattr(service_setup, "prepare", lambda service, say: say("install", service))
    monkeypatch.setattr(DS, "say_step", lambda name, word: steps.append(word))
    monkeypatch.setattr(gmail, "login", lambda client, manage: asked.append(manage))
    monkeypatch.setattr(DS, "_get_mail", lambda: "")
    monkeypatch.setattr(attendance, "login", lambda: None)
    monkeypatch.setattr(browser_login, "find_browser", lambda: "browser")
    monkeypatch.setattr(DS, "_get_classes", lambda: "")
    assert DS.connect("mail") == 0 and asked == [False] and steps == ["install", "sign"]        # 邮件由桌宠自己去读
    assert DS.connect("attendance") == 0 and DS.last("mail") == 0 and DS.last("attendance") > 0
    settings = paths.load_settings()
    assert settings["gmail_enabled"] and settings["attendance_enabled"]
    assert not settings["gmail_manage_enabled"] and not settings["attendance_submit_enabled"]          # AI 那边不会因此能改东西


def test_ontrack_uses_the_remembered_sign_in_first(monkeypatch, tmp_path):
    windows = []

    def login(base, interactive, timeout, log):
        windows.append(interactive)
        if not interactive:
            raise ontrack.OnTrackAuthError("no")
    monkeypatch.setattr(ontrack, "login_browser", login)
    monkeypatch.setattr(browser_login, "find_browser", lambda: "browser")
    monkeypatch.setattr(browser_login, "BROWSER_PROFILE", tmp_path / "profile" / "x")
    monkeypatch.setattr(paths, "BROWSER_PROFILE", tmp_path / "profile" / "x")
    monkeypatch.setattr(DS, "_get_tasks", lambda: "")
    (tmp_path / "profile").mkdir()
    assert DS.connect("ontrack") == 0 and windows == [True]                                   # 从没登录过，不用先试
    (tmp_path / "profile" / "x" / "Default").mkdir(parents=True)
    assert DS.connect("ontrack") == 0 and windows == [True, False, True]
    assert paths.load_settings()["ontrack_enabled"] and not paths.load_settings()["ontrack_write_enabled"]


@pytest.mark.parametrize("name", ["ontrack", "attendance"])
def test_one_sign_in_at_a_time(monkeypatch, name):
    """学校的几样都在同一个登录窗口里登录：窗口开着的时候不算没登录成功，请用户先去那边登完。"""
    monkeypatch.setattr(browser_login, "find_browser", lambda: "browser")
    monkeypatch.setattr(service_setup, "prepare", lambda *a: None)
    monkeypatch.setattr(attendance_http, "reach", lambda: None)
    monkeypatch.setattr(ontrack, "discover_login_url", lambda base: base)
    with browser_login._one_at_a_time(True, print):
        assert DS.connect(name) == DS.BUSY
    monkeypatch.setattr(browser_login, "find_browser", lambda: None)
    assert DS.connect(name) == DS.NO_BROWSER


def test_a_sign_in_elsewhere_brings_the_expired_ones_back(monkeypatch, tmp_path):
    monkeypatch.setattr(jobs, "STATUS_FILE", tmp_path / "status.json")
    monkeypatch.setattr(DS, "connected", lambda name: True)
    monkeypatch.setattr(attendance_auto, "due", lambda *a: False)
    for name in DS.SERVICES:
        DS.note(name, "out")
        assert not DS.due(name)
    jobs.update_status({"okta_at": time.time() + 1})
    assert [name for name in DS.SERVICES if DS.due(name)] == [name for name in DS.SERVICES if name != "mail"]        # 邮箱是 Google 的登录
    for name in DS.SERVICES:
        DS.note(name, "")
        assert not DS.due(name)                                                               # 本来就登录着的不用提前再取


@pytest.mark.parametrize("works", [True, False])
@pytest.mark.parametrize("okta, days, hours, want", [
    (None, 1, 9, []), (0.5, 1, 9, ["ontrack"]), (0.5, 6.5, 9, []), (5.5, 6.5, 5.5, ["attendance"]), (5.5, 1, 5.5, ["ontrack", "attendance"]),
    (5.5, 6.5, 0.4, []), (6.5, 1, 6.5, [])])
def test_sign_ins_are_renewed_while_okta_can_still_help(monkeypatch, tmp_path, works, okta, days, hours, want):
    """用户 okta 小时以前登录过，OnTrack 的登录还剩 days 天，考勤是 hours 小时以前登录的。等到过期再换，多半就要用户本人来了。"""
    now, renewed = time.time(), []
    monkeypatch.setattr(jobs, "STATUS_FILE", tmp_path / "status.json")
    monkeypatch.setattr(attendance_auto, "SESSION_FILE", tmp_path / "lifetime.json")
    monkeypatch.setattr(attendance_auto, "due", lambda *a: False)
    monkeypatch.setattr(DS, "connected", lambda name: True)
    jobs.update_status({"okta_at": now - okta * 3600} if okta else {})
    attendance_auto._save({"login_at": now - hours * 3600})
    monkeypatch.setattr(ontrack, "load_stored_session", lambda *a: {"refresh_cookies": [{"name": "refresh_token", "value": "made up", "expires": now + days * 86400}]})

    def renew(name, error):
        def go(**k):
            renewed.append(name)
            if not works:
                raise error
        return go
    monkeypatch.setattr(ontrack, "sync", lambda: None)
    monkeypatch.setattr(ontrack, "renew", renew("ontrack", ontrack.OnTrackAuthError("Okta wants a person")))
    monkeypatch.setattr(attendance, "sync", lambda days: None)
    monkeypatch.setattr(attendance_session, "renew", renew("attendance", browser_login.LoginBusy("someone is signing in")))
    assert DS.due("attendance") is ("attendance" in want)
    for name in ("ontrack", "attendance"):
        DS.refresh(name)
        assert DS.problem(name) == "" and not DS.due(name)                                    # 没换成也不算过期，原来那份还能用；也不会马上又来一遍
    assert renewed == want
    paths.save_settings({"auto_relogin": False})                                              # 用户不要自动登录
    for name in ("ontrack", "attendance"):
        DS.refresh(name)
    assert renewed == want


def test_connecting_says_what_went_wrong(window, monkeypatch):  # noqa: F811
    d, b = window
    monkeypatch.setattr(browser_login, "find_browser", lambda: None)
    assert DS.connect("ontrack") == DS.NO_BROWSER and DS.connect("nothing") == DS.FAILED

    def fail(error):
        def go(*a, **k):
            raise error
        return go
    monkeypatch.setattr(service_setup, "prepare", fail(RuntimeError("disk full")))
    assert DS.connect("mail") == DS.NOT_INSTALLED
    monkeypatch.setattr(service_setup, "prepare", lambda *a: None)
    offline = RuntimeError("x")
    offline.__cause__ = urllib.error.URLError("no network")
    for error, code in ((offline, DS.OFFLINE), (RuntimeError("closed"), DS.FAILED), (urllib.error.HTTPError("u", 500, "", {}, None), DS.FAILED),
                        (RuntimeError("Page.goto: net::ERR_INTERNET_DISCONNECTED"), DS.OFFLINE)):
        monkeypatch.setattr(gmail, "login", fail(error))
        assert DS.connect("mail") == code
    assert not paths.load_settings()["gmail_enabled"]
    assert "It only asks to read" in b.get("/connect?to=mail")[2]
    paths.save_settings({"gmail_manage_enabled": True})                                       # 以前在 AI 里开过，重新登录会照旧要，就照实说
    assert "It only asks to read" not in b.get("/connect?to=mail")[2] and "asks for that again" in b.get("/connect?to=mail")[2]
    d.joining = FakeTask()
    for code, words in ((DS.OFFLINE, "No connection"), (DS.NOT_INSTALLED, "could not be installed"), (DS.FAILED, "Not connected"), (DS.BUSY, "sign-in window is still open")):
        d.joining.code = code
        assert words in html.unescape(b.get("/connect?to=mail")[2])
        assert words not in html.unescape(b.get("/connect?to=ontrack")[2])                     # 那次连的不是这一样


def test_connecting_from_the_window(window, monkeypatch):  # noqa: F811
    d, b = window
    d.joining = FakeTask()
    d.joining.start = lambda name: d.joining.__dict__.update(on=True, name=name) or True
    assert said(b.post("/do/join", csrf=d.csrf, to="mail")) == (303, "/connect?to=mail") and d.joining.name == "mail"
    DS.say_step("mail", "sign")
    _, headers, text = b.get("/connect?to=mail")
    assert headers["Refresh"] and "/do/cancel-join" in text
    assert said(b.post("/do/join", csrf=d.csrf, to="ontrack")) == (303, "/connect?to=ontrack&said=join_busy")
    d.joining.on, d.joining.code = False, 0
    paths.save_settings({"gmail_enabled": True})
    gmail.TOKEN_FILE.write_text("{}")
    assert said(b.get("/connect?to=mail")) == (303, "/mail")                                  # 刚连好直接去看信，以后再来是管理
    assert b.get("/connect?to=mail")[0] == 200 and "/do/leave" in b.get("/connect?to=mail")[2]
    d.login = FakeTask()
    d.login.on = True
    assert "join_wait" in said(b.post("/do/join", csrf=d.csrf, to="ontrack"))[1]


def test_what_is_due_and_what_happened(joined, monkeypatch):
    monkeypatch.setattr(DS.time, "time", lambda: 1_000_000.0)
    assert DS.due("mail") and DS.due("ontrack")
    for name, work in (("mail", "_get_mail"), ("ontrack", "_get_tasks")):
        monkeypatch.setattr(DS, work, lambda: "")
        DS.refresh(name)
        assert DS.problem(name) == "" and not DS.due(name)
    monkeypatch.setattr(DS.time, "time", lambda: 1_000_000.0 + 26 * 60)
    assert DS.due("mail") and not DS.due("ontrack")

    def broken():
        raise ValueError("broken")
    monkeypatch.setattr(DS, "_get_tasks", broken)
    DS.refresh("ontrack")
    monkeypatch.setattr(DS.time, "time", lambda: 1_000_000.0 + 53 * 60)
    assert DS.problem("ontrack") == "failed" and DS.due("ontrack")                            # 没取到的不等三个小时


def test_an_expired_sign_in_is_told_apart_from_no_network(joined, monkeypatch):
    def fail(error):
        def go(*a, **k):
            raise error
        return go
    monkeypatch.setattr(ontrack, "sync", fail(ontrack.OnTrackAuthError("x")))
    DS.refresh("ontrack")
    offline = gmail.GmailAuthError("x")
    offline.__cause__ = type("TransportError", (Exception,), {})()
    monkeypatch.setattr(gmail, "Client", fail(offline))
    DS.refresh("mail")
    monkeypatch.setattr(attendance, "sync", fail(attendance.AttendanceAuthError("x")))
    monkeypatch.setattr(attendance_session, "maintain", lambda force: {"authenticated": False})
    DS.refresh("attendance")
    assert [DS.problem(n) for n in DS.SERVICES] == ["offline", "out", "out"]
    assert DS.add({})["services"]["out"] == ["ontrack", "attendance"]
    monkeypatch.setattr(ontrack, "sync", fail(ontrack.OnTrackError("x")))
    monkeypatch.setattr(gmail, "Client", fail(gmail.GmailAuthError("x")))
    DS.refresh("ontrack")
    DS.refresh("mail")
    assert [DS.problem(n) for n in DS.SERVICES] == ["out", "offline", "out"]


def test_a_holiday_is_no_reason_to_sign_in_again(joined):
    """放假没有课，考勤的登录过期了也不催。一周没读到了还是要说，不然开学了也不知道。"""
    def asked(days_ago, *records):
        at = (datetime.now(attendance.TZ) - timedelta(days=days_ago)).isoformat()
        attendance.CACHE_FILE.write_text(json.dumps({"last_success": at, "scanned_dates": [], "records": records}))
        return DS.add({})["services"]["out"] == ["attendance"]
    assert not asked(8)                                                                       # 还登录着
    DS.note("attendance", "out")
    assert [asked(3), asked(8)] == [False, True]
    assert [asked(3, klass(1, n)) for n in (-20, -2, 2)] == [False, True, True]
    attendance.CACHE_FILE.write_text("broken")
    assert DS.add({})["services"]["out"] == ["attendance"]
    assert DS.problem("attendance") == "out"                                                  # 设置和考勤那一页照实说


def test_mail_is_only_ever_in_memory(joined, monkeypatch, capsysbinary):
    before = {p for p in paths.HOME.rglob("*")}
    monkeypatch.setattr(gmail, "Client", lambda: Mailbox(*(letter(i, f"Subject {i}") for i in range(1, 9))))
    assert DS.refresh("mail") == 0 and DS.problem("mail") == ""
    DS.keep_mail(capsysbinary.readouterr().out)
    assert [x["title"] for x in DS.mailbox()["items"]] == [f"Subject {i}" for i in range(1, 6)] and len(DS.mail()["items"]) == 5
    assert {p for p in paths.HOME.rglob("*")} == before and not gmail.DB_FILE.exists()
    assert not any(b"Subject" in p.read_bytes() or b"zebras" in p.read_bytes() for p in DS.DATA_DIR.rglob("*") if p.is_file())
    DS.keep_mail(b"")                                                                         # 没读到：留着上次的
    assert len(DS.mailbox()["items"]) == 5
    monkeypatch.setattr(DS, "MAILBOX", None)                                                  # 重新打开桌宠，内存是空的
    assert not DS.due("mail")
    monkeypatch.setattr(DS, "last", lambda name: time.time() - 90)
    assert DS.due("mail")
    paths.save_settings({"gmail_enabled": False})
    DS.keep_mail(b'{"url": "", "items": []}')                                                 # 读的时候用户断开了
    assert DS.MAILBOX is None


def test_what_the_child_process_reads_comes_back_through_a_pipe(monkeypatch):
    real, got = desk.subprocess.Popen, []
    monkeypatch.setattr(desk.subprocess, "Popen", lambda command, **how: real([sys.executable, "-c", "print('x' * 300_000)"], **how))
    reader = desk.Reader("refresh", got.append)
    assert not reader.running() and reader.start("mail")
    for _ in range(400):
        if not reader.running():
            break
        time.sleep(0.05)
    assert not reader.running() and [len(x.strip()) for x in got] == [300_000]


def test_disconnecting_removes_what_was_kept_here(window, joined, monkeypatch):  # noqa: F811
    d, b = window
    revoked, cleared = [], []
    monkeypatch.setattr(google_export, "revoke_token", revoked.append)
    monkeypatch.setattr(ontrack, "clear_session", lambda: cleared.append(1))
    paths.save_settings({"gmail_manage_enabled": True, "attendance_submit_enabled": True})
    d.data = DS.add(dict(d.data))
    store = gmail.Store()                                                                     # 用命令行留过副本的，也一起删
    store.set_state("query", "newer_than:60d")
    store.close()
    (gmail.DB_FILE.parent / "attachments").mkdir()
    d.attending = FakeTask()
    d.attending.on = True
    assert "join_busy" in said(b.post("/do/leave", csrf=d.csrf, to="attendance"))[1] and DS.connected("attendance")        # 正在签到，先不断开
    d.attending.on = False
    for name in DS.SERVICES:
        assert said(b.post("/do/leave", csrf=d.csrf, to=name)) == (303, "/settings?said=c_left") and not DS.connected(name)
    settings = paths.load_settings()
    assert not any(settings[k] for keys in DS.SETTING.values() for k in keys)
    assert revoked == [gmail.TOKEN_FILE] and cleared and not gmail.TOKEN_FILE.exists() and not attendance.STATE_FILE.exists()
    assert not ontrack.CACHE_FILE.exists()
    assert DS.MAILBOX is None and not gmail.DB_FILE.exists() and not (gmail.DB_FILE.parent / "attachments").exists()
    assert d.data["services"] == {"out": []}


def test_reading_the_mail_page_clears_the_number_on_the_card(window, joined, monkeypatch):  # noqa: F811
    from woban import pet_alerts
    d, b = window
    d.fetching = {n: FakeTask() for n in DS.SERVICES}
    d.fetching["mail"].started = time.time()                                                   # 刚取过
    d.merge()
    left = lambda: len(pet_alerts.unseen(d.data, d.state.get("read") or {}, time.time())["mails"])  # noqa: E731
    assert left() == 1
    b.get("/todo")
    assert left() == 1                                                                         # 待办里只有标题，信在邮件那一页
    assert b.get("/mail")[0] == 200
    assert left() == 0 and "@" not in "".join(d.state["read"])                                 # 只记信的编号，不记邮箱和标题
    inbox(letter(0, "Just in"), *LETTERS[:2])
    d.merge()
    assert left() == 1 and "New mail" in b.get("/todo")[2] and "Just in" in b.get("/todo")[2] and "Loan due" in b.get("/todo")[2]        # 刚看过的先留着
    d.state["read"] = {k: at if k == pet_alerts.LETTER else at - 3600 for k, at in d.state["read"].items()}
    text = b.get("/todo")[2]
    assert "Just in" in text and "Loan due" not in text                                        # 看过的不再列，和卡片上的数字一样


def test_an_older_letter_that_moves_up_does_not_count(window, joined):  # noqa: F811
    from woban import pet_alerts
    d, _ = window
    left = lambda: [x["title"] for x in pet_alerts.unseen(d.data, d.state.get("read") or {}, time.time())["mails"]]  # noqa: E731
    first = [letter(n, f"Letter {n}") for n in range(1, 6)]
    inbox(*first)
    d.merge()
    assert len(left()) == 5                                                                    # 刚接上：没读的都算
    inbox(*first[1:], letter(400, "Months ago"))                                               # 在 Gmail 里删掉一封，下面补上来一封
    d.merge()
    assert left() == [f"Letter {n}" for n in range(2, 6)]
    inbox(letter(0, "Just in"), *first[1:])
    d.merge()
    assert left()[0] == "Just in" and len(left()) == 5


def test_the_card_looks_at_gmail_again_when_a_letter_is_still_new(window, joined, monkeypatch):  # noqa: F811
    d, b = window
    _quiet(d, monkeypatch)
    d.merge()
    d.look_at_mail()
    assert not d.fetching["mail"].on                                                           # 刚取过
    d.fetching["mail"].started -= desk.MAIL_FRESH + 1
    d.look_at_mail()
    assert d.fetching["mail"].on
    d.fetching["mail"].on = False
    b.get("/mail")
    d.fetching["mail"].on, d.fetching["mail"].started = False, 1.0
    d.look_at_mail()
    assert not d.fetching["mail"].on                                                           # 都看过了，不用问


def test_the_to_do_list_does_not_reload_while_you_read(window, joined, monkeypatch):  # noqa: F811
    """平时在后台取新的，待办不自己刷新；刚接上、一次都没取到过才等它。"""
    d, b = window
    _quiet(d, monkeypatch)
    d.merge()
    d.fetching["mail"].on = d.fetching["ontrack"].on = True
    assert not b.get("/todo")[1]["Refresh"]
    monkeypatch.setattr(DS, "MAILBOX", None)
    assert b.get("/todo")[1]["Refresh"]


def test_new_data_reaches_the_to_do_list_when_the_work_is_done(window, joined, monkeypatch):  # noqa: F811
    d, b = window
    d.fetching = {n: FakeTask() for n in DS.SERVICES}
    for t in d.fetching.values():
        t.start = lambda name, t=t: not t.on and (t.__dict__.update(on=True) or True)
    monkeypatch.setattr(DS, "due", lambda name: name != "attendance")
    assert d.auto_refresh() and [t.on for t in d.fetching.values()] == [True, True, False]
    d.settle()
    assert "services" not in d.data
    assert b.get("/todo")[1]["Refresh"] and not b.get("/attendance")[1]["Refresh"]             # 在取邮件，不会打断正在填签到码的人
    d.fetching["mail"].on = False
    before = d.data
    d.settle()
    assert d.data is not before and len(d.data["services"]["mail"]["items"]) == 1
    d.fetching["attendance"].on = True
    text = b.get("/attendance")[2]
    assert 'name="code"' not in text and "Workshop 01" in text                                # 这一页在自己刷新，先不让填
    d.login = FakeTask()
    d.login.on = True
    assert not d.auto_refresh()


def test_the_child_process_runs_what_the_window_asked_for(monkeypatch):
    got = []
    for name in ("connect", "refresh", "check_in", "codes"):
        monkeypatch.setattr(DS, name, lambda *a, name=name: got.append((name, *a)) or 0)
    for argv in (["connect", "mail"], ["refresh", "ontrack"], ["check-in", "id", "digest"], ["codes"]):
        assert desk.main(argv) == 0
    assert got == [("connect", "mail"), ("refresh", "ontrack"), ("check_in", "id", "digest"), ("codes",)]
