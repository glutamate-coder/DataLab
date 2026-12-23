"""Model boundary tests use local fixtures only and never execute provider output."""

import json
import threading

import httpx
import pytest

from lab import adaptive, contracts, probe, redraw, retry
from lab.agent import Agent, ModelReplyError, Settings

from .path_fixtures import project
from .test_selection import fixture


def respond(content, reason="stop", **extra):
    return httpx.Response(
        200,
        json={
            "choices": [
                {"finish_reason": reason, "message": {"content": content, **extra}}
            ]
        },
    )


def test_local_format_repair_preserves_string_data(monkeypatch, tmp_path):
    cfg = Settings(tmp_path)
    cfg.v.update(enabled=True, model="test")
    monkeypatch.setattr(cfg, "secret", lambda: "")
    calls = []
    raw = '{"text": "  {x,} 与 [x,] 还有 </think> 保留，\\" 署名", "next": ["A",],}'

    def post(url, **opts):
        calls.append(opts)
        return respond(
            [
                {
                    "type": "text",
                    "text": "<think>draft</think>\n\u0060\u0060\u0060json\n",
                },
                {"type": "text", "text": raw + "\n\u0060\u0060\u0060"},
            ]
        )

    monkeypatch.setattr(httpx, "post", post)
    value = Agent(cfg).ask("整理", {"background": "SENSITIVE"})
    assert value == {"text": '  {x,} 与 [x,] 还有 </think> 保留，" 署名', "next": ["A"]}
    assert len(calls) == 1
    assert contracts.parse_object(json.dumps('{"text":"ok"}')) == {"text": "ok"}
    assert contracts.parse_object('以下是回复。\n{"text":"ok"}') == {"text": "ok"}


@pytest.mark.parametrize(
    "content",
    [
        None,
        "",
        "   ",
        "SECRET",
        "{}",
        "[]",
        '[{"text":"SECRET"}]',
        '{"a":1} {"b":2}',
        '{"a":1} {',
        '{"a":"SECRET","a":"duplicate"}',
        '{"a":{"x":true, "x":false}}',
        '{"a":1e999}',
        '{"a":NaN}',
        r'{"a":"\ud800"}',
        '{"text":"SECRET"}\n{"extra"',
        '{"a":' + "[" * 1600 + "1" + "]" * 1600 + "}",
        [{"type": "refusal", "text": "SECRET"}],
    ],
)
def test_unusable_json_does_not_leak_text(content):
    with pytest.raises(ModelReplyError) as err:
        contracts.completion(respond(content))
    assert "SECRET" not in str(err.value)


@pytest.mark.parametrize(
    "response",
    [
        respond('{"code":"x=1"}', reason="length"),
        respond('<THINK>{"code":"x=1"}</THINK>'),
        respond('<think id="1">{"code":"x=1"}'),
        respond("  ", reasoning_content='{"code":"x=1"}'),
        respond([{"type": "reasoning", "text": '{"code":"x=1"}'}]),
        httpx.Response(200, json={"choices": []}),
        respond('{"code":"x=1"}', reason="content_filter"),
        respond('{"code":"x=1"}', refusal="SECRET"),
        httpx.Response(200, json={"error": {"message": "SECRET"}}),
    ],
)
def test_provider_limits_or_refusal_never_trigger_code_retries(tmp_path, response):
    calls = []

    class Fake:
        def code(self, *args):
            calls.append(1)
            return contracts.completion(response)

    def unexpected(*args):
        pytest.fail("incomplete script must not run")

    with pytest.raises(contracts.IncompleteReplyError) as err:
        retry.run_generated(
            Fake(),
            {},
            {"ops": [{"id": "a"}]},
            None,
            tmp_path,
            lambda msg: None,
            threading.Event(),
            unexpected,
        )
    assert len(calls) == 1 and "SECRET" not in str(err.value)


def test_reply_byte_budget_is_not_a_background_word_limit(monkeypatch):
    long = "段落" * 5000
    assert (
        contracts.text(
            contracts.completion(respond(json.dumps({"text": long}))), "背景"
        )
        == long
    )
    monkeypatch.setattr(contracts, "MAX_CONTENT_BYTES", 100)
    with pytest.raises(contracts.IncompleteReplyError, match="过大"):
        contracts.completion(respond(json.dumps({"text": long}, ensure_ascii=False)))


@pytest.mark.parametrize(
    "value",
    [
        '<THINK>{"draft": 1}</THINK>\n{"text":"ok"}',
        '<think mode="draft">{"draft":1}</think>\n<thinking>2</thinking>\n{"text":"ok"}',
        '{"draft":"ignore"}</think>\n\u0060\u0060\u0060json\n{"text":"ok",}\n\u0060\u0060\u0060',
        [
            {"type": "reasoning", "text": '{"draft":1}'},
            {"type": "text", "text": '{"text":"ok"}'},
        ],
    ],
)
def test_only_the_final_answer_can_be_used(value):
    assert contracts.completion(respond(value)) == {"text": "ok"}


def test_large_multistage_plan_preserves_body_and_falls_back_on_optional_nulls(
    tmp_path,
):
    p = project(tmp_path, True)
    val = valid()
    step = val["steps"][0]
    steps = [
        {
            **step,
            "title": f"独立分析企业 {i} 在各区域的完整指标和变化趋势",
            "short_title": "核查" if i % 2 else None,
            "risk": None,
            "formula": None,
            "symbols": None,
            "preview": None,
            "detail": "计算前先核对缺失口径。" * 120 + f"第 {i} 阶段须排除重复行。",
        }
        for i in range(40)
    ]
    val.update(steps=steps, short_title=None, question_title=None, cleaning_title=None)
    p.agent.ask = lambda *_: contracts.completion(
        respond(json.dumps({"plan": val}, ensure_ascii=False))
    )
    n = p.draft("核对各企业")
    assert len({op["id"] for op in n["ops"]}) == len(steps)
    for op, step in zip(n["ops"], steps):
        assert (
            op["step"]["detail"] == step["detail"]
            and op["step"]["title"] == step["title"]
        )
        assert len(op["title"]) <= 12 and op["step"]["preview"] == {"op": "custom"}


def valid():
    return {
        "name": "比较各地区促销前后的销售额变化",
        "summary": "全体门店",
        "cleaning": "原始记录",
        "focus": "排除春节影响",
        "steps": [
            {
                "title": "按地区核对两年度的促销前后每周变化",
                "detail": "按地区汇总",
                "why": "比较各地",
            }
        ],
    }


def test_preserves_full_titles_and_invalid_preview_is_not_executed(tmp_path):
    p = project(tmp_path, True)
    val = valid()
    val["short_title"] = "比较销售额"
    val["steps"][0].update(short_title="分地区汇总", preview={"op": "eq", "field": "x"})
    p.agent.ask = lambda *_: {"plans": [val]}
    node = p.draft("请比较")
    assert node["plan"]["full_name"] == val["name"]
    assert node["plan"]["short_title"] == "比较销售额"
    assert node["ops"][0]["title"] == "分地区汇总"
    assert node["ops"][0]["step"]["title"] == val["steps"][0]["title"]
    assert node["plan"]["steps"][0]["preview"] == {"op": "custom"}
    val["steps"][0].update(short_title={"bad": "title"})
    val["short_title"] = "过长" * 20
    model = p.agent.plan({}, "未指定", "", None)
    assert not model["short_title"] and not model["steps"][0]["short_title"]


@pytest.mark.parametrize(
    "response",
    [
        {"plans": []},
        {"plans": [valid(), valid()]},
        {"plan": valid(), "outline": {"stages": ["a"]}},
        {"clarification": {"question": "   "}},
        {"clarification": {"question": "问", "scope": "unexpected"}},
        {"outline": {"stages": ["x", " x "]}},
        {"outline": {"stages": [{"title": "a", "depends_on": ["a"]}]}},
        {"plan": {**valid(), "steps": []}},
        {"plan": {**valid(), "name": " "}},
        {"plan": {**valid(), "steps": [{"title": "a", "detail": "失效"}]}},
        {
            "plan": {
                **valid(),
                "steps": [
                    {"title": "a", "detail": "失效", "why": "b", "operations": [{}]}
                ],
            }
        },
        {
            "plan": {
                **valid(),
                "steps": [{"title": "a", "detail": {"note": "SECRET"}, "why": "b"}],
            }
        },
        {"plan": {**valid(), "steps": [{"title": "a", "detail": "a", "why": 2}]}},
        {"plan": {**valid(), "packages": [{"name": "package", "purpose": "  "}]}},
    ],
)
def test_invalid_plans_are_rejected_before_registration(tmp_path, response):
    p = project(tmp_path, True)
    p.agent.ask = lambda *_: response
    with pytest.raises(ModelReplyError) as exc:
        p.draft("比较")
    assert "SECRET" not in str(exc.value) and "pydantic" not in str(exc.value)
    assert not p.info["nodes"]


def test_execution_error_stays_local_during_repair(tmp_path):
    from lab import runner

    agent = Agent(Settings(tmp_path))
    sent = []
    node = {
        "plan": valid(),
        "ops": [{"title": "核查", "id": "x", "step": {"detail": "核查"}}],
        "question": "核对",
    }

    def ask(prompt, data):
        sent.append(data)
        if len(sent) > 1:
            raise RuntimeError("模拟断网")
        return {"blocks": [{"op_id": "x", "source": "x = int(tables[0].iloc[0, 0])"}]}

    def execute(body):
        try:
            int("LOCAL_CELL_TEST_123")
        except ValueError as err:
            raise runner.ScriptError(
                'File "C:/LocalUser/private/project.py", line 22, in _operation_0\n'
                f"ValueError: {err}"
            ) from err

    agent.ask = ask
    with pytest.raises(RuntimeError, match="模拟断网"):
        retry.run_generated(
            agent,
            {"record_scope": "summary", "datasets": []},
            node,
            None,
            tmp_path,
            lambda _: None,
            threading.Event(),
            execute,
        )
    assert (
        len(sent) == 2
        and "ValueError" in sent[1]["error"]
        and "核查" in sent[1]["error"]
    )
    assert "LOCAL_CELL_TEST_123" in node["repair_error"]
    assert "LOCAL_CELL_TEST_123" not in str(sent) and "LocalUser" not in str(sent)


def test_manual_reconfirmation_uses_safe_summary_only(tmp_path):
    from lab import runner
    from lab.agent import ConfirmationRequired

    agent = Agent(Settings(tmp_path))
    node = {
        "plan": valid(),
        "ops": [{"title": "汇总信号", "id": "x", "step": {"detail": "核查"}}],
        "question": "核对",
    }
    attempts = iter(["x = int(tables[0].iloc[0, 0])", "x = tables[0].mean()"])
    agent.ask = lambda *_: {"blocks": [{"op_id": "x", "source": next(attempts)}]}

    def execute(body):
        raise runner.ScriptError(
            "in _operation_0\nTypeError: only length-1 arrays can be converted "
            "to Python scalars LOCAL_CELL_TEST_123"
        )

    with pytest.raises(ConfirmationRequired):
        retry.run_generated(
            agent,
            {},
            node,
            None,
            tmp_path,
            lambda _: None,
            threading.Event(),
            execute,
        )
    assert "LOCAL_CELL_TEST_123" in node["failure_detail"]
    assert "LOCAL_CELL_TEST_123" not in node["failure_summary"]
    assert all(v in node["failure_summary"] for v in ("汇总信号", "TypeError", "数组"))


def test_code_repair_uses_summary_not_raw_inputs(tmp_path):
    ctx = {
        "record_scope": "full",
        "documents": [{"text": "SECRET"}],
        "datasets": [{"columns": {"x": {}}, "records": [{"x": "SECRET"}]}],
    }
    agent = Agent(Settings(tmp_path))
    node = {
        "plan": valid(),
        "ops": [{"title": "核查", "id": "x", "step": {"detail": "核查"}}],
        "question": "核对",
    }
    sent = []

    def ask(prompt, data):
        sent.append(data)
        return {
            "blocks": [
                {
                    "op_id": "x",
                    "source": "\u0060\u0060\u0060python\nx=1\n\u0060\u0060\u0060",
                }
            ]
        }

    agent.ask = ask
    previous = [
        {"source": "x = int(value)", "op_id": "x", "stage_metrics": [{"x": "SECRET"}]}
    ]
    assert (
        agent.code(ctx, node, error="KeyError: 'SECRET'", previous=previous)[0][
            "source"
        ]
        == "x=1"
    )
    assert "KeyError" in sent[0]["error"] and "SECRET" in str(previous)
    assert "SECRET" not in str(sent) and "SECRET" in str(ctx)
    assert sent[0]["context"]["record_scope"] == "summary"


@pytest.mark.parametrize(
    "reply",
    [
        {"intent": "inspect", "query": {"offset": "0"}},
        {"intent": ["branch"], "answer": "test"},
        {"intent": "explain", "answer": 2},
        {"intent": "explain", "answer": "test", "references": "x"},
        {"intent": "branch", "answer": "test", "through": ["x"]},
        {"intent": "split", "answer": "test", "op_ids": ["x", "x"]},
    ],
)
def test_invalid_questions_do_not_change_history(tmp_path, reply):
    p = fixture(tmp_path)
    p.agent.cfg.v["enabled"] = True
    p.agent.ask = lambda *_: reply
    with pytest.raises(ModelReplyError):
        p.chat("a", "这里?")
    assert not p.node("a")["messages"]


@pytest.mark.parametrize("ids", [["未知", "错误"], ["正确", "正确/均值/检验"]])
def test_unknown_or_skipped_operations_never_show_an_action(tmp_path, ids):
    p = fixture(tmp_path)
    p.agent.ask = lambda *_: {"intent": "merge", "answer": "合并", "op_ids": ids}
    with pytest.raises(ValueError, match="连续操作"):
        p.chat("a", "合并这些步骤")
    assert not p.node("a")["messages"]


def test_followup_never_readds_rejected_rows_or_private_paths(tmp_path, monkeypatch):
    p = fixture(tmp_path)
    cfg = Settings(tmp_path / "mock-config")
    cfg.v.update(enabled=True, model="test", scope="full")
    monkeypatch.setattr(cfg, "secret", lambda: "")
    p.agent = Agent(cfg)
    p.node("a")["inputs"][0]["path"] = "PRIVATE_FOLDER/data.mat"
    p.node("a")["failure_detail"] = "PRIVATE_DIAGNOSTIC"
    p.node("a")["repair_error"] = "PRIVATE_DIAGNOSTIC"
    p.node("a")["result"]["tables"] = [
        {"title": "T", "sample": [{"x": "PRIVATE_SAMPLE"}]}
    ]
    monkeypatch.setattr(p, "_checked_inputs", lambda *_: None)
    ctx = {"record_scope": "full", "datasets": [{"records": [{"x": "RAW_ROW"}]}]}
    monkeypatch.setattr(p, "context", lambda *args, **kwargs: ctx)
    sent = []

    def post(url, **kwargs):
        sent.append(kwargs["json"]["messages"][1]["content"])
        if len(sent) == 1:
            return httpx.Response(413)
        if len(sent) == 2:
            return respond('{"intent":"inspect","query":{"run_id":"a"}}')
        return respond('{"intent":"explain","answer":"查阅完成"}')

    monkeypatch.setattr(httpx, "post", post)
    p.chat("a", "查阅记录")
    assert ["RAW_ROW" in payload for payload in sent] == [True, False, False]
    assert "PRIVATE_" not in str(sent) and "data.mat" in sent[0]
    assert p.node("a")["messages"][-1]["record_scope"] == "summary"
    assert p.node("a")["messages"][-1]["attempted_record_scope"] == "full"
    assert ctx["record_scope"] == "full"


def test_boundary_applies_native_and_current_record_policy():
    native = {
        "name": "signal.mat",
        "key": "signal",
        "preview_only": True,
        "columns": {"x": {"mean": "PRIVATE_STAT"}},
        "meta": {
            "container": "MAT/scipy",
            "shape": [90000, 6],
            "sample": ["PRIVATE_SAMPLE"],
        },
        "records": [{"value": "PRIVATE_VALUE"}],
    }
    table = {"name": "ok.csv", "records": [{"x": i} for i in range(12)]}
    data = {"record_scope": "full", "datasets": [native, table]}
    sent, _ = adaptive.prepare("检查", data, {"scope": "sample"})
    parsed = json.loads(sent)
    assert "PRIVATE_" not in sent and parsed["datasets"][0]["meta"]["shape"] == [
        90000,
        6,
    ]
    assert (
        parsed["record_scope"] == "sample"
        and len(parsed["datasets"][1]["records"]) == 8
    )
    sent, _ = adaptive.prepare("检查", data, {"scope": "summary"})
    assert "records" not in sent and json.loads(sent)["record_scope"] == "summary"
    assert len(table["records"]) == 12 and "PRIVATE_" in str(native)


def test_repeated_history_lookup_cannot_run_forever(tmp_path):
    p = fixture(tmp_path)
    p.agent.cfg.v["enabled"] = True
    calls = []

    def ask(*args):
        calls.append(1)
        return {"intent": "inspect", "query": {"run_id": "a"}}

    p.agent.ask = ask
    with pytest.raises(ValueError, match="重复查阅"):
        p.chat("a", "这里?")
    assert len(calls) == 2 and not p.node("a")["messages"]


def test_text_interpretation_ping_and_suggestions():
    with pytest.raises(ModelReplyError):
        contracts.text({"text": {"secret": 1}}, "项目背景")
    with pytest.raises(ModelReplyError):
        contracts.ping({"ok": "false"})
    with pytest.raises(ModelReplyError):
        contracts.interpretation({"interpretation": []}, {})
    answer = contracts.interpretation(
        {
            "interpretation": "完成",
            "next": [1, "问题", " 问题 "],
            "primary_metric": "假指标",
        },
        {"实际指标": 1},
    )
    assert answer == {"interpretation": "完成", "next": ["问题"]}
    assert list(
        contracts.question_items(
            {"items": [{"question": "坏问题", "reason": {"details": 1}}, "有效问题"]}
        )
    ) == [{"question": "有效问题"}]


def test_provider_linebreaks_in_code_survive_local_json_cleanup():
    raw = 'Here is the response\n{"source":"x = 1\n\t# keep ,}\nprint(x)",}'
    assert contracts.parse_object(raw)["source"] == "x = 1\n\t# keep ,}\nprint(x)"
    with pytest.raises(ModelReplyError):
        contracts.parse_object('{"source":"a\nb", "source":"untrusted"}')


def test_branch_reply_has_display_fallback_but_no_executable_instruction():
    from lab.context import resolve_intent

    change = "改成按物种计算体重中位数。"
    original = {
        "intent": "branch",
        "through": "root",
        "instruction": change,
        "references": None,
    }
    result = resolve_intent(
        contracts.chat(original),
        {"run_id": "x"},
        {"nodes": [{"id": "x", "ops": [{"id": "s1"}]}]},
    )
    assert result["answer"] == change and result["through"] == "root"
    assert "instruction" not in result and "answer" not in original
    with pytest.raises(ModelReplyError):
        contracts.chat({"intent": "explain", "instruction": change})


def test_unwrapped_plan_and_optional_fields_do_not_weaken_action_validation():
    raw = dict(valid(), through=None, packages=None)
    raw["steps"][0].update(operations=None, preview="custom")
    kind, body = contracts.design(raw)
    assert kind == "plan"
    fields = contracts.plan_fields(body)
    assert "through" not in fields and "packages" not in fields
    assert fields["steps"][0]["preview"] == {"op": "custom"}
    assert "operations" not in fields["steps"][0]
    with pytest.raises(ModelReplyError):
        contracts.design(dict(raw, probe={"code": "pass"}))


def test_budget_retains_recent_chat_in_current_and_inspected_runs():
    messages = [{"text": "x" * 2000} for _ in range(12)] + [
        {"text": "最后提问"},
        {"text": "最后答复"},
    ]
    raw = {
        "context": {
            "evidence": [{"messages": messages}],
            "branch_decisions": ["排除缺测"],
        },
        "lookups": [{"items": [{"messages": messages}]}],
        "text": "延续刚才的口径",
    }
    compact = json.loads(adaptive.pack("system", raw, 4096))
    assert compact["context"]["evidence"][0]["messages"] == messages[-2:]
    assert compact["lookups"][0]["items"][0]["messages"] == messages[-2:]
    assert compact["context"]["branch_decisions"] == ["排除缺测"]
    assert len(messages) == 14


def test_redraw_and_probe_validation_does_not_run_bad_code(tmp_path):
    agent = Agent(Settings(tmp_path))
    agent.ask = lambda *_: {"source": "chart("}
    with pytest.raises(ModelReplyError, match="原图已保留"):
        redraw.script_for(agent, {"traces": [], "title": "图"}, "修改")
    with pytest.raises(probe.InvalidProbe):
        probe.validate(
            {
                "code": "pass",
                "measures": [
                    {"table": True, "key": "m1", "label": "项目", "fields": ["x"]}
                ],
            },
            [{"columns": {"x": {}}}] * 2,
        )


def test_failed_json_recovery_excludes_first_reply_and_samples(tmp_path, monkeypatch):
    cfg = Settings(tmp_path)
    cfg.v.update(enabled=True, model="test", scope="sample")
    monkeypatch.setattr(cfg, "secret", lambda: "")
    calls = []

    def post(url, **opts):
        calls.append(opts["json"]["messages"])
        return respond("bad BAD_REPLY") if len(calls) == 1 else respond('{"text":"ok"}')

    monkeypatch.setattr(httpx, "post", post)
    assert Agent(cfg).ask("比较", {"comparable_metrics": []}) == {"text": "ok"}
    assert len(calls) == 2 and "BAD_REPLY" not in str(calls[1])
    calls.clear()
    with pytest.raises(ModelReplyError):
        Agent(cfg).ask(
            "规划",
            {
                "context": {
                    "exploration": {},
                    "record_scope": "sample",
                    "datasets": [{"records": [{"value": "SENSITIVE"}]}],
                }
            },
        )
    assert len(calls) == 1
    calls.clear()

    def truncated(url, **opts):
        calls.append(opts)
        return respond("...", "length")

    monkeypatch.setattr(httpx, "post", truncated)
    with pytest.raises(contracts.OutputLimitError):
        Agent(cfg).ask("推荐", {"exploration": {}})
    assert len(calls) == 1


def test_recommendation_limits_and_clarification():
    from lab.explore import recommendation_limit

    assert recommendation_limit("核实 3 组有效样本，再给一个有价值的问题。") == 1
    assert recommendation_limit("请列出两条建议") == 2
    assert recommendation_limit("Suggest one useful follow-up.") == 1
    assert recommendation_limit("给我三个城市的销售趋势") is None
    assert recommendation_limit("找出 1 月销售最高的产品") is None
    assert (
        contracts.chat(dict(intent="clarify", answer="解释", question="如何计算？"))[
            "answer"
        ]
        == "如何计算？"
    )


def test_only_unused_top_level_plotly_import_can_be_omitted():
    src = "import plotly.graph_objects as go\nchart(title, traces, layout)"
    assert redraw._script(dict(source=src)) == "chart(title, traces, layout)"
    for statement in ["print(go)", "chart(title, [go.Bar()], layout)"]:
        assert redraw._script(dict(source=src + "\n" + statement)).startswith(
            "import plotly"
        )
    assert "sys" in redraw._script(
        dict(source="import sys\nchart(title, traces, layout)")
    )
    assert "plotly" in redraw._script(
        dict(source="import plotly, csv\nchart(title, traces, layout)")
    )


def test_repair_feedback_identifies_only_delimiters():
    info = contracts.repair_feedback("SyntaxError: unmatched ']' in PRIVATE_ROW", {})
    assert "右括号 ]" in info and "PRIVATE_ROW" not in info
    info = contracts.repair_feedback(
        "SyntaxError: '(' was never closed PRIVATE_ROW", {}
    )
    assert "左括号 (" in info and "PRIVATE_ROW" not in info
