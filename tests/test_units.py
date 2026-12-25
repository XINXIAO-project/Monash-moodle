"""课号和课名：合开的课、名字后面的学期、跟踪的课优先。"""
import pytest

from woban import content_index, edlib, moodlelib, units


@pytest.mark.parametrize("text, codes, name", [
    ("FIT2102 Programming paradigms (S2 2026)", ("FIT2102",), "Programming paradigms"),
    ("FIT2102-FIT2109 Programming paradigms - S2 2026", ("FIT2102", "FIT2109"), "Programming paradigms"),
    ("FIT2102/FIT2109 - S2 2026", ("FIT2102", "FIT2109"), ""),
    ("ETW1001: Statistics - applied - MUM S2 2026", ("ETW1001",), "Statistics - applied"),
    ("ENG1014 Numerical analysis (replaces FIT1008) (S1 2026)", ("ENG1014",), "Numerical analysis (replaces FIT1008)"),
    ("FIT1008 Seminar (2026)", ("FIT1008",), "Seminar"),
    ("Student portal", (), "Student portal"),
])
def test_codes_and_name(text, codes, name):
    unit = units.of(text)
    assert (unit.codes, unit.name) == (codes, name) and unit.key == (codes[0] if codes else text)


@pytest.fixture
def dbs(tmp_path):
    con, ed = moodlelib.db_connect(tmp_path / "moodle.db"), edlib.db_connect(tmp_path / "ed.db")
    con.executemany("INSERT INTO courses (id,code,folder,tracked) VALUES (?,?,?,?)", [
        (1, "FIT2109", "FIT2109 Workshop (S1 2025)", 0), (2, "FIT2102", "FIT2102-FIT2109 Programming paradigms (S2 2026)", 1), (3, None, "Student portal", 0)])
    ed.executemany("INSERT INTO courses (id,code,name,status,tracked) VALUES (?,?,?,'active',1)", [
        (10, "FIT2109/FIT2102 S2 2026", "Paradigms"), (11, "FIT2004 S2 2026", "Algorithms")])
    con.commit()
    ed.commit()
    ed.close()
    yield con, tmp_path / "moodle.db", tmp_path / "ed.db"
    con.close()


def test_every_code_leads_to_the_same_unit(dbs):
    con, moodle, ed = dbs
    known = units.known(moodle, ed)
    assert known["FIT2102"] is known["FIT2109"] and known["FIT2109"].label == "FIT2102 / FIT2109" and known["FIT2109"].moodle == 2       # 在上的课优先于以前的
    assert known["FIT2004"] == units.Unit("FIT2004", ("FIT2004",), "Algorithms")                                                          # 只在 Ed 上的课
    assert units.same(con, "fit2109") == ("FIT2102", "FIT2109") and units.same(con, "FIT9999") == ("FIT9999",)
    assert units.known(moodle.with_name("none.db"), ed.with_name("none.db")) == {}


def test_search_takes_either_code(dbs):
    con, *_ = dbs
    content_index.ensure_schema(con)
    con.execute("INSERT INTO content_files (path,source,course,title,mtime,size,indexed_at) VALUES ('a.txt','moodle','FIT2102','a.txt',0,1,'now')")
    con.execute("INSERT INTO content_fts (path,loc,text) VALUES ('a.txt','','folds and scans')")
    assert [len(content_index.search(con, "folds", c)) for c in ("FIT2102", "fit2109", "FIT2004", None)] == [1, 1, 0, 1]
