"""Regression coverage for editing, chart output and non-blocking exploration."""

import copy
import json
import threading
import time

import pytest

from lab.context import resolve_intent
from lab.project import Project

from .path_fixtures import use_installed_runtime
from .scenarios import probe_reply
from .test_parallel import setup
from .test_workflow import calculate


def wait_finished(bridge, task_id):
    until = time.monotonic() + 6
    while time.monotonic() < until:
        for item in bridge.pulse()["finished"]:
            if item["task_id"] == task_id:
                return item
        time.sleep(0.02)
    pytest.fail("后台任务未结束")


def test_explore_does_not_lock_or_follow_the_current_selection(tmp_path, monkeypatch):
    use_installed_runtime(monkeypatch, tmp_path)
    bridge, p = setup(tmp_path)
    waiting, release = threading.Event(), threading.Event()

    def ask(prompt, data):
        if "编写本地探索脚本" in prompt:
            return probe_reply(data)
        waiting.set()
        assert release.wait(5)
        return {"items": [{"question": data["datasets"][0]["name"]}]}

    p.agent.ask = ask
    first = p.files[0]["path"]
    result = bridge.call("explore", {"instance": p.instance})
    assert result["ok"], result
    try:
        assert waiting.wait(15)
        assert bridge.pulse()["jobs"][0]["exploring"]
        assert bridge.call("select", {"items": [{"path": p.files[1]["path"]}]})["ok"]
        assert bridge.call("state")["data"]["selected"][0]["path"] != first
        assert not p.info["nodes"]
    finally:
        release.set()
    item = wait_finished(bridge, result["data"]["task_id"])
    assert item["items"][0]["question"] == first.split("/")[-1]
    assert item["project_instance"] == p.instance


def test_cancel_exploration_drops_late_suggestions(tmp_path):
    bridge, p = setup(tmp_path)
    gate = threading.Event()
    p.agent.ask = lambda *_: gate.wait(5) and {"items": [{"question": "过期"}]}
    result = bridge.call("explore")
    assert result["ok"], result
    task = result["data"]["task_id"]
    try:
        assert bridge.cancel(task)
    finally:
        gate.set()
    item = wait_finished(bridge, task)
    assert item["status"] == "cancelled" and not item.get("items")
    assert not p.info["nodes"]


def test_exploration_uses_direction_and_keeps_valid_questions(tmp_path, monkeypatch):
    use_installed_runtime(monkeypatch, tmp_path)
    bridge, p = setup(tmp_path)

    def ask(prompt, data):
        if "编写本地探索脚本" in prompt:
            return probe_reply(data)
        return {
            "items": [
                {"question": "  "},
                {"question": data.get("direction", ""), "fields": ["correct", "rt_ms"]},
                {"question": "精度与速度有关吗？"},
            ]
        }

    p.agent.ask = ask
    task = bridge.call("explore", {"direction": "精度与速度有关吗？"})["data"]
    item = wait_finished(bridge, task["task_id"])
    assert item["status"] == "done", item
    assert item["items"] == [
        {"question": "精度与速度有关吗？", "fields": "correct、rt_ms", "reason": "", "expected": ""}
    ]


def test_exploration_reports_unusable_response_and_can_retry(tmp_path, monkeypatch):
    use_installed_runtime(monkeypatch, tmp_path)
    bridge, p = setup(tmp_path)
    replies = iter([{"items": [None]}, {"items": ["可以按组比较吗？"]}])
    p.agent.ask = lambda prompt, data: (
        probe_reply(data) if "编写本地探索脚本" in prompt else next(replies)
    )
    task = bridge.call("explore")["data"]
    failed = wait_finished(bridge, task["task_id"])
    assert failed["status"] == "failed" and failed["error"]
    task = bridge.call("explore")["data"]
    done = wait_finished(bridge, task["task_id"])
    assert done["status"] == "done" and done["items"][0]["question"] == "可以按组比较吗？"


def test_repeat_exploration_distinguishes_new_questions_from_identical_results(
    tmp_path, monkeypatch
):
    use_installed_runtime(monkeypatch, tmp_path)
    bridge, p = setup(tmp_path)
    p.agent.ask = lambda prompt, data: (
        probe_reply(data) if "编写本地探索脚本" in prompt else {"items": data["previous_questions"]}
    )
    task = bridge.call("explore", {"previous": ["是否有组间差异？"]})["data"]
    repeated = wait_finished(bridge, task["task_id"])
    assert repeated["status"] == "failed" and "上一批" in repeated["error"]


def test_redrawing_shared_chart_only_changes_selected_view(tmp_path, monkeypatch):
    from .scenarios import scripted_bridge
    from .test_selection import fixture

    bridge = scripted_bridge(tmp_path / "app")
    p = bridge._p = fixture(tmp_path)
    use_installed_runtime(monkeypatch, tmp_path)
    a, b = p.node("a"), p.node("b")
    a["result"]["charts"] = [
        {"title": "第一张", "traces": [{"type": "bar", "y": [2]}]},
        {"title": "第二张", "traces": [{"type": "bar", "y": [41]}]},
    ]
    b["evidence"] = {"正确": {"charts": [1], "source_run": "a"}}
    b["result"]["charts"] = [{"title": "新计算", "traces": [{"type": "bar", "y": [7]}]}]
    p.agent.ask = lambda *_: {"source": "chart(title, traces, dict(showlegend=False))"}
    args = {"id": "b", "source_run": "a", "request": "隐藏图例"}
    assert not bridge.call("redraw", {**args, "index": 0})["ok"]
    reply = bridge.call("redraw", {**args, "index": 1})
    assert reply["ok"], reply
    assert "variants" not in a
    chart = b["variants"][0]["chart"]
    assert chart["traces"] == [{"type": "bar", "y": [41]}]
    assert chart["layout"] == {"showlegend": False}
    assert b["result"]["charts"][0]["title"] == "新计算"


def test_manual_plan_can_be_saved_offline_and_forks_history(tmp_path):
    bridge, p = setup(tmp_path)
    n = p.draft("提示")
    p.agent.cfg.v["enabled"] = False
    plan = copy.deepcopy(n["plan"])
    plan["steps"] = [{"title": "统计样本", "detail": "按被试编号去重", "why": ""}]
    args = {"node_id": n["id"], "revision": n["revision"], "plan": plan, "instance": p.instance}
    response = bridge.call("manualPlan", args)
    assert response["ok"], response
    assert response["data"]["id"] == n["id"] and n["status"] == "draft"
    assert not bridge.call("manualPlan", args)["ok"]
    n.update(folder="分析结果/一", status="done", result={"answer": "旧结果"})
    original = copy.deepcopy(n)
    plan["steps"][0]["detail"] = "统计记录行数"
    plan["name"] = "不去重"
    args.update(revision=n["revision"], origin_at={"run_id": n["id"], "op_id": n["ops"][0]["id"]})
    result = bridge.call("manualPlan", args)
    assert result["ok"], result
    child = Project(tmp_path, p.agent).node(result["data"]["id"])
    assert child["parent"] == n["id"] and child["qid"] == n["qid"]
    assert not child.get("folder") and not child.get("result") and not child.get("blocks")
    assert child["ops"][0]["step"]["detail"] == "统计记录行数"
    assert child["plan"]["full_name"] == "不去重" and child["status"] == "draft"
    assert n == original
    with pytest.raises(ValueError, match="模型"):
        p.reserve(child["id"], [])


def test_chart_requests_and_layout_are_not_presets(tmp_path, monkeypatch):
    bridge, p = setup(tmp_path)
    use_installed_runtime(monkeypatch, tmp_path)
    n = p.draft("提示")
    at = {"run_id": n["id"]}
    reply = resolve_intent({"intent": "chart", "answer": "按字段重绘"}, at, p.info)
    assert reply["intent"] == "clarify" and "没有图表" in reply["answer"]
    n["plan"]["steps"] = [{"title": "统计", "detail": "分类数量", "why": "核对"}]
    p.edit(n["id"], n["plan"], "pending")
    p.agent.ask = lambda *_: {
        "code": (
            "counts=tables[0].condition.value_counts()\n"
            "chart('分组', [dict(type='pie', labels=counts.index, values=counts.values, "
            "hole=0.4)], layout=dict(showlegend=False))"
        )
    }
    calculate(p, n)
    figure = n["result"]["charts"][0]
    assert figure["traces"][0]["hole"] == 0.4 and not figure["layout"]["showlegend"]
    assert json.loads((p.folder(n) / "figures/chart_1.json").read_text("utf8")) == figure
    assert not bridge.call("variant", {"id": n["id"], "index": 0, "style": "bar"})["ok"]


def test_redraw_only_sends_layout_geometry_and_trace_structure():
    from lab.redraw import script_for
    from .ui_chart_layout import sample

    figure = sample()
    figure["layout"]["annotations"].append(
        dict(x=323.1234, y=124.5678, xref="x2", yref="y2", text="实测值", showarrow=False)
    )
    figure["layout"]["yaxis"]["tickvals"] = [123.456, 654.321]
    payload = {}

    class Capture:
        def ask(self, _, data):
            payload.update(data)
            return {"source": "chart(title, traces, layout)"}

    script_for(Capture(), figure, "防止重叠")
    layout = payload["layout_info"]
    assert layout["margin"]["b"] == 80
    assert layout["axes"]["xaxis2"] == {"domain": [0.575, 1], "title_chars": 2}
    assert layout["annotations"][2]["y"] == -0.23
    assert layout["annotations"][3]["yref"] == "y2"
    assert "y" not in layout["annotations"][3]
    assert payload["series"][1]["placement"] == {
        "xaxis": "x2",
        "yaxis": "y2",
        "textposition": "outside",
        "error_y": True,
    }
    body = json.dumps(payload, ensure_ascii=False)
    for private in (
        "实测值",
        "误差棒为",
        "323.1234",
        "124.5678",
        "123.456",
        "0.115562",
        "0.011438",
    ):
        assert private not in body


def test_redraw_runs_only_a_plot_script_with_saved_values(tmp_path, monkeypatch):
    bridge, p = setup(tmp_path)
    use_installed_runtime(monkeypatch, tmp_path)
    n = p.draft("提示")
    calculate(p, n)
    before = copy.deepcopy(n)
    original = n["result"]["charts"][0]
    folder = p.folder(n)
    saved = {
        name: (folder / name).read_bytes()
        for name in ("analysis.py", "body.py", "分析报告.md", "figures/chart_1.json")
    }
    # Neither the input file nor the old computation is needed for a chart edit.
    p.file(n["inputs"][0]["path"]).rename(tmp_path / "moved.csv")
    calls = []

    def draw(instruction, data):
        calls.append(data)
        return {"source": "chart('新图', [dict(type='violin', y=t['y']) for t in traces], layout)"}

    p.agent.ask = draw
    args = {"id": n["id"], "index": 0, "request": "换成小提琴图", "instance": p.instance}
    reply = bridge.call("redraw", args)
    assert reply["ok"], reply
    assert len(calls) == 1 and calls[0]["request"] == "换成小提琴图"
    assert "datasets" not in calls[0] and json.dumps(original["traces"][0]["y"]) not in json.dumps(
        calls
    )
    assert len(p.info["nodes"]) == 1
    assert {k: v for k, v in n.items() if k != "variants"} == before
    version = n["variants"][0]
    assert version["chart"]["traces"][0] == {"type": "violin", "y": original["traces"][0]["y"]}
    assert version["source"] and version["index"] == 0
    assert Project(tmp_path, p.agent).node(n["id"])["variants"] == [version]
    assert all((folder / name).read_bytes() == value for name, value in saved.items())
    assert not bridge.call("redraw", {**args, "index": -1})["ok"]
    assert not bridge.call("redraw", {**args, "source_run": "other"})["ok"]
    assert not bridge.call("redraw", {**args, "base": 2})["ok"]
    assert len(calls) == 1
    p.agent.ask = lambda *_: {"reason": "需要新数据"}
    denied = bridge.call("redraw", args)
    assert not denied["ok"] and "需要新数据" in denied["error"]
    p.agent.ask = lambda *_: {"source": "metrics['其他结果']=1\nchart('错误', traces, layout)"}
    assert not bridge.call("redraw", args)["ok"]
    assert n["variants"] == [version] and n["result"] == before["result"]


def test_chat_can_redraw_existing_chart_without_designing_a_branch(tmp_path, monkeypatch):
    bridge, p = setup(tmp_path)
    use_installed_runtime(monkeypatch, tmp_path)
    n = p.draft("提示")
    calculate(p, n)
    p.agent.ask = lambda *_: {"intent": "chart", "answer": "仅调整配色"}
    reply = bridge.call("chat", {"node_id": n["id"], "text": "仅调整配色"})
    assert reply["ok"], reply
    assert n["messages"][-1]["intent"] == "chart"
    assert len(p.info["nodes"]) == 1


def test_redraw_cannot_reuse_the_step_being_changed(tmp_path, monkeypatch):
    bridge, p = setup(tmp_path)
    use_installed_runtime(monkeypatch, tmp_path)
    n = p.draft("提示")
    calculate(p, n)
    first, second, _ = n["ops"]
    revised = p.draft("提示", "重绘", n["id"], change_op=second["id"])
    assert revised["reuse_ref"]["op_id"] == first["id"]
    assert revised["diff"]["shared"] == 1
    assert second["id"] not in [op["id"] for op in revised["ops"]]

    # The draft may either retain that input or explicitly expand it for editing.
    plan = copy.deepcopy(revised["plan"])
    args = {"node_id": revised["id"], "plan": plan, "revision": revised["revision"]}
    assert bridge.call("manualPlan", args)["ok"]
    assert revised["reuse_ref"]["op_id"] == first["id"]
    plan["steps"].insert(0, n["plan"]["steps"][0])
    args.update(from_root=True, revision=revised["revision"])
    assert bridge.call("manualPlan", args)["ok"]
    assert (
        not revised["reuse"] and not revised.get("inherited") and not revised.get("prefix_blocks")
    )
    assert revised["diff"]["shared"] == 0
    assert calculate(p, revised) == n["result"]["metrics"]
