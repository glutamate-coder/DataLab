"""Local validation at the model boundary. Never send a broken reply for reformatting."""

from __future__ import annotations

import ast
import json
import math
import re

from pydantic import BaseModel, ValidationError


class ModelReplyError(RuntimeError):
    """Safe to show to the user. Never include model text or row values here."""


class IncompleteReplyError(ModelReplyError):
    """The provider cannot supply a complete response. Avoid replaying this request."""


class OutputLimitError(IncompleteReplyError):
    """A reported output limit allows a smaller, distinct request, never a blind replay."""


# Resource guards, not per-paragraph style limits. Leave room for large code and study plans.
MAX_CONTENT_BYTES = 3_000_000
MAX_BODY_BYTES = 4 * MAX_CONTENT_BYTES
JSON_ERROR = "模型回复不是一个完整的 JSON 对象。请重试或更换支持 JSON 的模型。"


def _unique(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ModelReplyError("模型回复包含重复字段，无法确定取值。请重试。")
        obj[key] = value
    return obj


def _number(raw):
    number = float(raw)
    if not math.isfinite(number):
        raise ModelReplyError("模型返回了无效数值。请重试。")
    return number


def _json(text):
    return json.loads(
        text, object_pairs_hook=_unique, parse_float=_number, parse_constant=_number
    )


def _repair_json(text):
    # Preserve line breaks in model-written strings. Never guess a missing delimiter.
    chunks = []
    quoted = escaped = False
    start = 0
    for i, c in enumerate(text):
        if quoted and escaped:
            escaped = False
        elif quoted and c == "\\":
            escaped = True
        elif c == '"':
            quoted = not quoted
        elif quoted and c in "\r\n\t":
            chunks.extend((text[start:i], {"\n": "\\n", "\r": "\\r", "\t": "\\t"}[c]))
            start = i + 1
        elif not quoted and c == ",":
            j = i + 1
            while j < len(text) and text[j] in " \t\r\n":
                j += 1
            if j < len(text) and text[j] in "]}":
                chunks.append(text[start:i])
                start = i + 1
    return "".join([*chunks, text[start:]])


def _check_structure(obj, depth=0):
    if depth > 96:
        raise IncompleteReplyError("模型回复嵌套过深，未采纳。请分阶段提问。")
    if isinstance(obj, (list, dict)):
        for item in obj.values() if isinstance(obj, dict) else obj:
            _check_structure(item, depth + 1)


_THINK = re.compile(r"<(think|thinking|reasoning)(?:\s[^<>]{0,200})?>", re.IGNORECASE)
_END_THINK = re.compile(r"</(think|thinking|reasoning)\s*>", re.IGNORECASE)
_NO_ANSWER = "模型只返回了推理过程，未提供完整答复。请检查输出上限或更换模型。"


def _final_answer(text):
    """Discard leading reasoning only. Never promote a JSON example from a draft."""
    text = text.strip().lstrip("\ufeff").strip()
    for _ in range(8):
        if text.startswith("\x60" * 3) and text.endswith("\x60" * 3):
            text = text[3:-3].strip()
            if text[:4].lower() == "json":
                text = text[4:].lstrip()
            continue
        opening = _THINK.match(text)
        if opening:
            end = _END_THINK.search(text, opening.end())
            if not end or end[1].lower() != opening[1].lower():
                raise IncompleteReplyError(_NO_ANSWER)
            text = text[end.end() :].strip()
            continue
        # Some chat templates emit the opening tag outside message.content.
        # A delimiter followed by a real newline cannot be inside a valid JSON string.
        end = re.search(r"(?i)</(?:think|thinking|reasoning)>[ \t]*(?:\r?\n|$)", text)
        if end:
            text = text[end.end() :].strip()
            continue
        if not text:
            raise IncompleteReplyError(_NO_ANSWER)
        return text
    raise IncompleteReplyError(_NO_ANSWER)


def parse_object(text):
    """One local pass for wrappers, whitespace and stray final commas. Do not infer lost data."""
    if not isinstance(text, str) or not text.strip():
        raise IncompleteReplyError("模型回复为空。请检查模型是否支持文本输出后重试。")
    try:
        if len(text.encode("utf8")) > MAX_CONTENT_BYTES:
            raise IncompleteReplyError(
                "模型回复过大，未采纳。请分阶段处理或减少一次要求的内容。"
            )
        text = _final_answer(text)
        try:
            obj = _json(text)
        except json.JSONDecodeError:
            # Accept one unambiguous object with surrounding prose. Never extract from
            # an unfinished outer container, a list of replies or concatenated objects.
            start = text.find("{")
            end = text.rfind("}")
            if (
                start < 0
                or end <= start
                or _THINK.search(text[:start])
                or _END_THINK.search(text[end + 1 :])
                or any(c in text[:start] + text[end + 1 :] for c in '[]{}"')
            ):
                raise
            obj = _json(_repair_json(text[start : end + 1]))
        if isinstance(obj, str):
            obj = _json(obj)
        _check_structure(obj)
        # Reject lone surrogates before they reach the desktop bridge or SQLite.
        json.dumps(obj, ensure_ascii=False, allow_nan=False).encode("utf8")
    except (ValueError, RecursionError, OverflowError):
        raise ModelReplyError(JSON_ERROR) from None
    return object_reply(obj)


def object_reply(obj):
    if not isinstance(obj, dict) or not obj:
        raise ModelReplyError(JSON_ERROR)
    return obj


def completion(response):
    if len(response.content) > MAX_BODY_BYTES:
        raise IncompleteReplyError(
            "模型接口响应过大，未采纳。请缩小本次任务或分阶段处理。"
        )
    try:
        payload = _json(response.content)
    except (ValueError, RecursionError, OverflowError):
        raise IncompleteReplyError(
            "接口没有返回有效的 JSON。请检查接口地址和模型配置。"
        ) from None
    if not isinstance(payload, dict) or payload.get("error"):
        raise IncompleteReplyError("模型服务未完成本次请求。请检查接口和模型配置。")
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise IncompleteReplyError(
            "模型接口没有返回可用答复。请检查 Chat Completions 接口配置。"
        )
    choice = choices[0]
    finish = choice.get("finish_reason")
    if finish in ("length", "max_tokens", "max_output_tokens"):
        raise OutputLimitError(
            "模型输出被截断，未采纳不完整内容。请改为分阶段规划或缩小当前任务。"
        )
    message = choice.get("message")
    if finish == "content_filter" or (
        isinstance(message, dict) and message.get("refusal")
    ):
        raise IncompleteReplyError("模型未能回答这次请求。请调整问题或检查服务限制。")
    if not isinstance(message, dict) or finish not in (None, "stop", "end_turn"):
        raise IncompleteReplyError(
            "模型没有完成文本回复。请检查模型是否支持 Chat Completions 文本输出。"
        )
    content = message.get("content")
    if isinstance(content, list):
        content = [
            p
            for p in content
            if not (
                isinstance(p, dict)
                and p.get("type") in ("thinking", "reasoning", "reasoning_text")
            )
        ]
        if not all(
            isinstance(p, dict)
            and p.get("type") in ("text", "output_text")
            and isinstance(p.get("text"), str)
            for p in content
        ):
            raise IncompleteReplyError(
                "模型返回了非文本内容。请改用支持文本输出的模型。"
            )
        content = "".join(p["text"] for p in content)
    if not content and (message.get("reasoning_content") or message.get("reasoning")):
        raise IncompleteReplyError(_NO_ANSWER)
    return parse_object(content)


def required(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ModelReplyError(f"模型没有返回有效的{label}。请重试。")
    return value.strip()


def repair_feedback(trace, node, previous=None):
    """Reconstruct a diagnostic from known categories, never copy a traceback or cell."""
    if not trace:
        return ""
    ops = node.get("ops", [])
    match = re.match(r"第 (\d{1,5}) 步", trace)
    stack = re.findall(r"\bin _operation_(\d{1,5})\b", trace)
    index = int(match[1]) - 1 if match else int(stack[-1]) if stack else -1
    parts = []
    if 0 <= index < len(ops):
        parts.append(f"第 {index + 1} 步「{ops[index]['title']}」")

    kinds = re.findall(
        r"\b(?:AssertionError|AttributeError|ImportError|ModuleNotFoundError|NameError|"
        r"UnboundLocalError|IndexError|KeyError|TypeError|ValueError|ZeroDivisionError|"
        r"OverflowError|MemoryError|RuntimeError|SyntaxError|IndentationError|TabError|"
        r"FileNotFoundError|PermissionError|LinAlgError|ParserError|UnicodeDecodeError)\b",
        trace,
    )
    if kinds:
        parts.append(kinds[-1])
    if "SyntaxError" in kinds:
        # Read coordinates from the exact earlier block, never from traceback lines.
        diagnostic = trace
        for block in previous if isinstance(previous, list) else ():
            try:
                ast.parse(block["source"])
            except SyntaxError as err:
                diagnostic = err.msg
                if err.lineno and err.offset:
                    parts.append(
                        f"原块内第 {err.lineno} 行，第 {err.offset} 个字符（均从 1 起）"
                    )
                break
            except (KeyError, TypeError, RecursionError, ValueError):
                continue
        extra = re.search(r"unmatched '([)\]}])'", diagnostic)
        missing = re.search(r"'([(\[{])' was never closed", diagnostic)
        mismatch = re.search(
            r"closing parenthesis '([)\]}])' does not match opening parenthesis '([(\[{])'",
            diagnostic,
        )
        if extra:
            parts.append(f"多余的右括号 {extra[1]}，只删除此处的一个字符")
        elif missing:
            parts.append(f"左括号 {missing[1]} 未闭合，只补对应的右括号")
        elif mismatch:
            closer = {"(": ")", "[": "]", "{": "}"}[mismatch[2]]
            parts.append(
                f"右括号 {mismatch[1]} 与 {mismatch[2]} 不配对，只将此处右括号替换为 {closer}"
            )
        elif "unterminated string literal" in trace:
            parts.append("字符串引号未闭合")
    if "NameError" in kinds and isinstance(previous, list):
        # An unbound variable can be reported only if it is a name in the submitted code.
        unbound = re.search(r"NameError: name '(\w{1,128})' is not defined", trace)
        if unbound:
            for block in previous:
                try:
                    tree = ast.parse(block["source"])
                except (SyntaxError, ValueError, RecursionError, TypeError):
                    continue
                if any(
                    isinstance(n, ast.Name) and n.id == unbound[1]
                    for n in ast.walk(tree)
                ):
                    parts.append(f"未定义变量 {unbound[1]}")
                    break
    for key, hint in (
        ("图表缺少 traces", "图表的 traces 必须是字典列表"),
        (
            "图表暂无",
            "traces 需要真实可显示数据。没有可画的结果时在 checks 中说明原因。",
        ),
        ("文字类型 type", "图表的每个系列都要给出文字类型 type"),
        ("图表 layout", "图表 layout 必须为字典"),
        ("文字标题", "table 和 chart 的标题必须是非空文字"),
        ("metrics 仅接受", "metrics 中只放单个值，批量结果请用 table"),
        ("指标超过", "请减少汇总指标数量，批量结果请用 table"),
        ("checks 应为", "checks 每项都应为文字"),
        ("answer 应为", "answer 应为文字"),
        ("没有生成可核对", "请登记 metrics、table 或 chart"),
        ("op_id", "请核对 ordered_ops 中的 op_id 和顺序"),
        ("blocks", "请按 ordered_ops 输出完整的 blocks 数组"),
        ("JSON", "请仅返回完整的 JSON 对象"),
        ("脚本与失败版本相同", "不要重复提交原脚本"),
        ("could not convert", "请检查类型转换及缺失值处理"),
        ("invalid literal", "请检查类型转换及缺失值处理"),
        (
            "arrays can be converted",
            "请先按确认的口径汇总数组，仅对单元素结果使用 .item()",
        ),
    ):
        if key in trace:
            parts.append(hint)
            break
    if previous is None:
        parts.append("请核实数据类型、操作顺序和计算规则。")
    else:
        parts.append("请检查上次脚本和输出格式。详细诊断仅在本机查看。")
    return " · ".join(parts)


def python_source(value):
    source = required(value, "脚本")
    match = re.fullmatch(
        r"\x60{3}(?:py|python)?[ \t]*\r?\n(.*?)\r?\n\x60{3}",
        source,
        re.DOTALL | re.IGNORECASE,
    )
    return required(match[1] if match else source, "脚本")


_LABELS = {
    "name": "名称",
    "summary": "概述",
    "cleaning": "清洗规则",
    "focus": "分析目标",
    "steps": "步骤",
    "title": "标题",
    "detail": "计算规则",
    "why": "依据",
    "risk": "风险",
    "formula": "公式",
    "symbols": "符号",
    "operations": "子操作",
    "preview": "预览",
    "packages": "依赖",
    "purpose": "用途",
    "stages": "阶段",
    "depends_on": "前序阶段",
    "question": "问题",
    "impact": "影响",
    "options": "选项",
    "scope": "适用范围",
    "goal": "目标",
    "question_title": "问题名称",
    "cleaning_title": "清洗标题",
    "through": "复用位置",
}


def validated(model: type[BaseModel], raw, label):
    """Translate schema errors without leaking untrusted keys or rejected data."""
    try:
        return model.model_validate(raw)
    except ValidationError as exc:
        first = exc.errors(
            include_url=False, include_context=False, include_input=False
        )[0]
        location = ""
        for key in first["loc"]:
            if isinstance(key, int):
                location += f" {key + 1} "
            elif key in _LABELS:
                location += _LABELS[key]
        reason = "缺失" if first["type"] == "missing" else "格式无效"
        if label == "阶段大纲" and first["type"] == "value_error":
            reason = "无效，阶段名称须唯一，且只能依赖已列出的前序阶段"
        raise ModelReplyError(
            f"模型返回的{label}{location}{reason}。请重试。"
        ) from None


def _optional(obj, *keys):
    """Accept explicit nulls only where omission has an established meaning."""
    return {k: v for k, v in obj.items() if v is not None or k not in keys}


def plan_fields(raw):
    # Applied only to model replies, not manual edits. Never invent a step or its rules.
    value = _optional(raw, "through", "packages", "full_name")
    if isinstance(value.get("steps"), list):
        steps = []
        for step in value["steps"]:
            if isinstance(step, dict):
                step = _optional(step, "operations")
                # An optional UI preview cannot change how a step is executed.
                if "preview" in step and not isinstance(step["preview"], dict):
                    step["preview"] = {"op": "custom"}
            steps.append(step)
        value["steps"] = steps
    return value


def design(reply):
    reply = object_reply(reply)
    keys = [
        k
        for k in ("plan", "plans", "clarification", "outline")
        if reply.get(k) is not None
    ]
    if (
        not keys
        and {"name", "summary", "focus", "cleaning", "steps"} <= reply.keys()
        and not (
            {"probe", "lookup", "intent", "stages", "question", "blocks", "source"}
            & reply.keys()
        )
    ):
        return "plan", reply
    if len(keys) != 1:
        raise ModelReplyError("请让模型只返回一份分析方案、一份大纲或一个待确认问题。")
    key = keys[0]
    raw = reply[key]
    if key == "plans":
        # Some older adapters append empty option placeholders. Never silently
        # choose one of two meaningful proposals.
        if isinstance(raw, list):
            raw = [item for item in raw if item not in (None, {})]
        if not isinstance(raw, list) or len(raw) != 1:
            raise ModelReplyError("模型未返回唯一的分析方案。请重试。")
        key, raw = "plan", raw[0]
    if not isinstance(raw, dict):
        raise ModelReplyError("模型的方案结构无效，未创建分析。请重试。")
    if key == "clarification":
        raw = _optional(raw, "impact", "options")
    return key, raw


def preview(value):
    """Invalid optional previews must not stop review, or simulate a different calculation."""
    custom = {"op": "custom"}
    op = value.get("op")
    if op in ("identity", "custom"):
        return {"op": op}
    if op == "dropna":
        fields = value.get("fields", [])
        if isinstance(fields, list) and all(isinstance(k, str) and k for k in fields):
            return value
        return custom
    if not isinstance(value.get("field"), str) or not value["field"]:
        return custom
    if op == "eq" and "value" in value and not isinstance(value["value"], (dict, list)):
        return value
    if op == "range" and all(
        type(value.get(k)) in (int, float) for k in ("min", "max")
    ):
        return value if value["min"] <= value["max"] else custom
    if op in ("mean", "median", "sum", "count"):
        group = value.get("group")
        if (
            isinstance(group, list)
            and group
            and all(isinstance(g, str) and g for g in group)
        ):
            return value
    if op == "pivot":
        levels = value.get("levels")
        if (
            isinstance(levels, list)
            and len(levels) == 2
            and levels[0] != levels[1]
            and all(isinstance(k, (int, str, float)) for k in levels)
            and value.get("aggregation") in ("mean", "median")
            and all(
                isinstance(value.get(k), str) and value[k] for k in ("index", "columns")
            )
            and all(
                isinstance(value.get(k, ""), str) for k in ("difference", "row_count")
            )
        ):
            return value
    return custom


def text(reply, label):
    return required(object_reply(reply).get("text"), label)


def interpretation(reply, metrics):
    reply = object_reply(reply)
    explanation = required(reply.get("interpretation"), "结果解释")
    suggestions = reply.get("next")
    if isinstance(suggestions, str):
        suggestions = [suggestions]
    questions = []
    if isinstance(suggestions, list):
        questions = list(
            dict.fromkeys(
                s.strip() for s in suggestions if isinstance(s, str) and s.strip()
            )
        )
    result = {"interpretation": explanation, "next": questions}
    primary = reply.get("primary_metric")
    if isinstance(primary, str) and primary in metrics:
        result["primary_metric"] = primary
    return result


def ping(reply):
    if object_reply(reply).get("ok") is not True:
        raise ModelReplyError(
            "接口已响应，但没有按要求返回测试结果。请检查模型的 JSON 输出能力。"
        )
    return {"ok": True}


def chat(reply):
    reply = _optional(
        object_reply(reply), "references", "op_ids", "through", "question"
    )
    if reply.get("intent") == "inspect":
        query = reply.get("query")
        allowed = {"run_id", "qid", "number", "keyword", "op_id", "offset"}
        if (
            not isinstance(query, dict)
            or set(query) - allowed
            or any(not isinstance(v, str) for k, v in query.items() if k != "offset")
            or type(query.get("offset", 0)) is not int
            or query.get("offset", 0) < 0
        ):
            raise ModelReplyError(
                "模型的历史查询条件无效。请指定要查阅的问题或步骤后重试。"
            )
        return reply
    intent = required(reply.get("intent"), "追问类型")
    reply["intent"] = intent
    if intent == "clarify" and isinstance(reply.get("question"), str):
        question = reply["question"].strip()
        if question.endswith(("?", "？")):
            reply["answer"] = question
    if intent in ("new", "branch") and reply.get("answer") in (None, ""):
        # Some backends put the proposed change under instruction. It is display
        # text only. The eventual action still uses the user's original request.
        reply["answer"] = reply.get("instruction") or reply.get("question")
    required(reply.get("answer"), "追问答复")
    for key in ("through", "question"):
        if reply.get(key) is not None and not isinstance(reply[key], str):
            raise ModelReplyError("模型对后续步骤的指向不清。请指定要操作的步骤。")
    refs = reply.get("references", [])
    if not isinstance(refs, list) or any(
        not isinstance(ref, dict)
        or not isinstance(ref.get("run_id"), str)
        or not isinstance(ref.get("op_id", ""), str)
        for ref in refs
    ):
        raise ModelReplyError("模型的历史引用格式无效。请重新提问。")
    ids = reply.get("op_ids", [])
    if not isinstance(ids, list) or any(not isinstance(i, str) or not i for i in ids):
        raise ModelReplyError("模型的步骤列表无效。请重新选择步骤。")
    if reply["intent"] in ("merge", "split") and (
        len(ids) < 2 or len(set(ids)) != len(ids)
    ):
        raise ModelReplyError(
            "拆分或合并需要明确指定至少两个连续操作。请重新选择步骤。"
        )
    return reply


def question_items(reply):
    """Keep usable independent suggestions, not broken entries or their raw representation."""
    reply = object_reply(reply)
    items = reply.get("items") or reply.get("questions")
    if not isinstance(items, list):
        raise ModelReplyError("模型没有返回可用的问题列表。初查已保留，请重新探索。")
    for item in items:
        if isinstance(item, str):
            item = {"question": item}
        if not isinstance(item, dict) or not isinstance(item.get("question"), str):
            continue
        item = _optional(item, "fields", "expected", "reason", "evidence_ids")
        fields = item.get("fields", "")
        if not isinstance(fields, str) and not (
            isinstance(fields, list)
            and all(isinstance(f, str) and f.strip() for f in fields)
        ):
            continue
        if not isinstance(item.get("evidence_ids", []), list):
            continue
        if all(isinstance(item.get(k, ""), str) for k in ("expected", "reason")):
            yield item
