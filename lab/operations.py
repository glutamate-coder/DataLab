"""Only the host chooses block order, IDs and storage paths."""

import re
import shutil
import time
import uuid
from textwrap import indent

import pandas as pd

from . import dataio as io
from .paths import digest
from .runner import StepEvent, read_output


def block_hash(block):
    if "stage_metrics" in block:
        return digest([block["source"], block["stage_metrics"]])
    return digest(block["source"])


def compile_blocks(ordered, blocks):
    if [b.get("op_id") for b in blocks] != ordered or len(set(ordered)) != len(ordered):
        raise ValueError("返回的脚本与确认步骤不符，请重新生成")
    lines = []
    for i, b in enumerate(blocks):
        src = b["source"].strip()
        if not src:
            raise ValueError("脚本缺失操作")
        lines.append(
            f"# 操作 {i + 1} · {b['op_id']}\ndef _operation_{i}(inputs):\n    global answer\n"
            + indent(src, "    ")
        )
        if "stage_metrics" in b:
            # Set before _apply even on replay starting halfway through this stage.
            lines.append(f"stage_metrics = {b['stage_metrics']!r}")
        route = f", route={b['route']!r}" if "route" in b else ""
        lines.append(f"_apply({i}, {b['op_id']!r}, _operation_{i}{route})")
    return "\n\n".join(lines)


def record(project, node, op, seq, folder, read):
    # On Windows the target can become visible just before the worker releases
    # its rename handle. Retry only the guarded read, never the computation or
    # the write to project history. A missing event is normal while polling.
    name = f"step_{seq}.json"
    for delay in (0, 0.01, 0.02, 0.04, 0.08, 0.16):
        if delay:
            time.sleep(delay)
        try:
            if not (folder / name).exists():
                return None
            raw = read(folder, name, 2_000_000).read_bytes()
            break
        except PermissionError as exc:
            last_error = exc
    else:
        raise PermissionError(
            f"暂时无法读取第 {seq + 1} 步结果。请检查临时目录的访问权限或文件占用情况。"
        ) from last_error
    data = read_output(StepEvent, raw)
    if data.get("op_id") != op["id"] or data.get("sequence") != seq:
        raise ValueError("步骤清单与批准的操作不符")
    ports = {}
    for j, name in enumerate(data["ports"]):
        if not re.fullmatch("[a-zA-Z][a-zA-Z0-9_]{0,31}", name) or name in ports:
            raise ValueError("非法输出端口")
        path = read(folder, f"step_{seq}_{j}.parquet", 600_000_000)
        sha = io.sha(path)
        frame = pd.read_parquet(path)
        cache = io.guard(project.base, "checkpoints")
        cache.mkdir(exist_ok=True)
        dest = io.guard(cache, sha + ".parquet")
        if path.stat().st_size <= project.info["paths"]["cache_budget"]:
            tmp = io.guard(cache, uuid.uuid4().hex + ".tmp")
            try:
                shutil.copyfile(path, tmp)
                if io.sha(tmp) != sha:
                    raise ValueError("输出写入未完成")
                with project.lock:
                    if not dest.exists() or io.sha(dest) != sha:
                        tmp.replace(dest)
            finally:
                tmp.unlink(missing_ok=True)
        ports[name] = dict(
            sha=sha,
            rows=len(frame),
            columns=[str(c) for c in frame],
            sample=io.records(frame, 8),
            bytes=path.stat().st_size,
        )
    data["ports"] = ports
    data["block_hash"] = block_hash(node["blocks"][seq])
    node.setdefault("evidence", {})[op["id"]] = data
    return data


def publish_step(project, run_id, sequence, result, blocks):
    with project.lock:
        live = project.node(run_id)
        oid = result["op_id"]
        if live["ops"][sequence]["id"] != oid or live["status"] != "running":
            raise ValueError("步骤状态或顺序不匹配")
        live.setdefault("evidence", {})[oid] = result
        live["blocks"] = blocks
        project.persist()
        return project.info["paths"]["revision"]
