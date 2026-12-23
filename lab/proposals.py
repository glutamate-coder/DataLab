"""Translate a confirmed proposal into ordered immutable decisions."""

from copy import deepcopy
from difflib import SequenceMatcher
from itertools import zip_longest

from . import artifacts
from .operations import block_hash

from .labels import brief
from .history import operations
from .paths import OperationSpec, common_prefix, digest, operation_key, root_key


def attach_stage_input(project, node, source):
    """Bind an edit to the exact upstream run recorded by this version's roadmap."""
    road = node.get("roadmap")
    if not road or node.get("from_root") or node.get("new"):
        return
    stage = road["index"]
    completed = road.get("completed", [])
    if len(completed) != stage:
        raise ValueError("阶段记录不完整，请回到上一阶段检查结果。")
    node["stage_edit"] = True
    if not stage:
        return

    upstream_id = completed[-1]["run_id"]
    upstream = project.source(upstream_id)
    if (
        upstream["qid"] != node["qid"]
        or root_key(node["qid"], node["inputs"]) != root_key(upstream["qid"], upstream["inputs"])
        or upstream.get("status", "done") != "done"
    ):
        raise ValueError("前序阶段的数据或版本不一致，请回到原阶段核对。")
    if upstream.get("roadmap") and (
        upstream["roadmap"]["index"] != stage - 1
        or [s["run_id"] for s in upstream["roadmap"]["completed"]]
        != [s["run_id"] for s in completed[:-1]]
    ):
        raise ValueError("前序阶段的数据或版本不一致，请回到原阶段核对。")

    # An edited version may descend from a failed retry. Its parent is not
    # necessarily the stage that supplied the data, and the port may be named.
    # Only borrow a saved binding from a version of the same stage. An
    # initial, unapproved proposal may still point at the preceding stage.
    if not source.get("prefix") and node.get("parent"):
        parent = project.source(node["parent"], optional=True)
        if parent and (parent.get("roadmap") or {}).get("index") == stage:
            source = parent
    ref = source.get("reuse_ref")
    if ref and ref["run_id"] != upstream_id:
        ref = None
    prior = upstream.get("ops") or []
    if not ref:
        if not prior:
            raise ValueError("阶段记录不完整，请回到上一阶段检查结果。")
        last = prior[-1]["id"]
        ports = upstream.get("evidence", {}).get(last, {}).get("ports", {})
        if not ports:
            # A stage can legitimately finish with only statistics. stage_metrics
            # remains the source of those results and the raw inputs supply tables.
            if source.get("prefix"):
                raise ValueError("来源脚本无法验证")
            return
        if "rows" not in ports and len(ports) != 1:
            raise ValueError("末步有多个输出，请从需要的中间表继续分析。")
        ref = dict(
            run_id=upstream_id, op_id=last, port="rows" if "rows" in ports else next(iter(ports))
        )
    if prior and upstream.get("status") and prior[-1]["id"] != ref["op_id"]:
        raise ValueError("来源版本不符")

    # An archived upstream run may have been compacted. A complete inherited
    # copy on the edited version still contains the verified blocks and evidence.
    prefix = source.get("prefix") or prior
    blocks = source.get("prefix_blocks") or upstream.get("blocks", [])
    inherited = source.get("inherited") or upstream.get("evidence", {})
    if (
        not prefix
        or prefix[-1]["id"] != ref["op_id"]
        or len(blocks) != len(prefix)
        or (upstream.get("status") and [o["id"] for o in prior] != [o["id"] for o in prefix])
        or any(
            b.get("op_id") != op["id"]
            or block_hash(b) != inherited.get(op["id"], {}).get("block_hash")
            for op, b in zip(prefix, blocks)
        )
    ):
        raise ValueError("来源脚本无法验证")
    port = ref.get("port", "rows")
    old_table = inherited[ref["op_id"]].get("ports", {}).get(port)
    if not old_table or old_table.get("sha") != artifacts.port(project, ref)["sha"]:
        raise ValueError("来源版本不符")
    if node.get("change_op") in {op["id"] for op in prefix}:
        raise ValueError("要修改的步骤属于前序阶段，请选择对应阶段再修改。")
    evidence = {op["id"]: deepcopy(inherited[op["id"]]) for op in prefix}
    for item in evidence.values():
        item.setdefault("source_run", upstream_id)
    copies = deepcopy(blocks)
    copies[-1]["route"] = port
    node.update(
        reuse=upstream_id,
        reuse_ref=deepcopy(ref),
        prefix=deepcopy(prefix),
        prefix_blocks=copies,
        inherited=evidence,
    )


def _changes(before, after):
    """Compare authored operations, not run-specific IDs. Keep exact source rules inspectable."""

    def describe(item):
        step = item.get("step", {})
        rule = dict(title=step.get("title") or item["title"], detail=step.get("detail", ""))
        for key in ("formula", "symbols", "preview"):
            if step.get(key) and step[key] != {"op": "custom"}:
                rule[key] = step[key]
        return rule

    def signature(item):
        return digest(describe(item))

    matcher = SequenceMatcher(
        None, [signature(i) for i in before], [signature(i) for i in after], autojunk=False
    )
    changes = []
    for kind, a, b, c, d in matcher.get_opcodes():
        if kind == "equal":
            continue
        for old, new in zip_longest(before[a:b], after[c:d]):
            changes.append(
                dict(before=describe(old) if old else None, after=describe(new) if new else None)
            )
    return changes


def _same_operation(left, right):
    # Labels and tooltips can change without changing a calculation. Compare
    # the approved executable rule, including a sub-operation's own overrides.
    def key(op):
        step = op["step"]
        return (
            step.get("title"),
            step.get("detail"),
            step.get("formula") or "",
            step.get("symbols") or {},
            step.get("preview") or {"op": "custom"},
        )

    return key(left) == key(right)


def _resume_prefix(node, origin):
    """Match only consecutive, verified operations of the selected version.

    Keep the stage boundary separate: users can still edit a reused operation
    next time. The first difference invalidates every later operation.
    """
    base = len(node.get("prefix", []))
    node.pop("resume", None)
    if node.get("inherited"):
        # A further edit (including a fork of a previously edited run) can
        # move the boundary back. Never retain evidence from its old suffix.
        keep = {o["id"] for o in node["ops"][:base]}
        node["inherited"] = {k: v for k, v in node.get("inherited", {}).items() if k in keep}
    if (
        not origin
        or origin.get("status") != "done"
        or not origin.get("blocks")
        or node.get("from_root")
        or node.get("new")
        or node.get("stage_parent")
        or node.get("plan", {}).get("through") == "root"
        or root_key(node["qid"], node["inputs"]) != root_key(origin["qid"], origin["inputs"])
        or (node.get("roadmap") or {}).get("index") != (origin.get("roadmap") or {}).get("index")
        or node["plan"].get("packages") != origin["plan"].get("packages")
    ):
        return 0
    old = origin["ops"]
    if [o["id"] for o in old[:base]] != [o["id"] for o in node.get("prefix", [])]:
        return 0
    # A planner can explicitly return a verified 'through' and omit those
    # steps from the new plan. Only seed state for an edit of the same analysis.
    explicit = bool(node.get("edit_through") and base > len(origin.get("prefix", [])))
    if not explicit and (
        node.get("reuse_ref") != origin.get("reuse_ref") or base != len(origin.get("prefix", []))
    ):
        return 0
    start = base
    matched = []
    for op, prior in zip(node["ops"][base:], old[base:]):
        if prior["id"] == node.get("change_op") or not _same_operation(op, prior):
            break
        block = origin["blocks"][start] if start < len(origin["blocks"]) else {}
        ev = origin.get("evidence", {}).get(prior["id"])
        if not ev or block.get("op_id") != prior["id"] or block_hash(block) != ev.get("block_hash"):
            break
        matched.append(prior)
        start += 1

    # An exact duplicate is already available in history. A shortened plan
    # still needs its own final answer, so leave its last operation to run.
    if start == len(node["ops"]) and matched:
        matched.pop()
        start -= 1
    if not matched and not explicit:
        return 0
    # Where multiple ports are emitted, inputs[name] and tables[0] can be
    # different. Recover both exactly as the next operation originally saw them.
    begin = len(origin.get("prefix", []))
    refs = {}
    current = node.get("reuse_ref")
    for op in old[begin:start]:
        ev = origin["evidence"][op["id"]]
        if ev.get("ports"):
            refs = {k: dict(run_id=origin["id"], op_id=op["id"], port=k) for k in ev["ports"]}
            current = refs.get("rows", current)
    for op in matched:
        item = deepcopy(origin["evidence"][op["id"]])
        item.setdefault("source_run", origin["id"])
        node.setdefault("inherited", {})[op["id"]] = item
    node["resume"] = dict(
        start=start,
        begin=begin,
        ref=current,
        ports=refs,
        blocks=deepcopy(origin["blocks"][base:start]),
    )
    return len(matched)


def _rekey_suffix(node, origin, matched):
    """Splice in the original IDs, then key the new suffix off its actual parent."""
    base = len(node.get("prefix", []))
    ops = node["ops"]
    end = base + matched
    ops[base:end] = deepcopy(origin["ops"][base:end])
    parent = ops[end - 1]["id"]
    for op in ops[end:]:
        if op.get("join"):
            op["join"] = parent
        op["id"] = operation_key(parent, OperationSpec.model_validate(op["spec"]))
        parent = op["id"]


def diff_plan(origin, node):
    old = operations(origin) if origin else []
    new = node["ops"]
    shared = len(common_prefix([[o["id"] for o in items] for items in (old, new)]))
    previous = old[shared:]
    pending = new[shared:]
    if node.get("stage_edit"):
        # Never list the previous stage as removed when revising a draft
        # created by advance() which has not yet been run.
        same_stage = ((origin or {}).get("roadmap") or {}).get("index") == node["roadmap"]["index"]
        previous = old[len(origin.get("prefix", [])) :] if same_stage else []
    if node.get("stage_edit") or node.get("stage_parent"):
        shared = len(node.get("prefix", []))
        pending = new[shared:]
    if resume := node.get("resume"):
        shared = resume["start"]
        previous = old[shared:]
        pending = new[shared:]
    kind = (
        "root"
        if node.get("from_root")
        else "revision"
        if node.get("stage_edit")
        else "advance"
        if node.get("stage_parent")
        else "branch"
        if node.get("new")
        else "edit"
    )
    if kind in ("advance", "branch"):
        previous = []
    return dict(
        shared=shared,
        kind=kind,
        changes=_changes(previous, pending) if origin else [],
        removed=[o["title"] for o in previous if not any(o["title"] == x["title"] for x in pending)]
        if not (origin or {}).get("legacy")
        else [],
        changed=[o["title"] for o in pending],
        original=[o["title"] for o in previous],
        recompute=bool(origin and pending),
    )


def prepare_draft(project, node, origin=None):
    plan = node["plan"]
    parent = root_key(node["qid"], node["inputs"])
    ops = deepcopy(node.get("prefix", []))
    if ops and node.get("new"):
        # A reused input from another question has provenance, never two tree parents.
        inherited = {}
        for i, op in enumerate(ops):
            old = op["id"]
            op["id"] = digest([parent, old, node["reuse_ref"]])
            if op.get("join"):
                op["join"] = parent
            inherited[op["id"]] = node["inherited"].get(old) or node["inherited"][op["id"]]
            node["prefix_blocks"][i]["op_id"] = op["id"]
            parent = op["id"]
        node["inherited"] = inherited
    if ops:
        parent = ops[-1]["id"]
    for index, s in enumerate(plan["steps"]):
        s["title"] = s["title"].strip()
        s["short_title"] = brief(s["title"], s.get("short_title"))
        parts = s.get("operations") or [{}]
        for j, part in enumerate(parts):
            full = (part.get("title") or s["title"]).strip()
            title = brief(full, part.get("short_title") if part.get("title") else s["short_title"])
            detail = part.get("detail", s["detail"])
            spec = OperationSpec(
                kind="custom",
                params={"detail": detail, "preview": s["preview"]},
                token=digest([node["id"], index, j]),
            )
            if index == 0 and j == 0 and node.get("reuse_ref"):
                spec.inputs = [node["reuse_ref"].get("port", "rows")]
            key = operation_key(parent, spec)
            ops.append(
                dict(
                    id=key,
                    title=title,
                    kind=spec.kind,
                    spec=spec.model_dump(),
                    step={**s, "title": full, "short_title": title, "detail": detail},
                    group_title=s["short_title"] if s.get("operations") else "",
                    join=parent if j else "",
                )
            )
            parent = key
    node.update(ops=ops, revision=node.get("revision", 0) + 1, plan_hash=digest(plan))
    if node.get("stage_edit") and (
        not origin or (origin.get("roadmap") or {}).get("index") != node["roadmap"]["index"]
    ):
        origin = node.get("backup") or origin
    matched = _resume_prefix(node, origin)
    if matched:
        _rekey_suffix(node, origin, matched)
    node["diff"] = diff_plan(origin, node)
    node["duplicate"] = next(
        (
            x["id"]
            for x in project.info["nodes"]
            if x["status"] == "done" and operations(x) and operations(x)[-1]["id"] == ops[-1]["id"]
        ),
        "",
    )
    return node


def forks(info):
    children = {}
    for node in info["nodes"]:
        if not node.get("folder"):
            continue
        chain = [x["id"] for x in operations(node)]
        for i, op in enumerate(chain):
            children.setdefault(op, set()).add(chain[i + 1] if i + 1 < len(chain) else "")
    return {k for k, v in children.items() if len(v) > 1}


def expose_boundaries(info):
    split = forks(info)
    for n in info["nodes"]:
        for x, y in zip(n.get("ops", []), n.get("ops", [])[1:]):
            if x["id"] in split:
                info["paths"]["groups"][y["id"]] = ""


def regroup(project, node, op_ids, mode):
    if mode not in ("split", "merge") or not node.get("ops") or len(op_ids) < 2:
        raise ValueError("请选取已记录的相邻操作")
    chain = [x["id"] for x in node["ops"]]
    pos = chain.index(op_ids[0])
    if chain[pos : pos + len(op_ids)] != op_ids:
        raise ValueError("请按原顺序选择连续步骤")
    if mode == "merge" and forks(project.info).intersection(op_ids[:-1]):
        raise ValueError("这里有分叉，需保留共同步骤")
    if mode == "merge" and any(
        x["id"] in op_ids[:-1] and x["id"] == r.get("reuse_ref", {}).get("op_id")
        for r in project.info["nodes"]
        if r.get("folder")
        for x in node["ops"]
    ):
        raise ValueError("此处被其他运行引用，不能隐藏")
    with project.lock:
        paths = project.info["paths"]
        for prev, oid in zip(op_ids, op_ids[1:]):
            paths["groups"][oid] = prev if mode == "merge" else ""
        if mode == "merge" and paths["selection"].get("op_id") in op_ids[:-1]:
            paths["selection"]["op_id"] = op_ids[-1]
        project.persist()
    return project.snapshot()


def fork_at(project, at, boundary, side, request):
    node = project.node(at["run_id"])
    chain = [o["id"] for o in operations(node)]
    index = chain.index(boundary) + (1 if side == "after" else 0)
    ref = dict(run_id=node["id"], op_id=chain[index - 1], port="rows") if index else None
    if ref and "rows" not in node.get("evidence", {}).get(ref["op_id"], {}).get("ports", {}):
        raise ValueError("这里没有可复用的表，请选择已记录的数据输出")
    return dict(
        parent=node["id"],
        question=node["question"],
        origin_at=at,
        ref=ref,
        reuse=bool(ref),
        request=request,
    )
