import copy
import json
from pathlib import Path

import pytest

from lab import artifacts, context, datasets, history

from .path_fixtures import project
from .test_artifacts import case
from .test_recycle import client, remove
from .test_workflow import calculate


def run(p):
    n = p.reserve(p.draft("反应时间")["id"], [])
    n["status"] = "done"
    folder = p.folder(n)
    for name in [
        "analysis.py",
        "body.py",
        "分析报告.md",
        "figures/chart_1.json",
        "tables/table_1.csv",
        "运行记录.txt",
    ]:
        path = folder / name
        path.parent.mkdir(exist_ok=True)
        path.write_text("test", encoding="utf8")
    (folder / "run.json").write_text(json.dumps(n), encoding="utf8")
    p.persist()
    return n


def purge(call, batch):
    preview = call("previewPurge", id=batch)
    return call("purgeHistory", id=batch, token=preview["token"])


def test_purge_preserves_inputs_manual_files_and_other_batches(tmp_path):
    p = project(tmp_path, True)
    call = client(p)
    first, other = run(p), run(p)
    data = p.file(first["inputs"][0]["path"])
    before = data.read_bytes()
    folder = p.folder(first)
    extra = folder / "notes.txt"
    extra.write_text("mine")
    (folder / "tables/table_99.csv").write_text("added by user")
    first["result"] = dict(tables=[{"file": "table_1.csv"}], charts=[{}])
    first["inputs"].append({"path": first["folder"] + "/tables/table_1.csv"})
    batch = remove(call, "question", "Q01")["trash"][0]["id"]
    other_batch = remove(call, "question", "Q02", "Q02")["trash"][0]["id"]
    preview = call("previewPurge", id=batch)
    assert preview["bytes"] > 0 and preview["count"] == 1
    assert (folder / "analysis.py").exists()
    state = purge(call, batch)
    assert [b["id"] for b in state["trash"]] == [other_batch]
    assert not (folder / "analysis.py").exists() and not (folder / "figures").exists()
    assert extra.read_text() == "mine" and data.read_bytes() == before
    assert (folder / "tables/table_1.csv").exists()
    assert (folder / "tables/table_99.csv").read_text() == "added by user"
    assert (p.folder(other) / "analysis.py").exists()
    with pytest.raises(ValueError):
        call("restoreHistory", id=batch)
    call = client(project(tmp_path))
    assert call("restoreHistory", id=other_batch)["nodes"][0]["id"] == other["id"]


def test_purge_real_run_and_cache_with_surviving_draft(tmp_path, monkeypatch):
    p, n, ref = case(tmp_path, monkeypatch)
    shared = dict(run_id=n["id"], op_id=n["ops"][0]["id"])
    draft = p.draft("继续", "别的方法", n["id"], True, new=True, ref=shared)
    saved = datasets.save_dataset(p, ref, tmp_path / "saved", "parquet")
    private = p.base / "checkpoints" / (artifacts.port(p, ref)["sha"] + ".parquet")
    keep = artifacts.file_for(p, shared)
    batch = remove(client(p), "question", "Q01")["trash"][0]["id"]
    state = purge(client(p), batch)
    assert state["trash"] == [] and not p.folder(n).exists()
    assert not private.exists() and keep.exists()
    assert (tmp_path / saved["path"]).exists()
    assert "retained" not in state
    p = project(tmp_path)
    assert len(context.completed_steps(p.info, ref)) == 2
    source = p.source(n["id"])
    assert not {"blocks", "messages", "log", "plan"}.intersection(source)
    child = p.node(draft["id"])
    p.edit(child["id"], child["plan"], "pending", child["revision"])
    assert calculate(p, child)["W"] == 110
    remove(client(p), "question", "Q02", "Q02")
    purge(client(p), "all")
    assert not keep.exists() and (tmp_path / saved["path"]).exists()
    assert len(context.completed_steps(p.info, ref)) == 2
    assert p.draft("新问题")["qid"] == "Q03"


def test_shared_outputs_of_restorable_branch_are_reclaimed_last(tmp_path):
    p = project(tmp_path, True)
    a, b = run(p), run(p)
    a["result"] = dict(
        tables=[{"file": "table_1.csv"}], charts=[{"title": "共用图"}, {"title": "私有图"}]
    )
    (p.folder(a) / "figures/chart_2.json").write_text("private")
    b["evidence"] = {"x": dict(source_run=a["id"], charts=[0], tables=[0])}
    call = client(p)
    one = remove(call, "run", a["id"])["trash"][0]["id"]
    two = remove(call, "run", b["id"], "Q02")["trash"][0]["id"]
    purge(call, one)
    assert not (p.folder(a) / "figures/chart_2.json").exists()
    assert not (p.folder(a) / "analysis.py").exists()
    assert (p.folder(a) / "figures/chart_1.json").exists()
    assert (p.folder(a) / "tables/table_1.csv").exists()
    p = project(tmp_path)
    call = client(p)
    state = call("restoreHistory", id=two)
    assert state["sources"][a["id"]]["result"]["charts"] == [{"title": "共用图"}, None]
    remove(call, "run", b["id"], "Q02")
    purge(call, "all")
    assert not p.folder(a).exists() and not p.folder(b).exists()
    assert not p.info.get("retained")


def test_stale_missing_token_and_failed_commit_cannot_delete_files(tmp_path, monkeypatch):
    p = project(tmp_path, True)
    n = run(p)
    call = client(p)
    batch = remove(call, "run", n["id"])["trash"][0]["id"]
    path = p.folder(n) / "analysis.py"
    token = call("previewPurge", id=batch)["token"]
    path.write_text("replacement")
    with pytest.raises(ValueError):
        call("purgeHistory", id=batch, token=token)
    with pytest.raises(ValueError):
        call("purgeHistory", id=batch)
    before = copy.deepcopy(p.info)

    def fail():
        raise OSError("failed")

    monkeypatch.setattr(p, "persist", fail)
    with pytest.raises(OSError):
        purge(call, batch)
    assert path.exists() and p.info == before
    project(tmp_path)
    monkeypatch.undo()
    with pytest.raises(ValueError):
        purge(call, batch)
    assert path.exists()


def test_locked_file_retry_and_new_file_identity(tmp_path, monkeypatch):
    p = project(tmp_path, True)
    n = run(p)
    call = client(p)
    batch = remove(call, "run", n["id"])["trash"][0]["id"]
    script = p.folder(n) / "analysis.py"
    changed = p.folder(n) / "body.py"
    real = Path.unlink

    def deny(file, *args, **kwargs):
        if file in (script, changed):
            raise PermissionError("open")
        return real(file, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", deny)
        state = purge(call, batch)
    assert not state["trash"] and state["pending_cleanup"] == 2
    changed.write_text("user replacement")
    p = project(tmp_path)
    state = client(p)("retryCleanup")
    assert not state["pending_cleanup"] and not script.exists()
    assert changed.read_text() == "user replacement"


def test_paths_are_not_taken_from_the_client_or_untrusted_project(tmp_path):
    p = project(tmp_path, True)
    n = run(p)
    call = client(p)
    batch = remove(call, "run", n["id"])["trash"][0]["id"]
    path = tmp_path / "data" / "analysis.py"
    path.write_text("user data")
    for folder in ("data", "分析结果/../data", str(path.parent)):
        n["folder"] = folder
        with pytest.raises(ValueError):
            purge(call, batch)
        assert path.read_text() == "user data"
    assert history.read_state(p.db)["trash"]


def test_legacy_checkpoints_and_recoverable_batches(tmp_path):
    p = project(tmp_path, True)
    first, other = run(p), run(p)
    shared = p.folder(first) / "checkpoint.parquet"
    shared.write_bytes(b"checkpoint")
    first["result"] = {"checkpoint": {"rows": 10}}
    other["reuse"] = first["id"]
    call = client(p)
    remove(call, "question", "Q01")
    purge(call, "all")
    assert shared.read_bytes() == b"checkpoint"
    assert p.source(first["id"])["result"]["checkpoint"]["rows"] == 10
    remove(call, "question", "Q02", "Q02")
    purge(call, "all")
    assert not shared.exists()


def test_busy_project_identity_and_wrong_run_json(tmp_path):
    p = project(tmp_path, True)
    n = run(p)
    call = client(p)
    folder = p.folder(n)
    script = folder / "analysis.py"
    remove(call, "run", n["id"])
    with pytest.raises(ValueError):
        call("previewPurge", id="all", instance="another")
    pending = p.reserve(p.draft("其他问题")["id"], [])
    with pytest.raises(ValueError, match="任务"):
        purge(call, "all")
    pending["status"] = "done"
    (folder / "run.json").write_text('{"id":"mismatch"}')
    with pytest.raises(ValueError, match="不匹配"):
        purge(call, "all")
    assert script.exists()


def test_empty_folders_and_numbers_not_reused(tmp_path):
    p = project(tmp_path, True)
    n = run(p)
    second = p.reserve(n["id"], [])
    second["status"] = "failed"
    folder = p.folder(second)
    (folder / "tables").mkdir()
    (folder / "figures").mkdir()
    (folder / "analysis.py").write_text("error")
    call = client(p)
    remove(call, "run", second["id"])
    purge(call, "all")
    assert not folder.exists()
    assert p.reserve(n["id"], [])["serial"] == 3
