import threading
import time
from pathlib import Path
from types import MethodType

import pytest

from lab import examples, runner, sandbox
from lab.project import Project
from lab.tasks import CodeTimer, estimate

from .scenarios import scripted_bridge
from .test_selection import fixture


@pytest.mark.parametrize("action", ["ping", "background", "explainComparison"])
def test_browse_during_model_call_uses_original_settings(tmp_path, action):
    left, right = tmp_path / "left", tmp_path / "right"
    left.mkdir()
    right.mkdir()
    bridge = scripted_bridge(tmp_path / "app")
    p = bridge._p = fixture(left)
    p.agent = bridge._agent
    fixture(right)
    bridge._choose = lambda *a, **k: [str(right)]
    started, release = threading.Event(), threading.Event()
    replies, seen = [], []

    def answer(agent, prompt, data, *args):
        started.set()
        assert release.wait(8)
        seen.append(agent.cfg.v["model"])
        return {"ok": True} if action == "ping" else {"text": "已确认"}

    p.agent.ask = MethodType(answer, p.agent)
    args = dict(
        instance=p.instance,
        draft="原始背景",
        selections=[dict(run_id=i, op_id="正确") for i in ("a", "b")],
    )
    thread = threading.Thread(target=lambda: replies.append(bridge.call(action, args)))
    thread.start()
    try:
        assert started.wait(3), replies
        assert bridge.pulse()["active_requests"] == 1
        if action != "ping":
            assert bridge._tasks.project_at(left) is p
        assert bridge.call("state", {"instance": p.instance})["ok"]
        bridge._cfg.v["model"] = "changed"
        assert bridge.call("open")["ok"] and bridge._p.root == right
        assert thread.is_alive()
    finally:
        release.set()
        thread.join(3)
    assert replies[0]["ok"], replies
    assert seen == ["test-double"]
    assert bridge._p.root == right
    assert bridge.pulse()["active_requests"] == 0
    assert bridge._tasks.project_at(left) is None
    if action != "ping":
        assert not bridge.call(action, args)["ok"]


def test_timer_excludes_model_and_export():
    stamp = [70]
    timer = CodeTimer(lambda: stamp[0])
    assert timer.progress(8)["elapsed"] is None
    stamp[0] += 30
    with timer.measure():
        stamp[0] += 3
        assert timer.progress(8)["remaining"] == 5
        stamp[0] += 10
        assert timer.progress(8)["remaining"] is None
    stamp[0] += 90
    assert timer.progress(8)["elapsed"] is None
    assert timer.progress(8)["seconds"] == 13


def setup(tmp_path):
    examples.make(tmp_path)
    b = scripted_bridge(tmp_path / "app")
    p = b._p = Project(tmp_path, b._agent)
    return b, p


def test_parallel_and_isolated_folders(tmp_path, monkeypatch):
    bridge, p = setup(tmp_path)
    calls = threading.Barrier(4, timeout=50)
    monkeypatch.setattr(runner, "prepare", lambda *a, **k: None)
    p.runtime = Path("runtime").resolve()
    # Point at the developer venv without installing any user dependencies.
    monkeypatch.setattr(runner, "select_environment", lambda *a, **k: tmp_path / "environment")
    env = tmp_path / "environment"
    env.mkdir()
    for name in ["pyproject.toml", "uv.lock"]:
        (env / name).write_bytes((p.runtime / name).read_bytes())
    (env / "approved.json").write_text("[]")
    original = runner.isolation
    monkeypatch.setattr(runner, "isolation", lambda path, cancel: original(p.runtime, cancel))
    original_launch = sandbox.launch
    intervals = []

    def launch(*a, **kw):
        calls.wait()
        start = time.monotonic()
        try:
            return original_launch(*a, **kw)
        finally:
            intervals.append((start, time.monotonic()))

    monkeypatch.setattr("lab.sandbox.launch", launch)
    a = p.draft("提示是否有效")
    b = p.draft(a["question"], "别的方法", a["id"])
    assert len(a["options"]) == len(b["options"]) == 1
    d = p.draft("改用中位数", request="改用中位数")
    e = p.draft("取消这个任务")
    nodes = [a, b, d, e]
    for node in nodes:
        resp = bridge.call("run", {"id": node["id"], "approved": []})
        assert resp["ok"], resp
    assert not bridge.call("run", {"id": a["id"], "approved": []})["ok"]
    assert len(bridge.pulse()["jobs"]) == 4
    c = bridge.call("draft", {"question": "继续提问"})["data"]
    deadline = time.monotonic() + 90
    # The cancellation token belongs to just one interpreter, even during overlapping runs.
    while time.monotonic() < deadline:
        jobs = bridge.pulse()["jobs"]
        if len(jobs) == 4 and all(j["elapsed"] is not None for j in jobs) and calls.n_waiting == 0:
            assert all(j["estimate"] for j in jobs)
            assert bridge.cancel(e["id"])
            break
        time.sleep(0.02)
    while bridge.pulse()["jobs"] and time.monotonic() < deadline:
        time.sleep(0.12)
    assert p.info["current"] == c["id"]
    assert a["status"] == b["status"] == "done", (a.get("error"), b.get("error"))
    assert d["status"] == "done", d.get("error")
    assert e["status"] == "cancelled" and not e.get("result")
    assert len(intervals) == 4 and max(x[0] for x in intervals) < min(x[1] for x in intervals)
    assert len({x["folder"] for x in nodes}) == 4
    assert len(bridge.pulse()["finished"]) == 4
    assert a["code_seconds"] > 0 and b["code_seconds"] > 0
    assert a["result"]["metrics"]["配对人数"] == 48
    assert b["result"]["metrics"]["W"] == 110
    new = Project(tmp_path, bridge._agent)
    assert new.node(b["id"])["status"] == "done"


def test_single_plan_and_short_names(tmp_path):
    bridge, p = setup(tmp_path)
    p.agent.cfg.v["enabled"] = True

    def ask(prompt, data):
        assert "设计一个" in prompt and "备选方案" in prompt
        return {
            "plans": [
                dict(
                    name="配对分析：" + "特别长的中文标题" * 9,
                    cleaning="仅正确试次，" + "说明" * 20,
                    summary="比较组内差异",
                    focus="差值",
                    steps=[dict(title="筛选记录", why="测试", detail="A")],
                ),
                {},
            ]
        }

    p.agent.ask = ask
    node = p.draft("很长的用户问题" * 10)
    assert len(node["options"]) == 1 and node["plan"]["name"] == "配对分析"
    assert len(node["plan"]["question_title"]) <= 16 and len(node["plan"]["cleaning_title"]) <= 12
    assert len(node["plan"]["cleaning"]) > 20 and len(node["plan"]["full_name"]) > 20


def test_questions_can_finish_out_of_order(tmp_path):
    bridge, p = setup(tmp_path)
    p.agent.cfg.v["enabled"] = True
    slow = threading.Event()
    fast = threading.Event()
    release = threading.Event()

    def ask(instruction, data):
        if data["question"] == "第一个问题":
            slow.set()
            assert release.wait(20)
        else:
            fast.set()
        return {
            "plan": dict(
                name="配对检验",
                summary="比较差值",
                focus="差值",
                cleaning="正确试次",
                steps=[dict(title="核对配对", detail="按人汇总", why="防止重复计算")],
            )
        }

    p.agent.ask = ask
    first = bridge.call("design", {"question": "第一个问题"})["data"]["id"]
    assert slow.wait(10)
    try:
        assert not bridge.call("run", {"id": first, "approved": []})["ok"]
        second = bridge.call("design", {"question": "第二个问题"})["data"]["id"]
        assert fast.wait(10)
        deadline = time.monotonic() + 10
        while p.node(second)["status"] == "planning" and time.monotonic() < deadline:
            time.sleep(0.02)
        assert p.node(second)["status"] == "pending"
        assert p.node(first)["status"] == "planning"
        assert p.node(first)["qid"] != p.node(second)["qid"]
        assert all(j["elapsed"] is None for j in bridge.pulse()["jobs"])
    finally:
        release.set()
    deadline = time.monotonic() + 10
    while bridge.pulse()["jobs"] and time.monotonic() < deadline:
        time.sleep(0.02)
    assert p.node(first)["status"] == "pending"
    assert p.info["current"] == second
    assert all(not x.get("folder") for x in p.info["nodes"])


def test_environment_selection_and_duration_history(tmp_path):
    _, p = setup(tmp_path)
    pending = p.draft("提示是否有效")
    assert estimate(p, pending)[1] == "首次粗估"
    for seconds in [3, 4, 45]:
        p.info["nodes"].append({**pending, "status": "done", "code_attempts": [1, seconds]})
    p.info["nodes"].append({**pending, "status": "done", "inputs": [], "code_attempts": [180]})
    assert estimate(p, pending) == (4, "相同输入和方法")
    assert runner.select_environment(p.runtime, []) == p.runtime
    a = runner.select_environment(p.runtime, ["patsy", "plotnine"])
    assert a == runner.select_environment(p.runtime, ["plotnine", "patsy"])
    assert a != p.runtime and a != runner.select_environment(p.runtime, ["patsy==1.0"])
