"""窝伴里只有我们自己的开发者信息：别人的名字、邮箱、仓库和登录应用一处都不能有（ADR 0009）。

这里只写“允许谁”，不列不允许的名字，免得名单本身又把它们写进来。
唯一的例外是 LICENSE：用了 MIT 许可的代码，就必须带着它的版权声明。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OURS = "XINXIAO-project"
# 安全公告的出处，两个都是我们用到的库
LIBRARIES = {"py-pdf/pypdf", "python-pillow/Pillow"}
PLACES = ("src", "tests", "docs", "scripts", "skills", ".github", *(p.name for p in ROOT.iterdir() if p.is_file()))
SKIP = {"uv.lock", "LICENSE", ".git"}                     # uv.lock 是各个库的下载地址；LICENSE 见上


def _texts():
    for place in PLACES:
        p = ROOT / place
        for f in [p] if p.is_file() else sorted(p.rglob("*")):
            if f.is_file() and f.name not in SKIP and "__pycache__" not in f.parts and f.suffix not in (".png", ".ico"):
                yield f.relative_to(ROOT).as_posix(), f.read_text(encoding="utf-8", errors="ignore")


def test_every_repository_link_is_ours():
    found = re.compile(r"(?:github\.com|raw\.githubusercontent\.com)/([A-Za-z0-9][\w-]*)/([\w.-]+)")
    bad = [f"{name}: {m[0]}" for name, text in _texts() for m in found.finditer(text)
           if m[1] not in (OURS, "repos", "user", "orgs") and f"{m[1]}/{m[2]}" not in LIBRARIES]
    assert bad == []


def test_every_email_is_made_up():
    found = re.compile(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)*\.[a-z]{2,})\b", re.I)
    made_up = re.compile(r"(^|\.)(example\.(edu|org|com|net)|invalid|test|example|cloudfront\.net)$", re.I)
    ok = {"users.noreply.github.com", "github.com", "chatgpt.com", "learning.monash.edu"}      # 后三个是网址，不是邮箱
    bad = []
    for name, text in _texts():
        for m in found.finditer(text):
            if not made_up.search(m[1]) and m[1].lower() not in ok \
                    and m[0].lower() not in ("someone@monash.edu", "me@student.monash.edu", "a@student.monash.edu"):
                bad.append(f"{name}: {m[0]}")
    assert bad == []


def test_the_author_and_the_old_name():
    project = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert re.search(r"^authors = (.*)$", project, re.M)[1] == '[{ name = "%s" }]' % OURS
    old = re.compile(r"monash[-_ ]?study[-_ ]?kit|monash[-_ ]student[-_ ]mcp", re.I)
    assert [name for name, text in _texts() if old.search(text) or old.search(name)] == []


def test_the_google_sign_in_is_ours():
    """连接邮箱时 Google 页面上的应用名和邮箱，来自这个文件登记在谁的项目里。"""
    client = json.loads((ROOT / "src" / "woban" / "google_client.json").read_text(encoding="utf-8"))["installed"]
    assert client["project_id"].startswith("woban-")


def test_the_licence_keeps_every_copyright_notice():
    text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert f"Copyright (c) 2026 {OURS}\n" in text
    assert len(re.findall(r"^Copyright \(c\)", text, re.M)) == 2        # 少一行就是违反 MIT 许可


def test_the_documents_only_name_what_exists():
    """文档里提到的测试、代码文件和别的文档都真的在，免得说明书说的是一个旧的窝伴。"""
    missing = []
    for doc in [*ROOT.glob("*.md"), *(ROOT / "docs").rglob("*.md"), *(ROOT / "skills").rglob("*.md")]:
        text = doc.read_text(encoding="utf-8")
        where = doc.relative_to(ROOT).as_posix()
        block = ""
        for m in re.finditer(r"tests/(test_\w+\.py)(?:::(test_\w+))?|`(test_\w+)`", text):
            block, test = m[1] or block, m[2] or m[3]             # “Tests in 某文件：”后面只写名字
            source = ROOT / "tests" / block
            if not source.is_file() or test and f"def {test}(" not in source.read_text(encoding="utf-8"):
                missing.append(f"{where}: {block} {test or ''}")
        for link in re.findall(r"\]\((?!https?:|#|mailto:)([^)#\s]+)", text):
            if not (doc.parent / link).exists():
                missing.append(f"{where}: {link}")
    assert missing == []


def test_only_our_own_version_numbers():
    """窝伴从 1.0.0 开始。文档里不该出现更早那套编号，也不该有“某个旧版本加的”这种说法。"""
    current = tuple(int(x) for x in re.search(r'__version__ = "([\d.]+)"', (ROOT / "src/woban/__init__.py").read_text(encoding="utf-8"))[1].split("."))
    bad = []
    for name, text in _texts():
        for m in re.finditer(r"(?<![\w.=<>~])v?(1\.\d{1,2}\.\d{1,2})(?![\w.])", text):
            if tuple(int(x) for x in m[1].split(".")) > current and (name.endswith(".md") or name.startswith("src/")) and m[1] != "1.1.0":    # 1.1.0 是发布说明里举的例子
                bad.append(f"{name}: {m[0]}")
    assert bad == []
