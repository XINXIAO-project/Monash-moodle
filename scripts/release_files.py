"""发布时放到 GitHub 上的两样东西。release.yml 用；desktop.yml 也用同一个压缩包，像用户那样装一遍。

    python scripts/release_files.py zip Anban.zip      给人下载的压缩包，README 里的下载链接就是它。发布时另存一份叫 Woban.zip（见 release.yml）
    python scripts/release_files.py notes 1.0.0        这一版的说明，从 CHANGELOG 里取
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = "XINXIAO-project/Monash-moodle"
# 压缩包里只放安装要用的：测试、说明文档这些放进去，双击安装的那几个文件就不好找了
FILES = ("Install-Windows.cmd", "Install-Mac.command", "Install-Linux.sh", "Uninstall-Windows.cmd", "Uninstall-Mac.command", "Uninstall-Linux.sh",
         "README.md", "README.zh-CN.md", "PRIVACY.md", "LICENSE", "pyproject.toml", "scripts/install.ps1", "scripts/install.sh", "src")
FIRST_TIME = """

---

**Installing for the first time?** Download `Anban.zip` below, unzip it and open the `Install` file for your system. If you already have Anban, press **Update** in it instead.

**第一次安装？** 下载下面的 `Anban.zip`，解压后打开里面对应你的系统的 `Install` 文件。已经装过的话，在安伴里点**更新**就好。
"""


def pack(out: Path) -> None:
    """用 git 打包：只会有提交过的文件，换行和“能不能运行”也按仓库里写的来。"""
    subprocess.run(["git", "-C", str(ROOT), "archive", "--format=zip", f"--output={out.resolve()}", "HEAD", *FILES], check=True)


def notes(version: str) -> str:
    """CHANGELOG 里这一版的内容。里面的链接写的是仓库里的位置，在发布页上打不开，换成完整的网址。"""
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    found = re.search(rf"^## {re.escape(version)}\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    if not found:
        raise SystemExit(f"CHANGELOG 里没有 ## {version} 这一节")
    return re.sub(r"\]\((?!https?://|#)([^)\s]+)\)", rf"](https://github.com/{REPO}/blob/v{version}/\1)", found[1].strip()) + FIRST_TIME


if __name__ == "__main__":
    if sys.argv[1:2] == ["zip"]:
        pack(Path(sys.argv[2]))
    elif sys.argv[1:2] == ["notes"]:
        sys.stdout.buffer.write(notes(sys.argv[2]).encode())
    else:
        sys.exit(__doc__)
