import copy

import pytest

from lab import artifacts, context, datasets, proposals

from .path_fixtures import project
from .scenarios import scripted_bridge
from .test_artifacts import case
from .test_selection import fixture
from .test_workflow import calculate


def client(p):
    bridge = scripted_bridge(p.root)
    bridge._p = p

    def call(action, **args):
        return bridge._dispatch(action, {"instance": p.instance, **args})

    return call


def remove(call, scope, key, qid="Q01"):
    target = dict(scope=scope, key=key, qid=qid)
    preview = call("previewDelete", **target)
    return call("deleteHistory", token=preview["token"], **target)


def test_branch_uses_step_identity_and_keeps_other_paths(tmp_path):
    p = fixture(tmp_path)
    call = client(p)
    a = p.node("a")
    a["messages"].append({"text": "仅属于已删除的运行"})
    # A rerun of the same path and an unrelated path with an identical title.
    p.info["nodes"].append(dict(a, id="a2", serial=2))
    p.node("c")["ops"][0]["title"] = "均值"
    p.node("b")["plan"]["question_title"] = "后续诊断"
    call("selectPath", at={"run_id": "a", "op_id": "正确/均值"})
    preview = call("previewDelete", scope="branch", key="正确/均值", qid="Q01")
    assert preview["shared"] == ["正确"]
    b = p.node("b")
    state = remove(call, "branch", "正确/均值")
    assert p.node("b") is b
    assert [n["id"] for n in state["nodes"]] == ["b", "c"]
    assert state["tree"][0]["title"] == a["plan"]["question_title"]
    assert state["slice"]["at"]["run_id"] == "b"
    assert state["slice"]["at"]["op_id"] == "正确"
    assert "仅属于已删除的运行" not in str(state)
    assert state["trash"][0]["count"] == 2
    p = project(tmp_path)
    assert p.snapshot()["tree"] == state["tree"]
    call = client(p)
    with pytest.raises(ValueError):
        call("focus", id="a")
    view = remove(call, "branch", "正确")
    assert [n["id"] for n in view["nodes"]] == ["c"]
    call("restoreHistory", id=state["trash"][0]["id"])
    restored = call("restoreHistory", id=view["trash"][0]["id"])
    assert [n["id"] for n in restored["nodes"]] == ["a", "b", "c", "a2"]
    assert not restored["trash"]
    assert p.node("a")["messages"] == a["messages"]


def test_question_drafts_single_run_and_stable_ids(tmp_path):
    p = fixture(tmp_path)
    call = client(p)
    draft = p.draft("后续", parent="a")
    other = p.draft("其他问题")
    state = remove(call, "run", "a")
    assert state["current"] == other["id"]
    assert state["tree"][0]["drafts"] == [draft["id"]]
    state = remove(call, "question", "Q01")
    assert [n["id"] for n in state["nodes"]] == [other["id"]]
    state = remove(call, "run", other["id"], "Q02")
    assert not state["tree"] and not state["current"] and state["slice"] is None
    assert p.draft("全新问题")["qid"] == "Q03"
    assert len(project(tmp_path).snapshot()["trash"]) == 3


def test_question_numbers_are_only_a_view_of_visible_questions(tmp_path):
    p = project(tmp_path, True)
    first, middle, last = [p.draft(q) for q in ("最早", "中间", "最后")]
    later_branch = p.draft("最早", parent=first["id"])
    call = client(p)
    before = copy.deepcopy(last)
    state = remove(call, "run", first["id"])
    # The oldest question now only has a branch created after the other questions.
    assert [q["id"] for q in state["tree"]] == ["Q01", "Q02", "Q03"]
    assert state["tree"][0]["drafts"] == [later_branch["id"]]
    state = remove(call, "question", middle["qid"], middle["qid"])
    batch = state["trash"][0]["id"]
    assert state["question_numbers"] == {"Q01": "Q01", "Q03": "Q02"}
    assert p.node(last["id"]) == before
    assert "question_numbers" not in p.info
    ctx = context.build_context(p.info, {"run_id": last["id"]})
    assert ctx["focus"]["qid"] == "Q03"
    assert ctx["question_numbers"] == state["question_numbers"]
    matches = context.query_project(p.info, {"number": "Q02"})["items"]
    assert [m["run_id"] for m in matches] == [last["id"]]
    assert not context.query_project(p.info, {"qid": "Q02"})["items"]
    new = p.draft("新增")
    assert new["qid"] == "Q04"
    p = project(tmp_path)
    assert p.snapshot()["question_numbers"] == {"Q01": "Q01", "Q03": "Q02", "Q04": "Q03"}
    state = client(p)("restoreHistory", id=batch)
    assert state["question_numbers"] == {k: k for k in ("Q01", "Q02", "Q03", "Q04")}
    assert p.node(last["id"]) == before


def test_question_numbers_order_by_numeric_id_and_skip_purged_questions(tmp_path):
    p = project(tmp_path, True)
    p.info["reserved_numbers"] = {"question": 98}
    a, b, c = [p.draft(q) for q in ("一", "二", "三")]
    call = client(p)
    state = remove(call, "question", b["qid"], b["qid"])
    batch = state["trash"][0]["id"]
    preview = call("previewPurge", id=batch)
    state = call("purgeHistory", id=batch, token=preview["token"])
    assert state["question_numbers"] == {"Q99": "Q01", "Q101": "Q02"}
    assert [q["id"] for q in state["tree"]] == [a["qid"], c["qid"]]
    p.discard(a["id"])
    assert p.snapshot()["question_numbers"] == {"Q101": "Q01"}
    p.discard(c["id"])
    assert p.snapshot()["question_numbers"] == {}


def test_preview_stale_concurrent_and_storage_errors(tmp_path, monkeypatch):
    p = fixture(tmp_path)
    call = client(p)
    target = dict(scope="branch", qid="Q01", key="正确")
    original = call("previewDelete", **target)
    p.node("a")["status"] = "running"
    preview = call("previewDelete", **target)
    assert preview["blocked"]
    with pytest.raises(ValueError):
        call("deleteHistory", token=preview["token"], **target)
    p.node("a")["status"] = "done"
    p.info["nodes"].append(dict(p.node("a"), id="a2"))
    with pytest.raises(ValueError):
        call("deleteHistory", token=original["token"], **target)
    with pytest.raises(ValueError):
        remove(call, "branch", "正确", "Q02")
    with pytest.raises(ValueError):
        call("deleteHistory", token=original["token"], instance="another", **target)
    before = copy.deepcopy(p.info)

    def fail():
        raise OSError("storage")

    monkeypatch.setattr(p, "persist", fail)
    with pytest.raises(OSError):
        remove(call, "branch", "正确")
    assert p.info == before


def test_archived_source_keeps_real_shared_output_and_rerun(tmp_path, monkeypatch):
    p, n, _ = case(tmp_path, monkeypatch)
    ref = dict(run_id=n["id"], op_id=n["ops"][0]["id"])
    branch = p.draft(n["question"], "别的方法", n["id"], True, ref=ref)
    assert calculate(p, branch)["W"] == 110
    saved = datasets.save_dataset(p, ref, tmp_path / "shared", "parquet")
    script = p.folder(n) / "analysis.py"
    before = script.read_bytes()
    call = client(p)
    state = remove(call, "run", n["id"])
    assert script.read_bytes() == before
    assert state["tree"][0]["roots"][0]["runs"] == [branch["id"]]
    p = project(tmp_path)
    assert artifacts.frame(p, ref).equals(artifacts.frame(p, {**ref, "run_id": branch["id"]}))
    assert p.context([{"path": saved["path"], "key": ""}])["datasets"][0][
        "completed"
    ] == context.completed_steps(p.info, ref)
    assert context.completed_steps(p.info, ref)
    assert [
        x["run_id"] for x in context.build_context(p.info, {"run_id": branch["id"]})["project_overview"]
    ] == [branch["id"]]
    assert calculate(p, p.node(branch["id"]))["W"] == 110
    last = p.info["nodes"][-1]
    assert last["serial"] == 2
    state = remove(client(p), "run", last["id"])
    assert state["slice"]["at"]["run_id"] == branch["id"]
    assert state["slice"]["terminal"]
    assert p.reserve(branch["id"], [])["serial"] == 3


def test_restore_reopens_fork_after_regroup(tmp_path):
    p = fixture(tmp_path)
    call = client(p)
    view = remove(call, "branch", "正确/均值")
    proposals.regroup(p, p.node("b"), ["正确", "正确/中位数"], "merge")
    restored = call("restoreHistory", id=view["trash"][0]["id"])
    shared = restored["tree"][0]["roots"][0]["children"][0]
    assert shared["runs"] == ["a", "b"]
    assert [x["id"] for x in shared["children"]] == ["正确/均值", "正确/中位数"]


def test_other_question_can_finish_using_deleted_source(tmp_path, monkeypatch):
    p, n, _ = case(tmp_path, monkeypatch)
    ref = dict(run_id=n["id"], op_id=n["ops"][0]["id"])
    other = p.draft("另一个问题", "别的方法", n["id"], True, new=True, ref=ref)
    call = client(p)
    view = remove(call, "question", "Q01")
    assert view["tree"][0]["id"] == "Q02"
    p.edit(other["id"], other["plan"], "pending", other["revision"])
    assert calculate(p, other)["W"] == 110
    assert p.info["current"] == other["id"]
    assert p.snapshot()["tree"][0]["id"] == "Q02"


def test_root_delete_is_local_and_respects_read_only(tmp_path):
    p = fixture(tmp_path)
    call = client(p)
    p.node("c")["inputs"][0]["sha"] = "changed"
    root = p.snapshot()["tree"][0]["roots"][0]
    draft = p.draft("另一个方案", parent="a")
    p.readonly = "项目只读"
    with pytest.raises(ValueError, match="只读"):
        remove(call, "branch", root["id"])
    p.readonly = ""
    view = remove(call, "branch", root["id"])
    assert [n["id"] for n in view["nodes"]] == ["c", draft["id"]]
    assert view["current"] == draft["id"]
    assert view["tree"][0]["roots"][0]["runs"] == ["c"]
