"""Shared colours: readable, the same on every page, and never two units alike."""
import re
import sqlite3
from importlib.resources import files

from woban import theme


def _contrast(a: str, b: str) -> float:
    def lum(h):
        c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        c = [x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4 for x in c]
        return .2126 * c[0] + .7152 * c[1] + .0722 * c[2]
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + .05) / (lo + .05)


def _db(tmp_path, *codes):
    path = tmp_path / "moodle.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE courses (id INTEGER PRIMARY KEY, code TEXT, tracked INTEGER)")
    con.executemany("INSERT INTO courses (code, tracked) VALUES (?, 1)", [(c,) for c in codes])
    con.commit()
    con.close()
    return path


def test_white_text_is_readable_on_every_unit_colour():
    assert len(set(theme.UNIT_COLOURS)) == 8
    for colour in theme.UNIT_COLOURS:
        assert _contrast(colour, "#ffffff") >= 5


def test_panel_uses_the_same_unit_colours():
    html = files("woban").joinpath("ui/panel.html").read_text(encoding="utf-8")
    assert tuple(re.findall(r"--u\d: (#[0-9a-f]{6})", html)) == theme.UNIT_COLOURS


def test_unit_key_reads_the_code_out_of_any_course_name():
    assert theme.unit_key("FIT2102/FIT2109 - S2 2026") == "FIT2102"
    assert theme.unit_key("fit2102 Programming paradigms") == "FIT2102"
    assert theme.unit_key(" Library skills ") == "LIBRARY SKILLS"
    assert theme.unit_key(None) == ""


def test_units_never_share_a_colour_and_keep_it_on_every_page(tmp_path):
    codes = ["FIT2102", "FIT2109", "ETW1001", "ENG1014", "MTH1030", "FIT3162", "ECE2071", "BFC1001"]
    db = _db(tmp_path, *codes)
    everywhere = theme.unit_slots([], db)
    assert sorted(everywhere.values()) == list(range(8))
    # 只提到一门课的页面，也要给它同样的颜色
    for code in codes:
        assert theme.unit_slots([code + " S2 2026"], db) == everywhere
    assert theme.unit_colour(everywhere, "FIT2102 S2") == theme.UNIT_COLOURS[everywhere["FIT2102"]]


def test_unit_colours_work_without_a_database_and_past_eight_units(tmp_path):
    slots = theme.unit_slots([f"FIT{n}" for n in range(1000, 1012)] + [None, ""], tmp_path / "missing.db")
    assert len(slots) == 12 and set(slots.values()) == set(range(8))


def test_page_language_follows_the_browser():
    assert theme.page_lang("zh-CN,zh;q=0.9,en;q=0.8") == "zh"
    assert theme.page_lang("en-AU,zh;q=0.5") == "en"
    assert theme.page_lang(None) == theme.page_lang("") == "en"


def test_notice_escapes_its_text():
    page = theme.notice("<b>", "<script>x</script>", "zh")
    assert "<script>" not in page and "&lt;script&gt;" in page and 'lang="zh-CN"' in page
