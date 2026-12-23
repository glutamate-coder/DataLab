"""The assistant can inspect the entire current project independently of the UI slice."""

from __future__ import annotations

import json
from pathlib import Path

from .history import all_nodes, operations, path_slice, question_numbers

CHAT = """对项目中的追问分类并作答。text 是本次请求，“这里”始终指 context.focus。先看 evidence、project_overview、dependent_runs 和 lookups，区分已计算、未计算与临时验证，只呈现与问题相关的内容。内部 ID、字段 through、依据编号只填结构化字段，不能写在 answer 里，不展示源码、命令或堆栈。
证据已足够直接返回 {"intent":"explain","answer":"先回答问题，再给必要的数字和限制"}。引用其他路径时说明方法或版本，可附 references 数组，每项用真实 run_id 和可选 op_id。只在缺历史证据时单独返回 {"intent":"inspect","query":{"run_id":"实际ID"}}，也可按 number、keyword 或 op_id 查阅，翻页用 next_offset 作为 offset。不要重复查询。
每轮只选一种动作。最终回复必须同时给 intent 和自然语言 answer。操作建议用一句话说明要改什么，未执行前不复述历史结果。需要澄清时用 clarify，answer 只写一个关键问句，不预判偏差方向或解释原因。保存结果用 save。只改已有图样式、类型或布局用 chart，当前无图却要求改图时请用户选图或确认新建。
用户明确要另建分支或正式修改原分析时，返回 {"intent":"branch","answer":"拟议修改及影响","through":"root"}。独立新问题用 new 并附 question。branch 必填顶层 through，标明当前路径中最后一个可沿用的完整输出操作 ID，改动某步时沿用其之前的输出，从头计算填 root。仅调整步骤展示粒度用 split 或 merge，并给原顺序连续的至少两个 op_ids。所有 ID 都要取自项目，不能宣称操作已经执行。"""


def overview(n, detail=False):
    result = n.get("result") or {}
    items = []
    for op in operations(n):
        ev = n.get("evidence", {}).get(op["id"], {})
        item = dict(
            op_id=op["id"],
            title=op["title"],
            outputs={k: v["rows"] for k, v in ev.get("ports", {}).items()},
        )
        if detail:
            item.update(
                detail=op["step"].get("detail"),
                metrics=ev.get("metrics"),
                checks=ev.get("checks"),
            )
        items.append(item)
    value = dict(
        run_id=n["id"],
        qid=n["qid"],
        version=n.get("serial"),
        question=n["question"],
        method=n["plan"]["name"],
        status=n["status"],
        operations=items,
        source=n.get("reuse_ref"),
        answer=result.get("answer"),
        metrics=result.get("metrics", {}),
    )
    if detail:
        value.update(
            messages=[
                {k: m.get(k) for k in ("role", "text", "at", "references")}
                for m in n.get("messages", [])
            ],
            inputs=[
                dict(path=Path(f["path"]).name, key=f.get("key")) for f in n["inputs"]
            ],
            interpretation=result.get("interpretation"),
            checks=result.get("checks"),
            focus=n["plan"].get("focus"),
            tables=[
                dict(title=t["title"], rows=t.get("rows"))
                for t in result.get("tables", [])
            ],
            figures=[c["title"] for c in result.get("charts", [])],
        )
    return value


def query_project(state, query, scope="summary"):
    offset = max(0, int(query.get("offset", 0)))
    items = []
    number = query.get("number", "").strip().upper()
    if number.removeprefix("Q").isascii() and number.removeprefix("Q").isdecimal():
        number = "Q" + (number.removeprefix("Q").lstrip("0") or "0").zfill(2)
    numbers = question_numbers(state) if number else None
    for n in state["nodes"]:
        if numbers is not None and numbers[n["qid"]] != number:
            continue
        if (
            query.get("run_id")
            and n["id"] != query["run_id"]
            or query.get("qid")
            and n["qid"] != query["qid"]
        ):
            continue
        if query.get("op_id") and query["op_id"] not in [
            o["id"] for o in operations(n)
        ]:
            continue
        entry = overview(n, True)
        if (
            str(query.get("keyword", "")).lower()
            not in json.dumps(entry, ensure_ascii=False).lower()
        ):
            continue
        items.append(entry)
    return dict(
        items=items[offset : offset + 6],
        next_offset=offset + 6 if len(items) > offset + 6 else None,
    )


def lineage(index, ref):
    """Trace only to the exact consumed output, never through downstream operations."""
    stack = [ref]
    seen = set()
    while stack:
        current = stack.pop()
        n = index.get(current.get("run_id"))
        if not n:
            continue
        ops = operations(n)
        oid = current.get("op_id")
        end = (
            len(ops)
            if oid is None
            else next((i + 1 for i, o in enumerate(ops) if o["id"] == oid), 0)
        )
        key = (n["id"], end)
        if key in seen or (oid and not end):
            continue
        seen.add(key)
        yield n, ops[:end]
        if n.get("reuse_ref") and end:
            ref = n["reuse_ref"]
            source = index.get(ref["run_id"])
            if source and end < len(n.get("prefix", [])):
                ref = {**ref, "op_id": operations(source)[end - 1]["id"]}
            stack.append(ref)
        stack.extend(f["source_ref"] for f in n["inputs"] if f.get("source_ref"))


def completed_steps(state, ref):
    chain = list(lineage({n["id"]: n for n in all_nodes(state)}, ref))
    steps = []
    for n, ops in reversed(chain):
        for op in ops[len(n.get("prefix", [])) :]:
            steps.append(
                dict(
                    run_id=n["id"],
                    op_id=op["id"],
                    kind=op.get("kind", "custom"),
                    title=op["title"],
                    detail=op["step"].get("detail", ""),
                )
            )
    return steps


def build_context(state, at, scope="summary", purpose="chat", refs=()):
    current = path_slice(state, at)
    focus = current["at"]
    focus["title"] = current["steps"][-1]["title"] if current["steps"] else "原始输入"
    nodes = state["nodes"]
    if purpose == "plan":
        # The previous plan and computed values are already in original.
        node = next(n for n in nodes if n["id"] == focus["run_id"])
        return dict(
            focus=focus,
            question_numbers=question_numbers(state),
            operations=overview(node)["operations"],
            figures=[c["title"] for c in (node.get("result") or {}).get("charts", [])],
        )
    index = [
        overview(n)
        if n["id"] != focus["run_id"]
        else {
            "run_id": n["id"],
            "qid": n["qid"],
            "method": n["plan"]["name"],
            "status": n["status"],
            "version": n.get("serial"),
        }
        for n in nodes
    ]
    deps = set()
    by_id = {n["id"]: n for n in all_nodes(state)}
    for n in nodes:
        for source, ops in lineage(by_id, {"run_id": n["id"]}):
            if (focus["op_id"] and any(o["id"] == focus["op_id"] for o in ops)) or (
                not focus["op_id"] and source["inputs"] == current["inputs"]
            ):
                deps.add(n["id"])
                break
    if len(json.dumps(index, ensure_ascii=False)) > 65000:
        index = [
            {k: r[k] for k in ("run_id", "qid", "method", "status", "version")}
            for r in index
        ]
    return dict(
        project_revision=state["paths"]["revision"],
        question_numbers=question_numbers(state),
        focus=focus,
        project_overview=index,
        dependent_runs=sorted(deps),
        evidence=query_project(state, {"run_id": focus["run_id"]}, scope)["items"],
        background=state["background"][-1]["text"] if state["background"] else "",
        dictionary=state["dictionary"],
    )


def resolve_intent(reply, at, state, language="zh"):
    allowed = {"explain", "new", "branch", "chart", "clarify", "split", "merge", "save"}
    if reply.get("intent") not in allowed:
        raise ValueError("模型没有返回有效答复，请重试。")
    n = next(x for x in state["nodes"] if x["id"] == at["run_id"])
    ids = [o["id"] for o in operations(n)]
    through = reply.get("through")
    if through and through != "root" and through not in ids:
        return dict(
            intent="clarify", error="模型引用的步骤不存在，请重试或明确要沿用的步骤。"
        )
    if not isinstance(reply.get("answer"), str) or not reply["answer"].strip():
        raise ValueError("模型没有返回有效答复，请重试。")
    refs = []
    for ref in reply.get("references") or []:
        if not isinstance(ref, dict) or not ref.get("run_id"):
            continue
        try:
            refs.append(path_slice(state, ref)["at"])
        except ValueError:
            continue
    intent = reply["intent"]
    if intent in ("split", "merge"):
        chosen = reply.get("op_ids", [])
        if not isinstance(chosen, list) or len(chosen) < 2 or chosen[0] not in ids:
            raise ValueError("模型没有选中这条分析路径上的连续操作。请重新选择步骤。")
        start = ids.index(chosen[0])
        if ids[start : start + len(chosen)] != chosen:
            raise ValueError("拆分或合并只能选择原顺序下的连续操作。请重新选择步骤。")
    if intent == "chart" and not (
        (n.get("result") or {}).get("charts")
        or any(e.get("charts") for e in n.get("evidence", {}).values())
    ):
        return dict(
            intent="clarify",
            answer=(
                "This result has no chart. Select an existing chart or confirm you want to create one."
                if language == "en"
                else "当前结果没有图表。请选择已有图表，或确认是否要新建一张图。"
            ),
        )
    return dict(
        intent=intent,
        answer=reply["answer"],
        through=through,
        op_ids=reply.get("op_ids", []),
        references=refs,
        question=reply.get("question"),
    )
