"""类型检查不能把解析失败当成检查通过。"""
import importlib.util
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.fixture
def ratchet(monkeypatch, tmp_path):
    script = Path(__file__).resolve().parents[1] / "scripts" / "mypy_ratchet.py"
    spec = importlib.util.spec_from_file_location("mypy_ratchet", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.BASELINE = tmp_path / "baseline.json"
    module.BASELINE.write_text("{}\n", encoding="utf-8")

    def emit(stdout, code=1):
        result = subprocess.CompletedProcess([], code, stdout, "")
        monkeypatch.setattr(module, "subprocess", SimpleNamespace(run=lambda *a, **kw: result))

    return module, emit


@pytest.mark.parametrize("path", ["src/woban/file.py", "D:/sample root/文件.py"])
def test_ratchet_detects_errors_with_file_line_and_column(ratchet, path, capsys):
    check, emit = ratchet
    emit(f"{path}:2:9: error: wrong type  [assignment]\n")
    assert check.main([]) == 1
    assert f"{path} [assignment]: 0 -> 1" in capsys.readouterr().out


@pytest.mark.parametrize("output", [
    "Found 1 error in 1 file\n",
    "src/example.py:2: error: missing code\n",
    "src/example.py:2: error: issue  [assignment]\nsrc/example.py:4: error: missing code\n",
])
def test_unrecognized_error_cannot_pass_or_replace_the_baseline(ratchet, output, capsys):
    check, emit = ratchet
    emit(output)
    for args in ([], ["--update"]):
        with pytest.raises(SystemExit) as failure:
            check.main(args)
        assert failure.value.code == 1
        assert output in capsys.readouterr().out
        assert check.BASELINE.read_text(encoding="utf-8") == "{}\n"


def test_clean_run_is_accepted(ratchet):
    check, emit = ratchet
    emit("Success: no issues found in 1 source file\n", 0)
    assert check.main([]) == 0
