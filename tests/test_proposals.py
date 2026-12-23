import pytest

from .path_fixtures import project


def test_draft_does_not_fork(tmp_path):
    p = project(tmp_path, True)
    n = p.draft("反应时间")
    for _ in range(3):
        p.edit(n["id"], n["plan"], "draft")
    assert not p.snapshot()["tree"][0]["roots"] and n["revision"] == 4
    assert not (tmp_path / "分析结果").exists()
    p.discard(n["id"])
    assert p.snapshot()["tree"] == []


def test_remove_filter_recomputes_suffix(tmp_path, monkeypatch):
    from .path_fixtures import use_installed_runtime
    from .test_workflow import calculate

    use_installed_runtime(monkeypatch, tmp_path)
    p = project(tmp_path, True)
    a = p.draft("反应时间", "剔除极端值")
    calculate(p, a)
    b = p.draft(a["question"], "不剔除", a["id"])
    assert b["diff"]["shared"] == 1 and b["diff"]["removed"]
    assert b["ops"][1]["id"] != a["ops"][2]["id"]


def test_double_accept(tmp_path):
    p = project(tmp_path, True)
    a = p.draft("反应时间")
    with pytest.raises(ValueError):
        p.reserve(a["id"], [], revision=0)
    p.reserve(a["id"], [], revision=1)
    with pytest.raises(ValueError):
        p.reserve(a["id"], [], revision=1)
    assert len(list(tmp_path.rglob("Run_*"))) == 1


def test_resume_only_changed_operations_from_same_stage(tmp_path, monkeypatch):
    from copy import deepcopy
    from lab import artifacts, runner
    from .path_fixtures import use_installed_runtime
    from .test_workflow import calculate

    (tmp_path / "cost.csv").write_text("cost\n1\n2\n3\n", encoding="utf8")
    use_installed_runtime(monkeypatch, tmp_path)
    p = project(tmp_path)
    plan = dict(
        name="成本趋势",
        summary="分析费用",
        focus="每笔订单",
        cleaning="原始数据",
        steps=[
            dict(title=title, detail=detail, why="核对数据")
            for title, detail in [("换算", "乘 2"), ("费用统计", "平均值"), ("绘图", "柱状图")]
        ],
    )
    calls = []

    def ask(prompt, data):
        if "设计一个" in prompt:
            return {"plan": deepcopy(plan)}
        if "ordered_ops" not in data:
            return {"interpretation": "已核对"}
        blocks = []
        for item in data["ordered_ops"]:
            source = {
                "乘 2": "df=tables[0].assign(cost=tables[0].cost*2)\nmetrics['行数']=len(df)\nchecks.append('无缺失')\ncheckpoint(df)",
                "平均值": "metrics['费用']=tables[0].cost.mean()",
                "最大值": "metrics['费用']=tables[0].cost.max()",
                "柱状图": "kind='bar'",
                "散点图": "kind='scatter'",
            }[item["detail"]]
            if item["title"] == "费用统计":
                source += "\nassert metrics['行数']==3\ncheckpoint(tables[0])\ncheckpoint(pd.DataFrame({'value':[metrics['费用']]}),'model')\ntable('统计表',tables[0])"
            if item["title"] == "绘图":
                source += "\nassert checks==['无缺失'] and inputs['model'].value.iloc[0]==metrics['费用']\nchart('费用',[dict(type=kind,x=[1],y=[metrics['费用']])])\nanswer=str(metrics['费用'])"
            blocks.append(dict(op_id=item["op_id"], source=source))
        calls.append([x["detail"] for x in data["ordered_ops"]])
        return dict(blocks=blocks)

    p.agent.ask = ask
    starts = []
    execute = runner.execute

    def capture(*args, **kwargs):
        starts.append(args[-1])
        return execute(*args, **kwargs)

    monkeypatch.setattr(runner, "execute", capture)
    root = p.draft("比较成本")
    assert calculate(p, root) == {"行数": 3, "费用": 4}
    original = deepcopy(root["result"])
    plan["steps"][2]["detail"] = "散点图"
    draw = p.draft(root["question"], "只改图", root["id"])
    assert draw["diff"]["shared"] == 2 and draw["diff"]["changed"] == ["绘图"]
    assert len(draw["diff"]["changes"]) == 1 and draw["ops"][:2] == root["ops"][:2]
    ref = draw["resume"]["ports"]["model"]
    artifacts.file_for(p, ref).unlink()
    with pytest.raises(ValueError, match="确认复算"):
        p.reserve(draw["id"], [])
    assert artifacts.resolve(p, ref)["steps"] == ["费用统计"]
    import threading

    artifacts.restore(p, ref, threading.Event())
    assert calculate(p, draw) == {"行数": 3, "费用": 4}
    assert draw["result"]["checks"] == ["无缺失"]
    assert draw["result"]["charts"][0]["traces"][0]["type"] == "scatter"
    assert any(t["title"] == "统计表" for t in draw["result"]["tables"])
    assert draw["blocks"][:2] == root["blocks"][:2]
    plan["steps"][1]["detail"] = "最大值"
    changed = p.node(p.manual_plan(draw["id"], plan, draw["revision"])["id"])
    assert changed["diff"]["shared"] == 1 and changed["diff"]["changed"] == ["费用统计", "绘图"]
    assert calculate(p, changed) == {"行数": 3, "费用": 6}
    assert starts == [0, 1, 2, 1]
    assert calls == [["乘 2", "平均值", "柱状图"], ["散点图"], ["最大值", "散点图"]]
    assert root["result"] == original
    raw = p.node(p.manual_plan(changed["id"], plan, changed["revision"], from_root=True)["id"])
    assert not raw.get("resume") and raw["diff"]["shared"] == 0
