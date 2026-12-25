import copy
import threading

import pytest

from lab import retry, runner

from .path_fixtures import project, use_installed_runtime
from .scenarios import respond


def setup(path, monkeypatch, reply):
    p = project(path, True)
    use_installed_runtime(monkeypatch, path)
    n = p.draft("提示是否缩短了反应时间")
    calls = []

    def ask(prompt, data):
        if "Python 主体" not in prompt:
            return respond(prompt, data)
        calls.append(copy.deepcopy(data))
        return reply(len(calls), respond(prompt, data)["blocks"])

    p.agent.ask = ask
    return p, n, calls


def run(p, n, cancel=None):
    return p.run(n["id"], cancel or threading.Event(), lambda _: None, [])


def test_single_closure_before_conditional_preserves_indentation():
    from lab.retry import safe_edit

    before = "checks.append('质量检查'\nif missing:\n    checks.append('缺失')\ncheckpoint(frame)"
    fixed = before.replace("检查'", "检查')")
    assert safe_edit(before, fixed, "SyntaxError")
    assert not safe_edit(before, fixed.replace("frame", "different"), "SyntaxError")
    assert not safe_edit(
        before, fixed.replace("if missing", "if not missing"), "SyntaxError"
    )


def test_bad_response_then_syntax_error_then_valid_script(tmp_path, monkeypatch):
    def reply(i, blocks):
        if i == 1:
            return {"blocks": [{"op_id": "wrong"}]}
        if i == 2:
            blocks[-1]["source"] += "\nprint(1"
        else:
            blocks[-1]["source"] += "\nprint(1)"
        return {"blocks": blocks}

    p, n, calls = setup(tmp_path, monkeypatch, reply)
    result = run(p, n)
    assert result["status"] == "done", result.get("error")
    assert len(calls) == 3 and calls[1]["error"] and "SyntaxError" in calls[2]["error"]
    assert len(result["code_attempts"]) == 1 and result["retry_count"] == 2
    assert len(p.info["nodes"]) == 1 and all(
        c["approved"] == n["plan"] for c in calls[:2]
    )
    assert calls[2]["approved"]["steps"] == n["plan"]["steps"][-1:]
    assert [b["op_id"] for b in calls[2]["previous"]] == [n["ops"][-1]["id"]]


def test_missing_import_is_repaired_and_successful_replay_is_offline(
    tmp_path, monkeypatch
):
    def reply(i, blocks):
        blocks[-1]["source"] = (
            ("import math as mathlib\n" if i > 1 else "")
            + "value=mathlib.sqrt(len(tables[0]))\n"
            + blocks[-1]["source"]
        )
        return {"blocks": blocks}

    p, n, calls = setup(tmp_path, monkeypatch, reply)
    result = run(p, n)
    assert result["status"] == "done", result.get("error")
    assert len(calls) == 2 and "NameError" in calls[-1]["error"]
    assert calls[-1]["previous"] and n["ops"][-1]["title"] in calls[-1]["error"]
    assert (p.folder(n) / "attempt_1.py").is_file() and len(n["code_attempts"]) == 2
    assert "NameError" in (p.folder(n) / "运行记录.txt").read_text("utf8")
    p.agent.cfg.v["enabled"] = False
    replay = run(p, n)
    assert (
        replay["status"] == "done"
        and replay["result"]["metrics"] == n["result"]["metrics"]
    )
    assert len(calls) == 2 and not replay.get("retry_count")


def test_no_duplicate_execution_then_manual_repair_in_a_new_version(
    tmp_path, monkeypatch
):
    def reply(i, blocks):
        if i <= 3:
            blocks[-1]["source"] += "\nprint(undefined_label)"
        return {"blocks": blocks}

    p, n, calls = setup(tmp_path, monkeypatch, reply)
    failed = run(p, n)
    assert failed["status"] == "failed" and len(calls) == 3
    assert "undefined_label" in failed["error"]
    assert len(failed["code_attempts"]) == 1
    assert len(failed["evidence"]) == 2
    previous = copy.deepcopy(failed)
    original = (p.folder(n) / "analysis.py").read_bytes()
    p2 = project(tmp_path)
    p2.agent = p.agent
    fixed = run(p2, p2.node(n["id"]))
    assert fixed["status"] == "done", fixed.get("error")
    assert (
        len(calls) == 4
        and "undefined_label" in calls[3]["error"]
        and calls[3]["previous"]
    )
    assert fixed["serial"] == 2 and fixed["branch"] == n["branch"]
    assert fixed["id"] != n["id"] and fixed["ops"] == previous["ops"]
    assert (
        p2.node(n["id"])["status"] == "failed"
        and (p.folder(n) / "analysis.py").read_bytes() == original
    )


def test_confirmation_not_retried(tmp_path, monkeypatch):
    p, n, calls = setup(
        tmp_path, monkeypatch, lambda i, b: {"needs_confirmation": "需要修改样本筛选"}
    )
    result = run(p, n)
    assert result["status"] == "failed" and len(calls) == 1
    assert result["failure_kind"] == "confirmation"
    assert not result["code_attempts"]


def test_changed_decision_pauses_before_execution(tmp_path, monkeypatch):
    def reply(i, blocks):
        if i == 1:
            blocks[-1]["source"] += "\nprint(undefined_label)"
        else:
            blocks[0]["source"] = "tables[0]=tables[0].dropna()\n" + blocks[0]["source"]
        return {"blocks": blocks}

    p, n, calls = setup(tmp_path, monkeypatch, reply)
    result = run(p, n)
    assert result["status"] == "failed" and len(calls) == 2
    assert (
        result["failure_kind"] == "confirmation" and len(result["code_attempts"]) == 1
    )
    assert (p.folder(n) / "proposed_repair.py").exists()
    with pytest.raises(ValueError, match="确认"):
        run(p, n)


def test_cancel_while_generating_stops_retries(tmp_path, monkeypatch):
    stop = threading.Event()

    def reply(i, blocks):
        stop.set()
        return {"blocks": []}

    p, n, calls = setup(tmp_path, monkeypatch, reply)
    assert run(p, n, stop)["status"] == "cancelled"
    assert len(calls) == 1 and not n["code_attempts"]


def test_environment_errors_do_not_trigger_repair(tmp_path, monkeypatch):
    p, n, calls = setup(tmp_path, monkeypatch, lambda i, b: {"blocks": b})

    def fail(*args, **kwargs):
        raise RuntimeError("无法创建 AppContainer 身份")

    monkeypatch.setattr(runner, "execute", fail)
    result = run(p, n)
    assert result["status"] == "failed" and len(calls) == 1
    assert "AppContainer" in result["error"]


def test_only_technical_repairs_pass_decision_check():
    source = "avg = tables[0].x.mean()\nmetrics['平均值'] = avg"
    assert retry.safe_edit(
        source, source.replace("= avg", "= float(avg)"), "输出格式错误"
    )
    typo = source.replace("= avg", "= avgg")
    assert retry.safe_edit(
        typo, source, "NameError: name 'avgg' is not defined. Did you mean: 'avg'?"
    )
    assert not retry.safe_edit(
        typo,
        source.replace("mean", "median"),
        "NameError: name 'avgg' is not defined. Did you mean: 'avg'?",
    )
    assert not retry.safe_edit(
        source, source + "\nanswer=tables[0].dropna(inplace=True)", "error"
    )
    assert not retry.safe_edit(
        source, source.replace("= avg", "= float(avg/10)"), "输出格式错误"
    )
    assert not retry.safe_edit("x=df.x.mean(", "x=df.x.median()", "SyntaxError")


def test_output_error_can_be_repaired(tmp_path, monkeypatch):
    def reply(i, blocks):
        blocks[-1]["source"] += "\nchart('结果', " + ("{}" if i == 1 else "[]") + ")"
        return {"blocks": blocks}

    p, n, calls = setup(tmp_path, monkeypatch, reply)
    result = run(p, n)
    assert result["status"] == "done" and len(calls) == 2
    assert "traces" in calls[1]["error"]
    assert result["result"]["metrics"]
    assert not any(chart["title"] == "结果" for chart in result["result"]["charts"])
    assert any("暂无可显示数据" in item for item in result["result"]["checks"])


def test_repair_budget_after_real_failures(tmp_path, monkeypatch):
    def reply(i, blocks):
        blocks[-1]["source"] += f"\nprint(caption_{i})"
        return {"blocks": blocks}

    p, n, calls = setup(tmp_path, monkeypatch, reply)
    result = run(p, n)
    assert len(calls) == len(result["code_attempts"]) == 3
    assert result["status"] == "failed" and "caption_3" in result["error"]
    assert "caption_1" in (p.folder(n) / "attempt_1.py").read_text("utf8")
    assert "caption_2" in (p.folder(n) / "attempt_2.py").read_text("utf8")
    assert "caption_3" in (p.folder(n) / "analysis.py").read_text("utf8")
    assert "caption_2" in calls[2]["error"]
    # Only the failing block needs new code, even on the second repair attempt.
    target = n["ops"][-1]["id"]
    for data in calls[1:]:
        assert [v["op_id"] for v in data["previous"]] == [target]
        assert [v["op_id"] for v in data["ordered_ops"]] == [target]
        assert data["approved"]["steps"] == n["plan"]["steps"][-1:]
        assert data["batch"]["incoming"] == result["blocks"][-2]["source"]


def test_older_repair_and_invalid_syntax_guard():
    older = dict(
        folder="old",
        status="failed",
        plan={"engine": "ai"},
        ops=[{}],
        error="修复涉及计算代码，已暂停。",
        log=[
            "Traceback (most recent call last):\nNameError: missing",
            "修复脚本错误 · 1/2",
        ],
    )
    assert retry.can_repair(older)
    assert not retry.safe_edit(
        "samples = df[1:10]\nprint(1", "samples = df[1,10]\nprint(1)", "SyntaxError"
    )


def test_auth_failure_during_repair_keeps_the_last_worker_error(tmp_path, monkeypatch):
    def reply(i, blocks):
        if i > 1:
            raise RuntimeError("模型接口返回 HTTP 401")
        blocks[-1]["source"] += "\nprint(unknown_label)"
        return {"blocks": blocks}

    p, n, calls = setup(tmp_path, monkeypatch, reply)
    result = run(p, n)
    assert result["status"] == "failed" and "401" in result["error"] and len(calls) == 2
    assert retry.can_repair(result) and "unknown_label" in result["repair_error"]


def test_unmatched_closer_correction_is_exact_and_keeps_original():
    from lab import retry
    source = "flow = df['流量'].dropna()\nmetrics['比例（%）'] = float((flow <= 800).mean() * 100)]"
    original = [{"op_id": "id", "source":source}]
    assert retry._remove_extra_closer(original) == [{"op_id":"id","source":source[:-1]}]
    assert original[0]["source"] == source
    for invalid in ["answer=']'", "result = data[1:10)", "result=f(x", "y = z]]", "x = 1 # ]"]:
        assert retry._remove_extra_closer([dict(source=invalid)]) is None


def test_correct_closer_never_changes_expression_or_joins_tokens():
    from lab import retry
    for ambiguous in ["x=(1+2)*3)", "x=f(a)+b)", "foo()\nanswer = f(x))", "x=1)2", "x=im)age", "x=2*)*4"]:
        assert retry._remove_extra_closer([dict(source=ambiguous)]) is None
    assert not retry.safe_edit("if ok: emit()); count()", "if ok: emit();\ncount()", "SyntaxError")
    both = [dict(source="x=1)"), dict(source="y=2]")]
    assert retry._remove_extra_closer(both) == [dict(source="x=1"), dict(source="y=2")]
    assert retry._remove_extra_closer([both[0], dict(source="y=")]) is None
    assert retry.safe_edit("y = int(a.sum()]", "y = int(a.sum())", "SyntaxError")
    assert not retry.safe_edit("y = int(a.sum()]", "y = int(a.max())", "SyntaxError")
    assert not retry.safe_edit("y = [x,3)", "y = (x,3)", "SyntaxError")
