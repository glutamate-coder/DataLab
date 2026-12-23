"""Permanently remove a trash batch and only its unreferenced, managed files."""

import json
import re
import sqlite3
import stat
from collections import defaultdict
from contextlib import closing, suppress
from pathlib import Path

from . import context, history, recycle
from . import dataio as io
from .paths import digest, root_key


def _retained(info, candidates, survivors):
    """Keep dependency fragments, never a recoverable run, chat, script or private result."""
    index = {n["id"]: n for n in history.all_nodes(info)}
    shared = history.shared_outputs(
        {"nodes": survivors, "retained": candidates}, include_drafts=True
    )
    refs = [v["ref"] for v in info["paths"]["saved"].values()]
    ports = defaultdict(dict)
    legacy = set()
    for n in survivors:
        refs.extend(f["source_ref"] for f in n["inputs"] if f.get("source_ref"))
        resume = n.get("resume") or {}
        for ref in [n.get("reuse_ref"), resume.get("ref"), *resume.get("ports", {}).values()]:
            if not ref:
                continue
            refs.append(ref)
            source = index.get(ref["run_id"], {})
            oid = ref["op_id"]
            port = ref.get("port", "rows")
            data = source.get("evidence", {}).get(oid, {}).get("ports", {}).get(port)
            if data:
                ports[ref["run_id"]].setdefault(oid, {"ports": {}})["ports"][port] = data
        if n.get("reuse") and not n.get("reuse_ref"):
            legacy.add(n["reuse"])

    lengths = {}
    for ref in refs:
        for source, ops in context.lineage(index, ref):
            rid = source["id"]
            lengths[rid] = max(lengths.get(rid, 0), len(ops))
    result = []
    for n in candidates:
        rid = n["id"]
        if rid not in lengths and rid not in shared and rid not in legacy and rid not in ports:
            continue
        ops = history.operations(n)[: lengths.get(rid, 0)]
        slim = dict(
            id=rid,
            qid=n["qid"],
            inputs=n["inputs"],
            evidence=ports.get(rid, {}),
            ops=[
                dict(
                    id=o["id"],
                    title=o["title"],
                    kind=o.get("kind", "custom"),
                    step={"detail": o["step"].get("detail", "")},
                )
                for o in ops
            ],
            prefix=[None] * len(n.get("prefix", [])),
        )
        if n.get("reuse_ref") and ops:
            slim["reuse_ref"] = n["reuse_ref"]
        if rid in shared:
            slim.update(shared[rid])
        if rid in legacy:
            slim.setdefault("result", {})["checkpoint"] = n["result"]["checkpoint"]
        if rid in shared or rid in legacy:
            slim["folder"] = n["folder"]
        result.append(slim)
    return result


def _numbers(info, removed):
    # Do not assign an old run number to a new analysis after its files disappear.
    counters = info.get("reserved_numbers", {}).copy()
    for n in removed:
        qid = n["qid"]
        if re.fullmatch(r"Q\d+", qid):
            counters["question"] = max(counters.get("question", 0), int(qid[1:]))
        if branch := n.get("branch"):
            counters[qid] = max(counters.get(qid, 0), branch)
            key = f"{qid}/{branch}"
            counters[key] = max(counters.get(key, 0), n.get("serial", 0))
    return counters


def _metadata(info, trash, removed, survivors, retained):
    ids = {n["id"] for n in removed}
    qids = {n["qid"] for n in survivors}
    paths = info["paths"].copy()
    visible = qids | {root_key(n["qid"], n["inputs"]) for n in survivors}
    visible.update(op["id"] for n in survivors for op in history.operations(n))
    paths["folded"] = [v for v in paths["folded"] if v in visible]
    paths["labels"] = {k: v for k, v in paths.get("labels", {}).items() if k in visible}
    paths["groups"] = {
        k: v for k, v in paths["groups"].items() if k in visible and (not v or v in visible)
    }
    return dict(
        trash=trash,
        retained=retained,
        paths=paths,
        reserved_numbers=_numbers(info, removed),
        history_order=[i for i in info.get("history_order", []) if i not in ids] if trash else [],
        question_titles={k: v for k, v in info.get("question_titles", {}).items() if k in qids},
    )


def _caches(nodes):
    return {
        f".workbench/checkpoints/{p['sha']}.parquet"
        for n in nodes
        for kind in ("evidence", "inherited")
        for ev in n.get(kind, {}).values()
        for p in ev.get("ports", {}).values()
        if re.fullmatch("[0-9a-f]{64}", p.get("sha", ""))
    }


def _shared_files(nodes):
    files = set()
    for n in nodes:
        if not n.get("folder"):
            continue
        folder = n["folder"]
        result = n["result"]
        if result.get("checkpoint") is not None:
            files.add(folder + "/checkpoint.parquet")
        for table in result.get("tables", []):
            if table:
                files.add(folder + "/tables/" + table["file"])
                files.add(folder + "/tables/" + table["file"].replace(".csv", ".xlsx"))
        for i, chart in enumerate(result.get("charts", []), 1):
            if chart is not None:
                files.add(folder + "/figures/versions.json")
                files.update(f"{folder}/figures/chart_{i}.{ext}" for ext in ("json", "png"))
    return files


# Accept only filenames the runner creates. Never recursively remove an output directory.
RUN = r"分析结果/(?:Q[0-9]+_[\w.-]+/A[0-9]+_[\w.-]+|[\w.-]+)/Run_[0-9]+"
OUTPUT = (
    r"(?:analysis\.py|body\.py|attempt_[12]\.py|proposed_repair\.py|分析方案\.md|分析报告\.md|"
    r"运行记录\.txt|run\.json|worker\.log|inputs\.json|approved\.json|uv\.lock|pyproject\.toml|"
    r"checkpoint\.parquet|tables/table_\d+\.(?:csv|xlsx)|figures/(?:versions\.json|chart_\d+\.(?:png|json)))"
)
MANAGED = re.compile(rf"(?:{RUN}/{OUTPUT}|\.workbench/checkpoints/[0-9a-f]{{64}}\.parquet)")


def _files(project, n):
    if not n.get("folder"):
        return
    rel = Path(n["folder"]).as_posix()
    if not re.fullmatch(RUN, rel) or ".." in Path(rel).parts:
        raise ValueError("无法核实运行目录，未删除任何文件")
    folder = io.guard(project.root, rel)
    if not folder.exists():
        return
    record = io.guard(folder, "run.json")
    if record.exists() and json.loads(record.read_text("utf8")).get("id") != n["id"]:
        raise ValueError("运行目录与分析记录不匹配，未删除任何文件")
    result = n.get("result") or {}
    outputs = _shared_files([n]) if "tables" in result or "charts" in result else None
    for base in [folder, io.guard(folder, "tables"), io.guard(folder, "figures")]:
        if base.is_dir():
            for file in base.iterdir():
                name = file.relative_to(project.root).as_posix()
                if base != folder and outputs is not None and name not in outputs:
                    continue
                if MANAGED.fullmatch(name):
                    yield name


def _inputs(project, nodes):
    info = project.info
    files = [*info["selected"], *project.files, *(f for n in nodes for f in n["inputs"])]
    names = [*info["known"], *info["paths"]["saved"], *(f["path"] for f in files)]
    paths = set()
    for name in names:
        path = (project.root / name).absolute()
        if path.is_relative_to(project.root):
            paths.add(path.relative_to(project.root))
    return paths


def _stamp(project, name):
    if not MANAGED.fullmatch(name) or ".." in Path(name).parts:
        raise ValueError("文件不在工作台管理范围内")
    path = io.guard(project.root, name)
    try:
        s = path.lstat()
    except FileNotFoundError:
        return None
    if (
        not stat.S_ISREG(s.st_mode)
        or s.st_nlink != 1
        or getattr(s, "st_file_attributes", 0) & 0x400
    ):
        return None
    return [s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns]


def _idle(project):
    if project.readonly:
        raise ValueError(project.readonly)
    # Jobs can be between writing a cached table and publishing its reference.
    if any(n["status"] in recycle.BUSY for n in project.info["nodes"]):
        raise ValueError("项目有任务正在生成或使用中间文件，请等待任务完成后再清理。")


def _plan(project, batch_id):
    _idle(project)
    info = project.info
    batches = info.get("trash", [])
    targets = [b for b in batches if batch_id == "all" or b["id"] == batch_id]
    if not targets:
        raise ValueError("回收站记录已变化，请重新打开")
    trash = [] if batch_id == "all" else [b for b in batches if b["id"] != batch_id]
    removed = [n for b in targets for n in b["nodes"]]
    survivors = [*info["nodes"], *(n for b in trash for n in b["nodes"])]
    candidates = [*removed, *info.get("retained", [])]
    retained = _retained(info, candidates, survivors)
    protected = _inputs(project, [*survivors, *candidates])
    live_dirs = {Path(n["folder"]) for n in survivors if n.get("folder")}
    referenced = _shared_files(retained) | _caches([*survivors, *retained])
    names = _caches(candidates) | _shared_files(info.get("retained", []))
    for n in removed:
        if n.get("folder") and Path(n["folder"]) not in live_dirs:
            names.update(_files(project, n))
    files, kept = {}, []
    for name in sorted(names):
        stamp = _stamp(project, name)
        if not stamp:
            continue
        if (
            name in referenced
            or Path(name) in protected
            or live_dirs.intersection(Path(name).parents)
        ):
            kept.append(name)
        else:
            files[name] = stamp
    summary = dict(
        id=batch_id,
        count=len(removed),
        batches=len(targets),
        files=list(files),
        kept=kept,
        bytes=sum(s[2] for s in files.values()),
        title=targets[0]["title"] if batch_id != "all" else "全部回收站记录",
    )
    summary["token"] = digest([project.instance, summary, [b["id"] for b in targets], files])
    return summary, files, _metadata(info, trash, removed, survivors, retained)


def preview(project, batch_id):
    with project.lock:
        return _plan(project, batch_id)[0]


def execute(project, batch_id, token):
    with project.lock:
        summary, files, changes = _plan(project, batch_id)
        if not token or summary["token"] != token:
            raise ValueError("记录或文件已变化，请重新核对清理范围")
        # Persist the irreversible decision and exact file identities before touching the disk.
        # A crash or a sharing violation leaves a retryable queue, never a half-restored run.
        recycle.commit(project, **changes, cleanup={**project.info.get("cleanup", {}), **files})
        return _cleanup(project, files)


def retry(project):
    with project.lock:
        _idle(project)
        if not project.info.get("cleanup"):
            return project.snapshot()
        return _cleanup(project, project.info["cleanup"])


def _cleanup(project, files):
    info = project.info
    pending = info["cleanup"].copy()
    nodes = [*info["nodes"], *(n for b in info["trash"] for n in b["nodes"])]
    inputs = _inputs(project, nodes)
    protected = _caches([*nodes, *info["retained"]]) | _shared_files(info["retained"])
    folders = {Path(n["folder"]) for n in nodes if n.get("folder")}
    dirs = set()

    def remove_files():
        for name, stamp in files.items():
            path = Path(name)
            try:
                if (
                    name not in protected
                    and path not in inputs
                    and not folders.intersection(path.parents)
                    and _stamp(project, name) == stamp
                ):
                    io.guard(project.root, name).unlink()
                    if path.parts[0] == "分析结果":
                        dirs.update(parent for parent in path.parents if len(parent.parts) > 1)
            except (OSError, ValueError):
                continue
            pending.pop(name, None)
        for folder in list(dirs):
            if re.fullmatch(RUN, folder.as_posix()):
                dirs.update([folder / "tables", folder / "figures"])
        for folder in sorted(dirs, key=lambda d: -len(d.parts)):
            with suppress(OSError, ValueError):
                io.guard(project.root, folder).rmdir()
        info["cleanup"] = pending

    if files:
        # Serialize unlinking with other windows and recheck the on-disk revision first.
        original = info["cleanup"]
        try:
            history.store(project, before_write=remove_files)
        except (sqlite3.Error, OSError, ValueError):
            # The first commit is durable. A retry will skip any files already gone.
            info["cleanup"] = original
            return project.snapshot()
    with suppress(sqlite3.Error), closing(sqlite3.connect(project.db, timeout=0.5)) as db:
        if db.execute("pragma freelist_count").fetchone()[0]:
            db.execute("vacuum")
    return project.snapshot()
