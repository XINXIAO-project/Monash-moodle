"""AI 软件关着的时候，也在后台给 Moodle 续期。

MCP 服务器在跑的时候自己会每 20 分钟续一次期（mcp_server._background），但 Claude、Codex 一关就停了，
Moodle 空闲 4 小时就过期。这里把同一件事交给系统的定时任务：

    macOS    ~/Library/LaunchAgents 里的一个 launchd 任务
    Windows  任务计划程序里的一个任务（不会弹黑窗口，见 windowless）

每次运行只做一轮：续期；过期了就用专用浏览器配置无界面重新登录（和 MCP 后台用的是同一套 session_recovery），
要 MFA 时就停下，不会弹窗。电脑睡眠时系统不会运行它，醒来后会补跑一次。

macOS 用 launchd 的 StartInterval 定时跑一次续期命令，Windows 用任务计划程序，过期后都走无界面重新登录。
"""
from __future__ import annotations

import html
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from . import jobs
from .moodlelib import MoodleAuthError, now_iso
from .paths import HOME, is_default_profile, load_settings

LABEL = "io.github.xinxiao-project.woban.keepalive"
TASK_NAME = "woban keepalive"
LOG_FILE = HOME / "keepalive.log"
LOG_LIMIT = 64 * 1024
NO_WINDOW = 0x08000000           # CREATE_NO_WINDOW


# ---------------------------------------------------------------- 跑一轮

def run_once(log=None) -> dict:
    """续期一次；过期了就无界面重新登录。结果写进 status.json 的 keepalive_service。"""
    log = log or _log
    settings = load_settings()
    result: dict[str, str | int | None]
    if settings.get("materials_only"):
        result = {"result": "skipped", "detail": "只导课程资料模式不续期"}
    else:
        try:
            left = jobs.keepalive()
            result = {"result": "renewed", "time_remaining": left}
        except MoodleAuthError:
            if not settings.get("auto_relogin", True):
                result = {"result": "expired", "detail": "自动重新登录已关闭（auto_relogin false）"}
            else:
                from . import session_recovery
                state = session_recovery.recover_now(log)
                result = {"result": "relogged" if state == "valid" else state}
        except Exception as e:  # noqa: BLE001  定时任务里不能留下堆栈和凭据，只记类型
            jobs.update_status({"session": {"alive": None, "state": "network_error", "checked_at": now_iso()}})
            result = {"result": "network_error", "detail": type(e).__name__}
    result["ran_at"] = now_iso()
    jobs.update_status({"keepalive_service": result})
    log(f"{result['ran_at']} {result['result']}" + (f" {result['detail']}" if result.get("detail") else ""))
    return result


def _log(line: str) -> None:
    """只留最近的几十 KB，定时任务一天跑几十次，不能越写越大。"""
    try:
        old = LOG_FILE.read_text(encoding="utf-8") if LOG_FILE.exists() else ""
        if len(old) > LOG_LIMIT:
            old = old[-LOG_LIMIT // 2:].split("\n", 1)[-1]
        LOG_FILE.write_text(old + line + "\n", encoding="utf-8")
    except OSError:
        pass


def main() -> int:
    """系统定时任务调用的入口：python -m woban.keepalive_service"""
    try:
        run_once()
    except Exception as e:  # noqa: BLE001
        _log(f"{now_iso()} error {type(e).__name__}")
        return 1
    finally:
        check_update()
    return 0


# ---------------------------------------------------------------- 新版本的系统通知

def check_update(send=None) -> bool:
    """顺便查新版本（一天最多真查一次）；有还没通知过的新版本就弹一次系统通知。返回弹没弹。"""
    from . import update_check
    try:
        if not update_check.enabled():
            return False
        update_check.refresh()
        info = update_check.should_notify()
        if not info:
            return False
        zh = system_lang() == "zh"
        title = (f"安伴：{'重要更新' if info['important'] else '有新版本'} {info['version']}" if zh
                 else f"Anban: {'important update' if info['important'] else 'new version'} {info['version']}")
        notes = info["notes"].get("zh" if zh else "en") or next(iter(info["notes"].values()), "")
        how = "点桌面上的桌宠，再点“更新”" if zh else "Click the pet on your desktop, then press Update"
        body = f"{notes}\n{how}" if notes else how
        return (send or notify)(title, body)
    except Exception as e:  # noqa: BLE001  通知是锦上添花，出错只记一行
        _log(f"{now_iso()} notify_error {type(e).__name__}")
        return False


def system_lang() -> str:
    """系统界面语言是中文就返回 zh。launchd 和任务计划程序里没有 LANG，要直接问系统。"""
    try:
        if sys.platform == "win32":
            import ctypes
            return "zh" if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x04 else "en"
        if _platform() == "mac":
            r = subprocess.run(["defaults", "read", "-g", "AppleLanguages"], capture_output=True, encoding="utf-8", errors="replace", timeout=5)
            first = re.search(r'"?([A-Za-z-]+)"?', r.stdout.split("(", 1)[-1])
            return "zh" if first and first.group(1).lower().startswith("zh") else "en"
    except (OSError, AttributeError, subprocess.SubprocessError):
        pass
    import locale
    lang = os.environ.get("LANG") or (locale.getlocale()[0] or "")
    return "zh" if lang.lower().startswith("zh") or "chinese" in lang.lower() else "en"


# JXA 从 argv 拿标题和正文，中文、引号都不用转义
_MAC_SCRIPT = ("function run(argv){var a=Application.currentApplication();a.includeStandardAdditions=true;"
               "a.displayNotification(argv[1],{withTitle:argv[0]})}")

# Windows 通知用 PowerShell 的 AppID（不用另外注册），文字从环境变量读，避免拼进命令行
_WIN_SCRIPT = (
    "$ErrorActionPreference='Stop';"
    "[Windows.UI.Notifications.ToastNotificationManager,Windows.UI.Notifications,ContentType=WindowsRuntime]|Out-Null;"
    "[Windows.Data.Xml.Dom.XmlDocument,Windows.Data.Xml.Dom.XmlDocument,ContentType=WindowsRuntime]|Out-Null;"
    "$t=[Security.SecurityElement]::Escape($env:WOBAN_NOTE_TITLE);$b=[Security.SecurityElement]::Escape($env:WOBAN_NOTE_BODY);"
    "$x=New-Object Windows.Data.Xml.Dom.XmlDocument;"
    "$x.LoadXml(\"<toast><visual><binding template='ToastGeneric'><text>$t</text><text>$b</text></binding></visual></toast>\");"
    "$id='{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe';"
    "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($id).Show("
    "[Windows.UI.Notifications.ToastNotification]::new($x))")


def notify(title: str, body: str, run=subprocess.run) -> bool:
    if _platform() == "mac":
        r = run(["osascript", "-l", "JavaScript", "-e", _MAC_SCRIPT, title, body], capture_output=True, timeout=15)
    elif _platform() == "windows":
        r = run(["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", _WIN_SCRIPT],
                capture_output=True, timeout=30, env={**os.environ, "WOBAN_NOTE_TITLE": title, "WOBAN_NOTE_BODY": body},
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    else:
        import shutil
        if not shutil.which("notify-send"):
            return False
        r = run(["notify-send", "--app-name=Anban", "--", title, body], capture_output=True, timeout=15)
    return r.returncode == 0


# ---------------------------------------------------------------- 装到系统里

def _platform() -> str:
    if sys.platform == "darwin":
        return "mac"
    return "windows" if os.name == "nt" else "other"


def windowless(cmd: list[str], wait: bool = True, env: dict[str, str] | None = None) -> list[str]:
    """包装成从 Windows 系统里启动也不弹黑窗口的命令（定时任务、开机启动项用）。

    uv 建的环境里，pythonw.exe 其实和 python.exe 一样带窗口。所以由 Python 本体那个真正不带窗口的
    pythonw 来启动，再不带窗口地运行 cmd。wait：等它跑完并沿用退出码。env：另外带上的环境变量。
    """
    base = Path(getattr(sys, "_base_executable", None) or sys.executable).with_name("pythonw.exe")
    if _platform() != "windows" or not base.exists():
        return cmd
    code = (f"import subprocess, sys; sys.exit(subprocess.call({cmd!r}, creationflags={NO_WINDOW}))" if wait else
            f"import os, subprocess; subprocess.Popen({cmd!r}, creationflags={NO_WINDOW}, env={{**os.environ, **{env!r}}})" if env else
            f"import subprocess; subprocess.Popen({cmd!r}, creationflags={NO_WINDOW})")
    return [str(base), "-I", "-c", code]


def command() -> list[str]:
    """定时任务要跑的命令，都用绝对路径，launchd 和任务计划程序都不依赖 PATH。

    macOS 用装好的 monash 程序：系统设置的“登录项”里显示的就是 monash，而不是一个看不懂的 python3。
    Windows 要不带窗口地启动，否则每 20 分钟会闪一下黑窗口。
    """
    import shutil
    if _platform() != "windows" and (exe := shutil.which("monash")):
        return [str(Path(exe).resolve()), "keepalive", "run"]
    return windowless([sys.executable, "-m", "woban.keepalive_service"])


def plist_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def build_plist(cmd: list[str], minutes: int) -> str:
    args = "\n".join(f"    <string>{html.escape(a, quote=False)}</string>" for a in cmd)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>{LABEL}</string>
  <key>ProgramArguments</key>
  <array>
{args}
  </array>
  <key>StartInterval</key>
  <integer>{minutes * 60}</integer>
  <key>RunAtLoad</key>
  <true/>
  <key>ProcessType</key>
  <string>Background</string>
  <key>StandardOutPath</key>
  <string>/dev/null</string>
  <key>StandardErrorPath</key>
  <string>/dev/null</string>
</dict>
</plist>
"""


def build_task_xml(cmd: list[str], minutes: int, start: datetime | None = None) -> str:
    """任务计划程序的任务定义。用 XML 而不是 schtasks /SC MINUTE，因为后者默认“只在接通电源时运行”，
    笔记本用电池时就不续期了。"""
    start_time = (start or datetime.now()).replace(microsecond=0).isoformat()
    args = subprocess.list2cmdline(cmd[1:])
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>Anban: keep the Moodle login alive (monash keepalive uninstall removes this)</Description>
  </RegistrationInfo>
  <Triggers>
    <TimeTrigger>
      <Repetition>
        <Interval>PT{minutes}M</Interval>
        <StopAtDurationEnd>false</StopAtDurationEnd>
      </Repetition>
      <StartBoundary>{start_time}</StartBoundary>
      <Enabled>true</Enabled>
    </TimeTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <IdleSettings>
      <StopOnIdleEnd>false</StopOnIdleEnd>
      <RestartOnIdle>false</RestartOnIdle>
    </IdleSettings>
    <ExecutionTimeLimit>PT10M</ExecutionTimeLimit>
    <Enabled>true</Enabled>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{html.escape(cmd[0], quote=False)}</Command>
      <Arguments>{html.escape(args, quote=False)}</Arguments>
    </Exec>
  </Actions>
</Task>
"""


def build_units(cmd: list[str], minutes: int) -> dict[str, str]:
    """Linux 的 systemd 用户定时器，两个文件：做什么、多久做一次。"""
    line = " ".join('"' + word.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%").replace("$", "$$") + '"' for word in cmd)
    return {"woban-keepalive.service": f"[Unit]\nDescription=Anban: keep the Moodle login alive\n\n[Service]\nType=oneshot\nExecStart={line}\n",
            "woban-keepalive.timer": (f"[Unit]\nDescription=Anban: keep the Moodle login alive\n\n[Timer]\nOnActiveSec=1min\nOnUnitActiveSec={minutes}min\n"
                                      "\n[Install]\nWantedBy=timers.target\n")}


def units_folder() -> Path:
    return Path.home() / ".config" / "systemd" / "user"


def supported() -> bool:
    import shutil
    return _platform() in ("mac", "windows") or shutil.which("systemctl") is not None


def _refuse() -> str | None:
    if not supported():
        return ("这个系统还不能自动装。可以自己加一条 cron：\n"
                f"*/20 * * * * {subprocess.list2cmdline(command())}")
    if not is_default_profile():
        return "命名 profile 不装后台续期，请在默认账号下运行"
    if os.environ.get("WOBAN_HOME"):
        return "设了 WOBAN_HOME 时不装后台续期（定时任务读不到这个环境变量）"
    if load_settings().get("materials_only"):
        return "只导课程资料模式不续期"
    return None


def install(minutes: int | None = None, run=subprocess.run) -> dict:
    """装上（或更新）系统定时任务。已经装过就覆盖成当前的命令和间隔。"""
    problem = _refuse()
    if problem:
        raise ValueError(problem)
    minutes = max(5, int(minutes or load_settings().get("keepalive_minutes") or 20))
    cmd = command()
    if _platform() == "mac":
        path = plist_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(build_plist(cmd, minutes), encoding="utf-8")
        domain = f"gui/{_uid()}"
        run(["launchctl", "bootout", f"{domain}/{LABEL}"], capture_output=True)
        r = run(["launchctl", "bootstrap", domain, str(path)], capture_output=True)
        if r.returncode != 0:
            r = run(["launchctl", "load", "-w", str(path)], capture_output=True)
            if r.returncode != 0:
                raise OSError(f"launchctl 没能加载 {path}")
        where = str(path)
    elif _platform() == "other":
        folder = units_folder()
        folder.mkdir(parents=True, exist_ok=True)
        for name, text in build_units(cmd, minutes).items():
            (folder / name).write_text(text, encoding="utf-8")
        run(["systemctl", "--user", "daemon-reload"], capture_output=True)
        run(["systemctl", "--user", "enable", "woban-keepalive.timer"], capture_output=True)
        r = run(["systemctl", "--user", "restart", "woban-keepalive.timer"], capture_output=True)
        if r.returncode != 0:
            raise OSError("systemd 没能打开定时器：" + _decode(r.stderr))
        where = str(folder / "woban-keepalive.timer")
    else:
        xml = jobs.STATUS_FILE.parent / "keepalive-task.xml"
        xml.write_text(build_task_xml(cmd, minutes), encoding="utf-16")
        try:
            r = run(["schtasks", "/Create", "/TN", TASK_NAME, "/XML", str(xml), "/F"], capture_output=True)
        finally:
            xml.unlink(missing_ok=True)
        if r.returncode != 0:
            raise OSError("任务计划程序没能创建任务：" + _decode(r.stderr or r.stdout))
        where = f"任务计划程序 → {TASK_NAME}"
    return {"installed": True, "where": where, "minutes": minutes, "command": cmd}


def uninstall(run=subprocess.run) -> bool:
    """删掉系统定时任务。返回之前是不是装着。"""
    if _platform() == "mac":
        path = plist_path()
        if not path.exists():
            return False
        run(["launchctl", "bootout", f"gui/{_uid()}/{LABEL}"], capture_output=True)
        path.unlink(missing_ok=True)
        return True
    if _platform() == "windows":
        if not installed(run):
            return False
        run(["schtasks", "/Delete", "/TN", TASK_NAME, "/F"], capture_output=True)
        return True
    if not installed():
        return False
    run(["systemctl", "--user", "disable", "--now", "woban-keepalive.timer"], capture_output=True)
    for name in ("woban-keepalive.service", "woban-keepalive.timer"):
        (units_folder() / name).unlink(missing_ok=True)
    return True


def installed(run=subprocess.run) -> bool:
    if _platform() == "mac":
        return plist_path().exists()
    if _platform() == "windows":
        try:
            return run(["schtasks", "/Query", "/TN", TASK_NAME], capture_output=True).returncode == 0
        except OSError:
            return False
    return (units_folder() / "woban-keepalive.timer").exists()


def status() -> dict:
    last = jobs.read_status().get("keepalive_service") or {}
    return {"supported": supported(), "installed": installed(), "minutes": load_settings().get("keepalive_minutes") or 20,
            "last_run": last.get("ran_at"), "last_result": last.get("result"), "log": str(LOG_FILE)}


def _uid() -> int:
    return os.getuid() if hasattr(os, "getuid") else 0


def minutes_since(iso: str | None) -> float | None:
    if not iso:
        return None
    try:
        return (time.time() - datetime.fromisoformat(iso).timestamp()) / 60
    except ValueError:
        return None


def _decode(raw) -> str:
    if isinstance(raw, bytes):
        for enc in ("utf-8", "mbcs" if os.name == "nt" else "latin-1"):
            try:
                return raw.decode(enc).strip()
            except (UnicodeDecodeError, LookupError):
                continue
        return raw.decode("latin-1").strip()
    return (raw or "").strip()


if __name__ == "__main__":
    sys.exit(main())
