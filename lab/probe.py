"""Run a model-written probe on disposable tabular and native inputs in an AppContainer."""

from __future__ import annotations

import ast
import copy
import math
import shutil
import threading
from pathlib import Path

from pydantic import BaseModel, Field, PrivateAttr, ValidationError

from . import adaptive, contracts, dataio, runner, sandbox

_SPEC = (
    '{"purpose":"简短操作名","measures":[{"key":"m1","label":"统计量名称",'
    '"table":0,"fields":["实际字段名"],"unit":""}],"code":"多行 Python"}'
)

_INITIAL = (
    """编写本地探索脚本。结合 direction、背景、已确认事实和 findings，先验证用户明确要求的内容，遵守指定的分轮顺序。没有方向时选一项最影响判断的差异、变化或关系，用有意义的参照量化大小。仅在用户关心质量或质量问题会改变判断时重点检查缺失、重复等。优先直接可验证的分组差、分布、比例或关联，初查不自行扩展到复杂效应量、建模或多轮稳健性检验。明确要求深入时按需展开。
确认观察单位和可比范围。只按本次所需字段筛选，报告有效样本量或覆盖组数，不能用整表行数代替。按组比较要核实对照是否存在，多表先核实匹配粒度。不要把编号当数值、缺失当零、相关当因果。含义不明时只核实可靠事实。
只返回脚本 JSON，不给方案或推荐。格式 """
    + _SPEC
)

_TOOL = (
    "证据够用时直接按任务格式完成。需实算时单独返回 "
    '{"probe":' + _SPEC + "}，不要混入答案或方案。"
    "按用户指定的分轮顺序核实，其余相关指标尽量一次算完。"
    "每轮独立运行，不能依赖上轮变量、重复同一脚本或假定执行结果。"
)

_COMMON = """
environment.installed_packages 是项目已安装的包及版本，按版本选用 API。未就绪时仅可依赖 base_requirements 中即将准备的基础包及标准库。
已提供 pd、np、tables 和空字典 metrics。tables[i] 按 exploration.inputs 从 0 编号，普通表是完整 DataFrame。只用实际字段名，按需转换类型，不猜取值。
每个指标都要在 measures 声明，通常 1 至 5 项，最多 10 项，键 m1 至 m99 互异。table 和 fields 填主表序号和原字段，label 简述口径，单位未知留空，百分数乘 100 标 %。
核对每个 label 与代码的分组、分母、排序和统计量一一对应。极值所在组和数量最多的组不可混用。代码直接写 metrics['m1']=...，键须完全一致。仅返回实算的有限数值标量。先检查分母、缺失与空组。必要时先查有效计数，不能用零或计数冒充估计值。禁止输出单条样本、标识符、类别原值及其编码。只读本轮输入，不打印、绘图、写文件、联网、装包或启动进程。"""

PROMPT = _INITIAL + _COMMON
TOOL_PROMPT = _TOOL + _COMMON

_NATIVE = """
preview_only 为 true 时 tables[i] 只是预览。用 files[i] 读取本地副本，keys[i] 是所选变量，fields 写真实变量名、结构字段或无变量时的文件名。只取聚合值，标量参数确认 size==1 再用 .item()。不推测轴、采样率或单位。"""

_READERS = {
    "MAT/scipy": "经典 MAT 用 scipy.io.loadmat(files[i], variable_names=[keys[i]])[keys[i]]，结构体可用 simplify_cells=True。",
    "HDF5": "HDF5 用 h5py.File(files[i], 'r') 按存储顺序分块读取数值切片，禁止外链、虚拟数据或对象引用。",
    "npy": "NPY 用 np.load(files[i], mmap_mode='r', allow_pickle=False)。",
    "npz": "NPZ 用 np.load(files[i], allow_pickle=False)[keys[i]]。",
    "nc": "经典 NetCDF 用 scipy.io.netcdf_file 读取 variables[keys[i]]。",
    "图像": "图像用 PIL.Image.open(files[i])，按需转换色彩模式。",
    "音频": "音频用 soundfile.SoundFile(files[i])，按声道分块读取。",
    "视频": '视频用 av.open(str(files[i]), options={"protocol_whitelist":"file"})，按需抽帧。',
}


def reader_instructions(native):
    """Shared probe and analysis readers for selected native inputs, in stable order."""
    formats = set()
    for item in native:
        suffix = Path(item.get("name", "")).suffix.lower()
        kind = item.get("container")
        if not kind:
            if suffix in {".npy", ".npz", ".nc"}:
                kind = suffix[1:]
            elif suffix in {".h5", ".hdf", ".hdf5"}:
                kind = "HDF5"
            else:
                kind = dataio.KINDS.get(suffix)
        formats.add("HDF5" if kind == "MAT/HDF5" else kind)
    return "".join(hint for kind, hint in _READERS.items() if kind in formats)


def instructions(state, *, initial=False):
    """Only describe readers and checkpoints that this turn can actually use."""
    inputs = state.get("inputs", [])
    text = PROMPT if initial else TOOL_PROMPT
    if inputs and inputs[0].get("reused"):
        text += "\ntables[0] 是所选步骤的中间表，使用 exploration.inputs[0].fields，禁止用原表替代。若此表缺少计算所需的原始字段，说明原因，建议选中历史树中的原始数据再核对。"
    native = [item for item in inputs if item.get("preview_only")]
    if native:
        text += _NATIVE + reader_instructions(native)
    if state.get("error"):
        text += (
            "\n根据 exploration.error 修正一次。重新给出完整请求，失败轮没有可用结果。"
        )
    return text


class Measure(BaseModel):
    key: str = Field(pattern=r"^m[1-9][0-9]?$")
    label: str = Field(min_length=1, max_length=160)
    table: int = Field(ge=0, strict=True)
    fields: list[str] = Field(min_length=1, max_length=32)
    unit: str = Field(default="", max_length=36)


class Probe(BaseModel):
    _runtime_lock: str = PrivateAttr(default="")
    measures: list[Measure] = Field(min_length=1, max_length=10)
    code: str = Field(min_length=1, max_length=24000)


class InvalidProbe(ValueError):
    """Only fixed diagnostic categories, never row values, go back to the model."""


def fields(dataset):
    names = set(dataset["columns"])
    if dataset.get("preview_only"):
        meta = dataset["meta"]
        names.update(v["name"] for v in meta.get("variables", []))
        names.update(meta.get("fields", []))
        names.update(meta.get("preview_fields", []))
        names.update([dataset["name"], *meta.keys()])
        if dataset["key"]:
            names.add(dataset["key"])
    return names


def _measure(raw, table_count):
    # Canonicalize only lossless spellings; never split field names, guess joins
    # or silently map an out-of-range table number to an existing one.
    if not isinstance(raw, dict):
        return raw
    row = dict(raw)
    if table_count == 1:
        row.setdefault("table", 0)
    table = row.get("table")
    if (
        isinstance(table, str)
        and table.isascii()
        and table.isdecimal()
        and len(table) <= 6
    ):
        row["table"] = int(table)
    if isinstance(row.get("fields"), str):
        row["fields"] = [row["fields"]]
    if row.get("unit") is None:
        row["unit"] = ""
    return row


def _parse(reply, table_count):
    if not isinstance(reply, dict) or set(reply) - {"purpose", "measures", "code"}:
        raise InvalidProbe("探索字段不正确")
    measures = reply.get("measures")
    if isinstance(measures, dict):
        measures = [measures]
    if not isinstance(measures, list) or not 1 <= len(measures) <= 10:
        raise InvalidProbe("measures 需要 1 到 10 个指标")
    try:
        spec = Probe.model_validate(
            dict(reply, measures=[_measure(m, table_count) for m in measures])
        )
    except ValidationError as exc:
        raise InvalidProbe("需要返回有效的 measures 和 code") from exc
    if not spec.code.strip() or any(not m.label.strip() for m in spec.measures):
        raise InvalidProbe("脚本及指标名称不能为空")
    try:
        spec.code = contracts.python_source(spec.code)
    except contracts.ModelReplyError:
        raise InvalidProbe("脚本及指标名称不能为空") from None
    if len({m.key for m in spec.measures}) != len(spec.measures):
        raise InvalidProbe("指标键重复")
    if any(m.table >= table_count for m in spec.measures):
        raise InvalidProbe("来源表序号或字段不匹配")
    return spec


def _check_fields(spec, datasets):
    checked = {}
    for m in spec.measures:
        if m.table not in checked:
            checked[m.table] = fields(datasets[m.table])
        if not set(m.fields) <= checked[m.table]:
            raise InvalidProbe("来源表序号或字段不匹配")


def validate(reply, datasets):
    spec = _parse(reply, len(datasets))
    _check_fields(spec, datasets)
    return spec


def execute(runtime, frames, spec, cancel, sources):
    runner.prepare(runtime, cancel=cancel)
    with (
        runner.use_environment(runtime, cancel),
        runner.isolation(runtime, cancel, timeout=60) as (job, run),
    ):
        lock = runtime / "uv.lock"
        if lock.is_file():
            spec._runtime_lock = dataio.sha(lock)
        files, keys = [], []
        for i, df in enumerate(frames):
            if cancel.is_set():
                raise sandbox.Cancelled("已取消探索")
            file, key, *original = sources[i]
            keys.append(key)
            name = None
            if file:
                name = f"input_{i}{file.suffix.lower()}"
                digest = original[0] if original else dataio.sha(file)
                shutil.copyfile(file, job / name)
                if dataio.sha(job / name) != digest:
                    raise ValueError("原文件已变更，请重新探索。")
            files.append(name)
            try:
                df.to_parquet(job / f"table_{i}.parquet", index=False)
            except (ValueError, TypeError):
                df.astype("string").to_parquet(job / f"table_{i}.parquet", index=False)
        # The host treats generated Python as opaque text. Only the isolated interpreter runs it.
        runner.save(job / "sources.json", dict(files=files, keys=keys))
        template = Path(__file__).with_name("probe_worker.txt").read_text("utf8")
        (job / "main.py").write_text(
            template.replace("%%COUNT%%", str(len(frames))).replace(
                "%%CODE%%", spec.code
            ),
            encoding="utf8",
        )
        try:
            run()
        except RuntimeError as exc:
            if cancel.is_set() or isinstance(exc, sandbox.Cancelled):
                raise
            if not (job / "out" / "failed.txt").is_file():
                raise
            reason = runner.getfile(job / "out", "failed.txt", 160).read_text("utf8")
            raise InvalidProbe(
                reason if reason in _WORKER_HINTS else "脚本执行错误"
            ) from exc
        if cancel.is_set():
            raise sandbox.Cancelled("已取消探索")
        try:
            values = contracts.parse_object(
                runner.getfile(job / "out", "metrics.json", 4096).read_text("utf8")
            )
        except (OSError, ValueError, RecursionError, contracts.ModelReplyError) as exc:
            raise InvalidProbe("缺少有效的数值结果") from exc
    return _checked_values(spec, values)


def _checked_values(spec, values):
    if not isinstance(values, dict) or set(values) != {m.key for m in spec.measures}:
        raise InvalidProbe("metrics 和 measures 的键必须一致")
    for v in values.values():
        if type(v) not in (int, float) or abs(v) > 1e100 or not math.isfinite(v):
            raise InvalidProbe("指标必须为有限数值，检查分母、缺失或字符串")
    return values


def investigate(project, ctx, frames, offset, cancel=None, publish=None):
    cancel = cancel or threading.Event()
    payload = adaptive.followup(ctx)
    state = {
        "inputs": [
            _descriptor(d, i, {"path": d["name"]})
            for i, d in enumerate(ctx.get("datasets", []))
        ]
    }
    for attempt in range(2):
        if cancel.is_set():
            raise sandbox.Cancelled("已取消探索")
        reply = contracts.object_reply(
            project.agent.ask_with_preferences(
                "explore",
                instructions(state, initial=True),
                {**payload, "exploration": state, "environment": runner.environment_info(project.runtime, cancel)},
            )
        )
        if cancel.is_set():
            raise sandbox.Cancelled("已取消探索")
        try:
            spec = validate(reply, ctx["datasets"])
            _script_key(spec.code)
            if publish:
                publish("在本机运行探索脚本", spec.code)
            sources = [
                (project.file(f["path"]) if d.get("preview_only") else None, d["key"])
                for f, d in zip(project.info["selected"], ctx["datasets"], strict=True)
            ]
            values = execute(project.runtime, frames, spec, cancel, sources)
        except InvalidProbe as exc:
            if attempt:
                raise ValueError("本地探索未能完成，基础检查已保留。") from exc
            if publish:
                publish("正在修正探索脚本", "")
            state = {**state, "error": _feedback(exc, stopped=False)}
            continue
        return _findings(ctx["datasets"], spec, values, offset), spec.code


def _findings(datasets, spec, values, offset):
    facts = []
    for i, m in enumerate(spec.measures, offset + 1):
        d = datasets[m.table]
        v = values[m.key]
        display = f"{v:,}" if isinstance(v, int) else f"{v:.6g}"
        facts.append(
            dict(
                id=f"F{i}",
                kind="script",
                source=d["name"],
                key=d["key"],
                rows=None if d.get("preview_only") else d["rows"],
                fields=m.fields,
                text=f"{m.label}　{display} {m.unit}".strip(),
                metrics={m.key: v},
                unit=m.unit,
            )
        )
    return facts


MAX_ROUNDS = 4
MAX_FAILURES = 2


_RAW_CELL = "请汇总后再返回指标，不要返回单个样本或标识符"


def _check_metric_sources(tree):
    """Catch accidental direct row/element exports. This is a lint, not the sandbox."""
    aliases = {}

    def check(expr):
        seen = set()
        indexed = False
        element = False
        # Follow a scalar through simple aliases, casts and positional access. Stop at
        # an aggregation so e.g. corrcoef(...)[0, 1] and value_counts().iloc[0] work.
        while expr is not None and id(expr) not in seen:
            seen.add(id(expr))
            if isinstance(expr, ast.Name):
                if indexed and expr.id in {"tables", "files"}:
                    raise InvalidProbe(_RAW_CELL)
                expr = aliases.get(expr.id)
            elif isinstance(expr, ast.Subscript):
                indexed = True
                # A named MAT/NPZ member may itself be a single scalar, e.g. RPM.
                index = expr.slice
                if not (
                    (
                        isinstance(index, ast.Subscript)
                        and getattr(index.value, "id", None) == "keys"
                    )
                    or (
                        isinstance(index, ast.Constant) and isinstance(index.value, str)
                    )
                ):
                    element = True
                expr = expr.value
            elif isinstance(expr, ast.Attribute):
                if expr.attr in {"shape", "size", "ndim"}:
                    return
                expr = expr.value
            elif isinstance(expr, ast.Call):
                name = getattr(expr.func, "attr", getattr(expr.func, "id", None))
                if (
                    name
                    in {
                        "int",
                        "float",
                        "float32",
                        "float64",
                        "int64",
                        "round",
                        "asarray",
                    }
                    and expr.args
                ):
                    expr = expr.args[0]
                elif name in {
                    "item",
                    "astype",
                    "to_numpy",
                    "dropna",
                    "squeeze",
                    "ravel",
                    "flatten",
                } and isinstance(expr.func, ast.Attribute):
                    expr = expr.func.value
                elif element and name in {"load", "loadmat"}:
                    raise InvalidProbe(_RAW_CELL)
                else:
                    return
            else:
                return

    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    aliases[target.id] = node.value
                    if target.id == "metrics" and isinstance(node.value, ast.Dict):
                        for expr in node.value.values:
                            check(expr)
                if (
                    isinstance(target, ast.Subscript)
                    and getattr(target.value, "id", None) == "metrics"
                ):
                    check(node.value)
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "update"
            and getattr(node.func.value, "id", None) == "metrics"
        ):
            for arg in node.args:
                if isinstance(arg, ast.Dict):
                    for expr in arg.values:
                        check(expr)
            for kw in node.keywords:
                check(kw.value)


def _script_key(code):
    """Compare programs without comments/whitespace. Execution stays inside the worker."""
    try:
        tree = ast.parse(code)
        _check_metric_sources(tree)
        compile(tree, "<probe>", "exec")
        return ast.dump(tree, include_attributes=False)
    except InvalidProbe:
        raise
    except (SyntaxError, ValueError, RecursionError, OverflowError):
        raise InvalidProbe("脚本语法无效") from None


def _descriptor(document, index, item):
    native = document.get("preview_only", False)
    row = {
        "table": index,
        "name": Path(item["path"]).name,
        "key": item.get("key") or document.get("key", ""),
        "rows": None if native else document.get("rows"),
        "preview_only": bool(native),
        "reused": False,
    }
    if native:
        meta = document.get("meta", {})
        row.update({k: meta[k] for k in ("container", "shape", "dtype") if k in meta})
    return row


def _names(descriptor, names):
    # Never repeat huge schemas already supplied in the surrounding task context.
    picked = []
    size = 0
    for value in names:
        size += len(value)
        if size > 1600 or len(picked) >= 64:
            break
        picked.append(value)
    descriptor.update(fields=picked, field_count=len(names))
    if len(picked) < len(names):
        descriptor["fields_truncated"] = True


class Session:
    """One temporary, bounded sequence of local probes. No model calls or history writes."""

    def __init__(
        self,
        project,
        inputs,
        cancel=None,
        publish=None,
        ref=None,
        offset=0,
        datasets=None,
    ):
        self.project = project
        self.inputs = [
            {k: f.get(k, "") for k in ("path", "key", "sha")} for f in inputs
        ]
        self.cancel = cancel or threading.Event()
        self.publish = publish
        self.ref = copy.deepcopy(ref)
        self.offset = offset
        self.rounds = []
        self._seen = set()
        self._failures = 0
        self._error = ""
        self._stopped = False
        self._descriptions = []
        self._ref_sha = None
        for index, item in enumerate(self.inputs):
            dataset = datasets[index] if datasets and index < len(datasets) else {}
            doc = _descriptor(dataset, index, item)
            if index == 0 and ref:
                from . import artifacts

                try:
                    port = artifacts.port(project, ref)
                    if not port.get("sha") or "rows" not in port:
                        raise ValueError("中间表信息缺失")
                except (ValueError, KeyError):
                    self._stopped = True
                    self._error = "选中的中间表不可用，不能用原表替代。"
                    break
                self._ref_sha = port["sha"]
                doc.update(
                    name="所选中间表",
                    key="",
                    rows=port["rows"],
                    reused=True,
                    preview_only=False,
                )
                for k in ("container", "shape", "dtype"):
                    doc.pop(k, None)
                _names(doc, port.get("columns", []))
            elif dataset:
                listed = len(dataset.get("columns", {}))
                doc["field_count"] = dataset.get("field_count", listed)
                if doc["field_count"] > listed:
                    doc["fields_truncated"] = True
            self._descriptions.append(doc)

    @property
    def available(self):
        return (
            bool(self.inputs)
            and not self.cancel.is_set()
            and not self._stopped
            and len(self.rounds) < MAX_ROUNDS
        )

    def request(self):
        """Metadata only. Never load a source or rebuild an evicted checkpoint here."""
        result = {
            "available": self.available,
            "rounds": len(self.rounds),
            "remaining": MAX_ROUNDS - len(self.rounds) if self.available else 0,
            "inputs": self._descriptions,
            "findings": [finding for r in self.rounds for finding in r["findings"]],
        }
        if self._error:
            result["error"] = self._error
        return copy.deepcopy(result)

    def _cancelled(self):
        if self.cancel.is_set():
            raise sandbox.Cancelled("已取消探索")

    def check_inputs(self):
        self._cancelled()
        for item in self.inputs:
            if (
                not item["sha"]
                or dataio.sha(self.project.file(item["path"])) != item["sha"]
            ):
                self._stopped = True
                raise ValueError("探索中的输入文件已改变，结果未采用。请重新选择数据。")
            self._cancelled()
        if self.ref:
            from . import artifacts

            if artifacts.port(self.project, self.ref)["sha"] != self._ref_sha:
                self._stopped = True
                raise ValueError("中间表已改变，请从所选步骤重新开始探索。")

    def _notify(self, phase):
        if self.publish:
            self.publish(phase, copy.deepcopy(self.rounds))
        self._cancelled()

    def _load(self):
        frames, sources, datasets = [], [], []
        for index, item in enumerate(self.inputs):
            self._cancelled()
            if index == 0 and self.ref:
                from . import artifacts

                try:
                    frame = artifacts.frame(self.project, self.ref)
                except ValueError:
                    self._notify("正在还原所选步骤的中间表")
                    artifacts.restore(self.project, self.ref, self.cancel)
                    self.check_inputs()
                    frame = artifacts.frame(self.project, self.ref)
                name, key, native, meta = "所选中间表", "", False, {}
            else:
                frame, meta, key, _ = self.project.load(item)
                name = Path(item["path"]).name
                native = dataio.KINDS[Path(name).suffix.lower()] in (
                    "数组",
                    "图像",
                    "音频",
                    "视频",
                )
            dataset = {
                "name": name,
                "key": key,
                "rows": len(frame),
                "columns": list(frame.columns),
            }
            if native:
                dataset.update(
                    preview_only=True,
                    meta={**meta, "preview_fields": list(frame.columns[:16])},
                    columns=[],
                )
            frames.append(frame)
            sources.append(
                (self.project.file(item["path"]), key, item["sha"])
                if native
                else (None, key)
            )
            datasets.append(dataset)
        return frames, sources, datasets

    def run(self, spec):
        self._cancelled()
        if not self.available:
            raise ValueError("本次临时探索已结束，请根据现有结果完成任务。")
        self.check_inputs()
        try:
            proposal = _parse(spec, len(self.inputs))
            purpose = spec.get("purpose")
            if purpose is None:
                cfg = getattr(
                    getattr(getattr(self.project, "agent", None), "cfg", None), "v", {}
                )
                purpose = "Check data" if cfg.get("language") == "en" else "核对数据"
            if (
                not isinstance(purpose, str)
                or not purpose.strip()
                or len(purpose) > 500
            ):
                raise InvalidProbe("请简要说明本轮探索目的")
            key = _script_key(proposal.code)
            if key in self._seen:
                self._stopped = True
                raise InvalidProbe("与已尝试的脚本重复")
            frames, sources, datasets = self._load()
            _check_fields(proposal, datasets)
            self._seen.add(key)
            self._notify(f"正在本机执行第 {len(self.rounds) + 1} 轮探索")
            values = execute(
                self.project.runtime, frames, proposal, self.cancel, sources
            )
            self.check_inputs()
            _checked_values(proposal, values)
        except InvalidProbe as exc:
            self._cancelled()
            self._failures += 1
            self._stopped = self._stopped or self._failures >= MAX_FAILURES
            self._error = _feedback(exc, stopped=self._stopped)
            self._notify("已停止追加探索" if self._stopped else "正在修正探索脚本")
            return []
        findings = _findings(datasets, proposal, values, self.offset)
        entry = {
            "purpose": purpose.strip(),
            "code": proposal.code,
            "measures": [m.model_dump() for m in proposal.measures],
            "findings": findings,
        }
        if self._ref_sha:
            entry["ref_sha"] = self._ref_sha
        if proposal._runtime_lock:
            entry["runtime_lock"] = proposal._runtime_lock
        self.offset += len(findings)
        self._error = ""
        self.rounds.append(entry)
        self._notify(f"第 {len(self.rounds)} 轮探索完成")
        return copy.deepcopy(findings)


# The worker can only select a known error category. Never include exception
# messages, user rows or earlier Python in the next model call.
_WORKER_HINTS = {
    "KeyError": "核对原字段拼写、表序号和分组索引，勿假设某个类别必然存在",
    "TypeError": "检查字段类型和函数参数，数值列必要时先用 pd.to_numeric 转换",
    "ValueError": "核对形状和数据类型，确保输出均为有限数值标量而非数组、空值或布尔值",
    "IndexError": "先检查过滤后的长度和数组形状，不假设分组数或维度",
    "AttributeError": "检查对象类型，字段用方括号访问，区分 pandas 和 numpy 接口",
    "NameError": "每轮都要重新定义变量并导入所需模块",
    "ZeroDivisionError": "先核对分母和有效样本数，不可用零或计数代替无法估计的值",
    "ModuleNotFoundError": "只使用已提供的库，不安装额外依赖",
    "ImportError": "只使用已提供的库，检查导入名称",
}

_HINTS = {
    **_WORKER_HINTS,
    "来源表序号或字段不匹配": "table 从 0 开始，fields 仅填该表原字段，不填派生名或其他表的字段",
    "需要返回有效的 measures 和 code": "每项都需 key、label、table、fields，code 为一段完整 Python",
    "脚本语法无效": "检查缩进、换行和引号，直接提供可执行的 Python",
}

_DIAGNOSTICS = {
    _RAW_CELL,
    *_HINTS,
    "measures 需要 1 到 10 个指标",
    "探索字段不正确",
    "请简要说明本轮探索目的",
    "与已尝试的脚本重复",
    "脚本及指标名称不能为空",
    "指标键重复",
    "缺少有效的数值结果",
    "metrics 和 measures 的键必须一致",
    "指标必须为有限数值，检查分母、缺失或字符串",
}


def _feedback(exc, *, stopped):
    diagnostic = str(exc)
    if diagnostic not in _DIAGNOSTICS:
        diagnostic = "脚本执行错误"
    if stopped:
        return diagnostic + "。本次探索已结束，请依据已核实结果作答。"
    if diagnostic in _HINTS:
        diagnostic += "。" + _HINTS[diagnostic]
    return diagnostic + "。请修正后重试一次。"
