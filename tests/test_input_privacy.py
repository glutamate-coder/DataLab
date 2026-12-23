"""Only synthetic rows and local stand-ins for model responses are used."""

import copy
import json
import threading
import time

import httpx
import pytest

from lab import adaptive, dataio, library, operations, redraw, tasks, sharing
from lab.agent import Agent

from .path_fixtures import project, use_installed_runtime


def source(root, scope="full"):
    (root / "ledger.csv").write_text("tag,value\nSYNTH_RAW_A,12\nSYNTH_RAW_B,55\n", "utf8")
    p = project(root)
    p.info["selected"] = [{"path": "ledger.csv", "key": ""}]
    p.agent.cfg.v.update(scope=scope, documents=True, enabled=True)
    return p


def protected_run(p):
    n = p.begin_plan("audit", summary_only=True)
    frame = p.load(n["inputs"][0])[0]
    folder = p.base / "checkpoints"
    folder.mkdir(exist_ok=True)
    temp = folder / "tmp.parquet"
    frame.to_parquet(temp, index=False)
    sha = dataio.sha(temp)
    temp.rename(folder / (sha + ".parquet"))
    block = {"op_id": "step1", "source": "checkpoint(tables[0])"}
    port = {
        "sha": sha,
        "columns": list(frame.columns),
        "sample": frame.to_dict("records"),
        "rows": len(frame),
    }
    n.update(
        status="done",
        incomplete=False,
        ops=[{"id": "step1", "title": "A", "step": {"title": "A", "detail": "A", "why": "A"}}],
        evidence={"step1": {"ports": {"rows": port}, "block_hash": operations.block_hash(block)}},
        blocks=[block],
        result={"metrics": {}},
        roadmap={
            "index": 0,
            "completed": [],
            "goal": "goal",
            "stages": [{"title": "A"}, {"title": "B"}],
        },
    )
    n["inputs"][0]["sha"] = dataio.sha(p.root / "ledger.csv")
    n["plan"].update(name="A", steps=[{"title": "A"}])
    return p.register(n)


@pytest.mark.parametrize("scope", ["full", "sample"])
def test_manual_no_rows_sticks_to_reused_outputs_new_questions_and_stages(tmp_path, scope):
    p = source(tmp_path, scope)
    n = protected_run(p)
    branch = p.begin_plan("branch", parent=n["id"], reuse=True)
    new = p.begin_plan("new", parent=n["id"], reuse=True, new=True)
    next_stage = p.advance(n["id"])
    for item in [branch, new, next_stage]:
        assert item["local_only"]
        ctx = p.context(item["inputs"], local_only=item["local_only"])
        text, _ = adaptive.prepare("plan", {"context": ctx}, p.agent.cfg.v)
        assert "SYNTH_RAW_" not in text and ctx["record_scope"] == "summary"
    assert p.context()["record_scope"] == "summary"


def test_reopen_older_branch_recovers_parent_sharing_policy(tmp_path):
    p = source(tmp_path)
    n = protected_run(p)
    child = p.begin_plan("branch", parent=n["id"], reuse=True)
    child.pop("local_only", None)
    p.register(child)
    saved = project(tmp_path)
    assert saved.node(child["id"])["local_only"]


@pytest.mark.parametrize(
    "scope,summary_only,count", [("full", True, 0), ("summary", False, 0), ("sample", False, 8)]
)
def test_input_text_cannot_reenter_through_reference_documents(
    tmp_path, scope, summary_only, count
):
    text = "\n".join(f"SYNTH_TEXT_{i:02}" for i in range(1, 15))
    (tmp_path / "survey.txt").write_text(text, "utf8")
    (tmp_path / "copy.md").write_text(text, "utf8")
    (tmp_path / "notes.md").write_text("survey notes SYNTH_REFERENCE", "utf8")
    p = source(tmp_path, scope)
    selected = [{"path": "survey.txt", "key": ""}]
    references = library.lookup(p, "survey SYNTH_TEXT_14")
    assert len(references) == 3
    for sources in [None, references]:
        ctx = p.context(
            selected,
            query="survey SYNTH_TEXT_14",
            references=sources,
            local_only=summary_only,
            preview_sample=scope == "sample",
        )
        sent, _ = adaptive.prepare("test", ctx, p.agent.cfg.v)
        assert "SYNTH_TEXT_14" not in sent and "SYNTH_REFERENCE" in sent
        assert len(ctx["datasets"][0].get("records", [])) == count
        assert [d["name"] for d in ctx["documents"]] == ["notes.md"]


def test_retry_preserves_the_widest_outbound_scope():
    agent = Agent(None)
    n = {
        "question": "audit",
        "plan": {"name": "check"},
        "ops": [{"id": "x", "title": "check", "step": {"detail": "count"}}],
    }
    seen = []

    def ask(system, payload):
        sent, _ = adaptive.prepare(system, payload, {"scope": "full", "context_window": 32768})
        seen.append("SYNTH_RAW" in sent)
        return {"blocks": [{"op_id": "x", "source": "metrics['n']=len(tables[0])"}]}

    agent.ask = ask
    ctx = {
        "datasets": [{"records": [{"tag": "SYNTH_RAW"}]}],
        "record_scope": "full",
        "documents": [],
    }
    blocks = agent.code(ctx, n)
    agent.code(ctx, n, error="ValueError: test", previous=blocks)
    assert seen == [True, False]
    assert n["code_record_scope"] == n["code_attempted_record_scope"] == "full"
    assert n["code_repair_record_scope"] == "summary"


def test_identical_text_copy_of_csv_is_not_a_bypass(tmp_path):
    p = source(tmp_path)
    (tmp_path / "audit.txt").write_bytes((tmp_path / "ledger.csv").read_bytes())
    p.refresh()
    assert not p.context(query="audit", local_only=True)["documents"]


def test_summary_only_across_edit_run_retry_chat_and_branch(tmp_path, monkeypatch):
    (tmp_path / "audit.md").write_text("SYNTH_REFERENCE", "utf8")
    p = source(tmp_path)
    use_installed_runtime(monkeypatch, tmp_path)
    sent = []

    def ask(instruction, data):
        body, _ = adaptive.prepare(instruction, data, p.agent.cfg.v)
        sent.append(("SYNTH_RAW_" in body, "SYNTH_REFERENCE" in body))
        if "设计一个最适合" in instruction:
            return {
                "plan": {
                    "name": "count",
                    "summary": "count",
                    "cleaning": "all",
                    "focus": "count",
                    "steps": [{"title": "count", "detail": "count", "why": "count"}],
                }
            }
        if "Python 主体" in instruction:
            code = ("import math as mathlib\n" if data["error"] else "") + (
                "metrics['N']=mathlib.floor(len(tables[0]))\ncheckpoint(tables[0])\n"
                "chart('amount',[dict(type='bar', x=tables[0].tag.tolist(), y=tables[0].value.tolist())])"
            )
            return {"blocks": [{"op_id": data["ordered_ops"][0]["op_id"], "source": code}]}
        if "只根据计算指标" in instruction:
            return {"interpretation": "two", "primary_metric": "N"}
        if "只写一张交互图" in instruction:
            return {"source": "chart(title, traces, layout)"}
        if "对项目中的追问" in instruction:
            return {"intent": "explain", "answer": "two"}
        pytest.fail("Unexpected model request")

    p.agent.ask = ask
    queue = tasks.Tasks()

    def design(**args):
        rid = queue.design(p, {**args, "instance": p.instance})["id"]
        stop = time.monotonic() + 10
        while queue.pulse()["jobs"]:
            assert time.monotonic() < stop
            time.sleep(0.02)
        n = p.node(rid)
        assert not n.get("error") and n["local_only"]
        return n

    n = design(question="audit", summary_only=True)
    n = design(question="audit", parent=n["id"], request="audit again")
    p.manual_plan(n["id"], copy.deepcopy(n["plan"]), n["revision"])
    n = p.run(n["id"], threading.Event(), lambda _: None, [])
    assert n["status"] == "done" and n["local_only"] and n["code_repair_record_scope"] == "summary"
    p.chat(n["id"], "audit")
    redraw.script_for(p.agent, n["result"]["charts"][0], "redraw")
    fork = p.manual_plan(n["id"], copy.deepcopy(n["plan"]), n["revision"])
    assert p.node(fork["id"])["local_only"]
    design(question="audit", parent=n["id"], request="audit branch", reuse=True)
    assert not any(raw for raw, doc in sent)
    assert [doc for raw, doc in sent] == [True, True, True, False, False, True, False, True]


def test_rejected_initial_rows_stay_visible_on_plan_and_code_audit(tmp_path, monkeypatch):
    p = source(tmp_path)
    p.agent = Agent(p.agent.cfg)
    monkeypatch.setattr(p.agent.cfg, "secret", lambda: "")
    monkeypatch.setattr(p.agent.cfg, "read_window", lambda: {"context_window": 32768})
    seen = []

    def post(url, **kw):
        data = json.loads(kw["json"]["messages"][1]["content"])
        seen.append("SYNTH_RAW" in str(data))
        if seen[-1]:
            return httpx.Response(413)
        if "ordered_ops" in data:
            reply = {
                "blocks": [{"op_id": data["ordered_ops"][0]["op_id"], "source": "metrics['n']=1"}]
            }
        else:
            reply = {
                "plan": {
                    "name": "count",
                    "summary": "count",
                    "cleaning": "all",
                    "focus": "count",
                    "steps": [{"title": "count", "detail": "count", "why": "count"}],
                }
            }
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(reply)}}]})

    monkeypatch.setattr(httpx, "post", post)
    preview = sharing.SamplePreview.create(p, "audit", p.context(preview_sample=True))
    n = p.register(p.begin_plan("audit"))
    p.finish_plan(n, sample_preview=preview)
    assert n["request_info"]["record_scope"] == "summary"
    assert n["request_info"]["attempted_record_scope"] == "sample"
    assert n["local_only"]
    # A code request never inherits the sample, even with a legacy "full" value.
    fresh = {"question": n["question"], "plan": n["plan"], "ops": n["ops"]}
    p.agent.code(p.context(), fresh)
    assert fresh["code_record_scope"] == "summary"
    assert fresh["code_attempted_record_scope"] == "summary"
    assert seen == [True, False, False]


def _sample_bridge(root, monkeypatch, *, scope="summary", first_probe=False, reject_images=False):
    """Exercise the actual bridge, background planner and HTTP serializer with synthetic rows."""
    from lab import probe
    from lab.desktop import Bridge

    p = source(root, scope)
    (root / "ledger.csv").write_text(
        "tag,value\n" + "".join(f"SYNTH_CELL_{i:02},{i}\n" for i in range(12)), "utf8"
    )
    p.refresh()
    cfg = p.agent.cfg
    cfg.v.update(url="https://demo.test/v1", documents=reject_images, document_images=reject_images)
    monkeypatch.setattr(cfg, "secret", lambda: "")
    monkeypatch.setattr(cfg, "read_window", lambda: {"context_window": 32768})
    monkeypatch.setattr(httpx, "get", lambda *a, **kw: pytest.fail("unexpected metadata lookup"))
    bridge = Bridge(cfg)
    bridge._p = p
    p.agent = bridge._agent
    sent = []

    def local(runtime, frames, spec, cancel, sources):
        assert len(frames[0]) == 12 and frames[0].iloc[-1]["tag"] == "SYNTH_CELL_11"
        return {"m1": len(frames[0])}

    def post(url, **kw):
        content = kw["json"]["messages"][1]["content"]
        sent.append(json.loads(content[0]["text"] if isinstance(content, list) else content))
        if reject_images and len(sent) == 1:
            assert isinstance(content, list) and content[-1]["type"] == "image_url"
            return httpx.Response(415)
        if first_probe and len(sent) == 1:
            response = {
                "probe": {
                    "purpose": "count rows",
                    "measures": [{"key": "m1", "label": "rows", "table": 0, "fields": ["tag"]}],
                    "code": "metrics['m1'] = len(tables[0])",
                }
            }
        elif "ordered_ops" in sent[-1]:
            response = {
                "blocks": [
                    {
                        "op_id": sent[-1]["ordered_ops"][0]["op_id"],
                        "source": "metrics['n'] = len(tables[0])",
                    }
                ]
            }
        else:
            response = {
                "plan": {
                    "name": "count",
                    "summary": "count",
                    "cleaning": "all",
                    "focus": "count",
                    "steps": [{"title": "count", "detail": "count", "why": "count"}],
                }
            }
        return httpx.Response(
            200, json={"choices": [{"message": {"content": json.dumps(response)}}]}
        )

    monkeypatch.setattr(probe, "execute", local)
    monkeypatch.setattr(httpx, "post", post)
    return bridge, sent


def _sample_preview(bridge):
    args = {"instance": bridge._p.instance, "query": "audit", "preview_sample": True}
    result = bridge.call("context", args)
    assert result["ok"], result
    ctx = result["data"]
    rows = ctx["datasets"][0]["records"]
    assert [r["tag"] for r in rows] == [f"SYNTH_CELL_{i:02}" for i in range(8)]
    assert ctx["record_scope"] == "sample" and ctx["sample_token"]
    assert "SYNTH_CELL" not in repr(bridge._sample_preview)
    return {"instance": args["instance"], "question": "audit", "sample_token": ctx["sample_token"]}


def _wait_sample_plan(bridge, result):
    assert result["ok"], result
    deadline = time.monotonic() + 10
    while bridge.pulse()["jobs"]:
        assert time.monotonic() < deadline
        time.sleep(0.01)
    return bridge._p.node(result["data"]["id"])


def test_sample_token_grants_first_planning_turn_only(tmp_path, monkeypatch):
    bridge, sent = _sample_bridge(tmp_path, monkeypatch, first_probe=True)
    p = bridge._p
    args = _sample_preview(bridge)
    assert not sent
    started = bridge.call("design", args)
    replay = bridge.call("design", args)
    assert not replay["ok"] and replay["error"] == sharing.EXPIRED
    node = _wait_sample_plan(bridge, started)
    assert node["status"] == "pending", node.get("error")
    assert len(sent) == 2
    assert sent[0]["context"]["record_scope"] == "sample"
    assert len(sent[0]["context"]["datasets"][0]["records"]) == 8
    assert "SYNTH_CELL_07" in str(sent[0]) and "SYNTH_CELL_08" not in str(sent[0])
    assert sent[1]["context"]["exploration"]["findings"][0]["metrics"] == {"m1": 12}
    assert node["request_info"]["attempted_record_scope"] == "sample"
    assert node["request_info"]["record_scope"] == "summary"
    assert args["sample_token"] not in str(node) and "SYNTH_CELL_" not in str(node)
    assert p.agent.cfg.v["scope"] == "summary"
    p.agent.code(p.context(), node)
    another = _wait_sample_plan(
        bridge, bridge.call("design", {"instance": p.instance, "question": "audit"})
    )
    assert another["status"] == "pending" and len(sent) == 4
    assert args["sample_token"] not in str(sent) and "sample_token" not in str(sent)
    assert "SYNTH_CELL_" not in str(sent[1:]) and '"records"' not in json.dumps(sent[1:])


@pytest.mark.parametrize("scope", ["summary", "sample", "full"])
def test_summary_preview_and_submission_never_inherit_sample(tmp_path, monkeypatch, scope):
    bridge, sent = _sample_bridge(tmp_path, monkeypatch, scope=scope)
    args = _sample_preview(bridge)
    summary = bridge.call("context", {"instance": args["instance"], "query": "audit"})["data"]
    assert summary["record_scope"] == "summary" and "sample_token" not in summary
    assert "records" not in summary["datasets"][0] and "SYNTH_CELL_" not in str(summary)
    assert bridge.call("design", args)["error"] == sharing.EXPIRED
    node = _wait_sample_plan(
        bridge,
        bridge.call(
            "design", {"instance": args["instance"], "question": "audit", "summary_only": True}
        ),
    )
    assert node["status"] == "pending" and len(sent) == 1
    assert "SYNTH_CELL_" not in str(sent) and '"records"' not in json.dumps(sent)
    assert sent[0]["context"]["record_scope"] == "summary"


@pytest.mark.parametrize(
    "change",
    ["model", "endpoint", "documents", "selection", "expired", "question", "parent", "token"],
)
def test_sample_token_rejected_before_unapproved_request(tmp_path, monkeypatch, change):
    from dataclasses import replace

    bridge, sent = _sample_bridge(tmp_path, monkeypatch)
    args = _sample_preview(bridge)
    if change == "model":
        bridge._cfg.v["model"] = "different"
    elif change == "endpoint":
        bridge._cfg.v["url"] = "https://other.test/v1"
    elif change == "documents":
        bridge._cfg.v["documents"] = True
    elif change == "selection":
        bridge._p.info["selected"] = []
    elif change == "expired":
        bridge._sample_preview = replace(bridge._sample_preview, deadline=time.monotonic() - 1)
    elif change == "question":
        args["question"] = "different"
    elif change == "parent":
        args["parent"] = "previous-analysis"
    else:
        args["sample_token"] = "unissued"
    result = bridge.call("design", args)
    assert not result["ok"] and result["error"] == sharing.EXPIRED
    assert not sent and not bridge._p.info["nodes"] and not bridge.pulse()["jobs"]


@pytest.mark.parametrize("changed", ["SYNTH_CELL_01,1", "SYNTH_CELL_11,11"])
def test_sample_token_checks_whole_file_before_post(tmp_path, monkeypatch, changed):
    bridge, sent = _sample_bridge(tmp_path, monkeypatch)
    args = _sample_preview(bridge)
    file = tmp_path / "ledger.csv"
    body = file.read_text("utf8").replace(changed, "CHANGED_VALUE,24688")
    file.write_text(body, "utf8")
    result = bridge.call("design", args)
    error = _wait_sample_plan(bridge, result).get("error") if result["ok"] else result["error"]
    assert error == sharing.EXPIRED and not sent
    assert bridge.call("design", args)["error"] == sharing.EXPIRED


def test_one_time_rows_are_removed_on_image_fallback(tmp_path, monkeypatch):
    bridge, sent = _sample_bridge(tmp_path, monkeypatch, reject_images=True)

    def lookup(*args, **kwargs):
        return [
            {
                "name": "memo.pdf",
                "location": "p.1",
                "part": 1,
                "text": "synthetic",
                "image_status": "synthetic",
                "_pictures": ["data:image/jpeg;base64,AAAA"],
            }
        ]

    monkeypatch.setattr(library, "lookup", lookup)
    args = _sample_preview(bridge)
    node = _wait_sample_plan(bridge, bridge.call("design", args))
    assert node["status"] == "pending", node.get("error")
    assert len(sent) == 2 and "SYNTH_CELL_00" in str(sent[0]) and "SYNTH_CELL_" not in str(sent[1])
    assert node["request_info"]["record_scope"] == "summary"
    assert node["request_info"]["attempted_record_scope"] == "sample"


def test_background_reads_authorized_references_by_name_and_page(tmp_path):
    from zipfile import ZipFile

    (tmp_path / "brief.md").write_text("CENSUS see deck.pptx slide 21", "utf8")
    (tmp_path / "survey.txt").write_text("PRIVATE_ROW", "utf8")
    (tmp_path / "copy.md").write_text("PRIVATE_ROW", "utf8")
    with ZipFile(tmp_path / "deck.pptx", "w") as z:
        for page in range(1, 31):
            z.writestr(f"ppt/slides/slide{page}.xml", f"<slide><p><t>MARKER_{page}</t></p></slide>")
    p = source(tmp_path)
    p.info["selected"] = [{"path": "survey.txt", "key": ""}]
    sent = []

    def ask(prompt, data):
        sent.append(data)
        if len(sent) == 1:
            return {"lookup": {"target": "documents", "filename": "deck.pptx", "query": "slide 21"}}
        return {"text": "ok"}

    p.agent.ask = ask
    assert p.background("CENSUS") == "ok"
    assert len(sent) == 2 and "PRIVATE_ROW" not in str(sent)
    assert set(sent[0]["reference_files"]) == {"brief.md", "deck.pptx"}
    assert "MARKER_21" not in str(sent[0])
    assert sent[1]["documents"][0]["text"] == "MARKER_21"
    assert "CENSUS see deck" in str(sent[1]["documents"])
    assert sent[1]["consulted"][0]["filename"] == "deck.pptx"
    assert "reference_files" not in json.loads(adaptive.prepare("test",sent[0],{"documents":False})[0])


def test_background_cannot_use_arbitrary_files_or_repeat_search(tmp_path):
    from lab.contracts import ModelReplyError

    (tmp_path / "notes.md").write_text("SYNTH_REFERENCE", "utf8")
    p = source(tmp_path)
    seen = []
    def ask(prompt, data):
        seen.append(data)
        return {"lookup":{"target":"documents","filename":"notes.md","query":"extra"}}
    p.agent.ask = ask
    with pytest.raises(ModelReplyError):
        p.background("initial")
    assert len(seen) == 3
    p.agent.ask = lambda *_: {"lookup":{"target":"documents","filename":"../notes.md","query":"extra"}}
    with pytest.raises(ModelReplyError):
        p.background()
    p.agent.ask = ask
    p.agent.cfg.v["documents"] = False
    with pytest.raises(ModelReplyError):
        p.background()
    assert not seen[-1]["documents"] and "reference_files" not in seen[-1]
