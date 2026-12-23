import json
import subprocess
import sys

import pytest

from lab import artifacts, runner

from .test_artifacts import case
from .test_workflow import calculate


def test_report_ends_at_selection(tmp_path, monkeypatch):
    p, n, ref = case(tmp_path, monkeypatch)
    report = runner.report_at(n, 2)
    assert "8952" in report and "按被试" in report
    assert "配对样本 t 检验" not in report and "平均差值" not in report
    path = tmp_path / "报告.md"
    runner.write_export(path, b"original")
    with pytest.raises(FileExistsError):
        runner.write_export(path, b"new")
    assert path.read_bytes() == b"original"


def test_replay_after_eviction(tmp_path, monkeypatch):
    p, n, ref = case(tmp_path, monkeypatch)
    other = p.draft(
        n["question"], "改用中位数", n["id"], True, ref=dict(run_id=n["id"], op_id=n["ops"][0]["id"])
    )
    vals = calculate(p, other)
    assert vals["平均差值 (ms)"] == pytest.approx(-34.98, abs=0.005)
    report = p.folder(other) / "分析报告.md"
    original = report.read_bytes()
    artifacts.evict(p, 0)
    subprocess.run(
        [sys.executable, str(p.folder(other) / "analysis.py"), "--project", str(tmp_path)],
        cwd=tmp_path,
        check=True,
    )
    output = json.loads(next(tmp_path.glob("replay-*/output.json")).read_text("utf8"))
    assert output["metrics"] == vals
    assert report.read_bytes() == original
