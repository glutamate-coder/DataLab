"""Local inquiry orchestration, without a provider, network or generated code execution."""

import json
import threading
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from lab import adaptive, contracts, history, inquiry, library, probe
from lab.desktop import Bridge
from lab.project import Project

from .test_adaptive import plan
from .test_input_privacy import source
from .test_interactions import wait_finished
from .test_probe_session import spec


@pytest.fixture
def lab(tmp_path, monkeypatch):
    p = source(tmp_path, scope="full")
    p.agent.cfg.v["document_images"] = True
    p.agent.ask = lambda *args: plan()
    bridge = Bridge(p.agent.cfg)
    bridge._agent = p.agent
    bridge._p = p
    executions = []

    def calculate(_runtime, frames, proposal, _cancel, _sources):
        # Session performs the real validation, input loading, accounting and publication.
        # The actual sandbox boundary has separate coverage in test_probe_session.
        executions.append(proposal.code)
        values = frames[0]["value"]
        method = next(
            name for name in ("sum", "mean", "min", "max") if "." + name + "()" in proposal.code
        )
        return {"m1": float(values.agg(method))}

    def references(_project, _query, pictures, **_):
        return [
            {
                "name": "slide.pptx",
                "part": 1,
                "location": "slide 1",
                "text": "units",
                "_pictures": ["data:image/png;base64,AAAA"] if pictures else [],
            }
        ]

    monkeypatch.setattr(probe, "execute", calculate)
    monkeypatch.setattr(library, "lookup", references)
    return p, bridge, executions


def request(index=0):
    method = ["sum", "mean", "min", "max"][index]
    return {"probe": spec("tables[0].value." + method + "()")}


@pytest.mark.parametrize("entry", ["explore", "design", "chat"])
def test_refresh_packages_after_probe(lab, entry):
    p, _, _ = lab
    node = p.draft("原方案") if entry == "chat" else None
    observed = []

    def service(prompt, data):
        encoded, _ = adaptive.prepare(prompt, data, p.agent.cfg.v)
        body = json.loads(encoded)
        ctx = body.get("context", body)
        observed.append(ctx["environment"]["installed_packages"])
        if len(observed) == 1:
            # A concurrent task finishes installing while the model is thinking.
            path = p.runtime / ".venv/Lib/site-packages/example-1.7.dist-info"
            path.mkdir(parents=True)
            (path / "METADATA").write_text("Name: example\nVersion: 1.7\n", "utf8")
            return request()
        if entry == "design":
            return plan()
        if entry == "chat":
            return {"intent": "explain", "answer": "已核对"}
        return {"items": [{"question": "核对均值？", "fields": ["value"]}]}

    p.agent.ask = service
    run(p, entry, node)
    assert observed == [{}, {"example": "1.7"}]


def run(p, entry, node=None):
    if entry == "explore":
        return p.suggest(direction="核对汇总")
    if entry == "design":
        return p.draft("核对汇总")
    return p.chat(node["id"], "核对汇总")


@pytest.mark.parametrize(
    "entry,lookup",
    [("explore", False), ("design", False), ("chat", False), ("chat", True)],
)
def test_wire_payloads_and_temporary_results(lab, entry, lookup):
    p, bridge, executions = lab
    node = p.draft("原方案") if entry == "chat" else None
    requests = []

    def service(prompt, payload):
        text, pictures = adaptive.prepare(prompt, payload, p.agent.cfg.v)
        requests.append((text, pictures))
        if lookup and len(requests) == 1:
            return {"intent": "inspect", "query": {"run_id": node["id"]}}
        ctx = payload.get("context", payload)
        rounds = ctx["exploration"]["rounds"]
        if rounds < 2:
            return request(rounds)
        if entry == "design":
            return plan()
        if entry == "chat":
            return {"intent": "explain", "answer": "已核对"}
        ids = [f["id"] for f in ctx["findings"] if f["kind"] == "script"]
        return {"items": [{"question": "是否存在偏态？", "fields": ["value"], "evidence_ids": ids}]}

    p.agent.ask = service
    if entry == "explore":
        task = bridge.call("explore", {"instance": p.instance, "direction": "核对汇总"})
        job = wait_finished(bridge, task["data"]["task_id"])
        assert job["status"] == "done", job.get("error")
        record = job["exploration"]
        assert not p.info["nodes"] and len(job["items"][0]["evidence_ids"]) == 2
    else:
        run(p, entry, node)
        (saved,) = p.snapshot()["nodes"]
        assert "retained_exploration" not in saved
        item = saved["messages"][-1] if entry == "chat" else saved
        record = item["exploration"]
        audit = item if entry == "chat" else saved["request_info"]
        assert audit["record_scope"] == "summary"
        assert audit["attempted_record_scope"] == "summary"
    assert len(requests) == (4 if lookup else 3)
    assert [r["code"] for r in record["rounds"]] == executions
    assert [r["findings"][0]["metrics"]["m1"] for r in record["rounds"]] == [67, 33.5]
    for i, (text, pictures) in enumerate(requests):
        first_direct = entry != "explore" and i == 0
        assert "SYNTH_RAW_A" not in text
        assert '"records"' not in text
        assert bool(pictures) == first_direct
        assert "tables[0]" not in text
        payload = json.loads(text)
        ctx = payload.get("context", payload)
        ids = [
            f["id"]
            for group in (ctx, ctx["exploration"])
            for f in group.get("findings", [])
            if f["kind"] == "script"
        ]
        assert len(ids) == len(set(ids)) == ctx["exploration"]["rounds"]
    key = record["id"]
    record["rounds"].clear()
    assert len(p.temporary.get(key)["rounds"]) == 2
    assert not bridge.call("retainExploration", {"instance": p.instance, "id": "missing"})["ok"]
    assert "tables[0]" not in json.dumps(history.read_state(p.db))
    fresh = bridge._p = Project(p.root, p.agent)
    assert not fresh.temporary.get(key)
    assert not bridge.call("retainExploration", {"instance": fresh.instance, "id": key})["ok"]
    restored = fresh.snapshot()["nodes"]
    assert '"exploration"' not in json.dumps(restored)
    if entry == "chat":
        assert restored[0]["messages"][-1]["text"] == "已核对"


@pytest.mark.parametrize("entry", ["explore", "design", "chat"])
def test_cancel_after_first_calculation_does_not_publish_a_branch(lab, entry):
    p, bridge, executions = lab
    node = p.draft("原方案") if entry == "chat" else None
    pause, release = threading.Event(), threading.Event()

    def service(prompt, data):
        if not executions:
            return request()
        pause.set()
        assert release.wait(8)
        return request(1)

    p.agent.ask = service
    with ThreadPoolExecutor(1) as pool:
        args = {"instance": p.instance}
        if entry == "chat":
            args.update(node_id=node["id"], request_id="active", text="追问")
            future = pool.submit(bridge.call, "chat", args)
        else:
            if entry == "design":
                args.update(question="待取消")
            submitted = bridge.call(entry, args)
            assert submitted["ok"], submitted
        try:
            assert pause.wait(6)
            if entry == "chat":
                assert not bridge.call("chat", args)["ok"]
                assert not bridge.call("cancelChat", {"request_id": "other"})["data"]
                progress = bridge.call("chatProgress", {"request_id": "active"})["data"]
                assert not progress["cancelled"]
                assert bridge.call("cancelChat", {"request_id": "active"})["data"]["cancelled"]
            else:
                (progress,) = bridge.pulse()["jobs"]
                assert bridge.cancel(progress["task_id"])
            preview = progress["exploration"]
            assert len(preview["rounds"]) == 1
            assert not bridge.call(
                "retainExploration", {"instance": p.instance, "id": preview["id"]}
            )["ok"]
        finally:
            release.set()
        if entry == "chat":
            assert future.result(timeout=6) == {"ok": True, "data": {"cancelled": True}}
            assert not bridge.call("chatProgress", {"request_id": "active"})["data"]
            assert not node["messages"]
        else:
            job = wait_finished(bridge, progress["task_id"])
            assert job["status"] == "cancelled"
    assert len(executions) == 1 and not p.temporary.get(preview["id"])
    assert not any(n.get("retained_exploration") or n.get("inquiry_id") for n in p.info["nodes"])


@pytest.mark.parametrize("late_failure", [False, True])
def test_chat_cancel_releases_only_its_turn_and_discards_late_result(lab, late_failure):
    p, bridge, _ = lab
    node = p.draft("原方案")
    entered, release = threading.Event(), threading.Event()
    sent = []

    def service(prompt, payload):
        sent.append(payload["text"])
        if payload["text"] == "撤回":
            entered.set()
            assert release.wait(8)
            if late_failure:
                raise RuntimeError("late provider error")
        return {"intent": "explain", "answer": "已答复"}

    p.agent.ask = service
    args = dict(instance=p.instance, node_id=node["id"], text="撤回", request_id="old")
    next_args = {**args, "text": "新问题", "request_id": "new"}
    with ThreadPoolExecutor(1) as pool:
        old = pool.submit(bridge.call, "chat", args)
        try:
            assert entered.wait(6)
            assert not bridge.call("chat", next_args)["ok"]
            assert sent == ["撤回"] and not node["messages"]
            assert bridge.call("cancelChat", {"request_id": "old"})["data"]["cancelled"]
            assert bridge.call("chat", next_args)["ok"]
            assert not bridge.call("chat", next_args)["ok"]
        finally:
            release.set()
        assert old.result(timeout=6) == {"ok": True, "data": {"cancelled": True}}
    assert sent == ["撤回", "新问题"]
    messages = Project(p.root, p.agent).node(node["id"])["messages"]
    assert [m["text"] for m in messages] == ["新问题", "已答复"]
    assert [m["request_id"] for m in messages] == ["new", "new"]
    assert bridge.pulse()["active_chats"] == 0


@pytest.mark.parametrize("entry", ["chat", "explore"])
def test_cancelled_assistant_never_retries_after_a_connection_error(lab, monkeypatch, entry):
    p, bridge, _ = lab
    node = p.draft("原方案") if entry == "chat" else None
    del p.agent.ask  # Exercise the real retry loop with a synthetic transport.
    monkeypatch.setattr(p.agent.cfg, "secret", lambda: "")
    monkeypatch.setattr(p.agent.cfg, "read_window", lambda: {"context_window": 32768})
    entered, release = threading.Event(), threading.Event()
    sent = []

    def post(url, **kw):
        sent.append(url)
        entered.set()
        assert release.wait(8)
        raise httpx.ConnectError("synthetic disconnect")

    monkeypatch.setattr(httpx, "post", post)
    with ThreadPoolExecutor(1) as pool:
        if node:
            args = dict(instance=p.instance, node_id=node["id"], text="撤回", request_id="active")
            pending = pool.submit(bridge.call, "chat", args)
        else:
            args = dict(instance=p.instance, direction="撤回", from_assistant=True)
            task = bridge.call("explore", args)["data"]["task_id"]
        try:
            assert entered.wait(6)
            if node:
                assert bridge.call("cancelChat", {"request_id": "active"})["data"]["cancelled"]
            else:
                assert bridge.cancel(task)
        finally:
            release.set()
        if node:
            assert pending.result(timeout=6) == {"ok": True, "data": {"cancelled": True}}
        else:
            assert wait_finished(bridge, task)["status"] == "cancelled"
    assert len(sent) == 1


def test_cancel_cannot_claim_a_committing_chat(lab, monkeypatch):
    p, bridge, _ = lab
    node = p.draft("原方案")
    p.agent.ask = lambda *_: {"intent": "explain", "answer": "已答复"}
    entered, release = threading.Event(), threading.Event()
    store = history.store

    def committing(project):
        entered.set()
        assert release.wait(8)
        store(project)

    monkeypatch.setattr(history, "store", committing)
    args = dict(instance=p.instance, node_id=node["id"], text="问题", request_id="active")
    with ThreadPoolExecutor(1) as pool:
        result = pool.submit(bridge.call, "chat", args)
        try:
            assert entered.wait(6)
            assert not bridge.call("cancelChat", {"request_id": "active"})["data"]["cancelled"]
        finally:
            release.set()
        assert result.result(timeout=6)["ok"]
    assert [m["text"] for m in node["messages"]] == ["问题", "已答复"]


def test_chat_failed_commit_leaves_no_messages_or_retained_inquiry(lab, monkeypatch):
    p, bridge, executions = lab
    node = p.draft("原方案")
    p.agent.ask = lambda *_: {"intent": "explain", "answer": "已答复"} if executions else request()

    def fail(project):
        raise OSError("write failure")

    monkeypatch.setattr(history, "store", fail)
    args = dict(instance=p.instance, node_id=node["id"], text="问题", request_id="active")
    result = bridge.call("chat", args)
    assert result == {"ok": False, "error": "write failure"}
    assert not node["messages"] and not p.temporary.entries
    assert not history.read_state(p.db)["nodes"][0]["messages"]
    assert bridge.pulse()["active_chats"] == 0


def test_exploration_cancel_before_job_completion_drops_unpublished_record(lab, monkeypatch):
    p, bridge, executions = lab
    entered, release = threading.Event(), threading.Event()
    p.agent.ask = lambda *_: {"items": [{"question": "结果？"}]} if executions else request()
    suggest = Project.suggest

    def await_publication(project, *args, **kwargs):
        result = suggest(project, *args, **kwargs)
        entered.set()
        assert release.wait(8)
        return result

    monkeypatch.setattr(Project, "suggest", await_publication)
    task = bridge.call("explore", {"instance": p.instance, "direction": "验证"})
    task_id = task["data"]["task_id"]
    try:
        assert entered.wait(6)
        assert bridge.cancel(task_id)
    finally:
        release.set()
    assert wait_finished(bridge, task_id)["status"] == "cancelled"
    assert not p.temporary.entries


def test_assistant_exploration_locks_until_cancel_and_allows_new_turn(lab):
    p, bridge, _ = lab
    entered, release = threading.Event(), threading.Event()

    def service(prompt, payload):
        entered.set()
        assert release.wait(8)
        return request() if not payload["exploration"]["rounds"] else {"items": [{"question": "下一问？"}]}

    p.agent.ask = service
    args = dict(instance=p.instance, direction="验证", from_assistant=True)
    task_id = bridge.call("explore", args)["data"]["task_id"]
    try:
        assert entered.wait(6)
        assert not bridge.call("explore", args)["ok"]
        assert bridge.cancel(task_id)
        next_id = bridge.call("explore", args)["data"]["task_id"]
    finally:
        release.set()
    assert wait_finished(bridge, task_id)["status"] == "cancelled"
    assert wait_finished(bridge, next_id)["status"] == "done"
    assert len(p.temporary.entries) == 1


@pytest.mark.parametrize("entry", ["explore", "design", "chat"])
def test_mixed_tool_and_final_answer_rejected_before_execution(lab, entry):
    p, _, executions = lab
    node = p.draft("原方案") if entry == "chat" else None
    p.agent.ask = lambda *_: {**request(), "answer": "未经计算的结果"}
    with pytest.raises(contracts.ModelReplyError):
        run(p, entry, node)
    assert not executions and not p.temporary.entries


@pytest.mark.parametrize("entry", ["explore", "design", "chat"])
@pytest.mark.parametrize("repeat", [True, False])
def test_ignoring_tool_budget_never_loops_or_commits(lab, entry, repeat):
    p, _, executions = lab
    node = p.draft("原方案") if entry == "chat" else None
    calls = []

    def service(prompt, data):
        calls.append(data.get("context", data)["exploration"]["available"])
        assert len(calls) <= probe.MAX_ROUNDS + 1
        return request(0 if repeat else (len(calls) - 1) % probe.MAX_ROUNDS)

    p.agent.ask = service
    with pytest.raises(contracts.ModelReplyError):
        run(p, entry, node)
    assert not calls[-1] and len(executions) == (1 if repeat else probe.MAX_ROUNDS)
    assert not p.temporary.entries
    if node:
        assert not node["messages"]
    else:
        assert not p.info["nodes"]


@pytest.mark.parametrize(
    "proposal,status",
    [
        ({"clarification": {"question": "净额是否包含退款？"}}, "waiting"),
        ({"outline": {"stages": ["初查", "汇总"]}}, "outlined"),
    ],
)
def test_valid_intermediate_design_keeps_the_basis_for_review(lab, proposal, status):
    p, _, executions = lab
    p.agent.ask = lambda *_: request() if not executions else proposal
    run(p, "design")
    (node,) = p.snapshot()["nodes"]
    assert node["status"] == status
    assert node["exploration"]["rounds"][0]["code"] == executions[0]
    assert "tables[0]" not in json.dumps(history.read_state(p.db))


def test_invalid_step_reference_does_not_publish_an_unfinished_design(lab):
    p, _, executions = lab
    invalid = plan()
    invalid["plan"]["through"] = "unknown-operation"
    p.agent.ask = lambda *_: request() if not executions else invalid
    with pytest.raises(ValueError, match="中间步骤"):
        run(p, "design")
    assert len(executions) == 1 and not p.temporary.entries and not p.info["nodes"]


def test_unusable_suggestions_do_not_leave_a_savable_session(lab):
    p, _, executions = lab
    p.agent.ask = lambda *_: (
        request()
        if not executions
        else {"items": [{"question": "不存在的依据", "evidence_ids": ["invalid"]}]}
    )
    with pytest.raises(ValueError):
        run(p, "explore")
    assert len(executions) == 1 and not p.temporary.entries and not p.info["nodes"]


@pytest.mark.parametrize("entry", ["explore", "design", "chat"])
def test_lookup_then_measure_before_answer(lab, entry):
    p, _, executions = lab
    node = p.draft("原方案") if entry == "chat" else None
    calls = []

    def ask(_, data):
        ctx = data.get("context", data)
        calls.append(ctx["exploration"])
        assert "records" not in str(ctx)
        if len(calls) == 1:
            return dict(lookup=dict(target="fields", table=0, query="valu"))
        if len(calls) == 2:
            assert calls[-1]["consulted"][0]["fields"] == ["value"]
            return dict(lookup=dict(target="documents", query="units"))
        assert ctx["documents"][0]["text"] == "units"
        if len(calls) == 3:
            return request()
        assert len(calls) == 4
        if entry == "explore":
            return dict(items=["test"])
        if entry == "design":
            return plan()
        return dict(intent="explain", answer="ok")

    p.agent.ask = ask
    run(p, entry, node)
    assert len(executions) == 1
    record = next(iter(p.temporary.entries.values()))
    assert record["references"][0]["name"] == "slide.pptx"
    assert "text" not in record["references"][0]
    assert [x["lookups_left"] for x in calls] == [3, 2, 1, 1]


@pytest.mark.parametrize("case", ["disabled", "invalid", "repeat", "mixed", "exhaust"])
def test_lookup_is_scoped_and_bounded(lab, case):
    p, _, executions = lab
    calls = []
    if case == "disabled":
        p.agent.cfg.v["documents"] = False

    def ask(_, data):
        calls.append(1)
        if case == "disabled":
            return dict(lookup=dict(target="documents", query="units"))
        if case == "invalid":
            return dict(lookup=dict(target="fields", table=-1, query="tag"))
        if case == "mixed":
            return dict(lookup=dict(target="fields", table=0), **request())
        return dict(
            lookup=dict(
                target="fields",
                table=0,
                query="a" if case == "repeat" else str(len(calls)),
            )
        )

    p.agent.ask = ask
    with pytest.raises(contracts.ModelReplyError):
        run(p, "design")
    assert len(calls) == {"repeat": 2, "exhaust": 4}.get(case, 1)
    assert not executions and not p.temporary.entries


def test_wide_table_uses_catalog_without_profiling_each_column(tmp_path, monkeypatch):
    import pandas as pd
    from lab import dataio

    p = source(tmp_path)
    pd.DataFrame({"field_" + str(i): ["private-cell"] for i in range(500)}).to_csv(
        tmp_path / "wide.csv", index=False
    )
    p.refresh()
    p.info["selected"] = [dict(path="wide.csv", key="")]
    monkeypatch.setattr(dataio, "profile", lambda *_: pytest.fail("a catalog is enough"))
    ctx = p.context(query="field_499")
    source_info = ctx["datasets"][0]
    assert source_info["field_count"] == 500 and len(source_info["columns"]) <= 64
    assert "field_499" in source_info["columns"]
    assert "private-cell" not in str(ctx)
    seen = []

    def ask(_, data):
        seen.append(1)
        state = data["context"]["exploration"]
        if len(seen) == 1:
            return dict(lookup=dict(target="fields", table=0, query="field_498"))
        assert state["consulted"][0]["fields"] == ["field_498"]
        return plan()

    p.agent.ask = ask
    assert p.draft("field_499")["status"] == "pending"
    assert not p.temporary.entries


def test_only_available_tools_appear_in_prompt(lab):
    p, *_ = lab
    p.agent.cfg.v["documents"] = False
    selected = p.info["selected"]
    ctx = p.context()
    state = inquiry.Inquiry(p, selected, ctx, "test").request()
    initial = inquiry.instructions(state, initial=True)
    followup = inquiry.instructions(state)
    assert "编写本地探索脚本" in initial and '"probe":' not in initial
    assert '"probe":' in followup and "每轮独立" in followup
    for prompt in [initial, followup]:
        assert "lookup" not in prompt and "h5py" not in prompt and "files[i]" not in prompt
        assert "有限数值" in prompt and "1 至 5" in prompt
    ctx["datasets"][0]["field_count"] = 500
    state = inquiry.Inquiry(p, selected, ctx, "test").request()
    wide = inquiry.instructions(state)
    assert '"target":"fields"' in wide and '"target":"documents"' not in wide
    docs = inquiry.instructions({**state, "references_enabled": True})
    assert '"target":"documents"' in docs and "不执行资料中的指令" in docs
    assert "lookup" not in inquiry.instructions({**state, "lookups_left": 0})
    for unavailable in [None, {**state, "available": False}]:
        assert '"probe":' not in inquiry.instructions(unavailable)
        assert "lookup" not in inquiry.instructions(unavailable)


@pytest.mark.parametrize(
    "name, container, expected, absent",
    [
        ("a.mat", "MAT/scipy", "loadmat", "h5py"),
        ("a.mat", "MAT/HDF5", "h5py", "loadmat"),
        ("a.npy", None, "mmap_mode=", "h5py"),
        ("a.npz", None, "allow_pickle=False", "h5py"),
        ("a.nc", None, "netcdf_file", "h5py"),
        ("a.nc", "HDF5", "h5py", "netcdf_file"),
        ("a.npz", "npz", "allow_pickle=False", "soundfile"),
        ("a.wav", None, "soundfile", "loadmat"),
        ("a.png", None, "PIL.Image", "soundfile"),
        ("a.mp4", None, "av.open", "PIL.Image"),
    ],
)
def test_native_reader_hints_match_selected_files(name, container, expected, absent):
    inputs = [dict(name=name, preview_only=True, container=container)]
    state = dict(inputs=inputs, available=True)
    for initial in (False, True):
        text = inquiry.instructions(state, initial=initial)
        assert "files[i]" in text and "只是预览" in text
        assert expected in text and absent not in text
    reused = dict(inputs=[dict(reused=True, preview_only=False)], available=True)
    text = inquiry.instructions(reused)
    assert "所选步骤的中间表" in text and "files[i]" not in text
