import argparse
import io
import unittest
import urllib.error
from contextlib import redirect_stderr
from unittest import mock

from woban import cli, edquery
from woban.edlib import EdAuthError
from woban.moodlelib import MoodleAuthError, MoodleError
from woban.output import want_json


class ExitCodeTests(unittest.TestCase):
    """退出码要让调用方分得清需要登录、网络问题、参数错误和找不到。"""

    def run_main(self, exc, argv=("status",)):
        with mock.patch.object(cli, "cmd_status", side_effect=exc), redirect_stderr(io.StringIO()):
            return cli.main(list(argv))

    def test_each_error_maps_to_its_code(self):
        cases = [
            (MoodleAuthError("Moodle 登录已过期"), cli.EXIT_AUTH),
            (EdAuthError("Ed 返回 401"), cli.EXIT_AUTH),
            (edquery.NotFound("没有帖子 FIT2102#999"), cli.EXIT_NOT_FOUND),
            (LookupError("找不到课程 FIT9999"), cli.EXIT_NOT_FOUND),
            (ValueError("看不懂的时间"), cli.EXIT_USAGE),
            (MoodleError("GET /x -> 500"), cli.EXIT_NETWORK),
            (urllib.error.URLError("timed out"), cli.EXIT_NETWORK),
            (ConnectionResetError(), cli.EXIT_NETWORK),
            (KeyboardInterrupt(), cli.EXIT_INTERRUPTED),
        ]
        for exc, code in cases:
            self.assertEqual(self.run_main(exc), code, repr(exc))

    def test_bad_arguments_exit_1_not_2(self):
        # argparse 默认退 2，会被当成“需要登录”
        for argv in (["todo", "--days", "x"], ["nosuchcommand"], ["moodle"], ["ed", "threads", "--json", "--text"],
                     ["due", "--json", "--text"]):
            with self.assertRaises(SystemExit) as cm, redirect_stderr(io.StringIO()):
                cli.main(argv)
            self.assertEqual(cm.exception.code, cli.EXIT_USAGE, argv)

    def test_text_flag_beats_pipe(self):
        self.assertFalse(want_json(argparse.Namespace(json=False, text=True)))
        self.assertTrue(want_json(argparse.Namespace(json=True, text=False)))


if __name__ == "__main__":
    unittest.main()


class ConfigTests(unittest.TestCase):
    def test_numbers_can_have_decimals(self):
        self.assertEqual(cli.parse_setting("tz_offset", "9.5", 8), 9.5)     # 阿德莱德
        self.assertEqual(cli.parse_setting("tz_offset", "10", 8), 10)
        self.assertEqual(cli.parse_setting("auto_sync_hours", "0.5", 1), 0.5)

    def test_bad_values_are_rejected_with_a_hint(self):
        with self.assertRaises(ValueError):
            cli.parse_setting("tz_offset", "ten", 8)
        with self.assertRaises(ValueError):
            cli.parse_setting("web_notes", "flase", True)
        self.assertIs(cli.parse_setting("web_notes", "off", True), False)
        self.assertEqual(cli.parse_setting("browser", "C:\\Chrome\\chrome.exe", ""), "C:\\Chrome\\chrome.exe")

    def test_invalid_numeric_settings_cannot_break_the_next_start(self):
        for key, raw in (("tz_offset", "24"), ("tz_offset", "-24"), ("tz_offset", "nan"),
                         ("max_file_mb", "inf"), ("auto_sync_hours", "1e999"), ("name_limit", "nan")):
            with self.subTest(key=key, raw=raw), self.assertRaises(ValueError):
                cli.parse_setting(key, raw, 8)


def test_config_can_repair_a_bad_timezone_even_in_a_new_process(tmp_path):
    import json
    import os
    import subprocess
    import sys

    path = tmp_path / "settings.json"
    for key, bad, good in (("tz_offset", 24, 9.5), ("timezone", "Mars/Base", "Asia/Kuala_Lumpur")):
        path.write_text(json.dumps({key: bad, "use_ed": False}), encoding="utf-8")
        result = subprocess.run([sys.executable, "-m", "woban", "config", key, str(good)],
                                env={**os.environ, "WOBAN_HOME": str(tmp_path)}, capture_output=True, timeout=30)
        assert result.returncode == 0, result.stderr
        assert json.loads(path.read_text(encoding="utf-8")) == {key: good, "use_ed": False}


def test_update_installs_from_this_repository_never_pypi():
    git, zipped = cli.update_commands(media=False)
    assert git[-1] == "woban @ git+https://github.com/XINXIAO-project/Monash-moodle.git"
    assert zipped[-1] == "woban @ https://github.com/XINXIAO-project/Monash-moodle/archive/refs/heads/main.zip"
    assert cli.update_commands(media=True)[0][-1].startswith("woban[media] @ git+https://")
    # 装了 Gmail 和考勤的人更新后也不能丢掉这两个可选依赖
    for cmd in cli.update_commands(extras=["gmail", "attendance"]):
        assert cmd[-1].startswith("woban[attendance,gmail] @ ")


def test_install_hints_never_name_the_pypi_package():
    # 我们不在 PyPI 上发布，光写包名装不到，或者装到别人的东西
    import re
    from pathlib import Path
    src = Path(cli.__file__).parent
    bad = [p.name for p in src.rglob("*.py") if re.search(r"install[^\n]*woban(\[[\w,]+\])?[\"\s]*(and|$)", p.read_text(encoding="utf-8"), re.M)]
    assert bad == []
