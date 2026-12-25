import sqlite3

import pytest

from woban import content_index as CI

TRANSCRIPT = """# Week 5 字幕稿

> 自动生成

**[01:06]** Okay, hello everyone. Today we look at git rebase.

**[1:29:32]** Run git rebase main from the second branch, then push it.
"""


def test_fts_query_quotes_every_term():
    assert CI.fts_query('docker volumes') == '"docker" AND "volumes"'
    assert CI.fts_query('"git rebase" main*') == '"git rebase" AND "main"*'
    assert CI.fts_query('a-b (c) OR') == '"a" AND "b" AND "c" AND "OR"'
    assert CI.fts_query("  ") == ""


def test_transcript_chunks_keep_timestamps():
    assert [loc for loc, _ in CI.transcript_chunks(TRANSCRIPT)] == ["01:06", "1:29:32"]


def test_index_and_search(tmp_path, monkeypatch):
    files = tmp_path / "files"
    week = files / "FIT2109 Computer science workshop (S2 2026)" / "Week 05 - Git"
    week.mkdir(parents=True)
    (week / "Week 05 online seminar.transcript.md").write_text(TRANSCRIPT, encoding="utf-8")
    (week / "Week 05 online seminar.mp4").write_bytes(b"")
    (week / "notes.md").write_text("Monads are burritos.\n\nNothing about git here.", encoding="utf-8")
    monkeypatch.setattr(CI, "FILES_DIR", files)
    monkeypatch.setattr(CI, "ED_FILES_DIR", tmp_path / "no-ed")
    monkeypatch.setattr(CI, "ED_DB", tmp_path / "no-ed" / "ed.db")
    con = sqlite3.connect(":memory:")

    assert CI.index(con)["indexed"] == 2
    hits = CI.search(con, "rebase")                   # porter：rebase 也能匹配 rebase main
    assert [(h["course"], h["loc"], h["video"]) for h in hits][0][:2] in [("FIT2109", "01:06"), ("FIT2109", "1:29:32")]
    assert hits[0]["video"] == "Week 05 online seminar.mp4"
    assert hits[0]["path"].startswith("FIT2109 Computer science workshop (S2 2026)/")
    assert [h["loc"] for h in CI.search(con, '"second branch"')] == ["1:29:32"]
    assert CI.search(con, "monad")[0]["title"].endswith("notes.md")   # 词干：monad ↔ Monads
    assert CI.search(con, "monad", course="FIT2102") == []

    assert CI.index(con) == {"indexed": 0, "unchanged": 2, "removed": 0, "chunks": 0, "failed": 0, "failures": []}
    (week / "notes.md").unlink()
    assert CI.index(con)["removed"] == 1
    assert CI.search(con, "burritos") == []


# ---------------------------------------------------------------- 大库：只动该动的行，不长时间占着写锁

def _library(tmp_path, monkeypatch, n=4):
    """n 个文件，每个两块；库放在磁盘上，好让另一个连接来抢锁。"""
    week = tmp_path / "files" / "FIT2102 Paradigms" / "Week 01"
    week.mkdir(parents=True)
    monkeypatch.setattr(CI, "FILES_DIR", tmp_path / "files")
    monkeypatch.setattr(CI, "ED_FILES_DIR", tmp_path / "no-ed")
    monkeypatch.setattr(CI, "ED_DB", tmp_path / "no-ed" / "ed.db")
    monkeypatch.setattr(CI, "_removed", lambda: set())
    monkeypatch.setattr(CI, "CHUNK", 10)
    files = [week / f"n{i}.md" for i in range(n)]
    for i, f in enumerate(files):
        f.write_text(f"shared alpha{i} text\n\nshared beta{i} text", encoding="utf-8")
    return files, sqlite3.connect(tmp_path / "index.db")


def _rows(con):
    return dict(con.execute("SELECT path, count(*) FROM content_fts GROUP BY path").fetchall())


def _deletes(con, fn):
    seen = []
    con.set_trace_callback(lambda sql: seen.append(sql) if sql.startswith("DELETE FROM content_fts ") else None)
    try:
        fn()
    finally:
        con.set_trace_callback(None)
    return seen


def test_replacing_a_file_never_scans_the_whole_index(tmp_path, monkeypatch):
    files, con = _library(tmp_path, monkeypatch)
    assert _deletes(con, lambda: CI.index(con)) == []              # 新文件没有旧内容，不用删
    files[1].write_text("replacement gamma words", encoding="utf-8")
    files[2].unlink()
    deletes = _deletes(con, lambda: CI.index(con))
    assert len(deletes) == 2 and all("rowid BETWEEN" in sql for sql in deletes)
    assert _rows(con) == {str(files[0]): 2, str(files[1]): 1, str(files[3]): 2}
    assert CI.search(con, "alpha1") == [] and CI.search(con, "alpha2") == []
    assert len(CI.search(con, "gamma")) == 1 and len(CI.search(con, "shared")) == 4


def test_index_built_by_an_older_version_is_upgraded(tmp_path, monkeypatch):
    files, con = _library(tmp_path, monkeypatch)
    con.executescript("""
        CREATE TABLE content_files (path TEXT PRIMARY KEY, source TEXT, course TEXT, title TEXT, mtime REAL,
            size INTEGER, chunks INTEGER, indexed_at TEXT, url TEXT, stale INTEGER DEFAULT 0, index_error TEXT);
        CREATE VIRTUAL TABLE content_fts USING fts5(text, path UNINDEXED, loc UNINDEXED, tokenize = 'porter unicode61');
    """)
    for f in files:
        st = f.stat()
        con.execute("INSERT INTO content_files (path, source, course, title, mtime, size, chunks) VALUES (?,?,?,?,?,?,2)",
                    (str(f), "moodle", "FIT2102", f.name, st.st_mtime, st.st_size))
        con.executemany("INSERT INTO content_fts (text, path, loc) VALUES (?,?,?)",
                        [("legacy one", str(f), "¶1"), ("legacy two", str(f), "¶2")])
    con.commit()
    files[0].write_text("replacement gamma words", encoding="utf-8")
    files[3].unlink()
    stats = CI.index(con)
    assert (stats["indexed"], stats["unchanged"], stats["removed"]) == (1, 2, 1)
    assert _rows(con) == {str(files[0]): 1, str(files[1]): 2, str(files[2]): 2}
    assert len(CI.search(con, "legacy")) == 4
    assert con.execute("SELECT count(*) FROM content_files WHERE first_rowid IS NULL").fetchone()[0] == 0


def test_wrong_rowid_range_never_deletes_another_file(tmp_path, monkeypatch):
    files, con = _library(tmp_path, monkeypatch, n=2)
    CI.index(con)
    con.execute("UPDATE content_files SET first_rowid=1, last_rowid=99")
    con.commit()
    files[0].write_text("replacement gamma words", encoding="utf-8")
    CI.index(con)
    assert _rows(con) == {str(files[0]): 1, str(files[1]): 2}


def test_other_connections_can_write_while_text_is_extracted(tmp_path, monkeypatch):
    files, con = _library(tmp_path, monkeypatch)
    monkeypatch.setattr(CI, "BATCH_FILES", 2)
    CI.index(con)
    con.execute("CREATE TABLE other (n INTEGER)")
    con.commit()
    for f in files[1:]:                                             # 第一个没变，后面三个要重新抽
        f.write_text("replacement gamma words", encoding="utf-8")
    real, other = CI.extract, sqlite3.connect(tmp_path / "index.db", timeout=0)

    def extract(path):
        other.execute("INSERT INTO other VALUES (1)")               # 写锁被占着就会报 database is locked
        other.commit()
        return real(path)
    monkeypatch.setattr(CI, "extract", extract)
    stats = CI.index(con)
    assert (stats["indexed"], stats["failed"]) == (3, 0)
    assert other.execute("SELECT count(*) FROM other").fetchone()[0] == 3
    other.close()


def test_interrupted_index_keeps_finished_batches(tmp_path, monkeypatch):
    files, con = _library(tmp_path, monkeypatch, n=5)
    monkeypatch.setattr(CI, "BATCH_FILES", 2)
    real, calls = CI.extract, []

    def extract(path):
        calls.append(path)
        if len(calls) == 4:
            raise KeyboardInterrupt
        return real(path)
    monkeypatch.setattr(CI, "extract", extract)
    with pytest.raises(KeyboardInterrupt):
        CI.index(con)
    assert not con.in_transaction and len(_rows(con)) == 2          # 第一批两个文件已经存好
    monkeypatch.setattr(CI, "extract", real)
    stats = CI.index(con)
    assert (stats["indexed"], stats["unchanged"]) == (3, 2)
    assert set(_rows(con).values()) == {2} and len(_rows(con)) == 5


def test_two_processes_indexing_the_same_file_do_not_duplicate_it(tmp_path, monkeypatch):
    files, con = _library(tmp_path, monkeypatch, n=1)
    real, second = CI.extract, sqlite3.connect(tmp_path / "index.db")

    def extract(path):
        monkeypatch.setattr(CI, "extract", real)
        CI.index(second)                                            # 抽文字的时候，另一个进程先索引完了
        return real(path)
    monkeypatch.setattr(CI, "extract", extract)
    CI.index(con)
    second.close()
    assert _rows(con) == {str(files[0]): 2}
