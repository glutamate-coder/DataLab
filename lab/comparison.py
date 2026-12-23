"""Offline comparison of pinned run versions, up to the chosen operations."""

from pathlib import Path

from .history import path_slice
from .paths import common_prefix


def comparison_context(comparison):
    """Summarize the fork, without internal IDs, full answers or unrelated statistics."""
    metrics = comparison["comparable_metrics"]
    columns = []
    for column in comparison["columns"]:
        changes = column["suffix"]
        columns.append(
            dict(
                title=column["title"],
                inputs=[Path(label).name for label in column["inputs"]],
                version=column["serial"],
                status=column["status"],
                goal=column["goal"],
                decisions=column["decisions"],
                path=[step["title"] for step in comparison["common"] + changes],
                first_addition=changes[0] if changes else None,
                metrics={key: column["metrics"][key] for key in metrics},
            )
        )
    shared_inputs = all(
        item["inputs"] == comparison["columns"][0]["inputs"]
        for item in comparison["columns"][1:]
    )
    return dict(
        common=[step["title"] for step in comparison["common"]],
        columns=columns,
        same_input_versions=shared_inputs,
        warnings=(
            ["只说明已知的操作和目标差异，不猜测样本、预处理或版本差异，不计算差值。"]
            if comparison["warnings"]
            else []
        ),
        comparable_metrics=metrics,
    )


def compare_paths(info, selections):
    seen = set()
    columns = []
    chains = []
    targets = set()
    roots = set()
    populations = set()
    for selection in selections:
        view = path_slice(info, selection)
        at = view["at"]
        key = (at["run_id"], at["op_id"])
        if key in seen:
            continue
        seen.add(key)
        n = next(n for n in info["nodes"] if n["id"] == at["run_id"])
        items = [op for g in view["steps"] for op in g["items"]]
        chains.append([o["id"] for o in items])
        result = (n.get("result") or {}) if view["terminal"] else {}
        evidence = (items[-1].get("output") or {}) if items else {}
        plan = n["plan"]
        target = plan.get("focus") if view["terminal"] else ""
        roots.add(at["root_id"])
        populations.add(
            (
                plan.get("cleaning"),
                tuple(o["id"] for o in items if (o.get("output") or {}).get("ports")),
            )
        )
        targets.add((target, plan.get("method"), at["qid"]))
        sample = [
            f"{o['title']} · {port['rows']} 行"
            for o in items
            for port in (o.get("output") or {}).get("ports", {}).values()
        ]
        columns.append(
            dict(
                at=at,
                question=n["question"],
                title=items[-1]["title"] if items else "原始输入",
                serial=n.get("serial"),
                branch=n.get("branch"),
                favorite=n.get("favorite", False),
                created=n.get("created"),
                terminal=view["terminal"],
                inputs=[
                    f["path"] + " " + (f.get("sha") or "")[:8] for f in n["inputs"]
                ],
                path=[
                    dict(title=o["title"], detail=o["step"].get("detail", ""))
                    for o in items
                ],
                status="done" if evidence else n["status"],
                sample=sample,
                goal=target,
                metrics=result.get("metrics", evidence.get("metrics", {})),
                answer=result.get("answer"),
                checks=result.get("checks", evidence.get("checks", [])),
                decisions=[
                    d["answer"]
                    for d in n.get("decisions", [])
                    if d["after"] < len(items)
                ],
            )
        )
    if len(columns) < 2:
        raise ValueError("请至少选择两个不同的位置或运行版本")
    shared = common_prefix(chains) if len(roots) == 1 else []
    common = columns[0]["path"][: len(shared)]
    for c in columns:
        c["suffix"] = c.pop("path")[len(shared) :]
    warnings = []
    names = set.intersection(*(set(c["metrics"]) for c in columns))
    if any(c["decisions"] != columns[0]["decisions"] for c in columns[1:]):
        warnings.append("已确认的分析条件不同。请先核对各分支的口径。")
        names.clear()
    if (
        len(roots) > 1
        or len(targets) > 1
        or not all(c["goal"] for c in columns)
        or any(t[1] == "custom" for t in targets)
    ):
        warnings.append(
            "输入版本、分析阶段或统计目标可能不同。请核对样本、单位和差值方向，不直接计算差异。"
        )
        names.clear()
    if len(populations) > 1 or any(
        c["sample"] != columns[0]["sample"] for c in columns[1:]
    ):
        warnings.append("样本定义、预处理或行数不同。仅并列展示，不直接计算差异。")
        names.clear()
    return dict(
        common_ops=shared,
        common=common,
        columns=columns,
        warnings=warnings,
        comparable_metrics=sorted(names),
    )
