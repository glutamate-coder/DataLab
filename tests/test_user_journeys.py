"""Recovered suggestions must still refer to exactly the same project and inputs."""

import json
import shutil

from lab.project import Project

from .path_fixtures import use_installed_runtime
from .scenarios import probe_reply, scripted_bridge
from .test_adaptive import plan
from .test_interactions import wait_finished


def test_reopen_after_exploration_is_bound_to_inputs(tmp_path, monkeypatch):
    root = tmp_path / "sales"
    root.mkdir()
    (root / "sales.csv").write_text("qty\n42\n87\n", "utf8")
    use_installed_runtime(monkeypatch, root)
    bridge = scripted_bridge(tmp_path / "settings")
    original = bridge._p = Project(root, bridge._agent)
    cfg = bridge._agent.cfg.v
    cfg.update(scope="full", url="https://example.invalid/endpoint-not-for-ui")
    observed = []

    def answer(prompt, payload):
        if "编写本地探索脚本" in prompt:
            return probe_reply(payload)
        if "items" in prompt:
            return {
                "items": [
                    {"question": "哪一项数量更高？", "fields": ["qty"], "evidence_ids": ["F1"]}
                ]
            }
        observed.append(payload["context"])
        return plan()

    bridge._agent.ask = answer
    task_id = bridge.call("explore")["data"]["task_id"]
    done = wait_finished(bridge, task_id)
    assert done["status"] == "done", done
    assert "_basis" not in done and "endpoint-not-for-ui" not in json.dumps(bridge.pulse())
    question = done["items"][0]["question"]

    def select_suggestion():
        return bridge.call(
            "design",
            {"instance": bridge._p.instance, "exploration_id": task_id, "question": question},
        )

    def rejected():
        result = select_suggestion()
        assert not result["ok"] and "失效" in result["error"]
        assert not observed and not bridge._p.info["nodes"]

    # Same name, bytes and timestamps cannot authorize a different project.
    other = tmp_path / "other"
    other.mkdir()
    shutil.copy2(root / "sales.csv", other / "sales.csv")
    bridge._p = Project(other, bridge._agent)
    rejected()

    resumed = bridge._p = Project(root, bridge._agent)
    assert resumed.instance != original.instance
    # Each field individually invalidates the old recommendations.
    resumed.info["background"].append({"text": "净额不含运费", "time": "2026-01-01"})
    rejected()
    resumed.info["background"].clear()
    resumed.info["dictionary"]["qty"] = "件"
    rejected()
    resumed.info["dictionary"].clear()
    cfg["model"] = "changed"
    rejected()
    cfg["model"] = "test-double"
    cfg["scope"] = "sample"
    rejected()
    cfg["scope"] = "full"

    result = select_suggestion()
    assert result["ok"], result
    node_id = result["data"]["id"]
    pulse = bridge.pulse()
    job = next(j for j in pulse["jobs"] + pulse["finished"] if j["id"] == node_id)
    assert wait_finished(bridge, job["task_id"])["status"] == "pending"
    node = resumed.node(node_id)
    assert node["local_only"] and node["findings"][0]["id"] == "F1"
    assert node["exploration_script"] == done["script"]
    assert len(observed) == 1 and "records" not in observed[0]["datasets"][0]
