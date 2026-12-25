"""Only a verified rendering can become a layout-only chart revision."""

import copy
import json
import threading

import pytest

from lab import redraw
from lab.project import Project

from .path_fixtures import use_installed_runtime
from .scenarios import scripted_bridge
from .test_selection import fixture


def chart_project(tmp_path):
    bridge = scripted_bridge(tmp_path / "app")
    p = bridge._p = fixture(tmp_path)
    node = p.node("a")
    chart = dict(
        title="PRIVATE project",
        traces=[
            dict(
                type="scatter",
                name="PRIVATE series",
                x=[222.345],
                y=[343.987],
                text=["PRIVATE label"],
                customdata=[["PRIVATE observation"]],
                error_y=dict(type="data", array=[0.08881]),
                mode="markers+text",
            )
        ],
        layout=dict(
            margin=dict(b=20),
            xaxis=dict(title=dict(text="PRIVATE unit"), range=[-421.365, 611.432]),
            annotations=[
                dict(text="PRIVATE note", xref="x", yref="y", x=422.781, y=823.567, showarrow=False)
            ],
        ),
    )
    node["result"]["charts"] = [chart]
    p.persist()
    args = dict(
        instance=p.instance,
        id="a",
        source_run="a",
        index=0,
        base=0,
        width=480,
        height=300,
        issues=[
            dict(
                kind="point",
                other="annotation",
                trace=0,
                index=0,
                otherIndex=0,
                pixels=8.2,
                text="PRIVATE leaked label",
                axis="xaxis",
                otherAxis="PRIVATE bogus axis",
            ),
            dict(kind="annotation", edge="top", pixels=3, index=0),
            dict(kind="point", other="marker", pixels=5, otherTrace=0),
            dict(kind="PRIVATE raw diagnostic", other="point"),
        ],
    )
    return bridge, p, node, args


@pytest.mark.parametrize("action", ["redraw", "repairChart"])
def test_chart_request_retains_owner_across_project_switches(tmp_path, monkeypatch, action):
    left, right = tmp_path / "left", tmp_path / "right"
    left.mkdir()
    right.mkdir()
    bridge, p, node, args = chart_project(left)
    fixture(right)  # Same node IDs, separate project.
    layouts = bridge._layouts
    target = right
    bridge._choose = lambda *a, **k: [str(target)]
    started, release = threading.Event(), threading.Event()
    replies = []

    def answer(prompt, data):
        started.set()
        assert release.wait(8)
        return {"source": "layout['margin']['b']=89\nchart(title,traces,layout)"}

    def render(runtime, figure, source):
        result = copy.deepcopy(figure)
        result["layout"]["margin"]["b"] = 89
        return result

    p.agent.ask = answer
    monkeypatch.setattr(redraw, "render", render)
    args.update(request="调整下边距", manual=True)
    thread = threading.Thread(target=lambda: replies.append(bridge.call(action, args)))
    thread.start()
    try:
        assert started.wait(3), replies
        assert bridge.call("open")["ok"] and bridge._p.root == right
        assert bridge._tasks.project_at(left) is p
        target = left
        assert bridge.call("open")["ok"] and bridge._p is p
        assert bridge._layouts is layouts
        assert bridge.call("dictionary", dict(instance=p.instance, name="x", value="edited"))["ok"]
        target = right
        assert bridge.call("open")["ok"] and bridge._p.root == right
        assert thread.is_alive()
    finally:
        release.set()
        thread.join(3)
    assert replies[0]["ok"], replies
    result = replies[0]["data"]
    if action == "redraw":
        assert result["version_number"] == 1
        assert ("a", "a", 0, 1) in layouts.drawn
    else:
        assert not node.get("variants")
        assert bridge._tasks.project_at(left) is p
        accept = dict(instance=p.instance, token=result["token"])
        assert not bridge.call("acceptChartRepair", dict(accept, instance=bridge._p.instance))["ok"]
        saved = bridge.call("acceptChartRepair", accept)
        assert saved["ok"] and saved["data"]["instance"] == p.instance
    assert bridge.pulse()["active_requests"] == 0
    assert bridge._tasks.project_at(left) is None
    assert bridge._p.root == right and not bridge._p.node("a").get("variants")
    saved = Project(left, p.agent)
    assert saved.info["dictionary"]["x"] == "edited"
    assert saved.node("a")["variants"][0]["chart"]["layout"]["margin"]["b"] == 89


def test_private_two_phase_repair_runs_only_a_chart(tmp_path, monkeypatch):
    bridge, p, node, args = chart_project(tmp_path)
    use_installed_runtime(monkeypatch, tmp_path)
    calls = []
    script = "layout['margin']['b']=89\nchart(title,traces,layout)"

    def answer(prompt, data):
        calls.append(data)
        return {"source": script}

    p.agent.ask = answer
    old = copy.deepcopy(node)
    assert not bridge.call("repairChart", args)["ok"]  # Existing project/view
    assert not calls
    result = bridge.call("repairChart", dict(args, manual=True))
    assert result["ok"], result
    candidate = result["data"]
    assert node == old and set(candidate) == {"token", "chart"}
    assert candidate["chart"]["layout"]["margin"]["b"] == 89
    assert len(calls) == 1
    assert calls[0]["environment"]["installed_packages"] == {}
    body = json.dumps(calls[0], ensure_ascii=False)
    for excluded in (
        "PRIVATE",
        "222.345",
        "343.987",
        "0.08881",
        "421.365",
        "611.432",
        "422.781",
        "823.567",
    ):
        assert excluded not in body
    assert calls[0]["issues"] == [
        dict(
            kind="point", other="annotation", trace=0, index=0, otherIndex=0, pixels=9, axis="xaxis"
        ),
        dict(kind="annotation", edge="top", pixels=3, index=0),
        dict(kind="point", other="marker", pixels=5, otherTrace=0),
    ]
    assert not bridge.call("repairChart", dict(args, manual=True))["ok"] and len(calls) == 1
    # Neither supplied source nor a tampered response may be installed.
    candidate["chart"]["title"] = "forged"
    acceptance = dict(
        instance=p.instance, token=candidate["token"], source="forged", chart=candidate["chart"]
    )
    assert not bridge.call("acceptChartRepair", dict(acceptance, instance="wrong"))["ok"]
    saved = bridge.call("acceptChartRepair", acceptance)
    assert saved["ok"] and saved["data"]["instance"] == p.instance, saved
    assert not bridge.call("acceptChartRepair", acceptance)["ok"]
    version = node["variants"][0]
    assert version["source"] == script and version["auto_layout"] and version["base"] == 0
    assert version["chart"]["title"] == old["result"]["charts"][0]["title"]
    assert {k: v for k, v in node.items() if k != "variants"} == old
    assert not bridge.call("repairChart", dict(args, manual=True, base=1))["ok"] and len(calls) == 1
    assert Project(tmp_path, p.agent).node("a")["variants"] == node["variants"]


def test_only_new_runs_and_manual_redraws_are_eligible(tmp_path, monkeypatch):
    bridge, p, node, args = chart_project(tmp_path)
    calls = []

    def answer(prompt, data):
        calls.append(prompt)
        return {"source": "chart(title,traces,layout)"}

    def render(_, figure, source):
        chart = copy.deepcopy(figure)
        chart["layout"]["height"] = 300 + len(calls)
        return chart

    p.agent.ask = answer
    monkeypatch.setattr(redraw, "render", render)
    monkeypatch.setattr(bridge._tasks, "submit", lambda *_: {"id": "a"})
    assert bridge.call("run", dict(id="a", approved=[]))["ok"]
    shared = p.node("b")
    shared["evidence"] = {"正确": {"charts": [0], "source_run": "a"}}
    assert not bridge.call("repairChart", dict(args, id="b"))["ok"]
    assert not bridge.call("repairChart", dict(args, issues=[]))["ok"]
    assert not bridge.call("repairChart", dict(args, width=0))["ok"]
    assert not bridge.call("repairChart", dict(args, instance="wrong"))["ok"]
    p.agent.cfg.v["enabled"] = False
    assert not bridge.call("repairChart", args)["ok"] and not calls
    p.agent.cfg.v["enabled"] = True
    result = bridge.call("repairChart", args)
    assert result["ok"], result
    token = dict(instance=p.instance, token=result["data"]["token"])
    assert bridge.call("discardChartRepair", token)["ok"]
    assert not bridge.call("acceptChartRepair", token)["ok"]
    assert "variants" not in node and not bridge.call("repairChart", args)["ok"]
    assert bridge.call("redraw", dict(args, id="b", request="调整图例"))["ok"]
    assert not bridge.call("repairChart", dict(args, id="b", base=0))["ok"]
    candidate = bridge.call("repairChart", dict(args, id="b", base=1))
    assert candidate["ok"], candidate
    assert bridge.call("redraw", dict(args, id="b", base=1, request="改用横排"))["ok"]
    assert not bridge.call(
        "acceptChartRepair", dict(instance=p.instance, token=candidate["data"]["token"])
    )["ok"]
    assert "variants" not in node and len(shared["variants"]) == 2
    assert len(calls) == 4


def test_inflight_repair_does_not_block_ui_or_charge_twice(tmp_path, monkeypatch):
    bridge, p, node, args = chart_project(tmp_path)
    args["manual"] = True
    started, release = threading.Event(), threading.Event()

    def answer(*_):
        started.set()
        assert release.wait(10)
        return {"reason": "无法调整"}

    p.agent.ask = answer
    done = []
    worker = threading.Thread(target=lambda: done.append(bridge.call("repairChart", args)))
    worker.start()
    try:
        assert started.wait(3)
        assert bridge.call("state")["ok"]
        assert not bridge.call("repairChart", args)["ok"]
        assert worker.is_alive()
    finally:
        release.set()
        worker.join(5)
    assert not done[0]["ok"] and "variants" not in node


@pytest.mark.parametrize(
    "change",
    [
        lambda c: c["traces"][0].update(y=[3]),
        lambda c: c["traces"][0].update(error_y=None),
        lambda c: c["traces"][0].update(visible=False),
        lambda c: c["traces"][0].update(type="bar"),
        lambda c: c["layout"]["xaxis"].update(range=[0, 1]),
        lambda c: c["layout"]["annotations"][0].update(text="wrong"),
        lambda c: c["layout"]["annotations"][0].update(y=1),
    ],
)
def test_never_accepts_changed_data(tmp_path, monkeypatch, change):
    bridge, p, node, args = chart_project(tmp_path)
    p.agent.ask = lambda *_: {"source": "chart(title,traces,layout)"}
    chart = copy.deepcopy(node["result"]["charts"][0])
    change(chart)
    monkeypatch.setattr(redraw, "render", lambda *_: chart)
    result = bridge.call("repairChart", dict(args, manual=True))
    assert not result["ok"] and "variants" not in node and not bridge._layouts.pending


def test_geometry_only_permits_wrapping_and_moving_colorbars_without_changing_data():
    original = {
        "title": "标题",
        "traces": [
            {"type": "heatmap", "z": [[1, 2], [3, 4]], "colorbar": {"title": "强度"}},
            {"type": "scatter", "text": ["设备A", "设备B"], "marker": {"color": [123, 456]}},
        ],
        "layout": {
            "xaxis": {"title": "采样点", "range": [0, 2]},
            "annotations": [dict(x=0.5, y=-0.2, xref="paper", yref="paper", text="底部说明")],
        },
    }
    before = copy.deepcopy(original)
    changed = copy.deepcopy(original)
    changed["traces"][0]["colorbar"].update(
        x=1.25, orientation="h", title={"text": "强<br>度", "font": {"size": 13}}
    )
    changed["traces"][1]["marker"]["colorbar"] = {"x": 1.3, "len": 0.75}
    changed["traces"][1].update(textposition=["top left", "bottom right"])
    changed["layout"]["xaxis"].update(title={"text": "采样点", "standoff": 12}, automargin=True)
    changed["layout"]["annotations"][0].update(y=-0.35, text="底部<br>说明")
    changed["layout"]["coloraxis"] = {"colorbar": {"y": -0.05}}
    assert redraw._content(changed) == redraw._content(original)
    assert original == before
    changed["traces"][1]["marker"]["color"] = [123, 777]
    assert redraw._content(changed) != redraw._content(original)


def test_layout_save_failure_rolls_back_preview(tmp_path, monkeypatch):
    bridge, p, node, args = chart_project(tmp_path)
    p.agent.ask = lambda *_: {"source": "chart(title,traces,layout)"}

    def render(_, figure, source):
        result = copy.deepcopy(figure)
        result["layout"]["height"] = 465
        return result

    monkeypatch.setattr(redraw, "render", render)
    pending = bridge.call("repairChart", dict(args, manual=True))
    assert pending["ok"]

    def fail():
        raise OSError("只读")

    monkeypatch.setattr(p, "persist", fail)
    result = bridge.call(
        "acceptChartRepair", dict(instance=p.instance, token=pending["data"]["token"])
    )
    assert not result["ok"] and "variants" not in node


def test_word_wrap_can_replace_a_space_in_notes_but_not_values_or_data(tmp_path):
    _, _, node, _ = chart_project(tmp_path)
    original = node["result"]["charts"][0]
    updated = copy.deepcopy(original)
    note = updated["layout"]["annotations"][0]
    note["text"] = "PRIVATE<br>note"
    assert redraw._same_content(original, updated)
    note["text"] = "PRIVATE<br>note2"
    assert not redraw._same_content(original, updated)
    note["text"] = "PRIVATE<br>note"
    updated["traces"][0]["y"][0] += 1
    assert not redraw._same_content(original, updated)
