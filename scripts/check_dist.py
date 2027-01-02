"""发版前看一眼打出来的包：该有的都在，不该有的没混进去。

    uv build && python scripts/check_dist.py dist 1.1.0

查的是：
  * 正好一个 wheel 和一个 sdist，文件名里的版本号对
  * src/woban 下每个 .py 都进了 wheel（漏一个，装好就 ImportError）
  * 没有 __pycache__、测试工具的缓存、测试、数据库、cookie、令牌、.env 之类的东西
  * wheel 和源码包的名称、版本和许可证都对，wheel 还有入口命令和 README
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from email.parser import BytesHeaderParser
from pathlib import Path
from typing import NoReturn

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "src" / "woban"
# 文件名像这些的一律不该打进包里
BAD = re.compile(r"(__pycache__|(^|/)\.(hypothesis|pytest_cache|ruff_cache|mypy_cache|venv)/|\.pyc$|(^|/)tests?/|\.db$|\.sqlite|cookie|token$|\.env$|\.pem$|\.key$)", re.I)


def fail(msg: str) -> NoReturn:
    print(f"打包检查失败：{msg}", file=sys.stderr)
    sys.exit(1)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def check_metadata(metadata: bytes, package: Path, version: str) -> None:
    # 只读头部。README 正文里也可能有形如 Version: ... 的例子。
    headers = BytesHeaderParser().parsebytes(metadata)
    # 不区分大小写时，构建工具的 NOTICE* 默认规则也会匹配更新公告 notice.json。
    for key, want in (("Name", "woban"), ("Version", version), ("License-File", "LICENSE")):
        values = headers.get_all(key, [])
        if values != [want]:
            fail(f"{package.name} 的 {key} 应为 {want}，实际为 {values}")


def check_dir(dist: Path, version: str) -> tuple[Path, Path]:
    wheels = list(dist.glob("*.whl"))
    sdists = list(dist.glob("*.tar.gz"))
    if len(wheels) != 1 or len(sdists) != 1:
        fail(f"dist 里应该正好一个 wheel 和一个 sdist，现在是 {[p.name for p in dist.iterdir()]}")
    wheel, sdist = wheels[0], sdists[0]
    stem = f"woban-{version}"
    if not wheel.name.startswith(stem + "-") or sdist.name != stem + ".tar.gz":
        fail(f"打包文件名应对应 {stem}，实际为 {wheel.name}、{sdist.name}")

    with zipfile.ZipFile(wheel) as z:
        names = z.namelist()
        info_dir = stem + ".dist-info/"
        meta_name, entry_name = info_dir + "METADATA", info_dir + "entry_points.txt"
        if meta_name not in names or entry_name not in names:
            fail("wheel 里没有对应版本的 METADATA 或 entry_points.txt")
        metadata = z.read(meta_name)
        check_metadata(metadata, wheel, version)
        licenses = info_dir + "licenses/"
        if [n for n in names if n.startswith(licenses) and not n.endswith("/")] != [licenses + "LICENSE"]:
            fail("wheel 的许可证目录里应该只有 LICENSE")
        meta = metadata.decode("utf-8")
        entry = z.read(entry_name).decode("utf-8")

    want = {f"woban/{p.relative_to(PKG).as_posix()}" for p in PKG.rglob("*.py")
            if "__pycache__" not in p.parts}
    if missing := want - set(names):
        fail(f"wheel 里少了 {sorted(missing)}")
    if "woban/ui/panel.html" not in names:
        fail("wheel 没有打包 ui/panel.html")
    for n in names:
        if BAD.search(n):
            fail(f"wheel 里不该有 {n}")

    with tarfile.open(sdist) as t:
        prefix = stem + "/"
        if any(not m.name.startswith(prefix) and not (m.isdir() and m.name == stem) for m in t):
            fail(f"源码包内容应在 {prefix} 下")
        members = {m.name.removeprefix(prefix): m for m in t if not m.isdir()}
        if not all(name in members and members[name].isfile() for name in ("LICENSE", "PKG-INFO")):
            fail("源码包缺少 LICENSE 或 PKG-INFO")
        info = t.extractfile(members["PKG-INFO"])
        if info is None:
            fail("读不到源码包的 PKG-INFO")
        check_metadata(info.read(), sdist, version)
    for n in members:
        # 源码包可以带上测试，方便从源码跑。这个例外只适用于源码包。
        if BAD.search(n) and not (n.startswith("tests/") and n.endswith(".py")):
            fail(f"源码包里不该有 {n}")
    if "monash = woban.entry:main" not in entry:
        fail("没有 monash 命令的入口")
    if "Description-Content-Type: text/markdown" not in meta or "## Installation" not in meta:
        fail("PyPI 页面会没有 README")
    print(f"ok  {wheel.name}（{len(names)} 个文件，sha256={sha256_file(wheel)[:12]}...）")
    print(f"ok  {sdist.name}（{len(members)} 个文件，sha256={sha256_file(sdist)[:12]}...）")
    return wheel, sdist


def verify_reproducible(dist: Path, version: str) -> None:
    wheel, sdist = check_dir(dist, version)
    epoch = os.environ.get("SOURCE_DATE_EPOCH")
    if not epoch:
        fail("--verify-reproducible 需要先设置 SOURCE_DATE_EPOCH")
    with tempfile.TemporaryDirectory() as tmp1, tempfile.TemporaryDirectory() as tmp2:
        for out_dir in (tmp1, tmp2):
            res = subprocess.run(
                ["uv", "build", "--out-dir", out_dir],
                cwd=ROOT,
                env=os.environ.copy(),
                capture_output=True,
                text=True,
                check=False,
            )
            if res.returncode != 0:
                fail(f"可复现二次构建失败：{res.stderr or res.stdout}")
        w1, s1 = check_dir(Path(tmp1), version)
        w2, s2 = check_dir(Path(tmp2), version)
        for label, p0, p1, p2 in (("wheel", wheel, w1, w2), ("sdist", sdist, s1, s2)):
            h0, h1, h2 = sha256_file(p0), sha256_file(p1), sha256_file(p2)
            if not (h0 == h1 == h2):
                fail(f"{label} 构建不可复现：dist={h0}, build1={h1}, build2={h2}")
        print(f"ok  可复现构建校验通过（SOURCE_DATE_EPOCH={epoch}）")


def write_checksums(dist: Path, out: Path) -> None:
    lines = [
        f"{sha256_file(p)}  {p.name}"
        for p in sorted(dist.iterdir())
        if p.is_file() and (p.name.endswith(".whl") or p.name.endswith(".tar.gz"))
    ]
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"ok  已写入校验和：{out}")


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):  # 捕获输出的文本流可能不支持切换编码
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="检查 woban 构建产物与可复现性")
    parser.add_argument("dist", type=Path)
    parser.add_argument("version")
    parser.add_argument("--verify-reproducible", action="store_true")
    parser.add_argument("--write-checksums", type=Path, default=None)
    args = parser.parse_args()
    if args.verify_reproducible:
        verify_reproducible(args.dist, args.version)
    else:
        check_dir(args.dist, args.version)
    if args.write_checksums:
        write_checksums(args.dist, args.write_checksums)


if __name__ == "__main__":
    main()
