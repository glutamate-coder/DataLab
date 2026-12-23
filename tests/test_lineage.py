"""Regression checks for decision boundaries, exported scripts and saved inputs."""

import json
import subprocess
import sys
import threading

from lab import artifacts, context, dataio, datasets

from . import scenarios as examples
from .path_fixtures import project, use_installed_runtime
from .test_workflow import calculate, select


def test_number_stays_reserved(tmp_path):
    p = project(tmp_path, True)
    old = p.draft("反应时间")
    p.reserve(old["id"], [])
    p.folder(old).rename(tmp_path / "moved")
    old.update(status="done", missing_folder=True)
    new = p.reserve(old["id"], [])
    assert new["serial"] == 2 and not new.get("missing_folder")
    assert not p.folder(old).exists()


def test_preview_is_checkpoint(tmp_path, monkeypatch):
    p = project(tmp_path, True)
    use_installed_runtime(monkeypatch, tmp_path)
    n = p.draft("反应时间")
    steps = n["plan"]["steps"]
    df = p.load(n["inputs"][0])[0]
    calculate(p, n)
    actual = artifacts.port(p, dict(run_id=n["id"], op_id=n["ops"][1]["id"]))
    assert dataio.preview(df, steps[:2]) == {k: actual[k] for k in ("rows", "sample")}
    assert dataio.preview_at(df, steps)["before"] == actual["sample"]


def test_saved_chain(tmp_path, monkeypatch):
    use_installed_runtime(monkeypatch, tmp_path)
    p = project(tmp_path, True)
    select(p, 1)
    n = p.draft("问卷")
    reference = calculate(p, n)
    ref = dict(run_id=n["id"], op_id=n["ops"][0]["id"])
    saved = datasets.save_dataset(p, ref, tmp_path / "after", "parquet")
    p.info["selected"] = [dict(path=saved["path"], key="")]
    child = p.draft("信度")
    assert "反向计分" not in [o["title"] for o in child["ops"]]
    assert p.context(child["inputs"])["datasets"][0]["completed"][0]["title"] == "反向计分"
    assert calculate(p, child)["Cronbach α"] == reference["Cronbach α"]


def test_dependencies_stop_at_materialized_operation(tmp_path):
    from .test_selection import fixture

    p = fixture(tmp_path)
    for run, source, op in (("b", "a", "正确/均值"), ("c", "b", "B")):
        n = p.node(run)
        n["inputs"][0]["source_ref"] = dict(run_id=source, op_id=op)
        n["ops"] = [dict(id=run.upper(), title=run, step={})]

    def dependent(oid):
        return set(context.build_context(p.info, dict(run_id="a", op_id=oid))["dependent_runs"])

    assert dependent("正确") == {"a", "b", "c"}
    assert dependent("正确/均值/检验") == {"a"}


def test_port_on_export_and_replay(tmp_path, monkeypatch):
    use_installed_runtime(monkeypatch, tmp_path)
    p = project(tmp_path, True)

    def source(op):
        if op["kind"] == "eq":
            return """checkpoint(pd.DataFrame({'x':[1]}))
checkpoint(pd.DataFrame({'x':[10]},index=pd.Index([2],name='case')), 'other')"""
        if op["kind"] in ("mean", "median"):
            return "checkpoint(tables[0].copy())"
        return "metrics.update(total=int(tables[0].x.sum()), label=str(tables[0].index.name))"

    monkeypatch.setattr(examples, "source_block", source)
    n = p.draft("提示")
    calculate(p, n)
    ref = dict(run_id=n["id"], op_id=n["ops"][0]["id"], port="other")
    child = p.draft("提示", "中位数", n["id"], True, ref=ref)
    vals = calculate(p, child)
    subprocess.run(
        [sys.executable, str(p.folder(child) / "analysis.py"), "--project", str(tmp_path)],
        cwd=tmp_path,
        check=True,
    )
    out = json.loads(next(tmp_path.glob("replay-*/output.json")).read_text("utf8"))
    assert vals == out["metrics"] == dict(total=10, label="case")
    other = dict(run_id=child["id"], op_id=child["ops"][1]["id"])
    artifacts.evict(p, 0)
    artifacts.restore(p, other, threading.Event())
    df = artifacts.frame(p, other)
    assert df.x.sum() == 10 and df.index.name == "case"
    grandchild = p.draft("提示", "中位数", child["id"], True, ref=other)
    assert grandchild["inherited"][ref["op_id"]]["source_run"] == n["id"]


def test_approval_keeps_custom_ids(tmp_path):
    p = project(tmp_path, True)
    p.agent.cfg.v["enabled"] = True
    p.agent.ask = lambda *args: dict(
        plan=dict(
            name="样本",
            cleaning="原始",
            focus="描述",
            summary="检查",
            steps=[dict(title="统计", why="探索", detail="描述")],
        )
    )
    n = p.draft("提示")
    before = n["ops"][0]["id"]
    p.edit(n["id"], n["plan"], "pending", n["revision"])
    assert n["ops"][0]["id"] == before


def test_different_populations(tmp_path, monkeypatch):
    from lab.comparison import compare_paths

    use_installed_runtime(monkeypatch, tmp_path)
    p = project(tmp_path, True)
    all_rows = p.draft("慢反应", "所有试次超过1500")
    correct = p.draft("慢反应", "只看正确试次超过1500", all_rows["id"])
    for n in (all_rows, correct):
        calculate(p, n)
    result = compare_paths(p.info, [dict(run_id=n["id"]) for n in (all_rows, correct)])
    assert result["warnings"] and not result["comparable_metrics"]
