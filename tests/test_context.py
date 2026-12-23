import json

from lab.context import build_context, query_project

from .test_selection import fixture


def test_focus_keeps_project_visible(tmp_path):
    p = fixture(tmp_path)
    focus = dict(run_id="a", op_id="正确")
    p.info["paths"].update(selection=focus, folded=["正确"])
    p.node("b")["messages"].append(dict(role="user", text="旁支讨论"))
    ctx = build_context(p.info, focus)
    assert ctx["focus"]["op_id"] == "正确"
    assert {r["run_id"] for r in ctx["project_overview"]} == {"a", "b", "c"}
    assert set(ctx["dependent_runs"]) == {"a", "b"}
    assert "旁支讨论" in json.dumps(query_project(p.info, dict(run_id="b")), ensure_ascii=False)
    n = p.chat("a", "这里影响了什么", at=focus)
    assert n["messages"][-1]["intent"] == "explain"
    assert n["messages"][-1]["at"]["op_id"] == "正确"
    assert p.snapshot()["slice"]["steps"][-1]["id"] == "正确"


def test_other_project_and_scopes(tmp_path):
    p = fixture(tmp_path)
    p.agent.cfg.v["enabled"] = True
    p.node("b")["result"]["tables"] = [dict(title="T", sample=[{"secret": "NO_ROWS"}], rows=1)]
    calls = []

    def ask(prompt, data):
        calls.append(data)
        if len(calls) == 1:
            return dict(intent="inspect", query={"run_id": "b"})
        return dict(
            intent="explain", answer="见中位数路径", references=[dict(run_id="b", op_id="正确/中位数")]
        )

    p.agent.ask = ask
    p.chat("a", "这里影响了什么", at=dict(run_id="a", op_id="正确"))
    assert len(calls) == 2 and "NO_ROWS" not in json.dumps(calls)
    assert p.node("a")["messages"][-1]["references"][0]["run_id"] == "b"
    assert p.info["current"] == "a"
    assert not query_project(p.info, dict(run_id="unknown"))["items"]


def test_edit_from_middle(tmp_path):
    from .path_fixtures import project
    from .test_workflow import select

    p = project(tmp_path, True)
    select(p, 1)
    n = p.draft("信度")
    p.chat(n["id"], "从反向计分之后检查信度")
    assert n["messages"][-1]["through"] == n["ops"][0]["id"]
    p.chat(n["id"], "拆分反向计分和总分")
    assert n["messages"][-1]["op_ids"] == [x["id"] for x in n["ops"][:2]]


def test_large_tree_paging(tmp_path):
    import copy

    p = fixture(tmp_path)
    for i in range(12):
        p.info["nodes"].append({**copy.deepcopy(p.node("c")), "id": f"r{i}"})
    page = query_project(p.info, {})
    more = query_project(p.info, {"offset": page["next_offset"]})
    assert len(page["items"]) == 6 and more["items"][0]["run_id"] == "r3"
    p.node("r2")["result"]["answer"] = "新的结果"
    assert "新的结果" in str(build_context(p.info, {"run_id": "a"})["project_overview"])


def test_unknown_anchor(tmp_path):
    from lab.context import resolve_intent

    p = fixture(tmp_path)
    assert (
        resolve_intent(dict(intent="branch", through="unknown"), dict(run_id="a"), p.info)["intent"]
        == "clarify"
    )
