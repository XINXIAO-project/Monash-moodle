"""在真的桌面上把桌宠走一遍，并截图。发布前在三个系统上由 .github/workflows/desktop.yml 运行，数据全是编的。

    用装好的那份安伴自己的 Python 运行：python desktop_check.py <放截图的文件夹> first     刚装好时自己打开的桌宠和引导窗口
                                          python desktop_check.py <放截图的文件夹> look      桌宠、卡片、图标、最小化、通知
                                          python desktop_check.py <放截图的文件夹> start     开机启动：照系统登录后的做法启动它
                                          python desktop_check.py <放截图的文件夹> update    从一个编出来的新版本更新自己
                                          python desktop_check.py <放截图的文件夹> leave     旧名字的图标自己换名字；卸载以前：记下哪些地方放过东西
会放图标、发通知、换掉装着的程序，所以只在用完就扔的电脑或者隔离的目录里跑。
"""
from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
from pathlib import Path

OUT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path()
HUB = os.environ.get("WOBAN_CHECK_HUB")
WINDOWS = os.name == "nt"
problems: list[str] = []


def say(*words) -> None:
    print(*words, flush=True)
    with (OUT / "report.txt").open("a", encoding="utf-8") as f:
        print(*words, file=f)


def check(what: str, good) -> None:
    say("ok  " if good else "FAIL", what)
    if not good:
        problems.append(what)


def shot(name: str) -> None:
    path = str(OUT / f"{name}.png")
    if WINDOWS:
        code = ("Add-Type -AssemblyName System.Windows.Forms,System.Drawing; $s=[Windows.Forms.SystemInformation]::VirtualScreen; "
                "$b=New-Object Drawing.Bitmap $s.Width,$s.Height; [Drawing.Graphics]::FromImage($b).CopyFromScreen($s.X,$s.Y,0,0,$b.Size); $b.Save($env:SHOT)")
        command, env = ["powershell", "-NoProfile", "-Command", code], {**os.environ, "SHOT": path}
    else:
        command, env = ["screencapture", "-x", path] if sys.platform == "darwin" else ["import", "-window", "root", path], None
    if os.environ.get("WOBAN_CHECK_SHOTS", "1") == "1":
        subprocess.run(command, env=env, timeout=60, capture_output=True)


def mac_windows(mine: bool = True) -> list[tuple[int, int, int]]:
    """苹果屏幕上的桌宠窗口：(第几层, 宽, 高)。普通窗口在第 0 层，总在最前面的更高。截图里不仔细看会漏掉，所以数一数。"""
    script = "ObjC.import('CoreGraphics');JSON.stringify(ObjC.deepUnwrap(ObjC.castRefToObject($.CGWindowListCopyWindowInfo(1,0))))"
    found = json.loads(subprocess.run(["osascript", "-l", "JavaScript", "-e", script], capture_output=True, timeout=30, check=True).stdout)
    return [(w["kCGWindowLayer"], w["kCGWindowBounds"]["Width"], w["kCGWindowBounds"]["Height"]) for w in found
            if (w["kCGWindowOwnerPID"] == os.getpid() if mine else "python" in w["kCGWindowOwnerName"].lower())]


def around_the_pet() -> tuple:
    """截图里，桌宠窗口的左上角（它自己画不到的地方）和窗口外面紧挨着的一点。没有方底的话，两个颜色一样。"""
    import tkinter
    from woban import pet_art
    root = tkinter.Tk()
    root.withdraw()
    picture = tkinter.PhotoImage(master=root, file=str(OUT / "0-first-window.png"))
    sharp, size = picture.width() / root.winfo_screenwidth(), 3 * (1 if sys.platform == "darwin" else max(1.0, root.winfo_fpixels("1i") / 96))
    x = root.winfo_screenwidth() - (pet_art.BODY_W + pet_art.LEFT) * round(size) - 24                      # 见 pet.Pet.floor
    y = root.winfo_screenheight() - (pet_art.BODY_H + pet_art.TOP) * round(size) - 80
    colours = tuple(picture.get(round((x + dx) * sharp), round((y + 3) * sharp)) for dx in (3, -4))
    root.destroy()
    return colours


def first() -> int:
    from woban import pet
    shot("0-first-window")
    check("the installer opened the pet", pet.running())
    if not WINDOWS and os.environ.get("WOBAN_CHECK_SHOTS", "1") == "1":
        inside, outside = around_the_pet()
        check(f"there is no box around the pet {inside} {outside}", inside == outside)
    if sys.platform == "darwin":
        windows = mac_windows(mine=False)
        check(f"the pet is in front of the window it opened {windows}", windows and all(layer > 0 for layer, *_ in windows))
    return len(problems)


# ---------------------------------------------------------------- 看一遍

def panel_menu(words: dict[str, str]):
    """Linux：从外面经 D-Bus 找到面板里登记的那个图标，像面板一样读菜单、点菜单。"""
    from jeepney import DBusAddress, Properties, new_method_call
    from jeepney.io.blocking import open_dbus_connection
    conn = open_dbus_connection()
    watcher = DBusAddress("/StatusNotifierWatcher", "org.kde.StatusNotifierWatcher", "org.kde.StatusNotifierWatcher")
    found = conn.send_and_get_reply(Properties(watcher).get("RegisteredStatusNotifierItems"), timeout=5).body[0][1]
    name = next(i for i in found if f"-{os.getpid()}-" in i or i.startswith(":")).split("/")[0]
    menu = DBusAddress("/MenuBar", name, "com.canonical.dbusmenu")
    _, (_, _, rows) = conn.send_and_get_reply(new_method_call(menu, "GetLayout", "iias", (0, -1, [])), timeout=5).body
    numbers = {row[1][1]["label"][1]: row[1][0] for row in rows if "label" in row[1][1]}
    return lambda word: conn.send_and_get_reply(new_method_call(menu, "Event", "isvu", (numbers[words[word]], "clicked", ("s", ""), 0)), timeout=5)


def taskbar() -> bool:
    """GitHub 的 ARM 电脑停在第一次开机的设置画面时，Windows 还没有任务栏，图标没有地方放。"""
    if not WINDOWS:
        return True
    import ctypes
    return bool(ctypes.WinDLL("user32").FindWindowW("Shell_TrayWnd", None))


def look() -> int:
    os.environ["WOBAN_NO_UPDATE_CHECK"] = "1"
    from woban import desk, jobs, pet, pet_alerts, units
    from woban.moodlelib import db_connect
    from woban.paths import DATA_DIR
    from woban.pet_moves import PACKS
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    db_connect(DATA_DIR / "moodle.db").close()
    now = time.time()
    known = {code: units.Unit(code, codes, name) for code, codes, name in (
        ("FIT2102", ("FIT2102",), "Programming paradigms"), ("ENG1014", ("ENG1014", "ENG5014"), "Engineering numerical analysis"))}
    data = {"due": [{"id": 1, "course": "FIT2102", "activity": "Assignment 1: 反应式小游戏", "kind": "due", "due_ts": now + 2.5 * 3600, "url": "https://example.edu"},
                    {"id": 2, "course": "ENG1014", "activity": "Weekly quiz 6", "kind": "closes", "due_ts": now + 3 * 86400, "url": None}], "notes": []}
    setattr(pet, "known", lambda: known)
    setattr(pet, "never_synced", lambda: False)
    setattr(pet, "marks", lambda: [{"unit": u, "url": "https://example.edu", "items": [{"item": "Weekly quiz 1", "mark": "9 / 10"}]} for u in known.values()])
    setattr(pet_alerts, "quiet_now", lambda at: False)
    setattr(desk.Desk, "auto_sync", lambda self: False)
    setattr(desk.Desk, "open", lambda self, path="/todo": say("     window:", path))
    jobs.update_status({"session": {"state": "valid", "checked_at": "2026-12-24T01:00:00+00:00"}})
    pet.save_state(pet.load_state() | {"welcomed": True, "name": "豆豆", "still": list(PACKS)})
    p = pet.Pet(lambda: data, lang="zh")
    crashes: list = []
    setattr(p, "trouble", lambda *what: crashes.append(what))        # 每半秒做的那几件事出错时也走这里（见 Pet.safely）
    p.root.report_callback_exception = p.trouble

    def steps():
        if sys.platform.startswith("linux"):
            fonts = p.root.tk.call("tk::pkgconfig", "get", "fontsystem")
            check(f"letters are drawn well (font system: {fonts})", fonts == "xft")
        if not WINDOWS:
            check("the window has the shape of the pet", p.outline)
            if sys.platform == "darwin" and not p.outline:
                try:
                    from woban.mac_shape import Shape
                    Shape(p.root)
                except Exception:  # noqa: BLE001
                    say(traceback.format_exc())
        yield 3000
        check("a reminder is shown", p.bubble)
        shot("1-reminder")
        p.show_card()
        yield 1000
        check("the card is on the screen", p.card and p.card.winfo_viewable())
        shot("2-card")
        p.go("grades")
        yield 1500
        shot("3-marks")
        if sys.platform == "darwin":
            windows = mac_windows()
            check(f"only the pet and its card are on the screen, in front {windows}", len(windows) == 2 and all(layer > 0 for layer, *_ in windows))
        if not taskbar():
            say("SKIP this Windows has no taskbar: the icon, minimising and notifications were not tried")
            p.clicks.put("away")
            yield 2500
            check("without a taskbar the pet stays on the desktop", p.root.state() == "normal" and p.root.winfo_viewable())
            return
        check("there is an icon", p.tray and p.tray.shown)
        if not p.tray:
            return
        say("     the icon is in:", p.tray.place)
        press = p.clicks.put
        if p.tray.place == "panel":
            press = panel_menu({word: label for word, label in p.tray_items() if word})
        elif p.tray.place == "menubar":
            def press(word):
                p.tray.menu.performActionForItemAtIndex([w for w, _ in p.tray_items()].index(word))
        press("away")
        yield 2500
        check("minimise hides the pet and its card", p.root.state() == "withdrawn" and not p.card)
        shot("4-minimised")
        if sys.platform == "darwin":
            windows = mac_windows()
            check(f"nothing is left on the screen {windows}", not windows)
        check("a notification is sent", p.tray.note("还剩 2 小时", "FIT2102 Assignment 1", "待办"))
        yield 3000
        shot("5-notification")
        press("away")
        yield 2500
        check("the pet comes back", p.root.state() == "normal" and p.root.winfo_viewable())
        shot("6-back")
        p.state["look"] = "koala"
        yield 1000
        check("another look appears and waves", p.look == "koala" and p.move == "wave")
        p.act("lift")
        yield 1800
        check("it lifts weights", p.move == "lift")
        shot("7-koala")
        press("quit")
        yield 5000
        check("quit ends the pet", False)

    def go(walk=steps()):
        try:
            p.root.after(next(walk), go)
        except StopIteration:
            p.quit()
        except Exception as e:  # noqa: BLE001
            check(f"no surprise: {type(e).__name__}: {e}", False)
            p.quit()
    p.root.after(500, go)
    p.run()
    check(f"nothing crashed {[str(c[1]) for c in crashes]}", not crashes)
    return len(problems)


# ---------------------------------------------------------------- 开机启动

def start() -> int:
    """打开开关，再照系统登录后的做法启动它：Windows 打开“启动”文件夹里的快捷方式，苹果交给 launchd，Linux 由桌面自己的程序来开。"""
    from woban import pet, startup
    pet.save_state(pet.load_state() | {"welcomed": True, "name": "Biscuit"})
    check("it is off until somebody switches it on", not startup.is_on())
    check(f"the switch works: {startup.turn(True)!r}", startup.is_on())
    entry = startup.places()[0]
    say("     the entry:", entry.name, "" if WINDOWS else "\n" + entry.read_text(encoding="utf-8"))
    trap = Path.home() / "random.py"                  # 学生的主目录里常有练习用的文件，不能挡住桌宠
    trap.write_text("raise SystemExit('the wrong random')\n", encoding="utf-8")
    domain = "" if WINDOWS else f"gui/{os.getuid()}"
    if WINDOWS:
        subprocess.run(["explorer.exe", str(entry)], timeout=30)
    elif sys.platform == "darwin":
        added = subprocess.run(["launchctl", "bootstrap", domain, str(entry)], capture_output=True, text=True, timeout=30)
        check(f"macOS accepts the entry {added.stderr.strip()}", added.returncode == 0)
    else:
        generator = Path("/usr/lib/systemd/user-generators/systemd-xdg-autostart-generator")
        if generator.exists():                        # GNOME 和 KDE 登录后用它来读这些文件
            folders = [OUT / "units" / name for name in ("normal", "early", "late")]
            for folder in folders:
                folder.mkdir(parents=True)
            subprocess.run([generator, *folders], timeout=30, env={**os.environ, "XDG_CURRENT_DESKTOP": "GNOME", "SYSTEMD_LOG_TARGET": "console"})
            made = list((OUT / "units").rglob("app-woban*.service"))
            check("the systems of GNOME and KDE accept the entry", made)
            say(*(unit.read_text(encoding="utf-8") for unit in made))
        subprocess.run(["gio", "launch", str(entry)], cwd=Path.home(), timeout=30)
    end = time.monotonic() + 45
    while not pet.running() and time.monotonic() < end:
        time.sleep(0.5)
    check("the system starts the pet", pet.running())
    time.sleep(6)
    shot("8-started-with-the-computer")
    if sys.platform == "darwin":
        from rubicon.objc import ObjCClass
        say("     status:", startup._apple().statusForLegacyURL(ObjCClass("NSURL").fileURLWithPath(str(entry))))
        known = subprocess.run(["sudo", "-n", "sfltool", "dumpbtm"], capture_output=True, text=True, timeout=60).stdout.split("\n #")
        say(*(item for item in known if "woban" in item))
        subprocess.run(["open", "x-apple.systempreferences:com.apple.LoginItems-Settings.extension"], timeout=30)
        time.sleep(8)
        shot("9-login-items")
        subprocess.run(["osascript", "-e", 'quit app "System Settings"'], capture_output=True, timeout=30)
    if WINDOWS:
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, startup.SWITCHES) as key:
            winreg.SetValueEx(key, entry.name, 0, winreg.REG_BINARY, b"\x03" + bytes(11))
        check("switched off in Task Manager, it shows as off", not startup.is_on())
        check("switching it on here switches it on there", startup.turn(True) == "" and startup.is_on())
    check("it stops when asked", pet.stop(15) and not pet.running())
    if sys.platform == "darwin":
        subprocess.run(["launchctl", "bootout", f"{domain}/{entry.stem}"], capture_output=True, timeout=30)
    check("switched off, nothing is left", startup.turn(False) == "" and not entry.exists() and not startup.is_on())
    trap.unlink()
    return len(problems)


# ---------------------------------------------------------------- 更新一次

def publish(folder: Path) -> None:
    """把这份源码当成 GitHub 上新发布的 99.0.0 打包，再让装着的那份来这里下载。"""
    import woban
    project = Path(__file__).resolve().parents[1]
    new = folder / "pack" / "Monash-moodle-99.0.0"
    shutil.copytree(project, new, ignore=shutil.ignore_patterns(".git", ".venv", "dist", "tests", "docs", OUT.name, "__pycache__", ".*_cache"))
    first = new / "src" / "woban" / "__init__.py"
    first.write_text(first.read_text(encoding="utf-8").replace(f'"{woban.__version__}"', '"99.0.0"'), encoding="utf-8")
    shutil.make_archive(str(folder / "source"), "zip", folder / "pack")
    site = Path(woban.__file__).parents[1]
    shutil.copy(__file__, site / "woban_desktop_check.py")
    (site / "woban_desktop_check.pth").write_text("import woban_desktop_check\n", encoding="utf-8")


def pretend_to_be_github() -> None:
    folder = Path(str(HUB))

    def urlopen(request, *a, **k):
        url = request if isinstance(request, str) else request.full_url
        if url.endswith("/releases/latest"):
            return io.BytesIO(json.dumps({"tag_name": "v99.0.0", "body": "Made up"}).encode())
        if url.endswith("v99.0.0.zip"):
            return (folder / "source.zip").open("rb")
        raise urllib.error.URLError("isolated")
    urllib.request.urlopen = urlopen
    # .pth 加载时 argv 是 ["-m", *参数]，orig_argv 则以 ["-m", 模块名, *参数] 结尾。
    # 从末尾找模块名，兼容 pet.launch 加在 -m 前的 -X utf8，也不会把别的程序的参数当成模块。
    if sys.argv[:1] == ["-m"] and sys.orig_argv[-len(sys.argv)] == "woban.pet":
        threading.Thread(target=press_update, args=(folder,), daemon=True).start()


def press_update(folder: Path) -> None:
    """在桌宠自己的进程里：等它发现新版本，点菜单里的“更新”；换成新版本以后报个到。"""
    import gc
    pet = None
    while pet is None:
        time.sleep(0.3)
        pet = next((o for o in gc.get_objects() if type(o).__name__ == "Pet" and hasattr(o, "clicks")), None)
    from woban import __version__
    pet.desk.open = lambda path="/todo": None
    if __version__ == "99.0.0":
        time.sleep(3)
        (folder / "done.txt").write_text("99.0.0", encoding="utf-8")
        return
    while not pet.can_update():
        time.sleep(0.2)
    pet.clicks.put("update")
    while pet.updating or pet.desk.updating.code is None:
        time.sleep(0.2)
    if pet.desk.updating.code:
        (folder / "done.txt").write_text(f"exit code {pet.desk.updating.code}", encoding="utf-8")


def update() -> int:
    from woban import pet, update_check, updater
    update_check.clear()             # 上一步由系统启动的桌宠没有 CI 这个变量，可能刚查过；6 小时内不会再查
    folder = OUT / "hub"
    folder.mkdir()
    check("this copy can update itself", updater.can_update())
    publish(folder)
    for name in ("CI", "WOBAN_NO_UPDATE_CHECK"):
        os.environ.pop(name, None)
    os.environ["WOBAN_CHECK_HUB"] = str(folder)
    pet.save_state(pet.load_state() | {"welcomed": True, "name": "Biscuit", "version": pet.__version__})
    pet.launch()
    end = time.monotonic() + 150
    while not (folder / "done.txt").exists() and time.monotonic() < end:
        time.sleep(1)
    result = (folder / "done.txt").read_text(encoding="utf-8") if (folder / "done.txt").exists() else "nothing happened"
    check(f"one click installs the new version and opens it again: {result}", result == "99.0.0")
    shot("7-updated")
    if updater.LOG.exists() and problems:
        say(updater.LOG.read_text(encoding="utf-8")[-3000:])
    check("it is running and stops when asked", pet.stop() and not pet.running())
    shutil.rmtree(folder)
    return len(problems)


# ---------------------------------------------------------------- 卸载以前

def called(path: Path) -> str:
    """用户看到的名字：Linux 写在文件里面，别的就是文件名。"""
    return path.read_text(encoding="utf-8").split("\nName=")[1].splitlines()[0] if path.suffix == ".desktop" else path.stem


def leave() -> int:
    """让它像平时用着的样子：桌宠开着，开机启动也打开了。放过东西的地方写进 places.txt，双击卸载以后一处都不该剩。

    图标和启动项先放成 1.0.5 以前的样子，那时候叫窝伴：桌宠打开时要自己换成现在的名字。
    """
    from unittest.mock import patch
    from woban import paths, pet, shortcut, startup
    names, earlier = set(shortcut.NAMES.values()), set(shortcut.OLD_NAMES.values())
    shortcut.remove()
    startup.turn(False)
    with patch.dict(shortcut.NAMES, shortcut.OLD_NAMES):
        before = [called(p) for p in shortcut.add()]
        check(f"start with the computer is on: {startup.turn(True)!r}", startup.is_on())
    check(f"the icons have the earlier name {before}", set(before) <= earlier)
    pet.start()
    time.sleep(8)
    check("the pet is on the desktop", pet.running())
    icons = list(dict.fromkeys(p for name in (*names, *earlier) for p in shortcut.places(name) if p.exists()))
    entries = [p for p in startup.places() if p.exists()]
    check(f"there is an icon and a start-up entry {[p.name for p in icons + entries]}", len(icons) == len(before) and len(entries) == 1)
    check("the pet gave them the new name", all(called(p) in names for p in (icons if sys.platform == "darwin" else icons + entries)))
    commands = [Path(found) for name in ("monash", "woban") if (found := shutil.which(name))]
    places = [paths.HOME, paths.SECRETS_DIR, *icons, *entries, *commands, Path(sys.prefix)]
    (OUT / "places.txt").write_text("".join(f"{p}\n" for p in places), encoding="utf-8", newline="\n")
    return len(problems)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    say(f"---- {sys.argv[2]} on {sys.platform}, Python {sys.version.split()[0]}")
    sys.exit(min(1, {"first": first, "look": look, "start": start, "update": update, "leave": leave}[sys.argv[2]]()))
elif HUB:
    pretend_to_be_github()
