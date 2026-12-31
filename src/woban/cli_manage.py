"""CLI client wiring, background keepalive, self-update, and uninstall handlers."""
from __future__ import annotations

import contextlib
import os
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

from . import __version__
from .output import emit_json, local_time, want_json
from .update_check import REPO, package_spec

CONNECT_TARGETS = ["claude", "claude-desktop", "claude-code", "codex", "cursor", "vscode", "windsurf", "gemini", "hermes"]

# 用 git 从仓库的 main 装。没装 git 时用 main 的 zip
SOURCE = f"https://github.com/{REPO}/archive/refs/heads/main.zip"

# 可选依赖和用来判断装没装的模块。更新时要原样带上，不然 --reinstall 会把它们卸掉
OPTIONAL_EXTRAS = {"gmail": "google_auth_oauthlib", "attendance": "playwright", "media": "faster_whisper"}


def cmd_connect(args):
    from . import claude_setup, cli, clients
    if not args.client:
        print("可以接进这些 AI 软件（monash connect <名字>）：\n")
        rows = [["claude", "Claude Desktop + Claude Code", "运行 monash setup claude 也一样"]]
        for c in clients.CLIENTS.values():
            state = "已接入" if clients.is_connected(c.key) else ("检测到" if clients.detected(c) else "")
            rows.append([c.key, c.name, state])
        for key, name, state in rows:
            print(f"  {key:<10} {name:<30} {state}")
        print("\n--print 只打印要加的配置，不改文件；--remove 移除。")
        return 0
    if args.client.startswith("claude"):
        if args.print or args.remove:
            print("Claude 用 monash setup claude 接入、monash uninstall 移除", file=sys.stderr)
            return cli.EXIT_USAGE
        desktop = args.client != "claude-code" and claude_setup.install_desktop()
        code = args.client != "claude-desktop" and claude_setup.install_code()
        if args.client == "claude-code" and not code:
            print("没找到 claude 命令。先装好 Claude Code 再运行一次")
        return 0 if desktop or code else 1
    client = clients.CLIENTS[args.client]
    if args.print:
        print(f"# {client.path()}")
        print(clients.snippet(client, claude_setup.server_command()))
        return 0
    if args.remove:
        print(f"已从 {client.name} 移除 monash" if clients.disconnect(args.client) else f"{client.name} 里本来就没有 monash")
        return 0
    return 0 if clients.connect(args.client) else 1


def cmd_keepalive(args):
    from . import cli, keepalive_service as K
    if args.kcmd == "run":
        r = K.run_once(log=print if sys.stdout and sys.stdout.isatty() else None)
        K.check_update()
        return cli.EXIT_OK if r["result"] in ("renewed", "relogged", "skipped", "busy") else 1
    if args.kcmd == "install":
        r = K.install(args.minutes)
        print(f"已打开后台续期：每 {r['minutes']} 分钟给 Moodle 续一次期，AI 软件关着也会续")
        print(f"位置：{r['where']}")
        print("电脑睡眠时不会运行，醒来后会补一次；关掉：monash keepalive uninstall")
        return cli.EXIT_OK
    if args.kcmd == "uninstall":
        print("已关掉后台续期" if K.uninstall() else "本来就没开后台续期")
        return cli.EXIT_OK
    st = K.status()
    if want_json(args):
        return emit_json(st)
    if not st["supported"]:
        print("这个系统不能自动装后台续期（支持 Windows、macOS 和用 systemd 的 Linux）")
    elif not st["installed"]:
        print("后台续期：没开。AI 软件关着超过 4 小时 Moodle 会过期 → monash keepalive install")
    else:
        print(f"后台续期：已开，每 {st['minutes']} 分钟一次")
    if st["last_run"]:
        print(f"上次运行：{local_time(st['last_run'], '%m-%d %H:%M')}，结果 {st['last_result']}")
    return cli.EXIT_OK


def cmd_pet(args):
    from . import cli, pet, startup
    if args.pcmd == "run":
        return pet.main([])
    if args.pcmd == "stop":
        print("已收起桌宠" if pet.stop() else "桌宠本来就没开")
        return cli.EXIT_OK
    if args.pcmd == "uninstall":
        said = startup.turn(False)
        pet.stop()
        print("没能取消开机自启，桌宠已收起" if said else "已取消开机自启，并收起桌宠")
        return 1 if said else cli.EXIT_OK
    if (why := pet.problem()):
        print(why)
        return 1
    if args.pcmd == "install":
        from .desk_pages import WORDS
        said = startup.turn(True)
        print(WORDS["zh"][said] if said else "以后开机时桌宠会自动出现；取消：monash pet uninstall")
    if pet.start():
        print("桌宠来了，在屏幕右下角。点它看待办，拖动换位置，右键有更多选项")
    else:
        pet.show()                                    # 可能最小化在隐藏栏里，请它出来
        print("桌宠已经开着了，给你打开了窗口")
    return cli.EXIT_OK


# 双击卸载的人也会看到这几句，所以跟着系统的语言说
GOODBYE = {
    "claude": {"zh": "先完全退出 Claude Desktop（Windows 上在右下角的托盘图标上右键退出）。它开着的时候，改了它的配置也会被盖回去。",
               "en": "Quit Claude Desktop completely first (on Windows, right-click its tray icon). While it is open, it undoes the change to its settings."},
    "syncing": {"zh": "正在同步课件，等它同步完再卸载。第一次同步要几分钟，平时不到一分钟。",
                "en": "Your files are syncing. Wait until that is done: a few minutes the first time, usually less than one."},
    "claude_kept": {"zh": "没能改 Claude Desktop 的配置，要自己删掉 mcpServers 里的 monash 一项：{path}",
                    "en": "The settings of Claude Desktop could not be changed. Delete the monash entry under mcpServers yourself: {path}"},
    "window": {"zh": "安伴打开的学校网页或者登录窗口还开着，先把它们关掉。数据都还没有删。",
               "en": "A window that Anban opened for a university page or to sign in is still open. Close it first. None of your data has been deleted yet."},
    "linked": {"zh": "账号或登录资料使用了符号链接或目录联接。请先检查这些路径，数据都还没有删。",
               "en": "A profile or sign-in path uses a symbolic link or directory junction. Check the paths before trying again. No data has been deleted."},
    "google": {"zh": "没能撤销你给安伴的 Google 授权，数据都还没有删。联网后再试，或者先到 https://myaccount.google.com/permissions 自己撤销。",
               "en": "The access you gave Anban on Google could not be ended, so none of your data has been deleted yet. Try again when you are online, or end it yourself first at https://myaccount.google.com/permissions."},
    "in_use": {"zh": "有的文件正在用，没有删干净：{home}\n关掉从安伴打开的课件再试，或者自己把这个文件夹删掉。",
               "en": "Some files are in use and are still there: {home}\nClose the course files you opened from Anban and try again, or delete that folder yourself."},
    "deleted": {"zh": "课件、登录和设置都删掉了。", "en": "Your course files, sign-ins and settings have been deleted."},
    "ed": {"zh": "还有一件事要你自己做：到 https://edstem.org/au/settings/api-tokens 删掉给安伴用的 Ed 令牌。",
           "en": "One thing is left for you to do: delete the Ed token that Anban used, at https://edstem.org/au/settings/api-tokens."},
    "own_folder": {"zh": "除了你自己选的这个文件夹，里面的东西没有动：{folder}", "en": "Except for this folder, which you chose yourself: {folder}"},
}


def _goodbye(word: str, **facts: object) -> None:
    from .keepalive_service import system_lang
    print(GOODBYE[word][system_lang()].format(**facts))


def cmd_uninstall(args):
    import shutil
    from . import claude_setup, cli, clients, jobs
    data = getattr(args, "data", None)            # 双击卸载时已经在那个窗口里问过了

    def note(words: str) -> None:                 # 双击的人只看没做成的和要他自己做的，经过不用说
        if data is None:
            print(words)
    if jobs.syncing():                            # 桌宠退出了它也会跑完，会把刚删掉的又写回来
        _goodbye("syncing")
        return 1
    path = claude_setup.desktop_config_path()
    if path and claude_setup.connected(path):
        if claude_setup.desktop_running():
            _goodbye("claude")
            return 1
        try:
            claude_setup.remove_from_desktop_config(path)
            note("已从 Claude Desktop 移除 monash")
        except (ValueError, OSError):
            _goodbye("claude_kept", path=path)
    claude = shutil.which("claude")               # 用 npm 装的是 claude.cmd，只写名字运行不了
    if claude and claude_setup.connected(Path.home() / ".claude.json"):
        with contextlib.suppress(OSError, subprocess.SubprocessError):          # 它卡住了、被拦住了，都不该挡住卸载
            if subprocess.run([claude, "mcp", "remove", "-s", "user", claude_setup.SERVER_NAME], stdin=subprocess.DEVNULL, capture_output=True, timeout=60).returncode == 0:
                note("已从 Claude Code 移除 monash")
    for key, c in clients.CLIENTS.items():
        try:
            if clients.disconnect(key):
                note(f"已从 {c.name} 移除 monash")
        except (OSError, ValueError):             # 那个软件的配置坏了，不该挡住卸载
            pass
    from . import keepalive_service, pet, shortcut, startup
    try:
        startup.turn(False)
        if pet.stop():
            note("已收起桌宠")
        if shortcut.remove():
            note("已删掉桌面图标")
    except OSError:
        pass
    try:
        if keepalive_service.uninstall():
            note("已关掉后台续期")
    except OSError:
        pass
    if data == "delete" or (data is None and cli._yes(f"要删除所有数据吗（课件、登录状态、登录窗口的配置）？{cli.HOME}", default=False)):
        from .paths import SECRETS_DIR
        if not cli.delete_all_data(cli.HOME, SECRETS_DIR):
            return 3
    if data is None:
        print("最后运行 uv tool uninstall woban 卸载程序本身")


def _settles(done: Callable[[], bool], seconds: float = 5) -> bool:
    """刚请它们退出的程序可能还没收好，等几秒。"""
    end = time.monotonic() + seconds
    while not done():
        if time.monotonic() >= end:
            return False
        time.sleep(0.2)
    return True


def delete_all_data(home: Path, secrets: Path) -> bool:
    """删数据前先向 Google 吊销 Drive 和 Gmail 授权（默认账号和每个命名 profile）。
    只删本机文件的话，授权在 Google 那边还留着。吊销失败就什么都不删，方便联网后重试。

    没删干净就照实说：里面有登录信息，不能让人以为已经没了。"""
    import shutil
    from . import cli_profile, google_export, paths, site_window
    from .home import checked_sessions, is_directory_link, resolve_home
    root = home / "profiles"
    people: list[Path] = []

    def windows_closed() -> bool:
        # 等待时可能在新账号下打开网页。吊销授权也要用最后一次检查过的账号列表。
        nonlocal people
        if any(is_directory_link(p) for p in (home, root, secrets)):
            raise ValueError("账号或登录资料使用了链接")
        people = [home, *sorted(d for d in root.glob("*") if d.is_dir())]
        return not any(site_window._running(f) for p in people for f in checked_sessions(p))

    try:
        closed = _settles(windows_closed)
    except ValueError:
        _goodbye("linked")
        return False
    if not closed:
        _goodbye("window")                        # 开着的浏览器占着它的登录信息，删不掉，退出时还会再写一遍
        return False
    folders = [secrets, *(p / "secrets" for p in people[1:])]
    if any((folder / token).is_symlink() for folder in folders for token in cli_profile.TOKENS):
        _goodbye("linked")
        return False
    try:
        for folder in folders:
            for token in cli_profile.TOKENS:
                google_export.revoke_token(folder / token)
    except google_export.GoogleError:
        _goodbye("google")
        return False
    ed = (secrets / paths.ED_TOKEN_FILE.name).exists()
    pointed = resolve_home({}) == home            # 数据搬到过别处的话，默认位置里还有一个写着它在哪的小文件

    def wiped() -> bool:
        shutil.rmtree(home, ignore_errors=True)
        return all(p.is_dir() for p in home.rglob("*"))
    done = _settles(wiped)
    _goodbye("deleted" if done else "in_use", home=home)
    if done:
        for folder in dict.fromkeys((paths.FILES_DIR, paths.DATA_DIR, paths.ED_FILES_DIR, secrets)):
            if folder.exists() and home not in folder.parents:
                _goodbye("own_folder", folder=folder)
    if ed:                                        # 没删干净也现在就说：令牌的文件多半已经没了，下次再卸就不知道有过它
        _goodbye("ed")
    if done and pointed:
        paths.LOCATION_FILE.unlink(missing_ok=True)
        with contextlib.suppress(OSError):        # 里面还有别的就留着
            paths.DEFAULT_HOME.rmdir()
    return done


def installed_extras() -> list[str]:
    import importlib.util
    return [extra for extra, module in OPTIONAL_EXTRAS.items() if importlib.util.find_spec(module) is not None]


def update_commands(media: bool = False, extras=()) -> list[list[str]]:
    names = sorted(set(extras) | ({"media"} if media else set()))
    base = ["uv", "tool", "install", "--reinstall", "--refresh"]
    return [base + [package_spec(*names)], base + [package_spec(*names, source=SOURCE)]]


def cmd_update(args):
    import shutil
    # 先加载好：uv 换了 Python 时会把整个环境删掉重建，装完再 import 这个进程就找不到它了
    from . import pet, update_check, updater
    if updater.can_update():
        was_open = pet.stop()
        code = updater.run(print)
        if was_open:
            pet.start()
        print({0: "已更新。重启 AI 软件后，那边也会用新版本。", updater.NOTHING_NEW: f"没有发现新版本，现在是 {__version__}。",
               updater.BUSY: "正在同步或者已经在更新，等它做完再试。", updater.OFFLINE: "连不上网，没有更新，现在的版本照常能用。"}
              .get(code, f"没有更新成功，现在的版本照常能用。详情在 {updater.LOG}"))
        return 0 if code in (0, updater.NOTHING_NEW) else 1
    cmds = update_commands(extras=installed_extras())
    if pet.stop():                # 开着的桌宠占着程序文件，不退出就换不掉
        print("已先收起桌宠，更新后运行 monash pet 再打开")
    if os.name == "nt" or not shutil.which("uv"):
        # Windows 上正在运行的 monash.exe（包括 Claude 开着的那个）不能被覆盖，要先退出 Claude 再在新窗口里跑
        print("先完全退出 Claude Desktop（托盘图标 → Quit），然后在新的 PowerShell 窗口里运行：\n")
        print("  " + " ".join(f'"{c}"' if " " in c else c for c in cmds[0]))
        return 0
    r = subprocess.run(cmds[0])
    if r.returncode != 0:
        print("\n用 git 没装成，改下 zip 装：")
        r = subprocess.run(cmds[1])
    if r.returncode == 0:
        update_check.clear()
        print("\n已更新。重启 Claude Desktop 后生效。")
    return r.returncode
