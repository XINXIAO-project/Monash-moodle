"""课件全文索引：PDF、录播字幕稿、网页/文本课件，用 SQLite FTS5 搜。

    monash grep "monad"               # 搜，结果带页码 / 字幕时间戳（sync 完会自动增量建索引）
    monash grep "docker volume" FIT2109

索引两处的文件：
  - Moodle 同步下来的课件（FILES_DIR），课号取自第一层目录名；
  - Ed Lessons 的课件 PDF 和文字页（ED_FILES_DIR），课号和 lesson 标题查 ed.db。

切块：字幕稿按 **[MM:SS]** 段落，PDF 按页，docx/pptx 按段/页，其他文本按空行攒到约 1500 字。
zip 里的文本文件（starter code、README）也索引，loc 是 zip 内的路径，交给 read_file 的 inner。
每块一行，loc 记“p.3”“12:34”“slide 5”这类定位。文件没变（mtime + size）不重新抽取。
视频不索引。
"""
from __future__ import annotations

import os
import re
import sqlite3
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from . import moodlelib, textextract, units
from .edlib import DB_PATH as ED_DB
from .moodlelib import FILES_DIR, now_iso
from .paths import ED_FILES_DIR, keep_pages
TEXT_EXT = {".md", ".txt", ".html", ".htm", ".py", ".hs", ".java", ".c", ".h", ".js", ".ts", ".sh",
            ".json", ".csv", ".ipynb", ".r", ".sql", ".tex", ".yaml", ".yml"}
INDEX_EXT = TEXT_EXT | {".pdf", ".docx", ".pptx", ".zip"}
ZIP_MEMBER_MAX = 1 << 20      # zip 里单个文本文件最多读 1 MB，再大的多半是数据集
ZIP_MEMBERS_MAX = 300
ED_PREFIX = "ed:"             # Ed 的文件在 read_file 里带这个前缀
CHUNK = 1500
MAX_FILE = 30 * 1024 * 1024
UNREADABLE_DAYS = 7           # 读不出文字的文件（多半是扫描件）隔这么久再试一次
BATCH_FILES = 25              # 攒够这么多文件或这么多块就写一次库
BATCH_CHUNKS = 2000
CODE_RE = re.compile(r"\b([A-Z]{3}\d{4})\b")
TS_RE = re.compile(r"^\*\*\[(\d{1,2}:\d{2}(?::\d{2})?)\]\*\*\s*", re.M)

SCHEMA = """
CREATE TABLE IF NOT EXISTS content_files (
    path TEXT PRIMARY KEY, source TEXT, course TEXT, title TEXT,
    mtime REAL, size INTEGER, chunks INTEGER, indexed_at TEXT
);
CREATE VIRTUAL TABLE IF NOT EXISTS content_fts USING fts5(
    text, path UNINDEXED, loc UNINDEXED, tokenize = 'porter unicode61'
);
"""


def ensure_schema(con: sqlite3.Connection) -> None:
    con.executescript(SCHEMA)
    # first_rowid / last_rowid：这个文件的块在 content_fts 里的 rowid 范围，删旧内容时用
    for name, kind in (("stale", "INTEGER DEFAULT 0"), ("index_error", "TEXT"),
                       ("first_rowid", "INTEGER"), ("last_rowid", "INTEGER")):
        if name not in {r[1] for r in con.execute("PRAGMA table_info(content_files)")}:
            con.execute(f"ALTER TABLE content_files ADD COLUMN {name} {kind}")
    # 早期的库没有 url（Ed 课件的原文链接），补上
    if "url" not in {r[1] for r in con.execute("PRAGMA table_info(content_files)")}:
        con.execute("ALTER TABLE content_files ADD COLUMN url TEXT")


# ---------------------------------------------------------------- 抽文字

def _paragraph_chunks(text: str, prefix: str = "¶") -> list[tuple[str, str]]:
    out, buf, n = [], [], 0
    for para in re.split(r"\n\s*\n", text):
        para = para.strip()
        if not para:
            continue
        buf.append(para)
        if sum(len(p) for p in buf) >= CHUNK:
            n += 1
            out.append((f"{prefix}{n}", "\n\n".join(buf)))
            buf = []
    if buf:
        out.append((f"{prefix}{n + 1}", "\n\n".join(buf)))
    return out


def transcript_chunks(text: str) -> list[tuple[str, str]]:
    """**[01:06]** 开头的段落各成一块，loc 就是时间戳。"""
    parts = TS_RE.split(text)
    # split 结果：[开头, ts1, 正文1, ts2, 正文2, ...]
    return [(parts[i], parts[i + 1].strip()) for i in range(1, len(parts) - 1, 2) if parts[i + 1].strip()]


def pdf_chunks(path: Path) -> list[tuple[str, str]]:
    pages = textextract.pdf_pages(path)
    return [(f"p.{i}", " ".join(p.split())) for i, p in enumerate(pages, 1) if p.strip()]


def office_chunks(path: Path) -> list[tuple[str, str]]:
    parts = textextract.office_parts(path)
    if path.suffix.lower() == ".pptx":
        return parts
    return _paragraph_chunks(parts[0][1]) if parts else []


def zip_chunks(path: Path) -> list[tuple[str, str]]:
    """zip 里的文本文件按空行切块，loc 是 zip 内路径（read_file 的 inner 直接用它）。"""
    out = []
    with zipfile.ZipFile(path) as z:
        members = [i for i in z.infolist() if not i.is_dir() and i.file_size <= ZIP_MEMBER_MAX
                   and Path(i.filename).suffix.lower() in TEXT_EXT
                   and not i.filename.startswith("__MACOSX/") and not Path(i.filename).name.startswith(".")]
        for info in members[:ZIP_MEMBERS_MAX]:
            text = z.read(info).decode("utf-8", "replace")
            out += [(info.filename, chunk) for _, chunk in _paragraph_chunks(text)]
    return out


def extract(path: Path) -> list[tuple[str, str]]:
    ext = path.suffix.lower()
    if ext == ".pdf":
        return pdf_chunks(path)
    if ext == ".zip":
        try:
            return zip_chunks(path)
        except (zipfile.BadZipFile, NotImplementedError, RuntimeError) as e:  # 坏包、少见的压缩方式、加密
            raise ValueError("压缩包无法提取文字") from e
    if ext in (".docx", ".pptx"):
        try:
            return office_chunks(path)
        except (zipfile.BadZipFile, KeyError):
            return []
    text = path.read_text(encoding="utf-8", errors="replace")
    if path.name.endswith(".transcript.md"):
        return transcript_chunks(text)
    if ext in (".html", ".htm"):
        text = re.sub(r"(?s)<(script|style).*?</\1>|<[^>]+>", " ", text)
    return _paragraph_chunks(text)


# ---------------------------------------------------------------- 要索引哪些文件

def _ed_labels() -> dict[str, tuple[str, str, str | None]]:
    """Ed 课件的 local_path → (课号, "lesson 标题 · 文件标题", 原文链接)。

    两处来源：lesson_files（课件 PDF）和 lesson_texts（Ed 文字页、抓下来的阅读网页；
    服务器上的库可能有这张表，本包自己同步的库没有，没有就跳过）。"""
    db = ED_DB
    if not db.exists():
        return {}
    rows = []
    try:
        con = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)
    except sqlite3.Error:
        return {}
    try:
        cols = {r[1] for r in con.execute("PRAGMA table_info(lesson_files)")}
        url = "f.file_url" if "file_url" in cols else "NULL"
        rows += con.execute(f"""SELECT f.local_path, f.title, l.title, c.code, {url} FROM lesson_files f
                                JOIN lessons l ON l.id = f.lesson_id JOIN courses c ON c.id = f.course_id
                                WHERE f.local_path IS NOT NULL""").fetchall()
        try:
            rows += con.execute("""SELECT t.local_path, t.title, l.title, c.code,
                                          COALESCE(t.url, 'https://edstem.org/au/courses/' || t.course_id
                                                          || '/lessons/' || t.lesson_id || '/slides/' || t.slide_id)
                                   FROM lesson_texts t JOIN lessons l ON l.id = t.lesson_id
                                   JOIN courses c ON c.id = t.course_id
                                   WHERE t.local_path IS NOT NULL""").fetchall()
        except sqlite3.OperationalError:
            pass
    except sqlite3.Error:
        return {}
    finally:
        con.close()
    out = {}
    for rel, ftitle, ltitle, code, link in rows:
        m = CODE_RE.search(code or "")
        out[rel] = (m.group(1) if m else (code or "").strip(), f"{ltitle} · {ftitle}", link)
    return out


def _removed() -> set[str]:
    """Moodle 上已经下架的文件，不再进搜索。还没有库（第一次同步前、测试里）就当没有。"""
    if not (moodlelib.DATA_DIR / "moodle.db").exists():
        return set()
    con = moodlelib.db_connect()
    try:
        return moodlelib.removed_paths(con)
    finally:
        con.close()


def _inside(path: Path, root: Path) -> bool:
    """软链接指到文件目录外面的不进索引，和 read_file 的规则一样。"""
    return not path.is_symlink() or root.resolve() in path.resolve().parents


def candidates() -> list[dict]:
    files: list[dict] = []
    pages = keep_pages()               # 不存网页文字时，以前留在文件夹里的那些 md 也不算课件
    if FILES_DIR.exists():
        removed = _removed()
        for p in FILES_DIR.rglob("*"):
            if p.is_file() and p.suffix.lower() in INDEX_EXT and _inside(p, FILES_DIR):
                rel = p.relative_to(FILES_DIR)
                if rel.as_posix() in removed or not pages and rel.name == "links.md":
                    continue
                m = CODE_RE.search(rel.parts[0]) if len(rel.parts) > 1 else None
                files.append({"path": str(p), "source": "moodle", "course": m.group(1) if m else None,
                              "title": rel.as_posix(), "url": None})
    ed_files = ED_FILES_DIR
    if ed_files.exists():
        labels = _ed_labels()
        for p in ed_files.rglob("*"):
            if p.is_file() and p.suffix.lower() in INDEX_EXT and _inside(p, ed_files):
                ed_path = p.relative_to(ed_files).as_posix()
                if not pages and p.suffix.lower() == ".md" and ed_path not in labels:
                    continue
                course, title, url = labels.get(ed_path, (None, ed_path, None))
                files.append({"path": str(p), "source": "ed", "course": course, "title": title, "url": url})
    return files


# ---------------------------------------------------------------- 建索引 / 搜

def too_big(path: Path, size: int) -> bool:
    """太大就不索引。zip 除外：只读里面的小文本文件，压缩包本身多大都不占内存。"""
    return size > MAX_FILE and path.suffix.lower() != ".zip"


def _backfill_rowids(con: sqlite3.Connection) -> None:
    """早期建的索引没记 rowid 范围，扫一遍全表补上；补过就不再扫。"""
    if not con.execute("SELECT 1 FROM content_files WHERE chunks > 0 AND first_rowid IS NULL LIMIT 1").fetchone():
        return
    spans = [tuple(r) for r in con.execute("SELECT min(rowid), max(rowid), path FROM content_fts GROUP BY path")]
    con.executemany("UPDATE content_files SET first_rowid=?, last_rowid=? WHERE path=?", spans)
    con.commit()


def _delete_chunks(con: sqlite3.Connection, path: str) -> None:
    """删掉一个文件的旧内容。path 在 FTS 表里没有索引，只按它删要扫全表，所以先用 rowid 圈定范围；
    path 条件还要留着，万一范围对不上也不会删到别的文件。"""
    span = con.execute("SELECT first_rowid, last_rowid FROM content_files WHERE path=?", (path,)).fetchone()
    if span and span[0] is not None:
        con.execute("DELETE FROM content_fts WHERE rowid BETWEEN ? AND ? AND path = ?", (span[0], span[1], path))


def _write(con: sqlite3.Connection, docs=(), failed=(), labels=(), gone=(), blank=()) -> None:
    """在一个短事务里写库。旧内容的范围在事务里现查：别的进程可能刚索引过同一个文件。"""
    if not (docs or failed or labels or gone):
        return
    con.execute("BEGIN IMMEDIATE")
    try:
        for f, st, chunks in docs:
            _delete_chunks(con, f["path"])
            last = con.execute("SELECT rowid FROM content_fts ORDER BY rowid DESC LIMIT 1").fetchone()
            first = (last[0] if last else 0) + 1
            con.executemany("INSERT INTO content_fts (rowid, text, path, loc) VALUES (?,?,?,?)",
                            [(first + i, text, f["path"], loc) for i, (loc, text) in enumerate(chunks)])
            span = (first, first + len(chunks) - 1) if chunks else (None, None)
            con.execute("INSERT OR REPLACE INTO content_files (path, source, course, title, mtime, size, chunks, "
                        "indexed_at, url, first_rowid, last_rowid) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (f["path"], f["source"], f["course"], f["title"], st.st_mtime, st.st_size,
                         len(chunks), now_iso(), f["url"], *span))
        con.executemany("UPDATE content_files SET stale=1, index_error=? WHERE path=?", failed)
        con.executemany("INSERT OR REPLACE INTO content_files (path, source, course, title, mtime, size, chunks, indexed_at, url, index_error) VALUES (?,?,?,?,?,?,0,?,?,?)",
                        [(f["path"], f["source"], f["course"], f["title"], st.st_mtime, st.st_size, now_iso(), f["url"], reason) for f, st, reason in blank])
        con.executemany("UPDATE content_files SET course=?, title=?, url=? WHERE path=?", labels)
        for path in gone:
            _delete_chunks(con, path)
            con.execute("DELETE FROM content_files WHERE path = ?", (path,))
        con.commit()
    except BaseException:
        con.rollback()
        raise


def rebase(con: sqlite3.Connection, old: str, new: str) -> int:
    """数据目录从 old 搬到了 new：把索引里记的绝对路径改过去。文件没变，不用重新抽文字。返回改了几个文件。"""
    old, new = old.rstrip("\\/") + os.sep, new.rstrip("\\/") + os.sep
    same = "COLLATE NOCASE" if os.name == "nt" else ""        # Windows 的路径不分大小写
    con.execute("BEGIN IMMEDIATE")
    try:
        counts = [con.execute(f"UPDATE {table} SET path = ? || substr(path, ?) WHERE substr(path, 1, ?) = ? {same}",
                              (new, len(old) + 1, len(old), old)).rowcount for table in ("content_fts", "content_files")]
        con.commit()
    except BaseException:
        con.rollback()
        raise
    return counts[1]


def index(con: sqlite3.Connection, verbose: bool = False, only_paths: set[str] | None = None) -> dict:
    """增量更新索引。抽文字很慢（大 PDF 要好几秒），全在事务外面做，攒一批再写：
    别的读写不用等整次索引跑完，中途被关掉也只丢最后一批。"""
    ensure_schema(con)
    _backfill_rowids(con)
    known = {r[0]: tuple(r)[1:] for r in con.execute(
        "SELECT path, mtime, size, stale, course, title, url, index_error, indexed_at, chunks FROM content_files")}
    seen: set[str] = set()
    stats: dict[str, Any] = {"indexed": 0, "unchanged": 0, "removed": 0, "chunks": 0, "failed": 0, "failures": []}
    docs: list[tuple] = []
    failed: list[tuple] = []
    labels: list[tuple] = []
    blank: list[tuple] = []
    again = (datetime.now(timezone.utc) - timedelta(days=UNREADABLE_DAYS)).isoformat(timespec="seconds")
    for f in candidates():
        if only_paths is not None and f["path"] not in only_paths:
            continue
        p = Path(f["path"])
        try:
            st = p.stat()
        except OSError:         # 列完目录到这里之间被删了（同步正好在改名）
            continue
        seen.add(f["path"])
        if too_big(p, st.st_size):
            stats["failed"] += 1
            stats["failures"].append({"path": f["path"], "reason": "文件超过索引大小限制"})
            failed.append(("文件超过索引大小限制", f["path"]))
            continue
        old = known.get(f["path"])
        if old and old[:3] == (st.st_mtime, st.st_size, 0):
            # 标签可能变了（比如 ed 那边补了 lesson 标题），顺手更新
            if old[3:6] != (f["course"], f["title"], f["url"]):
                labels.append((f["course"], f["title"], f["url"], f["path"]))
            if old[6] and old[7] > again:                  # 上次就读不出文字，文件也没变：过一阵再试，不用每次都翻一遍
                stats["failed"] += 1
                stats["failures"].append({"path": f["path"], "reason": old[6]})
                continue
            if not old[6]:
                stats["unchanged"] += 1
                continue
        try:
            chunks = extract(p)
            if not chunks and p.suffix.lower() in {".pdf", ".docx", ".pptx"}:
                raise ValueError("未提取到文字，可能是扫描件、加密或损坏文件")
        except Exception as e:  # noqa: BLE001  一个坏文件（加密的 zip、半截的 docx）不该让整次索引失败
            stats["failed"] += 1
            reason = type(e).__name__ + ": 无法提取文字"
            stats["failures"].append({"path": f["path"], "reason": reason})
            failed.append((reason, f["path"]))
            if not isinstance(e, OSError) and not (old and old[8]):
                blank.append((f, st, reason))              # 记下来。被别的程序占着的、索引里还有上次内容的不记，下次就再试
            if verbose:
                print(f"! {p}: {e}")
            continue
        docs.append((f, st, chunks))
        stats["indexed"] += 1
        stats["chunks"] += len(chunks)
        if verbose:
            print(f"  {len(chunks):4d} 块  {f['title']}")
        if len(docs) >= BATCH_FILES or sum(len(d[2]) for d in docs) >= BATCH_CHUNKS:
            _write(con, docs)
            docs = []
    gone = (set(known) if only_paths is None else set(known) & only_paths) - seen
    stats["removed"] = len(gone)
    _write(con, docs, failed, labels, gone, blank)
    return stats


def fts_query(q: str) -> str:
    """用户输入 → FTS5 查询：每个词都要出现；"引号里的"当短语；词尾 * 当前缀。其余符号去掉，避免语法错误。"""
    parts = []
    for phrase, word in re.findall(r'"([^"]+)"|(\S+)', q):
        if phrase:
            toks = re.findall(r"\w+", phrase)
            if toks:
                parts.append('"' + " ".join(toks) + '"')
        else:
            star = word.endswith("*")
            for t in re.findall(r"\w+", word):
                parts.append(f'"{t}"' + ("*" if star else ""))
    return " AND ".join(parts)


def search(con: sqlite3.Connection, query: str, course: str | None = None, limit: int = 20) -> list[dict]:
    ensure_schema(con)
    q = fts_query(query)
    if not q:
        return []
    sql = """SELECT f.course, f.source, f.title, t.path, t.loc,
                    snippet(content_fts, 0, '«', '»', '…', 24) AS snip, bm25(content_fts) AS score, f.url, f.stale, f.indexed_at, f.index_error
             FROM content_fts t JOIN content_files f ON f.path = t.path
             WHERE content_fts MATCH ?"""
    args: list = [q]
    if course:
        wanted = units.same(con, course)               # 两个课号合开的课，写哪一个都行
        sql += f" AND f.course IN ({','.join('?' * len(wanted))})"
        args.extend(wanted)
    sql += " ORDER BY score LIMIT ?"
    args.append(limit)
    out = []
    for r in con.execute(sql, args):
        path = Path(r[3])
        hit = {"course": r[0], "source": r[1], "title": r[2], "loc": r[4],
               "snippet": " ".join(r[5].split()), "path": readable_path(path), "abs_path": r[3], "url": r[7],
               "video": _video_for(path) if path.name.endswith(".transcript.md") else None}
        if r[8]:
            hit.update(stale=True, indexed_at=r[9], warning="来自上次成功索引，当前文件重新索引失败", index_error=r[10])
        if path.suffix.lower() == ".zip":
            hit["inner"] = r[4]   # 命中的是 zip 里的这个文件，交给 read_file 的 inner
        out.append(hit)
    return out


def readable_path(path: Path) -> str | None:
    """给 read_file 用的相对路径：Moodle 课件是 FILES_DIR 下的相对路径，Ed 的加 "ed:" 前缀。"""
    if FILES_DIR in path.parents:
        return path.relative_to(FILES_DIR).as_posix()
    if ED_FILES_DIR in path.parents:
        return ED_PREFIX + path.relative_to(ED_FILES_DIR).as_posix()
    return None


def resolve_readable(rel: str) -> Path:
    """readable_path 的反向：相对路径 → 绝对路径，只允许落在两个文件目录里面。"""
    rel = rel.strip()
    base = FILES_DIR
    if rel.startswith(ED_PREFIX):
        base, rel = ED_FILES_DIR, rel[len(ED_PREFIX):]
    path = (base / rel.lstrip("/")).resolve()
    if base.resolve() not in path.parents or not path.is_file():
        raise ValueError("只能读 list_files / search_content 给出的文件（相对路径，Ed 的带 ed: 前缀）")
    if base is FILES_DIR and path.relative_to(FILES_DIR.resolve()).as_posix() in _removed():
        raise ValueError("这个文件已经在 Moodle 上撤下了")
    return path


def _video_for(transcript: Path) -> str | None:
    base = transcript.name[: -len(".transcript.md")]
    for ext in (".mp4", ".m4a", ".webm", ".mkv"):
        v = transcript.with_name(base + ext)
        if v.exists():
            return v.name
    return None
