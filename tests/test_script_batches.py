"""Long analyses and provider output limits must not yield partial executables."""

import threading

import httpx
import pytest

from lab import adaptive, contracts, retry
from lab.agent import Agent, Settings
from lab.sandbox import Cancelled


def run(tmp_path, count, ask, cancel=None, inherited=False, previous=None):
    agent = Agent(Settings(tmp_path))
    agent.ask = ask
    steps = [dict(title=f"Step {i}", detail=f"Calculate {i}") for i in range(count)]
    ops = [dict(id=str(i), title=s["title"], step=s) for i, s in enumerate(steps)]
    prefix = [dict(id="root")] if inherited else []
    node = dict(
        question="calculate",
        plan=dict(steps=steps),
        ops=prefix + ops,
        prefix=prefix,
        prefix_blocks=[dict(op_id="root", source="x=0")] if prefix else [],
    )
    ctx = dict(record_scope="full", datasets=[dict(records=[{"secret": True}])], documents=[])
    executions = []
    logs = []
    retry.run_generated(
        agent,
        ctx,
        node,
        previous,
        tmp_path,
        logs.append,
        cancel or threading.Event(),
        lambda script: executions.append(script),
    )
    assert len(executions) == 1 and len(node["blocks"]) == len(ops) + len(prefix)
    assert len(node["plan"]["steps"]) == count
    return node, logs


def blocks(data):
    return {
        "blocks": [{"op_id": o["op_id"], "source": f"x={o['op_id']}"} for o in data["ordered_ops"]]
    }


def cutoff(reason="length"):
    return contracts.completion(
        httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": reason,
                        "message": {"content": '{"blocks":[PRIVATE'},
                    }
                ]
            },
        )
    )


@pytest.mark.parametrize("reason", ["max_tokens", "length", "max_output_tokens"])
def test_cutoff_only_shrinks_affected_batch(tmp_path, reason):
    seen = []

    def ask(prompt, data):
        seen.append([o["op_id"] for o in data["ordered_ops"]])
        assert data["batch"]["total"] == 7
        assert len(data["approved"]["steps"]) == len(seen[-1])
        if len(seen) == 1:
            assert data["context"]["record_scope"] == "full"
            assert "incoming" not in data["batch"]
        else:
            assert data["context"]["record_scope"] == "summary"
            assert "secret" not in str(data)
            assert data["batch"]["incoming"] == f"x={int(seen[-1][0]) - 1}"
        adaptive.request_audit.set(dict(record_scope=data["context"]["record_scope"]))
        if len(seen) == 2:
            return cutoff(reason)
        return blocks(data)

    node, logs = run(tmp_path, 7, ask, inherited=True)
    assert seen == [["0", "1", "2"], ["3", "4", "5"], ["3"], ["4"], ["5"], ["6"]]
    assert node["code_record_scope"] == "full"
    assert "PRIVATE" not in str(node) + str(logs)
    assert "输出受限，缩小脚本批次" in logs
    assert [b["op_id"] for b in node["blocks"]] == ["root", *map(str, range(7))]


def test_short_plan_discovers_small_generation_limit(tmp_path):
    seen = []

    def ask(prompt, data):
        seen.append(len(data["ordered_ops"]))
        if len(seen) == 1:
            return cutoff()
        return blocks(data)

    run(tmp_path, 2, ask)
    assert seen == [2, 1, 1]


def test_single_block_overflow_stops_without_executing(tmp_path):
    seen = []

    def ask(prompt, data):
        seen.append(data["ordered_ops"][0]["op_id"])
        return blocks(data) if len(seen) == 1 else cutoff()

    with pytest.raises(contracts.OutputLimitError, match="第 4 步"):
        run(tmp_path, 4, ask)
    assert seen == ["0", "3"]


def test_input_can_also_be_reduced_before_transmission(tmp_path):
    seen = []

    def ask(prompt, data):
        seen.append(len(data["ordered_ops"]))
        if len(seen) == 1:
            raise adaptive.ContextBudgetError("输入过长")
        return blocks(data)

    run(tmp_path, 5, ask)
    assert seen == [3, 1, 1, 1, 1, 1]


def test_refusal_is_never_retried(tmp_path):
    seen = []

    def ask(prompt, data):
        seen.append(1)
        return cutoff("content_filter")

    with pytest.raises(contracts.IncompleteReplyError):
        run(tmp_path, 6, ask)
    assert len(seen) == 1


def test_cancel_discards_incomplete_program(tmp_path):
    cancel = threading.Event()
    seen = []

    def ask(prompt, data):
        seen.append(1)
        cancel.set()
        return blocks(data)

    with pytest.raises(Cancelled):
        run(tmp_path, 6, ask, cancel)
    assert len(seen) == 1


def test_repair_only_regenerates_one_function(tmp_path):
    saved = [dict(op_id=str(i), source=f"x={i}") for i in range(8)]
    saved[5]["source"] = "x=math.sqrt(5)"
    previous = dict(blocks=saved, error="in _operation_5\nNameError: name 'math' is not defined")
    seen = []

    def ask(prompt, data):
        seen.append(data["ordered_ops"])
        assert data["batch"]["start"] == 6
        assert data["previous"] == saved[5:6]
        return dict(blocks=[dict(op_id="5", source="import math\nx=math.sqrt(5)")])

    node, _ = run(tmp_path, 8, ask, previous=previous)
    assert len(seen) == len(seen[0]) == 1
    assert node["blocks"][:5] == saved[:5] and node["blocks"][6:] == saved[6:]


def test_unusable_late_reply_only_retries_current_batch(tmp_path):
    seen = []

    def ask(prompt, data):
        seen.append([op["op_id"] for op in data["ordered_ops"]])
        if len(seen) == 2:
            return {"blocks": [{"op_id": "unknown", "source": "x=123"}]}
        if len(seen) >= 3:
            assert "secret" not in str(data)
            assert data["batch"]["incoming"] == f"x={int(seen[-1][0]) - 1}"
            assert bool(data["error"]) == (len(seen) == 3)
        return blocks(data)

    node, _ = run(tmp_path, 7, ask)
    assert seen == [["0", "1", "2"], ["3", "4", "5"], ["3", "4", "5"], ["6"]]
    assert node["retry_count"] == 1
    assert [b["source"] for b in node["blocks"]] == [f"x={i}" for i in range(7)]


@pytest.mark.parametrize("wrapped", [True, False])
def test_single_missing_list_wrapper_keeps_id_check(tmp_path, wrapped):
    seen = []

    def ask(prompt, data):
        seen.append(data["error"])
        block = dict(op_id="wrong" if len(seen) == 1 else "0", source="x=1")
        return {"blocks": block} if wrapped else block

    node, _ = run(tmp_path, 1, ask)
    assert len(seen) == 2 and "op_id" in seen[-1]
    assert node["blocks"] == [dict(op_id="0", source="x=1")]


def test_resume_inside_step_aligns_approved_parts_for_every_batch(tmp_path):
    agent = Agent(Settings(tmp_path))
    parts = [dict(title=str(i), detail=f"rule {i}") for i in range(6)]
    ops = [dict(title=p["title"], id=p["title"], step=p) for p in parts]
    plan = dict(steps=[dict(operations=parts[:4]), dict(operations=parts[4:])])
    kept = [dict(op_id=str(i), source=f"retained={i}") for i in range(2)]
    node = dict(question="x", ops=ops, plan=plan, resume=dict(blocks=kept))
    sent = []

    def ask(prompt, data):
        approved = [p for s in data["approved"]["steps"] for p in s["operations"]]
        assert "context.resumed" in prompt
        assert [p["detail"] for p in approved] == [op["detail"] for op in data["ordered_ops"]]
        sent.append(approved)
        return blocks(data)

    agent.ask = ask
    retry.run_generated(
        agent,
        {"resumed": {"metrics": {"count": 3}}},
        node,
        None,
        tmp_path,
        lambda _: None,
        threading.Event(),
        lambda _: None,
    )
    assert sent == [parts[2:5], parts[5:]]
    assert node["blocks"][:2] == kept
    assert node["plan"]["steps"][0]["operations"] == parts[:4]


def test_code_prompt_omits_unrelated_runtime_instructions(tmp_path):
    agent = Agent(Settings(tmp_path))
    prompts = []
    node = dict(question="x", plan={}, ops=[dict(id="0", title="test", step=dict(detail="sum"))])

    def ask(prompt, data):
        prompts.append(prompt)
        return blocks(data)

    agent.ask = ask
    agent.code({"datasets": [dict(name="data.csv")]}, node)
    ctx = {
        "datasets": [dict(name="data.mat", preview_only=True, meta={"container": "MAT/scipy"})],
        "stage": {"completed": [{"metrics": {"n": 6}}]},
    }
    agent.code(ctx, node, error="TypeError")
    assert "checkpoint" in prompts[0] and "answer" in prompts[0]
    for rule in ("loadmat", "stage_metrics", "按 error"):
        assert rule not in prompts[0] and rule in prompts[1]
    agent.code({"datasets": [dict(name="signal.npz", preview_only=True)]}, node)
    assert "allow_pickle=False" in prompts[2] and "loadmat" not in prompts[2]
