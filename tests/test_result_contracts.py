"""Final and intermediate results must be safe to render before publication."""

import json
import threading

import pytest

from lab import operations, runner

from .path_fixtures import project, use_installed_runtime


def final(**overrides):
    data = {"metrics": {}, "tables": [], "checks": [], "charts": [], "answer": ""}
    return runner.read_output(runner.RunResult, json.dumps({**data, **overrides}).encode())


@pytest.mark.parametrize(
    "overrides",
    [
        {"charts": [{"title": "空图", "traces": []}]},
        {"charts": [{"title": {"invalid": "a"}, "traces": [{"type": "scatter", "y": [1]}]}]},
        {"charts": [{"title": "无类型", "traces": [{"x": [1]}]}]},
        {"charts": [{"title": "无效类型", "traces": [{"type": 12}]}]},
        {"charts": [{"title": "无效布局", "traces": [{"type": "bar", "y": [1]}], "layout": []}]},
        {"tables": [{"title": "缺文件"}]},
        {"tables": [{"title": "错误名称", "file": "table_2.csv"}]},
        {"metrics": {"x": float("nan")}},
        {"metrics": {"x": float("inf")}},
        {"metrics": {"x": "  "}},
        {"metrics": {"  ": 1}},
        {"metrics": {"x": [2, 3]}},
        {"checks": [{"text": "SECRET"}]},
        {"answer": ["SECRET"]},
    ],
)
def test_invalid_outputs_have_safe_errors(overrides):
    with pytest.raises(runner.ScriptError) as err:
        final(**overrides)
    assert "SECRET" not in str(err.value)


def test_large_chart_or_excess_metrics_report_the_budget_without_truncation(tmp_path):
    data = b'{"charts": [{"traces": [' + b"1," * 100 + b"2]}]}"
    path = tmp_path / "output.json"
    path.write_bytes(data)
    with pytest.raises(ValueError, match="100 字节，未采纳"):
        runner.getfile(tmp_path, path.name, 100)
    assert path.read_bytes() == data
    with pytest.raises(runner.ScriptError, match="批量结果请用 table"):
        final(metrics={str(i): i for i in range(runner.MAX_METRICS + 1)})


def test_wide_result_long_text_missing_and_unusual_chart_are_preserved():
    chart = {
        "title": "样本留存",
        "traces": [
            {
                "type": "sankey",
                "node": {"label": ["入组", "完成"]},
                "link": {"source": [0], "target": [1], "value": [54]},
            }
        ],
    }
    body = "复核计算条件与误差来源。" * 1000 + "最后的条件不能省略。"
    metrics = {f"列{i}": i for i in range(512)}
    result = final(
        metrics={**metrics, "缺失": None, "合格": True},
        answer=body,
        charts=[chart],
        checks=[" ", body],
    )
    assert result["answer"] == body and result["checks"] == [body]
    assert result["charts"] == [chart]
    assert result["metrics"]["合格"] is True and result["metrics"]["缺失"] is None
    assert result["metrics"]["列511"] == 511


@pytest.mark.parametrize(
    "bad",
    [
        {"metrics": {"x": [1, 2]}},
        {"checks": [{"text": "SECRET"}]},
        {"charts": [-1]},
        {"tables": [True]},
        {"before": -2},
        {"sequence": False},
    ],
)
def test_invalid_live_events_do_not_enter_history(tmp_path, bad):
    node = {"blocks": [{"source": "pass"}]}
    event = {"op_id": "a", "sequence": 0, "ports": [], "metrics": {}, "checks": [], **bad}
    (tmp_path / "step_0.json").write_text(json.dumps(event), "utf8")
    with pytest.raises(runner.ScriptError):
        operations.record(None, node, {"id": "a"}, 0, tmp_path, runner.getfile)
    assert "evidence" not in node


def test_isolated_array_scalars_and_blank_chart(tmp_path, monkeypatch):
    p = project(tmp_path, True)
    use_installed_runtime(monkeypatch, tmp_path)
    n = p.draft("核对原始记录")
    n["plan"]["steps"] = [{"title": "核对", "detail": "计算", "why": "复核"}]
    p.edit(n["id"], n["plan"], "pending")
    p.agent.ask = lambda *args: {
        "code": (
            "metrics.update({'观测值':np.array(0.5),'缺失':pd.NA,'布尔':np.bool_(True)})\n"
            "chart('空图',[dict(type='scatter',x=[],y=np.array([]))])\n"
            "chart('实图',[dict(type='indicator',value=0)])"
        )
    }
    result = p.run(n["id"], threading.Event(), lambda _: None, [])
    assert result["status"] == "done", result.get("error")
    data = result["result"]
    assert data["metrics"]["缺失"] is None and data["metrics"]["布尔"] is True
    assert data["metrics"]["观测值"] == 0.5 and len(data["charts"]) == 1
    assert data["charts"][0]["title"] == "实图"
    assert result["evidence"][result["ops"][0]["id"]]["charts"] == [0]
    assert any("暂无可显示数据" in check for check in data["checks"])


def test_an_empty_chart_alone_never_claims_success_or_retries(tmp_path, monkeypatch):
    p = project(tmp_path, True)
    use_installed_runtime(monkeypatch, tmp_path)
    n = p.draft("核对原始记录")
    n["plan"]["steps"] = [{"title": "核对", "detail": "计算", "why": "复核"}]
    p.edit(n["id"], n["plan"], "pending")
    calls = []

    def ask(*args):
        calls.append(1)
        return {"code": "chart('无数据',[])"}

    p.agent.ask = ask
    result = p.run(n["id"], threading.Event(), lambda _: None, [])
    assert result["status"] == "failed" and "暂无可显示数据" in result["error"]
    assert not result.get("result") and len(calls) == 1
