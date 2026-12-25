"""把邮件说短：讲什么、要你做什么、哪天之前。信全是编造的。"""
from datetime import date, datetime

import pytest

from woban.mail_digest import bulk, dates, digest, paragraphs

SENT = datetime(2026, 12, 22, 9, 0)                # 星期二


def due(day, time=""):
    return {"day": day, "time": time, "due": True}


def test_a_letter_that_wants_something():
    got = digest("Census date is next week", """Dear Sample,

I hope this email finds you well.

The census date for Semester 1 is Friday 8 January 2027. After this
date you will be charged for every unit you are still enrolled in, even if you
stop attending.

You must finalise your enrolment by 5:00 PM Friday, 8 January. Please check
that each unit is listed correctly.

- Remove any unit you do not plan to study
- Pay your outstanding fees by 15 January

If you have any questions, please contact Student Services.

Kind regards,
Faculty office
Please submit this line of the signature by 1 January.
""", SENT)
    assert got["gist"] == ["The census date for Semester 1 is Friday 8 January 2027.",
                           "After this date you will be charged for every unit you are still enrolled in, even if you stop attending."]
    assert got["do"] == ["You must finalise your enrolment by 5:00 PM Friday, 8 January.", "Please check that each unit is listed correctly.",
                         "Pay your outstanding fees by 15 January"]
    assert got["ask"] == [] and got["when"] == due(date(2027, 1, 8), "17:00")           # 12 月的信里说 1 月，是明年


def test_a_person_asking_and_an_older_letter_below():
    body = "Hi! Can we meet on Wednesday at 3pm? I have done the introduction.\n\nCheers,\nSam\n\nOn Mon, 21 Dec 2026 at 10:02, Other <o@example.edu> wrote:\n> Please submit by 1 January\n"
    got = digest("Group report", body, SENT)
    assert got["ask"] == ["Can we meet on Wednesday at 3pm?"] and got["do"] == [] and got["gist"] == ["I have done the introduction."]
    assert got["when"] == {"day": date(2026, 12, 23), "time": "15:00", "due": False}
    assert digest("Group report", body, SENT, bulk=True)["ask"] == []                 # 群发的信里，问句不是在问你


def test_chinese_and_forum_letters():
    got = digest("停水通知", "各位同学：\n\n宿舍将于12月29日上午9点停水检修。请在12月28日之前填写用水登记表。\n\n如有疑问，请联系宿舍办公室。\n\n此致\n敬礼", SENT)
    assert got == {"gist": ["宿舍将于12月29日上午9点停水检修。"], "do": ["请在12月28日之前填写用水登记表。"], "ask": [], "when": due(date(2026, 12, 28))}
    forum = digest("Marks", "FIT2102 -> Forums -> Announcements\nby Sample Teacher - Monday, 21 December 2026, 3:04 PM\n----------\nHi everyone,\n"
                   "A feedback session runs on Tuesday 5 January from 10am to 12pm.\n----------\nTo reply click on this link", SENT)
    assert forum["gist"] == ["A feedback session runs on Tuesday 5 January from 10am to 12pm."] and forum["do"] == []
    assert forum["when"] == {"day": date(2027, 1, 5), "time": "10:00", "due": False}  # “by 某老师 - 星期一”不是截止


def test_nothing_is_made_up():
    assert digest("Scan", "", SENT) == {"gist": [], "do": [], "ask": [], "when": None}
    got = digest("Sign-in", "We noticed a new sign-in at 10:41 today. If this was not you, please reset your password.", SENT)
    assert got["when"] is None and got["do"] == ["If this was not you, please reset your password."]
    news = digest("News", "View this email in your browser\nOur students built a robot that sorts recycling. Read more\nUnsubscribe here", SENT)
    assert news["gist"] == ["Our students built a robot that sorts recycling."]
    long = digest("Long", "This one goes on " + "and on " * 80 + ".", SENT)["gist"][0]
    assert len(long) <= 262 and long.endswith("…")


@pytest.mark.parametrize("words, want", [
    ("Submit it by 30/12/2026.", [due(date(2026, 12, 30))]),
    ("Submit it no later than 2027-01-04 17:30.", [due(date(2027, 1, 4), "17:30")]),
    ("The deadline is Jan 5th at noon.", [due(date(2027, 1, 5), "12:00")]),
    ("Your new due date is 11:55 PM on 4 January.", [due(date(2027, 1, 4), "23:55")]),
    ("Reply by 5 p.m. Friday.", [due(date(2026, 12, 25), "17:00")]),
    ("请在本周五前提交。", [due(date(2026, 12, 25))]),
    ("The library opens on 4 Jan.", [{"day": date(2027, 1, 4), "time": "", "due": False}]),
    ("Written by Sam on 4 January.", [{"day": date(2027, 1, 4), "time": "", "due": False}]),
    ("8/10 students liked it, and help is there 24/7.", []),
    ("We sat in the sun, and you may join next Friday.", []),              # “next Friday”说不准是哪一天
    ("Hand it in by 31 February.", []),
])
def test_dates(words, want):
    assert [{k: d[k] for k in ("day", "time", "due")} for d in dates(words, SENT.date())] == want


def test_text_hidden_in_markup_and_links():
    body = "<style>p{color:red}</style><p>Your <b>room&nbsp;key</b> is ready &amp; waiting.</p><p>Collect it (https://example.edu/a?b=c) from the office.</p>"
    assert paragraphs(body) == ["Your room key is ready & waiting.", "Collect it from the office."]
    assert paragraphs("One [image: logo] *bold* word\u200b <https://example.edu>\n===\n") == ["One bold word"]


def test_mail_sent_to_many():
    assert bulk([{"name": "List-Unsubscribe", "value": "<x>"}], "") and bulk([{"name": "From", "value": "No-Reply <no-reply@example.edu>"}], "") and bulk([], "Unsubscribe")
    assert not bulk([{"name": "From", "value": "Sam <sam@example.edu>"}, {"name": "Auto-Submitted", "value": "no"}], "Hello")
