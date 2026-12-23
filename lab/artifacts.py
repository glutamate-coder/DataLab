"""Resolve a specific table without changing any historical run."""

import copy
import re
import shutil
import tempfile
from pathlib import Path

import pandas as pd

from . import dataio as io
from . import operations, runner
from .tasks import CodeTimer


def port(p, ref):
    n = p.source(ref["run_id"])
    value = (
        n.get("evidence", {}).get(ref["op_id"], {}).get("ports", {}).get(ref.get("port", "rows"))
    )
    if not value or not re.fullmatch("[0-9a-f]{64}", value["sha"]):
        raise ValueError("本步未保留完整的数据表")
    return value


def file_for(p, ref):
    sha = port(p, ref)["sha"]
    for name, saved in p.info["paths"]["saved"].items():
        if saved["sha"] == sha and saved["lossless"]:
            candidate = io.guard(p.root, name)
            if candidate.is_file() and io.sha(candidate) == sha:
                return candidate
    path = io.guard(p.base, "checkpoints/" + sha + ".parquet")
    if not path.is_file() or io.sha(path) != sha:
        raise ValueError("完整中间表已清理或损坏，需要先确认复算")
    path.touch()
    return path


def frame(p, ref):
    with p.lock:
        return pd.read_parquet(file_for(p, ref))


def required_refs(node):
    """Exact inputs to the first operation that will run, including named tables."""
    resume = node.get("resume") or {}
    refs = []
    for ref in [resume.get("ref", node.get("reuse_ref")), *resume.get("ports", {}).values()]:
        if ref and ref not in refs:
            refs.append(ref)
    return refs


def resumed_values(node, begin, end):
    metrics, checks = {}, []
    for op in node["ops"][begin:end]:
        ev = (node.get("inherited") or {}).get(op["id"]) or node["evidence"][op["id"]]
        metrics.update(ev.get("metrics", {}))
        checks.extend(ev.get("checks", []))
    return dict(metrics=metrics, checks=checks)


def resume_input(p, node):
    """Bind the calculation to verified local artifacts. No table cells enter the prompt."""
    resume = node["resume"]
    values = resumed_values(node, resume["begin"], resume["start"])
    ports = resume["ports"]
    local = {}
    descriptions = {}
    for name, ref in ports.items():
        meta = port(p, ref)
        descriptions[name] = {"columns": meta["columns"], "rows": meta["rows"]}
        if name != "rows":
            local[name] = file_for(p, ref)
    state = {**values, "ports": local, "has_rows": "rows" in ports or not ports}
    return state, dict(metrics=values["metrics"], ports=descriptions)


def include_outputs(p, node, dest, result):
    """Keep unchanged tables and plots accessible in the new terminal result.

    New outputs retain their operation-local indices. Older outputs are appended
    from the recorded owner; no later results or interpretations are copied.
    """
    resume = node["resume"]
    for op in node["ops"][resume["begin"] : resume["start"]]:
        event = node["inherited"][op["id"]]
        if not (event.get("tables") or event.get("charts")):
            continue
        owner = p.source(event["source_run"])
        folder = p.folder(owner)
        for i in event.get("tables", []):
            old = copy.deepcopy(owner["result"]["tables"][i])
            name = f"table_{len(result['tables']) + 1}"
            for ext in (".csv", ".xlsx"):
                filename = f"table_{i + 1}{ext}"
                if ext == ".xlsx" and not (folder / "tables" / filename).is_file():
                    continue
                src = runner.getfile(folder / "tables", filename, 600_000_000)
                shutil.copyfile(src, dest / "tables" / (name + ext))
            old["file"] = name + ".csv"
            result["tables"].append(old)
        for i in event.get("charts", []):
            old = copy.deepcopy(owner["result"]["charts"][i])
            name = f"chart_{len(result['charts']) + 1}"
            runner.save(dest / "figures" / (name + ".json"), old)
            if old.get("static"):
                src = runner.getfile(folder / "figures", f"chart_{i + 1}.png")
                shutil.copyfile(src, dest / "figures" / (name + ".png"))
            result["charts"].append(old)


def resolve(p, ref):
    n = p.source(ref["run_id"])
    data = port(p, ref)
    try:
        file_for(p, ref)
        return dict(state="ready", data=data)
    except ValueError:
        pass
    try:
        if data["bytes"] > p.info["paths"]["cache_budget"]:
            raise ValueError("请先调大项目中间表缓存上限")
        p._checked_inputs(n)
        dest = p.folder(n)
        if not n.get("lock") or io.sha(io.guard(dest, "uv.lock")) != n["lock"]:
            raise ValueError("原环境锁缺失或已变化")
        if io.sha(io.guard(dest, "body.py")) != n.get("body_sha"):
            raise ValueError("原脚本已变化")
        end = [o["id"] for o in n["ops"]].index(ref["op_id"]) + 1
        start = 0
        for i in range(end - 1, -1, -1):
            op = n["ops"][i]
            ev = n["evidence"][op["id"]]
            if operations.block_hash(n["blocks"][i]) != ev["block_hash"]:
                raise ValueError("脚本内容不匹配")
            if i < end - 1 and list(ev["ports"]) == ["rows"]:
                try:
                    file_for(p, dict(run_id=n["id"], op_id=op["id"]))
                    start = i + 1
                    break
                except ValueError:
                    pass
        return dict(
            state="replay_required",
            start=start,
            end=end,
            steps=[o["title"] for o in n["ops"][start:end]],
        )
    except (KeyError, IndexError, ValueError, OSError) as exc:
        return dict(state="unavailable", reason=str(exc) or "无法验证旧记录")


def restore(p, ref, cancel):
    plan = resolve(p, ref)
    if plan["state"] == "ready":
        return ref
    if plan["state"] != "replay_required":
        raise ValueError(plan["reason"])
    n = copy.deepcopy(p.source(ref["run_id"]))
    start, end = plan["start"], plan["end"]
    inputs = p._checked_inputs(n)
    frames = [p.load(f)[0] for f in n["inputs"]]
    if start:
        frames[0] = frame(p, dict(run_id=n["id"], op_id=n["ops"][start - 1]["id"]))
    dest = p.folder(n)
    env = runner.select_environment(p.runtime, [], dest)
    runner.prepare(env, restore=dest)
    if io.sha(env / "uv.lock") != n["lock"]:
        raise ValueError("复算依赖不匹配")
    script = operations.compile_blocks([o["id"] for o in n["ops"][:end]], n["blocks"][:end])
    script += "\nmetrics['复算步骤数']=" + str(end - start)
    import uuid

    n["id"] = uuid.uuid4().hex
    done = set()

    def collect(folder, read):
        for seq in range(start, end):
            if seq in done:
                continue
            if operations.record(p, n, n["ops"][seq], seq, folder, read) is None:
                break
            done.add(seq)

    with tempfile.TemporaryDirectory(dir=p.base, ignore_cleanup_errors=True) as tmp:
        runner.execute(
            env,
            inputs,
            frames,
            script,
            Path(tmp),
            n["seed"],
            "",
            cancel,
            lambda _: None,
            CodeTimer(),
            collect,
            start,
            **(
                {"resumed": resumed_values(n, len(n.get("prefix", [])), start)}
                if start > len(n.get("prefix", []))
                else {}
            ),
        )
    if (
        end - 1 not in done
        or n["evidence"][ref["op_id"]]["ports"][ref.get("port", "rows")]["sha"]
        != port(p, ref)["sha"]
    ):
        raise ValueError("复算结果与原始版本不同，未替换历史")
    file_for(p, ref)
    return ref


def cache_files(p):
    directory = io.guard(p.base, "checkpoints")
    return [
        x
        for x in directory.glob("*.parquet")
        if re.fullmatch("[0-9a-f]{64}.parquet", x.name) and x.is_file() and not x.is_symlink()
    ]


def evict(p, budget_bytes):
    with p.lock:
        pinned = {
            v["sha"]
            for n in p.info["nodes"]
            if n["status"] in ("running", "queued", "planning")
            for ev in [*n.get("evidence", {}).values(), *n.get("inherited", {}).values()]
            for v in ev["ports"].values()
        }
        files = cache_files(p)
        total = sum(x.stat().st_size for x in files)
        removed = 0
        for file in sorted(files, key=lambda x: x.stat().st_mtime_ns):
            if total <= budget_bytes:
                break
            if file.stem in pinned:
                continue
            try:
                size = file.stat().st_size
                file.unlink()
                total -= size
                removed += size
            except PermissionError:
                continue
        return removed
