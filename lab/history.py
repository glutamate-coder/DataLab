"""Single-writer project store. The JSON mirror is never used to replace the database."""

import json
import shutil
import sqlite3
import uuid
from contextlib import closing

from .dataio import guard
from .paths import PathState, root_key
from .labels import brief, caption, distinct_titles, valid_label


def read_state(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        row = db.execute("select state from workspace where id=1").fetchone()
        if not row:
            raise ValueError("项目数据库没有历史记录，请从备份恢复")
        return json.loads(row[0])


def backup_v1(base, prefix="v1"):
    dest = guard(base, "backups/" + prefix + "-" + uuid.uuid4().hex)
    dest.mkdir(parents=True)
    path = dest / "history.sqlite"
    with (
        closing(sqlite3.connect((base / "history.sqlite").as_uri() + "?mode=ro", uri=True)) as src,
        closing(sqlite3.connect(path)) as copy,
    ):
        src.backup(copy)
        if copy.execute("pragma integrity_check").fetchone() != ("ok",):
            raise ValueError("备份校验失败")
    if guard(base, "project.json").exists():
        shutil.copy2(base / "project.json", dest / "project.json")
    return dest


def restore_copy(backup, target):
    if target.exists() and any(target.iterdir()):
        raise ValueError("只允许恢复到空目录")
    read_state(backup / "history.sqlite")
    shutil.copytree(backup, target / ".workbench")
    return target


def archived_nodes(info):
    for batch in info.get("trash", []):
        yield from batch["nodes"]
    yield from info.get("retained", [])


def all_nodes(info):
    yield from info["nodes"]
    yield from archived_nodes(info)


def shared_outputs(info, *, include_drafts=False):
    """Expose only the tables and figures used by surviving paths, at their original indices."""
    if not info.get("trash") and not info.get("retained"):
        return {}
    refs = {}
    for n in info["nodes"]:
        outputs = list(n.get("evidence", {}).values())
        if include_drafts:
            outputs.extend(n.get("inherited", {}).values())
        for ev in outputs:
            if source := ev.get("source_run"):
                indexes = refs.setdefault(source, {"charts": set(), "tables": set()})
                for key in indexes:
                    indexes[key].update(ev.get(key, []))
    sources = {}
    for n in archived_nodes(info):
        if n["id"] not in refs:
            continue
        indexes = refs[n["id"]]
        result = n.get("result") or {}
        sources[n["id"]] = dict(
            id=n["id"],
            result={
                k: [v if i in indices else None for i, v in enumerate(result.get(k, []))]
                for k, indices in indexes.items()
            },
            variants=[
                v
                for v in n.get("variants", [])
                if "source" not in v and v["index"] in indexes["charts"]
            ],
        )
    return sources


def public_info(info):
    private = {
        "trash",
        "history_order",
        "question_titles",
        "retained",
        "cleanup",
        "reserved_numbers",
    }
    view = {k: v for k, v in info.items() if k not in private}
    view["pending_cleanup"] = len(info.get("cleanup", {}))
    view["trash"] = [
        {
            **{k: v for k, v in batch.items() if k != "nodes"},
            "count": len(batch["nodes"]),
        }
        for batch in info.get("trash", [])
    ]
    view["sources"] = shared_outputs(info)
    return view


def load_or_upgrade(root):
    base = guard(root, ".workbench")
    path = guard(base, "history.sqlite")
    if not path.exists():
        if (base / "project.json").exists():
            raise ValueError("历史数据库缺失，请先恢复备份")
        return dict(
            name=root.name,
            version=2,
            adaptive_version=1,
            background=[],
            dictionary={},
            selected=[],
            nodes=[],
            current="",
            known={},
            paths=PathState().model_dump(),
        )
    data = read_state(path)
    if data.get("version") not in (1, 2):
        raise ValueError("无法识别项目版本，未改写原记录")
    if data.get("adaptive_version", 0) not in (0, 1):
        data["readonly"] = "项目来自更新的工作台版本，仅供查看。"
    elif data["version"] == 2 and "adaptive_version" not in data:
        try:
            if read_state(backup_v1(base, "pre-adaptive") / "history.sqlite") != data:
                raise ValueError("备份与原记录不一致")
        except (OSError, sqlite3.Error, ValueError) as exc:
            data["readonly"] = f"升级前备份失败，当前只读。{exc}"
    if data["version"] == 1:
        try:
            if read_state(backup_v1(base) / "history.sqlite") != data:
                raise ValueError("备份与原记录不一致")
        except (OSError, sqlite3.Error, ValueError) as exc:
            data["readonly"] = f"备份失败，当前只读。{exc}"
        data["paths"] = PathState().model_dump()
        for n in data["nodes"]:
            n["legacy"] = bool(n.get("folder"))
        data["version"] = 2
    if not data.get("readonly"):
        data["adaptive_version"] = 1
    for n in all_nodes(data):
        if n.get("folder"):
            n["missing_folder"] = not guard(root, n["folder"]).is_dir()
    return data


def store(project, *, before_write=None):
    if project.readonly:
        raise ValueError(project.readonly)
    info = project.info
    version = info["paths"]["revision"]
    with closing(sqlite3.connect(project.db)) as db, db:
        db.execute("begin immediate")
        db.execute("create table if not exists workspace (id integer primary key,state text)")
        row = db.execute("select state from workspace where id=1").fetchone()
        if row and json.loads(row[0]).get("paths", {}).get("revision", 0) != version:
            raise ValueError("其他窗口已更新项目，请重新打开")
        if before_write:
            before_write()
        data = {**info, "paths": {**info["paths"], "revision": version + 1}}
        db.execute(
            "insert or replace into workspace values(1,?)",
            (json.dumps(data, ensure_ascii=False, allow_nan=False),),
        )
    info["paths"]["revision"] = version + 1


def commit_change(project, expected_revision, change):
    with project.lock:
        if expected_revision != project.info["paths"]["revision"]:
            raise ValueError("记录已更新，请刷新")
        change(project.info)
        project.persist()
        return project.info["paths"]["revision"]


def operations(node):
    if "ops" in node:
        return node["ops"]
    return [
        dict(id=f"{node['id']}-{i}", title=s["title"], step=s, legacy=True)
        for i, s in enumerate(node["plan"].get("steps", []))
    ]


def display_steps(info, node):
    groups = info["paths"]["groups"]
    steps = []
    ops = operations(node)
    for op in ops:
        oid = op["id"]
        joint = groups.get(oid, op.get("join", ""))
        output = node.get("evidence", {}).get(oid)
        item = dict(**op, output=output)
        if joint and steps and joint == steps[-1]["id"]:
            g = steps[-1]
            g["id"] = oid
            g["items"].append(item)
        else:
            steps.append(dict(id=oid, items=[item]))
    for g in steps:
        parts = g["items"]
        full = "、".join(part["step"].get("title") or part["title"] for part in parts)
        preferred = parts[0]["title"]
        if len(parts) > 1:
            common = parts[0].get("group_title")
            if common and all(p.get("group_title") == common for p in parts):
                preferred = common
            else:
                preferred = brief(parts[0]["title"] + "与" + parts[-1]["title"])
        g.update(title=caption(info, g["id"], full, preferred), full_title=full)
    return steps


def rename(project, key, value, expected):
    """Override a display name without changing a question, plan or execution."""
    with project.lock:
        info = project.info
        keys = {n["qid"] for n in info["nodes"]}
        if key not in keys and not any(
            key == group["id"]
            for node in info["nodes"]
            if node.get("folder")
            for group in display_steps(info, node)
        ):
            raise ValueError("这个步骤已变更，请重新选择。")
        labels = info["paths"].get("labels", {})
        if labels.get(key, "") != expected:
            raise ValueError("名称已被修改，请查看最新记录再试。")
        updated = dict(labels)
        if value == "":
            updated.pop(key, None)
        else:
            updated[key] = valid_label(value)
        info["paths"]["labels"] = updated
        try:
            project.persist()
        except Exception:
            info["paths"]["labels"] = labels
            raise
        return project.snapshot()


def question_numbers(info):
    """Number visible questions, independently of which branches survived deletion."""
    ids = list(dict.fromkeys(node["qid"] for node in info["nodes"]))
    # DataLab assigns increasing IDs at creation. Keep original order for legacy IDs.
    if all(q.startswith("Q") and q[1:].isdecimal() for q in ids):
        ids.sort(key=lambda q: int(q[1:]))
    return {qid: f"Q{position:02d}" for position, qid in enumerate(ids, 1)}


def tree_view(info, numbers=None, *, overrides=None):
    questions = {}
    index = {}
    peers = {}
    for node in info["nodes"]:
        qid = node["qid"]
        q = questions.setdefault(
            qid,
            dict(
                id=qid,
                title=info.get("question_titles", {}).get(qid)
                or node["plan"].get("question_title")
                or node["question"],
                roots=[],
                drafts=[],
            ),
        )
        if "full_title" not in q:
            q["full_title"] = node["question"]
            # A legacy or locally shortened question can split a filename, number
            # or unit in half. Prefer an intact, authored method label in that case.
            title = q["title"] or node["question"]
            if "…" in brief(title):
                title = brief("", node["plan"].get("short_title")) or title
            q["title"] = caption(info, qid, title)
        if not node.get("folder"):
            q["drafts"].append(node["id"])
            continue
        root = root_key(qid, node["inputs"])
        children = q["roots"]
        parent = root
        for oid, title, full in [("", "原始数据", "原始数据")] + [
            (g["id"], g["title"], g["full_title"]) for g in display_steps(info, node)
        ]:
            key = oid or root
            if (qid, key) not in index:
                index[qid, key] = dict(
                    id=key, op_id=oid, title=title, full_title=full, runs=[], children=[]
                )
                children.append(index[qid, key])
                if oid and oid not in info["paths"].get("labels", {}):
                    peers.setdefault((qid, parent, title), []).append(index[qid, key])
            item = index[qid, key]
            item["runs"].append(node["id"])
            children = item["children"]
            parent = key
    for (_, _, title), group in peers.items():
        if len(group) < 2:
            continue
        names = distinct_titles(title, [item["full_title"] for item in group])
        if names:
            for item, name in zip(group, names):
                item["title"] = name
                if overrides is not None:
                    overrides[item["id"]] = name
    if numbers is None:
        numbers = question_numbers(info)
    return [questions[qid] for qid in numbers]


def path_slice(info, at=None):
    at = at or info["paths"]["selection"]
    rid = at.get("run_id") or info["current"]
    node = next((x for x in info["nodes"] if x["id"] == rid), None)
    if not node:
        if at.get("run_id"):
            raise ValueError("分析记录不存在")
        return None
    steps = display_steps(info, node)
    oid = at.get("op_id", steps[-1]["id"] if steps else "")
    end = next((i + 1 for i, g in enumerate(steps) if g["id"] == oid), None) if oid else 0
    if end is None:
        raise ValueError("此运行不包含所选步骤")
    root = root_key(node["qid"], node["inputs"])
    if at.get("root_id", root) != root or at.get("qid", node["qid"]) != node["qid"]:
        raise ValueError("输入版本不匹配")
    return dict(
        at=dict(run_id=rid, op_id=oid, qid=node["qid"], root_id=root),
        steps=steps[:end],
        inputs=node["inputs"],
        terminal=end == len(steps),
    )
