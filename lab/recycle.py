"""Reversible history edits. Files and content-addressed checkpoints stay in place."""

import uuid
from datetime import datetime

from . import history
from .paths import common_prefix, digest, root_key
from .proposals import expose_boundaries

BUSY = {"queued", "running", "planning"}


def _target(info, args):
    scope, qid, key = args["scope"], args["qid"], args["key"]
    q = next((q for q in history.tree_view(info) if q["id"] == qid), None)
    if not q:
        raise ValueError("分析问题已变化，请刷新后重试")
    nodes = [n for n in info["nodes"] if n["qid"] == qid]
    if scope == "question" and key == qid:
        return nodes, q["title"], q["title"]
    if scope == "run":
        for n in nodes:
            if n["id"] == key:
                return [n], n["plan"]["name"], q["title"]
    if scope == "branch":
        # These are exactly the runs passing through the visible step, regardless of
        # which earlier analysis prompted the user to create them.
        stack = list(q["roots"])
        while stack:
            item = stack.pop()
            if item["id"] == key:
                ids = set(item["runs"])
                selected = [n for n in nodes if n["id"] in ids]
                title = (
                    item["title"]
                    if item["op_id"]
                    else "、".join(f["path"] for f in selected[0]["inputs"])
                )
                return selected, title, q["title"]
            stack.extend(item["children"])
    raise ValueError("所选分析或分支已变化，请重新选择")


def _preview(info, args):
    nodes, title, question = _target(info, args)
    ids = {n["id"] for n in nodes}
    blocked = ""
    if any(n["status"] in BUSY for n in nodes):
        blocked = "其中有任务还在进行，请等待完成或取消任务后再删除。"
    elif any(n["status"] == "planning" and n.get("parent") in ids for n in info["nodes"]):
        blocked = "有新方案正在读取这次分析，请等待方案生成或取消任务后再删除。"
    surviving = {
        step["id"]
        for n in info["nodes"]
        if n["qid"] == args["qid"] and n["id"] not in ids and n.get("folder")
        for step in history.display_steps(info, n)
    }
    shared = {
        step["id"]: step["title"]
        for n in nodes
        if n.get("folder")
        for step in history.display_steps(info, n)
        if step["id"] in surviving
    }
    runs = [
        dict(
            id=n["id"],
            name=n["plan"]["name"],
            status=n["status"],
            created=n.get("created"),
            favorite=n.get("favorite", False),
            branch=n.get("branch"),
            serial=n.get("serial"),
            revision=n.get("revision"),
        )
        for n in nodes
    ]
    data = dict(
        scope=args["scope"],
        qid=args["qid"],
        key=args["key"],
        question=question,
        title=title,
        runs=runs,
        blocked=blocked,
        shared=list(shared.values()),
    )
    return {**data, "token": digest(data)}


def preview(project, args):
    with project.lock:
        return _preview(project.info, args)


def _fallback(info, remaining):
    """Keep the selection at the deepest surviving point on the same path."""
    current = history.path_slice(info)
    if not current:
        return "", {}
    at = current["at"]
    if any(n["id"] == at["run_id"] for n in remaining):
        return at["run_id"], info["paths"]["selection"]
    previous = [g["id"] for g in current["steps"]]
    best, depth = {}, -1
    for n in remaining:
        if not n.get("folder") or root_key(n["qid"], n["inputs"]) != at["root_id"]:
            continue
        chain = [g["id"] for g in history.display_steps(info, n)]
        shared = common_prefix([previous, chain])
        if len(shared) >= depth:
            best = dict(run_id=n["id"], op_id=shared[-1] if shared else "")
            depth = len(shared)
    return best.get("run_id", ""), best


def commit(project, **changes):
    # Background workers share this dictionary and the individual live run objects.
    before = project.info.copy()
    project.info.update(changes)
    try:
        project.persist()
    except Exception:
        project.info.clear()
        project.info.update(before)
        raise


def delete(project, args):
    with project.lock:
        info = project.info
        check = _preview(info, args)
        if check["blocked"]:
            raise ValueError(check["blocked"])
        if check["token"] != args.get("token"):
            raise ValueError("删除范围已变化，请重新查看并确认")
        ids = {r["id"] for r in check["runs"]}
        remaining = [n for n in info["nodes"] if n["id"] not in ids]
        title = check["title"]
        run = check["runs"][0]
        if check["scope"] == "run" and run["serial"]:
            title += f" · 方案 {run['branch']} 第 {run['serial']} 次"
        batch = dict(
            id=uuid.uuid4().hex,
            time=datetime.now().isoformat(timespec="seconds"),
            title=title,
            scope=check["scope"],
            qid=check["qid"],
            nodes=[n for n in info["nodes"] if n["id"] in ids],
        )
        current, selection = _fallback(info, remaining)
        order = dict.fromkeys(info.get("history_order", ()))
        order.update(dict.fromkeys(n["id"] for n in info["nodes"]))
        titles = {**info.get("question_titles", {}), check["qid"]: check["question"]}
        commit(
            project,
            nodes=remaining,
            trash=[batch, *info.get("trash", [])],
            history_order=list(order),
            question_titles=titles,
            paths={**info["paths"], "selection": selection},
            current=current,
        )
        return project.snapshot()


def restore(project, batch_id):
    with project.lock:
        info = project.info
        batch = next((b for b in info.get("trash", []) if b["id"] == batch_id), None)
        if not batch:
            raise ValueError("这组记录已恢复或不存在")
        trash = [b for b in info["trash"] if b is not batch]
        nodes = [*info["nodes"], *batch["nodes"]]
        order = {rid: i for i, rid in enumerate(info["history_order"])}
        nodes.sort(key=lambda n: order.get(n["id"], len(order)))
        # The user may have merged steps while the fork was absent.
        paths = {**info["paths"], "groups": info["paths"]["groups"].copy()}
        expose_boundaries(dict(nodes=nodes, paths=paths))
        current = info["current"] or batch["nodes"][-1]["id"]
        commit(
            project,
            nodes=nodes,
            trash=trash,
            paths=paths,
            current=current,
            history_order=info["history_order"] if trash else [],
            question_titles=info["question_titles"] if trash else {},
        )
        return project.snapshot()
