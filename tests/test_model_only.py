"""The demo must use the same model boundary as any other folder."""

import threading
from pathlib import Path

import httpx
import pytest

from lab import examples
from lab.agent import Agent, Settings
from lab.desktop import Bridge
from lab.project import Project

from .path_fixtures import use_installed_runtime


def test_offline_demo_has_no_synthetic_interactions(tmp_path, monkeypatch):
    bridge = Bridge(Settings(tmp_path))
    use_installed_runtime(monkeypatch, tmp_path)

    def unexpected(*args, **kwargs):
        pytest.fail("Opening and viewing must be offline")

    monkeypatch.setattr(httpx, "post", unexpected)
    state = bridge.call("open", {"demo": True})["data"]
    assert state["nodes"] == [] and state["selected"]
    assert bridge.call("inspect", {"file": state["selected"][0]})["ok"]
    for name, args in [
        ("suggest", {}),
        ("background", {}),
        ("design", {"question": "测试"}),
        ("draft", {"question": "测试"}),
    ]:
        r = bridge.call(name, args)
        assert not r["ok"] and "模型" in r["error"]
    assert not bridge._p.info["nodes"] and not bridge.pulse()["jobs"]


def test_real_contract_no_fallback_or_canned_suggestions(tmp_path, monkeypatch):
    examples.make(tmp_path)
    cfg = Settings(tmp_path / ".testing")
    cfg.v.update(enabled=True, model="test-model")
    agent = Agent(cfg)
    use_installed_runtime(monkeypatch, tmp_path)
    p = Project(tmp_path, agent)
    calls = []

    def respond(prompt, data):
        calls.append(prompt)
        if "编写本地探索脚本" in prompt:
            from .scenarios import probe_reply

            return probe_reply(data)
        if "items" in prompt:
            return {
                "items": [
                    dict(question="模型返回的问题", reason="原因", fields="字段", expected="输出")
                ]
            }
        if "设计一个" in prompt:
            return {
                "plan": dict(
                    name="来自模型",
                    engine="local",
                    method="mean",
                    summary="检查",
                    cleaning="原始",
                    focus="计划中的目标",
                    steps=[dict(title="取均值", detail="汇总", why="检查")],
                )
            }
        if "Python 主体" in prompt:
            return {"code": "metrics['实际行数']=len(tables[0])"}
        if "追问分类" in prompt:
            return {"intent": "explain", "answer": "模型对本步骤的答复"}
        raise RuntimeError("模型不可用")

    monkeypatch.setattr(agent, "ask", respond)
    assert p.suggest()[0]["question"] == "模型返回的问题"
    n = p.draft("与示例无关的问题")
    assert n["plan"]["engine"] == "ai"
    assert n["plan_model"] == "test-model"
    assert not any("Python 主体" in c for c in calls)
    p.run(n["id"], threading.Event(), lambda _: None, [])
    assert n["result"]["metrics"] == {"实际行数": 9600}
    assert not n["result"]["next"] and not n["result"]["interpretation"]
    assert n["code_model"] == "test-model"
    p.chat(n["id"], "如果不剔除异常值呢？")
    msg = n["messages"][-1]
    assert msg["intent"] == "explain" and msg["model"] == "test-model"
    assert msg["text"] == "模型对本步骤的答复"
    cfg.v["enabled"] = False
    with pytest.raises(ValueError, match="模型"):
        p.chat(n["id"], "换成小提琴图")
    assert n["messages"][-1] == msg
    assert Project(tmp_path, Agent(cfg)).node(n["id"])["result"] == n["result"]


def test_failed_model_does_not_invent_a_plan(tmp_path, monkeypatch):
    examples.make(tmp_path)
    cfg = Settings(tmp_path / ".testing")
    cfg.v.update(enabled=True, model="test")
    p = Project(tmp_path, Agent(cfg))
    monkeypatch.setattr(httpx, "post", lambda *a, **kw: httpx.Response(503))
    for action in (p.suggest, p.background, lambda: p.draft("提示是否有效")):
        with pytest.raises(RuntimeError, match="503"):
            action()
    assert not p.info["nodes"]


def test_no_domain_shortcuts():
    ui = Path("ui/src")
    text = "\n".join(path.read_text("utf8") for path in ui.glob("*.tsx"))
    for shortcut in (
        "改用中位数",
        "剔除极端值",
        "如果不剔除异常值呢",
        "换成小提琴图",
        "平均差值 (ms)",
        "本地示例",
    ):
        assert shortcut not in text
    assert not any(hasattr(examples, k) for k in ("suggestions", "source_block", "local_plan"))


def test_wrong_step_never_looks_like_a_model_message(tmp_path):
    from .path_fixtures import project

    p = project(tmp_path, True)
    n = p.draft("提问")
    p.agent.ask = lambda *args: {
        "intent": "branch",
        "through": "not-an-operation",
        "answer": "不应保存",
    }
    with pytest.raises(ValueError, match="步骤不存在"):
        p.chat(n["id"], "改这里")
    assert not n["messages"]


def test_old_presets_preserved_without_running_demo_code(tmp_path, monkeypatch):
    from .path_fixtures import project

    p = project(tmp_path, True)
    n = p.draft("旧问题")
    n["plan"].update(engine="local")
    from lab.paths import digest

    n["plan_hash"] = digest(n["plan"])
    p.persist()
    old = tmp_path / "示例项目" / "四类研究数据"
    old.mkdir(parents=True)
    sample = old / "已有记录.txt"
    sample.write_text("原件", encoding="utf8")
    bridge = Bridge(Settings(tmp_path))
    monkeypatch.setattr("lab.runner.prepare", lambda *args: None)
    assert bridge.call("open", {"demo": True})["data"]["root"] != str(old)
    assert sample.read_text("utf8") == "原件"
    with pytest.raises(ValueError, match="旧版预设"):
        p.reserve(n["id"], [])
    assert not n.get("folder")
