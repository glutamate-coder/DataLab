"""Request budgeting and explicit, user-confirmed knowledge for DataLab."""

from __future__ import annotations

import copy
import json
import math
import re
from contextvars import ContextVar

from pydantic import BaseModel, Field, field_validator

request_audit = ContextVar("request_audit", default=None)


class Clarification(BaseModel):
    question: str = Field(min_length=1)
    impact: str = ""
    options: list[str] = Field(default_factory=list)
    scope: str = "branch"


class Stage(BaseModel):
    title: str = Field(min_length=1)
    goal: str = ""
    depends_on: list[str] = Field(default_factory=list)


class Outline(BaseModel):
    goal: str = ""
    stages: list[Stage] = Field(min_length=1)

    @field_validator("stages", mode="before")
    @classmethod
    def titles(cls, values):
        if not isinstance(values, list):
            raise ValueError("阶段列表格式不正确")
        return [dict(title=s) if isinstance(s, str) else s for s in values]

    @field_validator("stages")
    @classmethod
    def ordered(cls, stages):
        known = set()
        for stage in stages:
            if stage.title in known or not set(stage.depends_on).issubset(known):
                raise ValueError("阶段名需要唯一，且只能依赖已列出的前序阶段")
            known.add(stage.title)
        return stages


def encode(value):
    return json.dumps(
        value, ensure_ascii=False, default=str, allow_nan=False, separators=(",", ":")
    )


def estimate(text):
    # Heuristic for mixed CJK and structured input. Reserve extra space for framing and output.
    return math.ceil(len(text.encode("utf8")) / 2)


_NATIVE_META = frozenset(
    "container shape dtype selected fields preview_fields variable_count axes catalog_note "
    "note mode frames sampleRate skip_preview preview_only".split()
)


def widest_scope(*scopes):
    return next(
        (scope for scope in ("full", "sample", "summary") if scope in scopes), None
    )


def attempted_scope(*audits):
    """Keep the widest submitted request even if the provider accepted only a smaller retry."""
    return widest_scope(
        *(
            scope
            for audit in audits
            for scope in (
                audit.get("attempted_record_scope"),
                audit.get("record_scope"),
            )
        )
    )


def limit_records(ctx, allowed):
    """Apply the stricter of the current model setting and the prepared request scope."""
    out = dict(ctx)
    if not isinstance(ctx.get("datasets"), list):
        return out
    requested = ctx.get("record_scope")
    scope = "summary"
    if requested in ("full", "sample") and allowed in ("full", "sample"):
        scope = "full" if requested == allowed == "full" else "sample"
    datasets = []
    for original in ctx["datasets"]:
        item = dict(original)
        rows = item.pop("records", None)
        if item.get("preview_only"):
            # Keep a structural description even if a cached UI preview includes values.
            meta = item.get("meta", {})
            item["meta"] = {k: v for k, v in meta.items() if k in _NATIVE_META}
            if "variables" in meta:
                item["meta"]["variables"] = [
                    {k: v for k, v in var.items() if k in ("name", "shape", "dtype")}
                    for var in meta["variables"][:32]
                ]
            item["columns"] = {}
            item.pop("sample", None)
        elif scope != "summary" and isinstance(rows, list):
            item["records"] = rows if scope == "full" else rows[:8]
        datasets.append(item)
    out["datasets"] = datasets
    out["record_scope"] = scope if any("records" in d for d in datasets) else "summary"
    return out


def followup(ctx):
    """No repeat submissions of raw records, previews or document images on tool turns."""
    data = limit_records(ctx, "summary")
    data.pop("_pictures", None)
    if "datasets" in data:
        data["datasets"] = [
            {k: v for k, v in d.items() if k not in ("sample", "records")}
            for d in data["datasets"]
        ]
    if "documents" in data:
        data["documents"] = [
            {k: v for k, v in d.items() if k != "_pictures"} for d in data["documents"]
        ]
    return data


def detach_pictures(data, cfg):
    """Turn only explicitly enabled library previews into labelled multimodal input."""
    pictures = []
    if not isinstance(data, dict):
        return data, pictures
    safe = limit_records(data, cfg.get("scope", "full"))
    for key in ("context", "data"):
        if isinstance(data.get(key), dict):
            safe[key], extra = detach_pictures(data[key], cfg)
            pictures.extend(extra)
    if not cfg.get("documents"):
        safe.pop("reference_files", None)
        safe.pop("consulted", None)
    if isinstance(data.get("documents"), list):
        safe["documents"] = []
        if cfg.get("documents"):
            for doc in data["documents"]:
                item = dict(doc)
                images = item.pop("_pictures", [])
                if cfg.get("document_images"):
                    for url in images:
                        pictures.append((item["name"] + " · " + item["location"], url))
                safe["documents"].append(item)
    return safe, pictures


SUMMARY_NOTICE = (
    "所选数据超出本次输入预算，已改发字段和统计摘要。本地计算仍使用完整输入。"
)


def fit_records(data, window, extra=0, *, rejected=False):
    """Only drop rows explicitly marked optional by Project.context, as one unit."""
    if not isinstance(data, dict):
        return data
    ctx = data.get("context", data)
    if not isinstance(ctx, dict) or ctx.get("record_scope") not in ("full", "sample"):
        return data
    if not rejected:
        budget = window - max(1024, window // 4) - extra - 128
        text = encode(data)
        if len(text) <= 3_000_000 and estimate(text) <= budget:
            return data
    notice = (
        "服务商拒绝了超长请求，已移除记录并用摘要重试。本地计算仍使用完整输入。"
        if rejected
        else SUMMARY_NOTICE
    )
    scoped = dict(
        ctx,
        datasets=[
            {k: v for k, v in d.items() if k != "records"} for d in ctx["datasets"]
        ],
        record_scope="summary",
        record_notice=notice,
    )
    return scoped if ctx is data else {**data, "context": scoped}


class ContextBudgetError(ValueError):
    """The request could not fit locally and no request has been sent."""


def pack(instruction, data, window, image_tokens=0):
    """Drop secondary context first. Never trim code, explicit conditions or requested records."""
    reserve = max(1024, window // 4)
    limit = window - reserve - estimate(instruction) - image_tokens - 128
    content = encode(data)
    if len(content) <= 3_000_000 and estimate(content) <= limit:
        return content
    if not isinstance(data, dict):
        raise ValueError("必要输入超出模型上下文，请缩小任务范围。")
    payload = copy.deepcopy(data)
    notes = []
    payload["context_limits"] = notes

    def ready():
        value = encode(payload)
        return value if len(value) <= 3_000_000 and estimate(value) <= limit else None

    containers = [payload]
    for key in ("context", "project"):
        for obj in containers[:]:
            if isinstance(obj.get(key), dict):
                containers.append(obj[key])
    for obj in containers:
        for key in (
            "project_overview",
            "dependent_runs",
            "previous_questions",
            "possibleJoins",
        ):
            if obj.pop(key, None):
                notes.append(f"省略 {key}，必要时按引用查阅")
        if value := ready():
            return value
    # Chat follow-ups often refer to the last answer. Keep recent exchanges
    # before dropping less useful history, including messages in inspect pages.
    entries = [
        e for obj in containers for e in obj.get("evidence", []) if isinstance(e, dict)
    ]
    if isinstance(payload.get("lookups"), list):
        entries.extend(
            e
            for page in payload["lookups"]
            if isinstance(page, dict)
            for e in page.get("items", [])
            if isinstance(e, dict)
        )
    for retain in (6, 2):
        reduced = False
        for entry in entries:
            messages = entry.get("messages", [])
            if isinstance(messages, list) and len(messages) > retain:
                entry["messages"] = messages[-retain:]
                reduced = True
        if reduced:
            notes.append(f"较长对话仅保留最近 {retain} 条消息")
            if value := ready():
                return value
    for key in ("tables", "figures", "messages"):
        removed = [entry.pop(key, None) for entry in entries]
        if any(removed):
            notes.append(f"省略历史 {key}")
            if value := ready():
                return value
    # A long project narrative is a separate source. Keep explicit requirements, the
    # introduction and matched passages. Confirmed branch/project decisions are never pruned.
    from .library import terms

    query = terms(
        " ".join(
            str(payload.get(k, ""))
            for k in ("question", "request", "direction", "text")
        )
    )
    # For a wide table, retain every column name and type, and keep the full
    # statistics for explicitly requested fields. Never subset records here.
    for obj in containers:
        for dataset in obj.get("datasets", []):
            columns = dataset.get("columns")
            if not isinstance(columns, dict) or len(columns) < 20:
                continue
            reduced = 0
            for name, stats in columns.items():
                if (
                    not isinstance(stats, dict)
                    or "type" not in stats
                    or terms(name) & query
                ):
                    continue
                columns[name] = {"type": stats["type"]}
                reduced += 1
            if reduced:
                notes.append(
                    f"{dataset.get('name', '宽表')} 保留所有字段名，其中 {reduced} 列仅保留类型"
                )
                if value := ready():
                    return value
    for obj in containers:
        background = obj.get("background")
        if isinstance(background, str) and len(background) > 1200:
            chunks = [
                s.strip()
                for s in re.split(r"\n+|(?<=[。！？])", background)
                if s.strip()
            ]
            chunks = [s[i : i + 450] for s in chunks for i in range(0, len(s), 450)]
            required = {
                i
                for i, s in enumerate(chunks)
                if re.search(
                    "必须|禁止|不得|务必|只允许|不可|不含|不要|须按|仅限|排除|约束|口径",
                    s,
                )
            }
            required.add(0)
            hits = sorted(
                range(len(chunks)), key=lambda i: -len(terms(chunks[i]) & query)
            )
            size = sum(estimate(chunks[i]) for i in required)
            for i in hits:
                if i not in required and size + estimate(chunks[i]) <= max(
                    500, limit // 4
                ):
                    required.add(i)
                    size += estimate(chunks[i])
            if len(required) < len(chunks):
                obj["background"] = "\n".join(chunks[i] for i in sorted(required))
                notes.append(
                    f"背景按任务选取 {len(required)}/{len(chunks)} 段，原文保存在项目内"
                )
                if value := ready():
                    return value
    for obj in containers:
        for key in ("reference_files", "documents", "findings"):
            group = obj.get(key)
            if isinstance(group, list) and len(group) > 1:
                count = len(group)
                notes.append("")
                while len(group) > 1:
                    del group[max(1, len(group) // 2) :]
                    notes[-1] = (
                        f"{key} 按相关度保留 {len(group)}/{count} 项，未覆盖全部内容"
                    )
                    if value := ready():
                        return value
    if any(d.get("records") for obj in containers for d in obj.get("datasets", [])):
        raise ValueError(
            "数据超出本次模型上下文，完整请求未发送。请减少选中的数据或在设置中选择摘要。"
        )
    raise ContextBudgetError(
        "当前窗口无法容纳必要依据，未发送。请缩小任务范围、拆分阶段或核对模型上下文容量。"
    )


def prepare(instruction, data, cfg):
    safe, pictures = detach_pictures(data, cfg)
    window = cfg.get("context_window", 32768)
    safe = fit_records(safe, window, estimate(instruction) + 1400 * len(pictures))
    try:
        text = pack(instruction, safe, window, 1400 * len(pictures))
    except ValueError:
        if not pictures:
            raise
        text = pack(instruction, safe, window)
        pictures = []
    parsed = json.loads(text)
    scope = parsed.get("context", parsed) if isinstance(parsed, dict) else {}
    docs = scope.get("documents", []) if isinstance(scope, dict) else []
    labels = {d["name"] + " · " + d["location"] for d in docs if "part" in d}
    pictures = [(k, v) for k, v in pictures if k in labels]
    if docs:
        for doc in docs:
            if "image_status" in doc and doc["name"] + " · " + doc["location"] not in {
                k for k, _ in pictures
            }:
                doc["image_status"] = "仅文字，图片未核实"
        text = encode(parsed)
    audit = {
        "estimated": estimate(text) + estimate(instruction) + 1400 * len(pictures),
        "window": window,
        "limits": parsed.get("context_limits", []) if isinstance(parsed, dict) else [],
        "sources": [{k: v for k, v in d.items() if k != "text"} for d in docs],
    }
    if isinstance(scope, dict) and "record_scope" in scope:
        audit["record_scope"] = scope["record_scope"]
        if scope.get("record_notice"):
            audit["limits"].insert(0, scope["record_notice"])
    request_audit.set(audit)
    return text, pictures


def inherited(origin, ref=None):
    """A decision starts at the first operation it affects, never before the branch point."""
    if not origin:
        return []
    through = len(origin.get("ops", []))
    if ref and "op_id" in ref:
        through = next(
            (
                i + 1
                for i, o in enumerate(origin.get("ops", []))
                if o["id"] == ref["op_id"]
            ),
            0,
        )
    return [
        copy.deepcopy(d) for d in origin.get("decisions", []) if d["after"] < through
    ]


def knowledge(info, node=None):
    return {
        "project_facts": info.get("project_facts", []),
        "branch_decisions": (node or {}).get("decisions", []),
    }


def stage_position(roadmap):
    index = roadmap["index"]
    return dict(
        current=roadmap["stages"][index],
        position=index + 1,
        total=len(roadmap["stages"]),
    )


def stage_context(roadmap):
    return dict(
        **stage_position(roadmap),
        goal=roadmap["goal"],
        completed=roadmap["completed"],
        remaining=[s["title"] for s in roadmap["stages"][roadmap["index"] + 1 :]],
    )
