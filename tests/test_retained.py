"""Temporary probe results become replayable history only on explicit retention."""

import copy
import json
import threading

import pytest

from lab import artifacts, dataio, probe, purge, recycle, runner
from lab.desktop import Bridge
from lab.project import uid
from lab.retained import retain

from .path_fixtures import project, use_installed_runtime
from .test_workflow import calculate, select


def csv_project(root):
    (root / "readings.csv").write_text("x\n1\n3\n8\n", encoding="utf8")
    return project(root)


def inputs(p):
    return [{**f, "sha": dataio.sha(p.file(f["path"]))} for f in p.info["selected"]]


def spec(code="metrics['m1'] = tables[0]['x'].mean()", field="x"):
    return {
        "purpose": "计算温度均值",
        "code": code,
        "measures": [{"key": "m1", "table": 0, "fields": [field], "label": "温度", "unit": "℃"}],
    }


def record(p):
    return {
        "id": uid(),
        "title": "温度检查",
        "question": "这批数据的典型温度是多少？",
        "model": "test",
        "inputs": inputs(p),
        "answer": "平均温度为 4 ℃。",
        "rounds": [
            {
                **spec(),
                "findings": [
                    {
                        "kind": "script",
                        "id": "F1",
                        "source": "readings.csv",
                        "key": "",
                        "fields": ["x"],
                        "rows": 3,
                        "unit": "℃",
                        "text": "温度 4 ℃",
                        "metrics": {"m1": 4},
                    }
                ],
            }
        ],
    }


def remove(p, node):
    params = {"scope": "run", "key": node["id"], "qid": node["qid"]}
    token = recycle.preview(p, params)["token"]
    recycle.delete(p, {**params, "token": token})
    return p.info["trash"][0]["id"]


def rerun(p, node):
    p.agent.ask = lambda *a, **kw: pytest.fail("复算不需要模型")
    fresh = p.run(node["id"], threading.Event(), lambda line: None, [])
    assert fresh["status"] == "done", fresh.get("error")
    assert fresh["result"]["metrics"] == node["result"]["metrics"]
    assert fresh["run_source"] == node["id"]
    assert fresh["local_only"]
    return fresh


def test_real_two_rounds_independent_scopes_save_once_and_replay(tmp_path, monkeypatch):
    p = csv_project(tmp_path)
    use_installed_runtime(monkeypatch, tmp_path)
    item = record(p)
    session = probe.Session(p, item["inputs"])
    first = spec("hidden = 9\nmetrics['m1']=np.array(tables[0].x.mean())\ntables[0]['x']=0")
    second = spec(
        "assert files[0] is None and not metrics and 'hidden' not in globals()\nscale=1\nmetrics['m1']=sum(scale * value for value in tables[0].x)"
    )
    second["purpose"] = "计算温度之和"
    assert session.run(first)
    assert session.run(second)
    item["rounds"] = session.rounds
    p.agent.cfg.v["enabled"] = False
    with monkeypatch.context() as m:
        for module, name in [
            (probe, "execute"),
            (runner, "prepare"),
            (runner, "execute"),
            (p.agent, "ask"),
        ]:
            m.setattr(module, name, lambda *a, **kw: pytest.fail("保存不能重新运行"))
        node = retain(p, item)
        assert retain(p, item) is node
    assert len(p.info["nodes"]) == 1 and len(node["ops"]) == 2
    assert list(node["result"]["metrics"].values()) == [4, 12]
    assert node["result"]["answer"] == item["answer"]
    assert node["local_only"] and not node["parent"]
    for op, expected in zip(node["ops"], [4, 12], strict=True):
        assert list(node["evidence"][op["id"]]["metrics"].values()) == [expected]
    folder = p.folder(node)
    for name in (
        "分析方案.md",
        "分析报告.md",
        "运行记录.txt",
        "analysis.py",
        "body.py",
        "uv.lock",
        "tables/table_1.csv",
        "tables/table_1.xlsx",
    ):
        assert (folder / name).stat().st_size > 10
    assert item["answer"] in (folder / "分析报告.md").read_text("utf8")
    assert json.loads((folder / "run.json").read_text("utf8"))["id"] == node["id"]
    reopened = project(tmp_path)
    assert reopened.snapshot()["slice"]["terminal"]
    live = retain(reopened, item)
    assert live["id"] == node["id"]
    again = rerun(reopened, live)
    assert again["branch"] == node["branch"] and again["serial"] == 2
    assert retain(reopened, item)["id"] == node["id"]
    assert reopened.info["current"] == node["id"]


def test_mat_source_is_available_only_as_native_input(tmp_path, monkeypatch):
    from scipy.io import savemat

    savemat(tmp_path / "sensor.mat", {"trace": [1, 2, 3, 4]})
    p = project(tmp_path)
    use_installed_runtime(monkeypatch, tmp_path)
    item = record(p)
    session = probe.Session(p, item["inputs"])
    plan = spec(
        "from scipy.io import loadmat\nmetrics['m1']=loadmat(files[0])[keys[0]].mean()", "trace"
    )
    assert session.run(plan)
    item["rounds"] = session.rounds
    node = retain(p, item)
    assert node["inputs"][0]["key"] == "trace"
    assert next(iter(node["result"]["metrics"].values())) == 2.5
    rerun(p, node)


def test_retain_reused_table_on_draft_and_replay_without_polluting_source(tmp_path, monkeypatch):
    p = project(tmp_path, True)
    use_installed_runtime(monkeypatch, tmp_path)
    select(p, 0)
    original = p.draft("比较提示")
    calculate(p, original)
    oid = original["ops"][0]["id"]
    ref = {"run_id": original["id"], "op_id": oid, "port": "rows"}
    baseline = copy.deepcopy(original)
    draft = p.draft("比较提示", parent=original["id"], reuse=True, ref=ref)
    item = record(p)
    item.update(at={"run_id": draft["id"]}, ref=ref, inputs=original["inputs"])
    session = probe.Session(p, item["inputs"], ref=ref)
    field = artifacts.port(p, ref)["columns"][0]
    assert session.run(
        spec("assert files[0] is None and keys[0]==''\nmetrics['m1']=len(tables[0])", field)
    )
    item["rounds"] = session.rounds
    node = retain(p, item)
    assert node["qid"] == draft["qid"] == original["qid"]
    assert node["parent"] == draft["id"] and node["reuse_ref"] == ref
    assert node["ops"][0]["id"] == oid and node["evidence"][oid]["source_run"] == original["id"]
    assert node["branch"] != original["branch"] and original == baseline
    assert next(iter(node["result"]["metrics"].values())) == artifacts.port(p, ref)["rows"]
    selected = {"run_id": original["id"], "op_id": oid}
    direct = retain(p, {**item, "id": uid(), "at": selected})
    assert direct["origin_at"] == selected and direct["parent"] == original["id"]
    assert direct["reuse_ref"] == ref and direct["ops"][0]["id"] == oid
    other = p.draft("另一问题", parent=original["id"], reuse=True, new=True, ref=ref)
    cross = retain(p, {**item, "id": uid(), "at": {"run_id": other["id"]}})
    assert cross["parent"] == other["id"] and cross["qid"] == other["qid"] != original["qid"]
    assert cross["ops"][0]["id"] == other["ops"][0]["id"] != oid
    assert cross["evidence"][cross["ops"][0]["id"]]["source_run"] == original["id"]
    assert original == baseline
    rerun(p, node)
    bad = copy.deepcopy(item)
    bad["id"] = uid()
    bad["rounds"][0]["ref_sha"] = "a" * 64
    with pytest.raises(ValueError, match="中间表"):
        retain(p, bad)
    remove(p, original)
    with pytest.raises(ValueError):
        retain(p, {**item, "id": uid()})


def test_draft_only_branch_keeps_question_but_never_invents_output(tmp_path):
    p = csv_project(tmp_path)
    origin = p.draft("测量温度")
    before = copy.deepcopy(origin)
    item = {**record(p), "at": {"run_id": origin["id"]}}
    node = retain(p, item)
    assert node["parent"] == origin["id"] and node["qid"] == origin["qid"]
    assert not node.get("prefix") and len(node["ops"]) == 1
    assert origin == before


def test_retain_bridge_requires_live_session_and_handles_delete(tmp_path):
    p = csv_project(tmp_path)
    bridge = Bridge(p.agent.cfg)
    bridge._p = p
    item = record(p)
    params = {"id": item["id"], "instance": p.instance}
    assert not bridge.call("retainExploration", params)["ok"]
    p.temporary.add(item)
    assert not bridge.call("retainExploration", {**params, "instance": "other"})["ok"]
    saved = bridge.call("retainExploration", {**params, "rounds": []})
    assert saved["ok"], saved
    assert bridge.call("retainExploration", params)["ok"] and len(p.info["nodes"]) == 1
    node = p.node(saved["data"]["current"])
    folder = p.folder(node)
    batch = remove(p, node)
    assert not bridge.call("retainExploration", params)["ok"]
    recycle.restore(p, batch)
    assert retain(p, item)["id"] == node["id"]
    batch = remove(p, node)
    purge.execute(p, batch, purge.preview(p, batch)["token"])
    assert not folder.exists() and p.file("readings.csv").exists()
    assert not bridge.call("retainExploration", params)["ok"]


def test_changed_inputs_or_bad_round_cannot_create_history(tmp_path):
    p = csv_project(tmp_path)
    item = record(p)
    for invalid in (
        {"id": "../bad"},
        {"id": 1122334455667788},
        {"rounds": []},
        {"rounds": [{**item["rounds"][0], "findings": []}]},
        {"rounds": [{**item["rounds"][0], "code": "metrics['m1']="}]},
        {"rounds": [{**item["rounds"][0], "code": "metrics['m1']=tables[0].x.iloc[0]"}]},
        {"rounds": [{**item["rounds"][0], "runtime_lock": "bad"}]},
    ):
        with pytest.raises(ValueError):
            retain(p, {**item, **invalid})
    p.file("readings.csv").write_text("x\n5\n")
    with pytest.raises(ValueError, match="变化"):
        retain(p, item)
    assert not p.info["nodes"] and not list(tmp_path.rglob("Run_*"))


def test_failed_commit_leaves_original_history_and_no_output(tmp_path, monkeypatch):
    p = csv_project(tmp_path)

    def failed():
        raise ValueError("其他窗口已更新项目")

    before = copy.deepcopy(p.info)
    monkeypatch.setattr(p, "persist", failed)
    with pytest.raises(ValueError, match="其他窗口"):
        retain(p, record(p))
    assert before == p.info
    assert not list(tmp_path.rglob("Run_*"))


def test_retention_rejects_incomplete_dependency_record_without_leaking_paths(tmp_path):
    p = csv_project(tmp_path)
    item = record(p)
    item["rounds"][0]["runtime_lock"] = dataio.sha(runner.BASE / "uv.lock")
    with pytest.raises(ValueError, match="运行环境"):
        retain(p, item)
    p.runtime.mkdir(exist_ok=True, parents=True)
    for filename in ("uv.lock", "pyproject.toml"):
        (p.runtime / filename).write_bytes((runner.BASE / filename).read_bytes())
    with pytest.raises(ValueError, match="环境记录不完整") as error:
        retain(p, item)
    assert str(tmp_path) not in str(error.value)
    assert not p.info["nodes"] and not list(tmp_path.rglob("Run_*"))
    (p.runtime / "approved.json").write_text("[]", encoding="utf8")
    assert retain(p, item)["lock"] == item["rounds"][0]["runtime_lock"]


def test_export_uses_record_language_and_preserves_observations(tmp_path):
    p = csv_project(tmp_path)
    p.agent.cfg.v["language"] = "en"
    item = record(p)
    node = retain(p, item)
    p.agent.cfg.v["language"] = "zh"
    assert node["language"] == "en" and node["question"] == item["question"]
    assert item["rounds"][0]["code"] in node["exploration_script"]
    assert "Round 1" in node["exploration_script"]
    folder = p.folder(node)
    text = (folder / "分析报告.md").read_text("utf8")
    assert text == runner.report_at(node, len(node["ops"]))
    assert "**Data preparation**" in (folder / "分析方案.md").read_text("utf8")
    for token in [
        "## Initial findings",
        "## Answer",
        "## Data quality and limitations",
        "## Follow-up questions",
        "Exploration metrics",
        "温度 (℃)",
        item["answer"],
        item["question"],
        item["rounds"][0]["purpose"],
    ]:
        assert token in text
    assert "## 回答" not in text
    assert "## Answer" not in runner.report_at(node, 0)
    node["plan"]["steps"][0]["risk"] = "样本量小"
    node["ops"][0]["step"]["risk"] = "样本量小"
    node["decisions"] = [{"after": 0, "question": "定义", "answer": "使用均值"}]
    node["roadmap"] = {"completed": [], "stages": [{"title": "步骤"}], "index": 0}
    node["references"] = [{"name": "资料", "location": "page 1", "version": "1234"}]
    node["project_facts"] = [{"question": "单位", "answer": "摄氏度"}]
    evidence = next(iter(node["evidence"].values()))
    evidence.update(before=3, ports={"rows": {"rows": 2, "columns": ["温度", "温度2"]}}, charts=[0])
    node["result"]["charts"] = [{"title": "分布", "static": False}]
    before = copy.deepcopy(node)
    text = runner.report_at(node, 1)
    assert before == node
    for token in [
        "Potential risk",
        "样本量小",
        "Confirmed",
        "定义",
        "Stage progress",
        "Current stage",
        "References",
        "Version 1234",
        "Project definition",
        "Interactive chart definition",
        "3 → 2 rows, 2 columns",
        "分布",
    ]:
        assert token in text
    assert "## 回答" in runner.report_at({**node, "language": "zh"}, 1)
    runner.legacy_report(folder, node)
    assert "## Results" in (folder / "分析报告.md").read_text("utf8")
