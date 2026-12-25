"""Commit server-held probe observations as ordinary, replayable analysis steps."""

from __future__ import annotations

import copy
import re
import shutil
import tempfile
from pathlib import Path

import pandas as pd
from pydantic import ValidationError

from . import artifacts, dataio, history, operations, probe, proposals, runner
from .agent import AnalysisPlan
from .labels import brief
from .paths import digest


def _origin(project, item):
    at = item.get("at") or {}
    ref = item.get("ref") or {}
    if not at and not ref:
        return None
    if not at.get("run_id"):
        raise ValueError("缺少探索的来源位置，请从原步骤重新探索。")
    origin = project.node(at["run_id"])  # Never resolve a deleted run via project.source.
    if at.get("op_id") or at.get("root_id") or at.get("qid"):
        history.path_slice(project.info, at)
    if ref:
        if ref.get("run_id") != origin["id"]:
            if ref != origin.get("reuse_ref"):
                raise ValueError("探索的来源表与所选分析不匹配。")
        elif at.get("op_id") != ref.get("op_id") and "op_id" in at:
            raise ValueError("探索的来源表与所选步骤不匹配。")
        source = project.node(ref["run_id"])
        if source["qid"] != origin["qid"] and ref != origin.get("reuse_ref"):
            raise ValueError("来源问题已改变。")
        port = artifacts.port(project, ref)
        if any(r.get("ref_sha", port["sha"]) != port["sha"] for r in item["rounds"]):
            raise ValueError("探索使用的中间表已改变，请重新探索。")
        if source.get("body_sha"):
            body = dataio.guard(project.folder(source), "body.py")
            if not body.is_file() or dataio.sha(body) != source["body_sha"]:
                raise ValueError("来源脚本已变化，请从原步骤重新探索。")
    return origin


def _inputs(project, item, origin):
    selected = origin["inputs"] if origin else project.info["selected"]
    if not selected or len(selected) != len(item["inputs"]):
        raise ValueError("参与探索的数据选择已变化。")
    result = []
    for expected, observed in zip(selected, item["inputs"], strict=True):
        path = observed["path"]
        if path != expected["path"] or expected.get("sha", observed["sha"]) != observed["sha"]:
            raise ValueError("探索来源已变化，请重新探索。")
        key, observed_key = expected.get("key", ""), observed.get("key", "")
        if not key or not observed_key:
            members = dataio.members(project.file(path))
            if not members:
                raise ValueError("数据集已不存在。")
            key = key or members[0]
            observed_key = observed_key or members[0]
        if observed_key != key:
            raise ValueError("所选工作表或变量已更改，请重新探索。")
        info = {"path": path, "key": key, "sha": observed["sha"]}
        saved = project.info["paths"]["saved"].get(path)
        if expected.get("source_ref"):
            info["source_ref"] = copy.deepcopy(expected["source_ref"])
        elif saved and saved["sha"] == info["sha"]:
            info["source_ref"] = copy.deepcopy(saved["ref"])
        result.append(info)
    project._checked_inputs({"inputs": result})
    return result


def _rounds(item, inputs, en):
    rounds = item["rounds"]
    if not 1 <= len(rounds) <= probe.MAX_ROUNDS:
        raise ValueError("没有可保留的完整探索记录。")
    used = set()
    for index, entry in enumerate(rounds, 1):
        spec = probe.Probe.model_validate(entry)
        if not spec.code.strip() or not entry["purpose"].strip():
            raise ValueError("探索步骤缺少目的或脚本。")
        probe._script_key(spec.code)  # Apply the original safety checks without running code.
        names, values, details = {}, {}, []
        facts = entry["findings"]
        if len(spec.measures) != len(facts):
            raise ValueError("探索缺少对应的指标。")
        for m, f in zip(spec.measures, facts, strict=True):
            if (
                m.table >= len(inputs)
                or m.key in names
                or not m.label.strip()
                or set(f["metrics"]) != {m.key}
                or not f["id"]
                or not isinstance(f["key"], str)
                or f["fields"] != m.fields
                or not f["text"].strip()
                or not f["source"].strip()
            ):
                raise ValueError("探索指标与脚本声明不一致。")
            value = f["metrics"][m.key]
            label = m.label.strip()
            if m.unit and m.unit not in label:
                label += f" ({m.unit})" if en else f"（{m.unit}）"
            if label in used:
                label = f"Round {index} · {label}" if en else f"第 {index} 轮 · {label}"
            while label in used:
                label += f" · {m.key}"
            used.add(label)
            names[m.key] = label
            values[m.key] = value
            fields = (", " if en else "、").join(m.fields)
            details.append(f"{label} · {f['source']} · {fields}")
        probe._checked_values(spec, values)
        yield {
            "name": entry["purpose"].strip(),
            "code": spec.code,
            "names": names,
            "metrics": {names[k]: v for k, v in values.items()},
            "findings": facts,
            "detail": "\n".join(details),
        }


def _block(round_, inputs, reused, last, en, table_name):
    """Build source text only. The existing AppContainer worker executes it on replay."""
    keys, native = [], []
    for index, f in enumerate(inputs):
        kind = dataio.KINDS[Path(f["path"]).suffix.lower()]
        is_ref = reused and index == 0
        native.append(not is_ref and kind in ("数组", "图像", "音频", "视频"))
        keys.append("" if is_ref else f["key"])
    # A fresh globals dictionary preserves top-level Python name resolution for
    # comprehensions and nested functions. Probe code cannot overwrite host metrics.
    mismatch = "Metrics differ from the saved step" if en else "复算指标与原步骤不一致"
    invalid = "Expected a finite number" if en else "复算指标不是有限数值"
    separator = " · " if en else "；"
    lines = [
        "np.random.seed(42)",
        "_frames = [pd.read_parquet(ROOT / p).reset_index(drop=True) for p in settings['tables']] if IN_WORKER else [t.reset_index(drop=True) for t in tables]",
        f"_files = [p if keep else None for p, keep in zip(files, {native!r})]",
        f"_scope = dict(np=np, pd=pd, tables=_frames, files=_files, keys={keys!r}, metrics={{}}, Path=Path, math=math, json=json)",
        "exec(",
        *[f"    {line!r}" for line in round_["code"].splitlines(keepends=True)],
        ", _scope)",
        f"_names = {round_['names']!r}",
        "_values = _scope['metrics']",
        f"if not isinstance(_values, dict) or set(_values) != set(_names): raise ValueError({mismatch!r})",
        "for _key, _name in _names.items():",
        "    _v = _values[_key]",
        "    if isinstance(_v, np.generic) or (isinstance(_v, np.ndarray) and _v.ndim == 0): _v = _v.item()",
        f"    if type(_v) not in (int, float) or abs(_v) > 1e100 or not math.isfinite(_v): raise ValueError({invalid!r})",
        "    metrics[_name] = _v",
    ]
    if last:
        lines.extend(
            [
                f"table({table_name!r}, pd.DataFrame([metrics]))",
                f"answer = {separator!r}.join(f'{{name}} {{metrics[name]:.6g}}' for name in list(_names.values())[:2])",
            ]
        )
    return "\n".join(lines)


def _node(project, item, origin, token):
    ref, at = item.get("ref"), item.get("at")
    inputs = _inputs(project, item, origin)
    language = project.agent.cfg.v.get("language", "zh")
    en = language == "en"
    table_name = "Exploration metrics" if en else "探索指标"
    rounds = list(_rounds(item, inputs, en))
    title = item["title"].strip() or rounds[-1]["name"]
    parent = origin["id"] if origin else ""
    owner = ref["run_id"] if ref else parent
    if origin and origin.get("incomplete") and not ref:
        # This draft supplied only the question, not a verified output.
        owner = ""
    node = project._plan_base(
        item["question"], parent=owner, reuse=bool(ref), ref=ref, origin_at=at, summary_only=True
    )
    node.pop("roadmap", None)
    if origin:
        node.update(
            parent=parent, qid=origin["qid"], new=origin["qid"] != node["qid"] and bool(ref)
        )
    plan = AnalysisPlan(
        name=brief(title) or ("Local exploration" if en else "本地探索"),
        full_name=title,
        question_title=brief(item["question"]),
        summary=(
            "Saved the results and scripts from this local exploration."
            if en
            else f"已保留 {len(rounds)} 轮本机计算及其脚本。"
        ),
        focus=item["question"],
        cleaning=(
            (
                "Reuse the selected step’s intermediate table"
                if ref
                else "Read the original inputs again for each round"
            )
            if en
            else ("沿用所选步骤的中间表" if ref else "每轮独立读取原始输入")
        ),
        method="exploration",
        steps=[{"title": r["name"], "detail": r["detail"], "why": r["name"]} for r in rounds],
    ).model_dump()
    model = item.get("model", "")
    node.update(
        inputs=inputs,
        plan=plan,
        options=[plan],
        status="done",
        incomplete=False,
        language=language,
        references=copy.deepcopy(item.get("references", [])),
        retained_exploration=item["id"],
        retained_digest=token,
        plan_model=model,
        code_model=model,
        local_only=True,
        seed=42,
        log=[
            "Saved the local exploration without rerunning it."
            if en
            else "已保存本地探索结果，未重新计算。"
        ],
        findings=[f for r in rounds for f in r["findings"]],
        exploration_script="\n\n".join(
            (f"# Round {i}\n" if en else f"# 第 {i} 轮\n") + r["code"]
            for i, r in enumerate(rounds, 1)
        ),
    )
    proposals.prepare_draft(project, node, origin)
    node["blocks"] = copy.deepcopy(node.get("prefix_blocks", []))
    node["evidence"] = copy.deepcopy(node.get("inherited", {}))
    metrics = {}
    for index, r in enumerate(rounds):
        seq = len(node["blocks"])
        oid = node["ops"][seq]["id"]
        last = index == len(rounds) - 1
        source = _block(r, inputs, bool(ref), last, en, table_name)
        if ref and index == 0:
            # Standalone replay runs the upstream operations too. Only the selected
            # table crosses the boundary into the independent measurements.
            source = "metrics.clear()\n" + source
        block = {"op_id": oid, "source": source}
        node["blocks"].append(block)
        event = {
            "op_id": oid,
            "sequence": seq,
            "ports": {},
            "checks": [],
            "charts": [],
            "tables": [0] if last else [],
            "metrics": r["metrics"],
            "block_hash": operations.block_hash(block),
        }
        node["evidence"][oid] = event
        metrics.update(r["metrics"])
    node["result"] = {
        "answer": (item.get("answer") or "").strip()
        or (" · " if en else "；").join(f["text"] for f in rounds[-1]["findings"][:2]),
        "metrics": metrics,
        "checks": [],
        "charts": [],
        "tables": [{"title": table_name, "file": "table_1.csv", "sample": [metrics], "rows": 1}],
        "primary_metric": next(iter(rounds[-1]["metrics"])),
        "interpretation": "",
        "next": [],
        "anticipated_risks": [],
        "model": model,
    }
    return node


def _write(project, node, item, dest):
    environment = project.runtime if (project.runtime / "uv.lock").is_file() else runner.BASE
    if environment == runner.BASE and any(r.get("runtime_lock") for r in item["rounds"]):
        raise ValueError("探索时使用的运行环境已改变，请重新探索。")
    for filename in ("uv.lock", "pyproject.toml", "approved.json"):
        if environment == runner.BASE and filename == "approved.json":
            runner.save(dest / filename, [])
        else:
            source = dataio.guard(environment, filename)
            if not source.is_file():
                raise ValueError("探索环境记录不完整，请修复运行环境后重新探索。")
            shutil.copyfile(source, dest / filename)
    node["lock"] = dataio.sha(dest / "uv.lock")
    if any(r.get("runtime_lock", node["lock"]) != node["lock"] for r in item["rounds"]):
        raise ValueError("探索时使用的运行环境已改变，请重新探索。")
    body = operations.compile_blocks([o["id"] for o in node["ops"]], node["blocks"])
    (dest / "body.py").write_text(body, "utf8")
    node["body_sha"] = dataio.sha(dest / "body.py")
    replay = {
        "seed": 42,
        "inputs": node["inputs"],
        "keys": [f["key"] for f in node["inputs"]],
        "reused": False,
        "checkpoint": "",
    }
    (dest / "analysis.py").write_text(runner.script(body, replay), "utf8")
    (dest / "分析方案.md").write_text(runner.plan_md(node["plan"], node["language"]), "utf8")
    (dest / "运行记录.txt").write_text("\n".join(node["log"]), "utf8")
    (dest / "tables").mkdir()
    frame = runner.safe_csv(pd.DataFrame([node["result"]["metrics"]]))
    frame.to_csv(dest / "tables/table_1.csv", index=False, encoding="utf-8-sig")
    xlsx = dest / "tables/table_1.xlsx"
    try:
        frame.to_excel(xlsx, index=False)
    except (ValueError, OSError, TypeError, ImportError):
        xlsx.unlink(missing_ok=True)
        node["result"]["checks"].append(
            "Use the CSV file. Excel export failed."
            if node["language"] == "en"
            else "此表无法转为 Excel，可使用 CSV。"
        )
    runner.report(dest, node)
    runner.save(dest / "run.json", node)


def retain(project, exploration):
    """Accept only the server-side record selected by its opaque temporary ID."""
    item = copy.deepcopy(exploration)
    if (
        not isinstance(item, dict)
        or not isinstance(item.get("id"), str)
        or not re.fullmatch("[0-9a-f]{16}", item["id"])
    ):
        raise ValueError("临时探索标识无效。")
    with runner.use_environment(project.runtime), project.lock:
        if project.readonly:
            raise ValueError(project.readonly)
        info = project.info
        token = digest(
            {k: item.get(k) for k in ("id", "inputs", "rounds", "at", "ref", "references")}
        )
        try:
            origin = _origin(project, item)
        except (KeyError, TypeError, AttributeError) as exc:
            raise ValueError("探索来源不完整，请重新探索。") from exc
        for n in history.all_nodes(info):
            if n.get("retained_exploration") != item["id"] or n.get("run_source"):
                continue
            if n not in info["nodes"] or n.get("retained_digest") != token:
                raise ValueError("已保存的探索记录已删除或改变，请检查回收站。")
            if info["current"] != n["id"] or info["paths"]["selection"]:
                project.info = {
                    **info,
                    "current": n["id"],
                    "paths": {**info["paths"], "selection": {}},
                }
                try:
                    project.persist()
                except Exception:
                    project.info = info
                    raise
            return n
        if item.get("_retained_id"):
            raise ValueError("已保存的探索记录已删除，请重新探索。")
        try:
            node = _node(project, item, origin, token)
        except (KeyError, TypeError, AttributeError, ValidationError) as exc:
            raise ValueError("探索记录不完整，请重新探索。") from exc
        branch, serial, dest = project.allocate_run(node)
        node.update(branch=branch, serial=serial, folder=dest.relative_to(project.root).as_posix())
        dest.rmdir()
        with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
            work = Path(tmp) / "run"
            work.mkdir()
            _write(project, node, item, work)
            work.rename(dest)
            # Commit only once, after files are ready. A failed revision check
            # must leave both the current tree and the original branch intact.
            project.info = {
                **info,
                "nodes": [*info["nodes"], node],
                "current": node["id"],
                "known": {**info["known"], **{f["path"]: f["sha"] for f in node["inputs"]}},
                "paths": {
                    **info["paths"],
                    "selection": {},
                    "groups": dict(info["paths"]["groups"]),
                },
            }
            try:
                proposals.expose_boundaries(project.info)
                project.persist()
            except Exception:
                project.info = info
                dest.rename(work)
                raise
        if project.temporary.get(item["id"]):
            project.temporary.add({**item, "_retained_id": node["id"]})
        return node
