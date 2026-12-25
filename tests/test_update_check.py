"""新版本提示：版本比较、缓存节奏、网络出错不崩、各处提示。"""
import json
import time
import types
import urllib.error

import pytest

from woban import __version__, update_check as U


def _on(tmp_path, monkeypatch):
    monkeypatch.delenv("WOBAN_NO_UPDATE_CHECK", raising=False)
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.setattr(U, "CACHE_FILE", tmp_path / "update-check.json")
    monkeypatch.setattr(U, "HOME", tmp_path)


def test_version_comparison():
    assert U.is_newer("0.10.0", "0.9.3") and U.is_newer("1.0.0", "0.99.99")
    assert not U.is_newer("0.2.0", "0.2.0") and not U.is_newer(None, "0.1.0") and not U.is_newer("0.1.9", "0.2.0")
    assert U.parse("0.2.0rc1") == (0, 2, 0)


def test_checks_every_few_hours_and_survives_network_errors(tmp_path, monkeypatch):
    _on(tmp_path, monkeypatch)
    calls = []
    monkeypatch.setattr(U, "fetch_release", lambda timeout=5: calls.append(1) or REL)
    monkeypatch.setattr(U, "fetch_notice", lambda release: None)
    assert U.refresh()["latest"] == "99.0.0"
    U.refresh()
    assert len(calls) == 1                                    # 6 小时内不再查
    assert U.available() == "99.0.0" and "monash update" in U.notice()

    def down(timeout=5):
        raise OSError("no network")
    monkeypatch.setattr(U, "fetch_release", down)
    assert U.refresh(force=True)["latest"] == "99.0.0"        # 没网就沿用上次的结果
    monkeypatch.setattr(U, "fetch_release", lambda timeout=5: calls.append(1) or REL)
    U.refresh()
    assert len(calls) == 1
    now = time.time()
    monkeypatch.setattr(U.time, "time", lambda: now + U.AGAIN + 1)
    U.refresh()
    assert len(calls) == 2                                    # 开机时没网，不用等 6 小时
    U.clear()
    assert U.available() is None


def test_disabled_by_env_or_setting(tmp_path, monkeypatch):
    _on(tmp_path, monkeypatch)
    (tmp_path / "update-check.json").write_text(json.dumps({"checked_at": time.time(), "latest": "99.0.0"}),
                                                encoding="utf-8")
    assert U.available() == "99.0.0"
    monkeypatch.setenv("CI", "true")
    assert U.available() is None
    monkeypatch.delenv("CI")
    monkeypatch.setattr(U, "load_settings", lambda: {"update_check": False})
    assert U.available() is None


def test_version_regex_matches_the_real_file():
    from pathlib import Path
    src = (Path(U.__file__).parent / "__init__.py").read_text(encoding="utf-8")
    assert U.VERSION_RE.search(src).group(1) == __version__


def test_notice_reaches_study_todo_and_status(tmp_path, monkeypatch):
    from woban import mcp_server as M
    _on(tmp_path, monkeypatch)
    (tmp_path / "update-check.json").write_text(json.dumps({"checked_at": time.time(), "latest": "99.0.0"}),
                                                encoding="utf-8")
    init = M.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})["result"]
    assert "99.0.0" in init["instructions"]
    r = M.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "study_todo"}})["result"]
    update = json.loads(r["content"][0]["text"])["update"]
    assert update["version"] == "99.0.0" and update["command"] == "monash update"
    assert r["_meta"]["monash/view"]["update"]["version"] == "99.0.0"      # 面板顶部的横幅


REL = {"latest": "99.0.0", "tag": "v99.0.0", "text": ""}


def _web(monkeypatch, pages, git=None):
    """pages：网址 -> 内容，或者出错的状态码。返回都问了哪些网址。"""
    asked = []

    def get(url, timeout):
        asked.append(url)
        got = pages.get(url, 404)
        if isinstance(got, int):
            raise urllib.error.HTTPError(url, got, "", {}, None)
        return got if isinstance(got, bytes) else json.dumps(got).encode()
    monkeypatch.setattr(U, "_get", get)
    monkeypatch.setattr(U, "_tag_from_git", lambda timeout: git)
    return asked


def test_only_published_releases_count(monkeypatch):
    latest = f"{U.API}/releases/latest"
    asked = _web(monkeypatch, {latest: {"tag_name": "v2.3.0", "body": "Faster"}})
    assert U.fetch_release() == {"latest": "2.3.0", "tag": "v2.3.0", "text": "Faster"} and asked == [latest]
    assert "XINXIAO-project/Monash-moodle" in latest and "pypi" not in latest
    for tag, version in (("2.4.0", "2.4.0"), ("v2.4.0-beta", None), ("v2;rm", None), (None, None)):
        _web(monkeypatch, {latest: {"tag_name": tag}})
        assert (U.fetch_release() or {}).get("latest") == version
    _web(monkeypatch, {latest: b"<html>oops</html>"})
    assert U.fetch_release() is None
    _web(monkeypatch, {U.API: {}}, git="v9.0.0")                    # 公开了但还没发布过：标签不算发布
    assert U.fetch_release() is None
    _web(monkeypatch, {latest: 403})                                # 接口的次数被同一个网络的人用完了
    monkeypatch.setattr(U, "_tag_from_page", lambda timeout: "v2.5.0")
    assert U.fetch_release()["latest"] == "2.5.0"
    _web(monkeypatch, {latest: 500})
    with pytest.raises(OSError):
        U.fetch_release()


def test_private_repository_gives_no_reminder_and_no_error(tmp_path, monkeypatch):
    _on(tmp_path, monkeypatch)
    _web(monkeypatch, {})
    assert U.refresh(force=True)["latest"] is None and U.notice() is None
    _web(monkeypatch, {}, git="v99.0.0")                            # 作者自己的电脑上 git 有权限
    assert U.refresh(force=True)["latest"] == "99.0.0"


def test_git_never_asks_for_a_password(monkeypatch):
    seen = {}

    def run(cmd, **k):
        seen.update(k, cmd=cmd)
        return types.SimpleNamespace(stdout="a\trefs/tags/v2.9.0\nb\trefs/tags/v2.10.0\nc\trefs/tags/v3.0.0-rc1\nd\trefs/tags/old\n")
    monkeypatch.setattr(U.shutil, "which", lambda name: "git")
    monkeypatch.setattr(U.subprocess, "run", run)
    assert U._tag_from_git(1) == "v2.10.0"
    assert seen["env"]["GIT_TERMINAL_PROMPT"] == "0" and seen["env"]["GCM_INTERACTIVE"] == "never" and seen["stdin"] == U.subprocess.DEVNULL
    assert "https://XINXIAO-project@github.com/XINXIAO-project/Monash-moodle.git" in seen["cmd"]           # 写明账号，不用问是哪个
    assert "@github.com" not in U.package_spec()                                                          # 给别人用的安装命令里不写
    monkeypatch.setattr(U.shutil, "which", lambda name: None)
    assert U._tag_from_git(1) is None


def test_malformed_update_cache_never_breaks_cli_notices(tmp_path, monkeypatch):
    _on(tmp_path, monkeypatch)
    for bad in ([], None, 42, {"checked_at": "yesterday", "latest": []}, {"checked_at": float("inf"), "latest": 42}):
        U.CACHE_FILE.write_text(json.dumps(bad), encoding="utf-8")
        assert U.available() is None
        assert U.read_cache().get("checked_at", 0) == 0


def test_update_survives_the_tool_environment_being_replaced(monkeypatch):
    # uv can delete and rebuild the whole environment while `monash update` runs.
    # After that the running process cannot import new modules, so anything the
    # command needs afterwards has to be loaded before the install starts.
    import subprocess
    import sys
    from woban import cli, pet, updater

    cleared = []
    monkeypatch.setattr(pet, "stop", lambda: False)
    monkeypatch.setattr(updater, "can_update", lambda: False)
    monkeypatch.setattr(U, "clear", lambda: cleared.append(True))
    monkeypatch.setattr(cli.os, "name", "posix")
    monkeypatch.setattr("shutil.which", lambda name: "/usr/bin/" + name)

    def fake_run(cmd, *a, **k):
        import woban
        monkeypatch.setitem(sys.modules, "woban.update_check", None)
        monkeypatch.delattr(woban, "update_check", raising=False)
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(cli.subprocess, "run", fake_run)
    assert cli.cmd_update(None) == 0
    assert cleared == [True]


def _cache(tmp_path, **extra):
    (tmp_path / "update-check.json").write_text(json.dumps({"checked_at": time.time(), "latest": "99.0.0", **extra}),
                                                encoding="utf-8")


def test_notice_json_is_cleaned():
    assert U.clean_notice({"version": "not a version", "zh": "x"}) is None
    assert U.clean_notice(["1.0.0"]) is None
    n = U.clean_notice({"version": "2.0.0", "zh": "修好了\x07登录" + "很" * 600, "en": "  ", "important": "yes",
                        "extra": "ignored"})
    assert n["important"] is False and "en" not in n and "extra" not in n
    assert "\x07" not in n["zh"] and len(n["zh"]) == U.NOTE_LIMIT and n["zh"].endswith("…")


def test_notes_only_show_for_the_released_version(tmp_path, monkeypatch):
    _on(tmp_path, monkeypatch)
    _cache(tmp_path, notice={"version": "99.0.0", "zh": "加了后台续期", "en": "Background keepalive", "important": True})
    i = U.info()
    assert i["notes"] == {"zh": "加了后台续期", "en": "Background keepalive"} and i["important"]
    assert "加了后台续期" in U.notice() and "重要更新" in U.notice()
    # 说明写的不是最新版本：只提示有新版本，不显示说明
    _cache(tmp_path, notice={"version": "99.1.0", "zh": "还没发布"})
    assert U.info()["notes"] == {} and "还没发布" not in U.notice()


def test_notes_come_from_the_tag_or_the_release_page(tmp_path, monkeypatch):
    _on(tmp_path, monkeypatch)
    latest, notes = f"{U.API}/releases/latest", f"https://raw.githubusercontent.com/{U.REPO}/v99.0.0/notice.json"
    pages = {latest: {"tag_name": "v99.0.0", "body": "更快了"}, notes: {"version": "99.0.0", "en": "Hello"}}
    _web(monkeypatch, pages)
    assert U.look() == "99.0.0" and U.info()["notes"] == {"en": "Hello"}
    pages[notes] = {"version": "98.0.0", "en": "Old"}               # 发布时忘了改 notice.json
    U.look()
    assert U.info()["notes"] == {"zh": "更快了"}
    _web(monkeypatch, {latest: 500})
    assert U.refresh(force=True)["notice"]["zh"] == "更快了"         # 没网时留着上次的
    with pytest.raises(OSError):
        U.look()


def test_ai_is_told_once_a_day(tmp_path, monkeypatch):
    from woban import mcp_server as M
    _on(tmp_path, monkeypatch)
    _cache(tmp_path, notice={"version": "99.0.0", "zh": "加了后台续期"})
    texts = []
    for i in range(2):
        r = M.handle({"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": "get_monash_status"}})
        texts.append([c["text"] for c in r["result"]["content"]])
    assert len(texts[0]) == 2 and "加了后台续期" in texts[0][1] and "monash update" in texts[0][1]
    assert len(texts[1]) == 1
    assert U.read_cache()["notice"]["zh"] == "加了后台续期"       # 记“已经说过”不会弄丢说明


def test_system_notification_once_per_version(tmp_path, monkeypatch):
    from woban import keepalive_service as K
    _on(tmp_path, monkeypatch)
    monkeypatch.setattr(K, "LOG_FILE", tmp_path / "keepalive.log")
    monkeypatch.setattr(K, "system_lang", lambda: "zh")
    _cache(tmp_path, notice={"version": "99.0.0", "zh": "加了后台续期", "en": "Keepalive"})
    sent = []
    send = lambda title, body: sent.append((title, body)) or True  # noqa: E731
    assert K.check_update(send) is True and K.check_update(send) is False
    assert sent == [("窝伴：有新版本 99.0.0", "加了后台续期\n点桌面上的桌宠，再点“更新”")]
    monkeypatch.setattr(U, "load_settings", lambda: {"update_check": False})
    _cache(tmp_path, latest="99.0.1")
    assert K.check_update(send) is False and len(sent) == 1


def test_notification_commands_pass_text_safely(monkeypatch):
    from woban import keepalive_service as K
    calls = []
    def run(args, **kw):
        calls.append((args, kw))
        return type("R", (), {"returncode": 0})()
    monkeypatch.setattr(K, "_platform", lambda: "mac")
    assert K.notify('标题 "x"', "正文'; rm -rf ~", run=run)
    assert calls[-1][0][-2:] == ['标题 "x"', "正文'; rm -rf ~"]          # 通过 argv 传，不拼进脚本
    monkeypatch.setattr(K, "_platform", lambda: "windows")
    assert K.notify("t", "b<&>", run=run)
    assert calls[-1][1]["env"]["WOBAN_NOTE_BODY"] == "b<&>" and "b<&>" not in " ".join(calls[-1][0])
    monkeypatch.setattr(K, "_platform", lambda: "other")
    monkeypatch.setattr("shutil.which", lambda name: None)
    assert K.notify("t", "b", run=run) is False                         # 没有能发通知的命令
    monkeypatch.setattr("shutil.which", lambda name: "/usr/bin/" + name)
    assert K.notify("--help", "b; rm -rf ~", run=run) and calls[-1][0][-3:] == ["--", "--help", "b; rm -rf ~"]


def test_repo_notice_json_is_valid():
    from pathlib import Path
    path = Path(U.__file__).resolve().parents[2] / "notice.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    n = U.clean_notice(data)
    assert n and set(data) <= {"version", "zh", "en", "important"}
    assert not U.is_newer(n["version"])                     # 不能写还没发的版本号
    assert n.get("zh") and n.get("en") and len(data["zh"]) <= U.NOTE_LIMIT and len(data["en"]) <= U.NOTE_LIMIT
