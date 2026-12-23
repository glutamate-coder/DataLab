import threading

from lab import artifacts

from .path_fixtures import project, use_installed_runtime
from .test_workflow import calculate


def case(tmp_path, monkeypatch):
    p = project(tmp_path, True)
    use_installed_runtime(monkeypatch, tmp_path)
    n = p.draft("反应时间")
    calculate(p, n)
    return p, n, dict(run_id=n["id"], op_id=n["ops"][1]["id"])


def test_cache_and_replay(tmp_path, monkeypatch):
    p, n, ref = case(tmp_path, monkeypatch)
    path = artifacts.file_for(p, ref)
    path.unlink()
    plan = artifacts.resolve(p, ref)
    assert plan["state"] == "replay_required" and len(plan["steps"]) == 1
    artifacts.restore(p, ref, threading.Event())
    assert len(artifacts.frame(p, ref)) == 48
    assert artifacts.evict(p, 0) > 0
    assert len(artifacts.resolve(p, ref)["steps"]) == 2
    p.info["paths"]["cache_budget"] = 0
    assert artifacts.resolve(p, ref)["state"] == "unavailable"


def test_stale_data(tmp_path, monkeypatch):
    p, n, ref = case(tmp_path, monkeypatch)
    artifacts.file_for(p, ref).write_bytes(b"invalid")
    (p.folder(n) / "uv.lock").unlink()
    assert artifacts.resolve(p, ref)["state"] == "unavailable"
    p.file(n["inputs"][0]["path"]).write_text("changed")
    assert artifacts.resolve(p, ref)["state"] == "unavailable"


def test_locked_artifact(tmp_path, monkeypatch):
    p, n, ref = case(tmp_path, monkeypatch)
    n["status"] = "running"
    artifacts.evict(p, 0)
    assert artifacts.file_for(p, ref).exists()


def test_reuse(tmp_path, monkeypatch):
    p, n, ref = case(tmp_path, monkeypatch)
    branch = p.draft(
        n["question"], "别的方法", n["id"], True, ref=dict(run_id=n["id"], op_id=n["ops"][0]["id"])
    )
    assert branch["prefix"][0]["id"] == n["ops"][0]["id"]
    assert calculate(p, branch)["W"] == 110
    assert branch["evidence"][branch["ops"][0]["id"]]["source_run"] == n["id"]
