import threading
import time

from lab.tasks import Tasks

from . import scenarios as examples
from .path_fixtures import project, use_installed_runtime


def test_partial_failure(tmp_path, monkeypatch):
    p = project(tmp_path, True)
    use_installed_runtime(monkeypatch, tmp_path)
    orig = examples.source_block
    monkeypatch.setattr(
        examples,
        "source_block",
        lambda op: (
            "import time\ntime.sleep(2)\nraise ValueError('third')"
            if op["kind"] == "ttest"
            else orig(op)
        ),
    )
    n = p.draft("提示")
    tasks = Tasks()
    tasks.submit(p, n["id"], [])
    until = time.time() + 25
    while (
        time.time() < until and n["status"] in ("running", "queued") and len(n.get("evidence", {})) < 2
    ):
        time.sleep(0.1)
    observed = n["status"]
    while tasks.pulse()["jobs"] and time.time() < until:
        time.sleep(0.1)
    assert observed == "running"
    assert len(n["evidence"]) == 2 and n["status"] == "failed" and not n.get("result")


def test_two_projects_same_ids(tmp_path, monkeypatch):
    tasks = Tasks()
    release = threading.Event()
    from lab.project import Project

    monkeypatch.setattr(Project, "run_reserved", lambda *_: release.wait(8))
    try:
        for name in ("a", "b"):
            path = tmp_path / name
            path.mkdir()
            p = project(path, True)
            n = p.draft("提示")
            n["id"] = "same"
            tasks.submit(p, "same", [])
        jobs = tasks.pulse()["jobs"]
        assert len(jobs) == 2 and len({j["task_id"] for j in jobs}) == 2
        assert tasks.cancel(jobs[0]["task_id"])
        assert sum(j["cancelling"] for j in tasks.pulse()["jobs"]) == 1
    finally:
        release.set()
