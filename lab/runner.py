from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import tomllib
import uuid
from pathlib import Path

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, NonNegativeInt, ValidationError, field_validator

from . import dataio as io
from .sandbox import NO_WINDOW, isolation

BASE = Path(__file__).resolve().parents[1] / "runtime"
WORKER = Path(__file__).with_name("worker.txt")
ENV_LOCKS = {}


def select_environment(runtime, extras, restore=None):
    """Never resync a live venv in order to satisfy a different job's dependencies."""
    initial = runtime / "approved.json"
    installed = json.loads(initial.read_text("utf8")) if initial.exists() else []
    base_lock = runtime / "uv.lock"
    if restore:
        identity = io.sha(restore / "uv.lock")
        if base_lock.exists() and io.sha(base_lock) == identity:
            return runtime
    elif not set(extras).difference(installed):
        return runtime
    else:
        identity = hashlib.sha256(json.dumps(sorted(extras)).encode()).hexdigest()
    return io.guard(runtime.parent, Path("environments") / identity[:20])


def save(p, obj):
    p.parent.mkdir(exist_ok=True, parents=True)
    tmp = p.with_name("." + uuid.uuid4().hex)
    tmp.write_text(
        json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False, default=str), encoding="utf8"
    )
    tmp.replace(p)


def slug(name):
    return re.sub(r"[^\w\u4e00-\u9fff.-]+", "_", name[:24]).strip(" .") or "分析"


def packages(runtime):
    path = runtime / "uv.lock"
    if not path.is_file():
        return {}
    return {
        p["name"]: p["version"]
        for p in tomllib.loads(path.read_text("utf8"))["package"]
        if p.get("source", {}).get("registry")
    }


def safe_package(name):
    if not re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_.-]{0,70}(?:==[0-9][0-9a-zA-Z.]{0,25})?", name):
        raise ValueError("仅允许标准软件包名称和可选的 == 版本号")
    return name


def prepare(runtime, extras=(), repair=False, restore=None):
    with ENV_LOCKS.setdefault(runtime, threading.RLock()):
        runtime.mkdir(parents=True, exist_ok=True)
        uv = shutil.which("uv") or str(Path.home() / ".local/bin/uv.exe")

        def cmd(*args):
            proc = subprocess.run(
                [
                    uv,
                    *args,
                    "--system-certs",
                    "--no-config",
                    "--no-build",
                    "--index-url",
                    "https://pypi.org/simple",
                    "--python",
                    sys.executable,
                ],
                cwd=runtime,
                capture_output=True,
                encoding="utf8",
                errors="replace",
                timeout=420,
                creationflags=NO_WINDOW,
                env={
                    **{
                        k: v
                        for k, v in os.environ.items()
                        if not k.startswith(("UV_", "VIRTUAL_ENV", "PYTHON"))
                    },
                    "UV_LINK_MODE": "copy",
                },
            )
            if proc.returncode:
                raise RuntimeError("准备依赖失败\n" + proc.stderr[-1600:])

        # Only generate manifests from our own template and previously approved package names.
        manifest = runtime / "pyproject.toml"
        lock = runtime / "uv.lock"
        added = runtime / "approved.json"

        def valid_lock(p):
            for item in tomllib.loads(p.read_text("utf8"))["package"]:
                src = item.get("source", {})
                if src != {"virtual": "."} and src != {"registry": "https://pypi.org/simple"}:
                    raise ValueError("环境锁文件包含非 PyPI 来源")
                for w in item.get("wheels", []):
                    if not w["url"].startswith("https://files.pythonhosted.org/"):
                        raise ValueError("未知软件源")

        chosen = json.loads(added.read_text("utf8")) if added.exists() else []
        if restore:
            chosen = json.loads((restore / "approved.json").read_text("utf8"))
        chosen = sorted(set(safe_package(s) for s in [*chosen, *extras]))
        raw = (BASE / "pyproject.toml").read_text("utf8")
        if chosen:
            raw = raw.replace(
                "dependencies = [", "dependencies = [\n " + ", ".join(map(json.dumps, chosen)) + ","
            )
        changed = not manifest.exists() or manifest.read_text("utf8") != raw
        if changed:
            manifest.write_text(raw, "utf8")
        if restore or not chosen:
            source = (restore or BASE) / "uv.lock"
            valid_lock(source)
            if not lock.exists() or io.sha(lock) != io.sha(source):
                shutil.copyfile(source, lock)
                changed = True
        else:
            if lock.exists():
                valid_lock(lock)
            if changed or not lock.exists():
                cmd("lock")
        valid_lock(lock)
        if repair or changed or not (runtime / ".venv/Lib/site-packages/numpy").exists():
            for flag in runtime.glob(".acl-*"):
                flag.unlink()
            cmd("sync", "--locked", "--no-install-project", *(["--reinstall"] if repair else []))
        if not added.exists() or json.loads(added.read_text("utf8")) != chosen:
            save(added, chosen)
        return packages(runtime)


def repair_is_presentation_only(previous, proposed):
    """Conservative gate in addition to the model's method-change flag."""

    def scalar(value):
        if isinstance(value, ast.Call) and not value.keywords:
            if (
                isinstance(value.func, ast.Name)
                and value.func.id == "float"
                and len(value.args) == 1
            ):
                return value.args[0]
            if (
                isinstance(value.func, ast.Attribute)
                and value.func.attr == "item"
                and not value.args
            ):
                return value.func.value
        return value

    def decisions(body):
        code = ast.parse(body)
        keep = []
        for node in code.body:
            display = (
                isinstance(node, ast.Expr)
                and isinstance(node.value, ast.Call)
                and (
                    isinstance(node.value.func, ast.Name)
                    and node.value.func.id in {"print", "chart", "table"}
                )
            )
            answer = (
                isinstance(node, ast.Assign)
                and len(node.targets) == 1
                and (isinstance(node.targets[0], ast.Name) and node.targets[0].id == "answer")
            )
            if display or answer:
                # Even a display expression can mutate data. Ignore only the outer display call.
                if not any(
                    isinstance(x, (ast.NamedExpr, ast.Call)) and not (display and x is node.value)
                    for x in ast.walk(node)
                ):
                    continue
            # A scalar conversion at registration may fix NumPy serialization.
            # Keep the metric key and the entire expression being measured.
            if (
                isinstance(node, ast.Assign)
                and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Subscript)
                and isinstance(node.targets[0].value, ast.Name)
                and node.targets[0].value.id == "metrics"
            ):
                node.value = scalar(node.value)
            elif (
                isinstance(node, ast.Expr)
                and isinstance(node.value, ast.Call)
                and isinstance(node.value.func, ast.Attribute)
                and isinstance(node.value.func.value, ast.Name)
                and node.value.func.value.id == "metrics"
                and node.value.func.attr == "update"
                and len(node.value.args) == 1
                and isinstance(node.value.args[0], ast.Dict)
            ):
                node.value.args[0].values = [scalar(v) for v in node.value.args[0].values]
            keep.append(ast.dump(node))
        return keep

    try:
        return decisions(previous) == decisions(proposed)
    except SyntaxError:
        return False


def script(body, replay):
    import textwrap

    loader = (
        Path(io.__file__)
        .read_text("utf8")
        .split("from __future__ import annotations", 1)[1]
        .split("def records(", 1)[0]
    )
    return (
        WORKER.read_text("utf8")
        .replace("%%LOADER%%", textwrap.indent(loader, "    "))
        .replace("%%REPLAY%%", repr(replay))
        .replace("%%BODY%%", body)
    )


def getfile(folder, name, cap=80_000_000):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", name):
        raise ValueError("无效的输出名")
    p = io.guard(folder, name)
    if not p.is_file() or p.stat().st_nlink > 1:
        raise ValueError("无效或过大的产物 " + name)
    if p.stat().st_size > cap:
        if name == "output.json" or re.fullmatch(r"step_\d+\.json", name):
            raise ValueError(
                f"图表或文字结果超过 {cap:,} 字节，未采纳。请将明细另存为统计表，"
                "仅在图上绘制必要的数据点，或分阶段分析。"
            )
        raise ValueError("无效或过大的产物 " + name)
    return p


class ScriptError(RuntimeError):
    """Python in the worker failed, or its declared result does not meet the output contract."""


MAX_METRICS = 2000
Metrics = dict[str, bool | int | float | str | None]


class ResultFields(BaseModel):
    model_config = ConfigDict(strict=True, allow_inf_nan=False)
    metrics: Metrics = Field(max_length=MAX_METRICS)
    checks: list[str]

    @field_validator("metrics")
    @classmethod
    def meaningful_metrics(cls, values):
        if any(not k.strip() or (isinstance(v, str) and not v.strip()) for k, v in values.items()):
            raise ScriptError("指标名称或数值不能为空白，缺失值请使用 None。")
        return values

    @field_validator("checks")
    @classmethod
    def omit_blank_checks(cls, checks):
        return [check for check in checks if check.strip()]


class StepEvent(ResultFields):
    op_id: str
    sequence: NonNegativeInt
    before: NonNegativeInt = 0
    ports: list[str]
    tables: list[NonNegativeInt] = Field(default_factory=list)
    charts: list[NonNegativeInt] = Field(default_factory=list)
    metrics: Metrics = Field(default_factory=dict, max_length=MAX_METRICS)
    checks: list[str] = Field(default_factory=list)


class RunResult(ResultFields):
    charts: list[dict]
    tables: list[dict]
    answer: str

    @field_validator("tables", "charts")
    @classmethod
    def titles(cls, outputs):
        if any(not isinstance(o.get("title"), str) or not o["title"].strip() for o in outputs):
            raise ScriptError("图表和统计表需要非空文字标题。")
        return outputs

    @field_validator("charts")
    @classmethod
    def chart_payloads(cls, charts):
        for chart in charts:
            traces = chart.get("traces")
            if not isinstance(traces, list) or not all(isinstance(t, dict) for t in traces):
                raise ScriptError("图表缺少 traces 字典列表")
            if not traces:
                raise ValueError("图表暂无数据")
            if any(not isinstance(t.get("type"), str) or not t["type"].strip() for t in traces):
                raise ScriptError("请给每个图表系列指定有效的文字类型 type。")
            if not isinstance(chart.get("layout", {}), dict):
                raise ScriptError("图表 layout 必须为字典")
        return charts

    @field_validator("tables")
    @classmethod
    def table_files(cls, tables):
        for i, item in enumerate(tables, 1):
            if item.get("file") != f"table_{i}.csv":
                raise ScriptError("统计表的文件名缺失或与输出顺序不符。请使用 table 登记。")
        return tables


def read_output(schema, payload):
    """Validate both live events and the final result before they reach history or the UI."""
    try:
        return schema.model_validate_json(payload).model_dump()
    except ValidationError as err:
        issue = err.errors(include_input=False, include_url=False, include_context=False)[0]
        field = next(iter(issue["loc"]), "")
        if field == "metrics" and issue["type"] == "too_long":
            raise ScriptError(f"指标超过 {MAX_METRICS} 项，批量结果请用 table 输出。") from None
        messages = {
            "metrics": "metrics 仅接受有限数值、布尔值、文本或 None，批量结果请用 table。",
            "checks": "checks 应为文字列表。",
            "charts": "图表暂无可显示数据，请检查筛选条件和 traces。",
            "tables": "统计表列表格式有误。",
            "answer": "answer 应为文字。",
        }
        raise ScriptError(
            "输出格式错误。" + messages.get(field, "请核对步骤和结果结构。")
        ) from None


def safe_csv(frame):
    def value(v):
        return "'" + v if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")) else v

    frame = frame.copy()
    frame.columns = [value(c) for c in frame.columns]
    for n in frame.select_dtypes(include=["object", "string"]):
        frame[n] = frame[n].map(value)
    return frame


def execute(
    runtime,
    inputs,
    frames,
    body,
    dest,
    seed,
    reused,
    cancel,
    log,
    meter,
    collect=None,
    start=0,
    *,
    resumed=None,
):
    (dest / "tables").mkdir(exist_ok=True)
    (dest / "figures").mkdir(exist_ok=True)
    src = script(
        body,
        dict(
            seed=seed,
            inputs=[{k: v for k, v in x.items() if k != "source"} for x in inputs],
            keys=[x["key"] for x in inputs],
            reused=bool(reused),
            checkpoint=reused,
        ),
    )
    (dest / "analysis.py").write_text(src, "utf8")
    spec = dict(start=start, files=[], tables=[], keys=[], seed=seed, reused=bool(reused))
    with isolation(runtime, cancel) as (job, run):
        for i, (item, df) in enumerate(zip(inputs, frames)):
            srcfile = item["source"]
            raw = f"input_{i}{srcfile.suffix.lower()}"
            tab = f"data_{i}.parquet"
            shutil.copyfile(srcfile, job / raw)
            if io.sha(job / raw) != item["sha"]:
                raise ValueError("原文件已改变，请重新生成方案。")
            if srcfile.suffix.lower() == ".shp":
                for s in [".dbf", ".shx", ".prj"]:
                    if srcfile.with_suffix(s).is_file() and not srcfile.with_suffix(s).is_symlink():
                        shutil.copyfile(srcfile.with_suffix(s), (job / raw).with_suffix(s))
            try:
                df.to_parquet(job / tab)
            except (ValueError, TypeError):
                if i == 0 and start:
                    raise
                df.astype("string").to_parquet(job / tab)
            spec["tables"].append(tab)
            spec["files"].append(raw)
            spec["keys"].append(item["key"])
        if resumed:
            # Named ports must be available to the isolated worker, never as host paths.
            spec["resumed"] = {**resumed, "ports": {}}
            for index, (key, source) in enumerate(resumed.get("ports", {}).items()):
                name = f"port_{index}.parquet"
                shutil.copyfile(source, job / name)
                spec["resumed"]["ports"][key] = name
        save(job / "inputs.json", spec)
        save(dest / "inputs.json", spec)
        (job / "main.py").write_text(src, "utf8")
        log("执行受限 Python 脚本")
        try:
            with meter.measure():
                run((lambda: collect(job / "out", getfile)) if collect else None)
        finally:
            out = job / "out"
            if collect:
                collect(out, getfile)
            if (out / "worker.log").is_file():
                path = getfile(out, "worker.log", 8_000_000)
                txt = path.read_text("utf8", errors="replace")
                (dest / "worker.log").write_text(txt, "utf8")
                if txt:
                    log(txt[-1200:])
            if (out / "error.txt").exists():
                raise ScriptError(getfile(out, "error.txt").read_text("utf8")[-2400:])
        log("核对输出与统计表")
        payload = getfile(out, "output.json", 20_000_000).read_bytes()
        result = read_output(RunResult, payload)
        if not result["metrics"] and not result["tables"] and not result["charts"]:
            if any("暂无可显示数据，已跳过" in check for check in result["checks"]):
                raise ValueError("暂无可显示数据。请核对筛选条件、变量或分析范围。")
            raise ScriptError("脚本没有生成可核对的结果，请按方案登记 metrics、table 或 chart。")
        for t in result["tables"]:
            name = t["file"]
            try:
                frame = pd.read_csv(getfile(out, name), low_memory=False)
            except pd.errors.EmptyDataError:
                raise ScriptError(
                    "统计表缺少列名。请保留列名，或在 checks 中说明暂无数据。"
                ) from None
            t.update(sample=io.records(frame, 200), rows=len(frame))
            frame = safe_csv(frame)
            frame.to_csv(dest / "tables" / name, encoding="utf-8-sig", index=False)
            if len(frame) < 1048576 and len(frame.columns) <= 16384:
                try:
                    frame.to_excel((dest / "tables" / name).with_suffix(".xlsx"), index=False)
                except Exception:
                    result["checks"].append("此表无法转为 Excel，可使用 CSV。")
        for i, chart in enumerate(result["charts"]):
            image = f"chart_{i + 1}.png"
            chart["static"] = (out / image).is_file()
            if chart["static"]:
                shutil.copyfile(getfile(out, image), dest / "figures" / image)
            save(dest / "figures" / f"chart_{i + 1}.json", chart)
        if (out / "checkpoint.parquet").exists():
            checkpoint = getfile(out, "checkpoint.parquet", 600_000_000)
            preview = pd.read_parquet(checkpoint)
            result["checkpoint"] = {"rows": len(preview), "sample": io.records(preview, 30)}
            shutil.copyfile(checkpoint, dest / "checkpoint.parquet")
        return result


def plan_md(plan, language="zh"):
    label = "**Data preparation** " if language == "en" else "**数据处理** "
    lines = ["# " + plan["name"], plan["summary"], label + plan["cleaning"]]
    for i, s in enumerate(plan["steps"], 1):
        lines.extend([f"## {i}. {s['title']}", s["detail"], s["why"], s["risk"]])
        if s["formula"]:
            lines.append("$" + s["formula"] + "$")
    return "\n\n".join(lines)


def legacy_report(dest, node):
    en = node.get("language") == "en"
    figure = "Chart" if en else "图表"
    r = node["result"]
    body = [
        "# " + node["question"],
        r["answer"],
        "## Results" if en else "## 计算结果",
        "\n".join(f"- {k}  {v}" for k, v in r["metrics"].items()),
        "## Interpretation" if en else "## 解释",
        r.get("interpretation", ""),
        "## Data quality and limitations" if en else "## 质量与局限",
        *r["checks"],
        "## Suggested next steps" if en else "## 后续建议",
        *r.get("next", []),
        "## Charts" if en else "## 图表",
        *[f"![{figure}](figures/{x.name})" for x in sorted((dest / "figures").glob("*.png"))],
        "## Tables" if en else "## 数据表",
        *[f"[{t['title']}](tables/{t['file']})" for t in r["tables"]],
        plan_md(node["plan"], node.get("language")),
    ]
    (dest / "分析报告.md").write_text("\n\n".join(body), "utf8")


def report_at(node, count):
    """Translate only report labels, never stored facts, inputs or analysis text."""
    en = node.get("language") == "en"
    space = "  " if en else "　"
    ops = node["ops"]
    result = node.get("result") or {}
    lines = ["# " + node["question"], f"{node['qid']} · {node['id']} · {node['created']}"]
    lines.extend(f"- {f['path']}  {f.get('key', '')}  `{f['sha']}`" for f in node["inputs"])
    if count == len(ops):
        if node.get("findings"):
            lines.append("## Initial findings" if en else "## 初查依据")
            for fact in node["findings"]:
                lines.append(
                    f"- {fact['id']} · {fact['source']} {fact['key']}{space}{fact['text']}"
                )
        for item in node.get("project_facts", []):
            label = "Project definition" if en else "项目定义"
            lines.append(f"- {label}{space}{item['question']}{space}{item['answer']}")
        if road := node.get("roadmap"):
            lines.append("## Stage progress" if en else "## 阶段进度")
            for entry in road["completed"]:
                lines.append(
                    f"- {entry['title']} · {entry['run_id']}{space}{entry.get('answer') or ''}"
                )
            lines.append(
                ("Current stage  " if en else "本阶段　") + road["stages"][road["index"]]["title"]
            )
        if node.get("references"):
            lines.append("## References" if en else "## 方案参考资料")
            version = "Version" if en else "版本"
            for doc in node["references"]:
                lines.append(
                    f"- {doc['name']} · {doc['location']} · {version} {doc['version'][:12]}"
                )
    for decision in node.get("decisions", []):
        if decision["after"] < count:
            label = "Confirmed" if en else "已确认"
            lines.append(f"- {label}{space}{decision['question']}{space}{decision['answer']}")
    for i, op in enumerate(ops[:count], 1):
        step = op["step"]
        ev = node.get("evidence", {}).get(op["id"])
        lines.extend([f"## {i}. {op['title']}", step.get("detail", ""), step.get("why", "")])
        if step.get("risk"):
            label = (
                "Potential risk (identified during planning)  "
                if en
                else "方案预期风险（非观测结果）　"
            )
            lines.append(label + step["risk"])
        if step.get("formula"):
            lines.append("$" + step["formula"] + "$")
        if not ev:
            lines.append("No verified output" if en else "没有已验证的输出")
            continue
        if ev.get("source_run"):
            lines.append(("Reused from run " if en else "沿用运行 ") + ev["source_run"])
        for name, port in ev["ports"].items():
            rows = port["rows"]
            columns = len(port["columns"])
            shape = (
                f"{rows} {'row' if rows == 1 else 'rows'}, {columns} {'column' if columns == 1 else 'columns'}"
                if en
                else f"{rows} 行，{columns} 列"
            )
            lines.append(f"{name} · {ev['before']} → {shape}")
        lines.extend(f"- {k}{space}{v}" for k, v in ev["metrics"].items())
        lines.extend(ev["checks"])
        if not ev.get("source_run"):
            for j in ev["charts"]:
                if j < len(result.get("charts", [])):
                    chart = result["charts"][j]
                    if chart.get("static", True):
                        lines.append(f"![{chart['title']}](figures/chart_{j + 1}.png)")
                    else:
                        label = "Interactive chart definition" if en else "交互图定义"
                        lines.append(f"[{chart['title']} · {label}](figures/chart_{j + 1}.json)")
            for j in ev["tables"]:
                if j < len(result.get("tables", [])):
                    table = result["tables"][j]
                    lines.append(f"[{table['title']}](tables/{table['file']})")
    if count == len(ops):
        if node.get("status") == "done":
            lines.extend(
                [
                    "## Answer" if en else "## 回答",
                    result.get("answer", ""),
                    result.get("interpretation", ""),
                    "## Data quality and limitations" if en else "## 质量与局限",
                    *result.get("checks", []),
                    "## Follow-up questions" if en else "## 后续问题",
                    *result.get("next", []),
                ]
            )
        else:
            lines.extend(["## Incomplete" if en else "## 未完成", node.get("error", "")])
    return "\n\n".join(lines) + "\n"


def report(dest, node):
    if not node.get("ops"):
        return legacy_report(dest, node)
    text = report_at(node, len(node["ops"]))
    (dest / "分析报告.md").write_text(text, "utf8")


def write_export(path, data):
    with path.open("xb") as output:
        output.write(data)
