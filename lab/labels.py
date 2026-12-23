"""Small navigation labels are presentation data. Never use them as operation IDs."""

from __future__ import annotations

import re
import unicodedata


def clean(value):
    if not isinstance(value, str):
        return ""
    text = "".join(
        " " if ch.isspace() else ch
        for ch in value
        if ch.isspace() or unicodedata.category(ch) not in ("Cc", "Cf", "Cs")
    )
    return re.sub(r"\s+", " ", text).strip(" #*。:：")


def label_limit(name):
    """Short Latin captions fit more letters than CJK captions in the same tree."""
    return (
        22
        if re.search(r"[A-Za-z]", name) and not re.search(r"[\u2e80-\u9fff\uf900-\ufaff]", name)
        else 12
    )


def _english_brief(text, limit):
    text = re.sub(
        r"^(?:step\s+\d+\s*[:.)-]\s*|(?:could|can) you\s+|please\s+|help me\s+|"
        r"how (?:do|does|did)\s+|what (?:is|are)\s+|are there\s+|make a plan to\s+)+",
        "",
        text,
        flags=re.I,
    )
    if len(text) <= limit:
        return text
    phrase = re.split(r"[,;:!?（(|｜]", text, 1)[0].strip()
    if 3 <= len(phrase) <= limit:
        return phrase
    words = []
    # Keep words intact. Prefer a complete action/object pair to a dangling preposition.
    for word in text.split(maxsplit=limit):
        if len(" ".join([*words, word])) > limit:
            break
        words.append(word)
    while len(words) > 1 and words[-1].lower() in {
        "a",
        "an",
        "the",
        "of",
        "in",
        "to",
        "on",
        "for",
        "by",
        "at",
        "from",
        "and",
        "or",
        "with",
        "vs",
        "vs.",
        "across",
        "between",
        "after",
        "before",
        "under",
        "over",
    }:
        words.pop()
    if words:
        return " ".join(words).strip(" .,:;-")
    return next((word for word in text.split() if 3 <= len(word) <= limit), "Analysis")


def valid_label(value):
    name = clean(value)
    if not name or len(name) > label_limit(name) or not any(c.isalnum() for c in name):
        if label_limit(name) == 22:
            raise ValueError("English display names can contain up to 22 characters.")
        raise ValueError("请输入 1 至 12 个字的显示名称，至少包含一个文字或数字。")
    return name


def brief(full, preferred="", limit=None):
    """Prefer authored captions. Preserve the distinguishing end of long names."""
    name = clean(preferred)
    if (
        name
        and len(name) <= (limit or label_limit(name))
        and "…" not in name
        and any(c.isalnum() for c in name)
    ):
        return name
    text = clean(full)
    if limit is None:
        limit = label_limit(text)
        if limit == 22:
            return _english_brief(text, limit)
    text = re.sub(
        r"^(?:第\s*[一二三四五六七八九十百\d]+\s*步|步骤\s*\d+)\s*[:：、.）)]\s*", "", text
    )
    if len(text) <= limit and not text.endswith("…") and not re.search(r"[，；。]", text):
        return text
    # Older saves may have lost the end of a title. Never infer missing facts.
    phrase = re.split(r"[，,。；;：:！!？?（(|｜、]", text, 1)[0].strip()
    if 3 <= len(phrase) <= limit and not phrase.endswith(("…", "的", "与", "和", "及", "并", "或")):
        return phrase
    text = re.sub(
        r"^(?:请帮我|请你|帮我|请|先|然后|接下来|最后|针对|对所选数据|对数据集|对数据进行|使用原始数据)",
        "",
        text,
    )
    text = re.sub(r"(?:并输出|并提供|并展示|并报告|，|。|；).*", "", text).strip(" ，。:：")
    if len(text) <= limit:
        return text or clean(full)[:limit]
    # Keep both the action and the subject, e.g. comparisons with different endpoints.
    last = (limit - 1) // 2
    return text[: limit - 1 - last].rstrip() + "…" + text[-last:].lstrip()


# Keep the whole quantity, including its unit and sign. Do not take arbitrary
# differences between substrings: they can destroy negation, decimals or scope.
_QUANTITY = re.compile(
    r"(?<!\d)(?:[<>≤≥]=?\s*)?[+−-]?\d+(?:\.\d+)?\s*(?:个百分点|个月|小时|分钟|毫秒|周|天|日|年|月|秒|次|倍|组|万元|元|%|‰|ms\b|days?\b|kg\b|Hz\b|s\b)",
    re.IGNORECASE,
)


def distinct_titles(title, full_names):
    """Prefer real conditions that distinguish otherwise identical peer labels."""
    if len(full_names) < 2 or len(set(full_names)) != len(full_names):
        return None
    cleaned = [clean(n) for n in full_names]
    if all(0 < len(n) <= label_limit(n) and "…" not in n for n in cleaned) and len(
        set(cleaned)
    ) == len(cleaned):
        return cleaned

    # A different parameter at the same position with all other text identical.
    # Example: several repurchase windows that the model called 计算复购率.
    matches = [list(_QUANTITY.finditer(n)) for n in cleaned]
    for column in zip(*matches):
        values = [m.group().replace(" ", "") for m in column]
        if len(set(values)) != len(values):
            continue
        if len({(n[: m.start()], n[m.end() :]) for n, m in zip(cleaned, column)}) != 1:
            continue
        names = (
            [f"{m.group().strip()} · {title}" for m in column]
            if label_limit(title) == 22
            else [f"{value}·{title}" for value in values]
        )
        if all(len(n) <= label_limit(n) for n in names) and not _QUANTITY.search(title):
            return names
    # A short, intact phrase in the original name can be clearer than a number.
    candidates = [brief(n) for n in cleaned]
    if all(n and "…" not in n for n in candidates) and len(set(candidates)) == len(candidates):
        return candidates
    return None


def caption(info, key, full, preferred=""):
    original = info.get("showcase", {}).get("captions", {}).get(key)
    return info["paths"].get("labels", {}).get(key) or brief(full, original or preferred)
