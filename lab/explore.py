"""Bounded, read-only checks. Only aggregate observations go into recommendation prompts."""

from __future__ import annotations

import re

import numpy as np
import pandas as pd


def recommendation_limit(direction):
    """Recognize explicit counts for suggestions, never counts of rows or groups."""
    cn = re.search(
        r"(?:推荐|给(?:我|出)?|列(?:出)?|提(?:出)?|建议|想要|只要|保留|返回)\s*"
        r"([一二两三四五六七八九十]|\d{1,2})\s*[个条项]?"
        r"[^，。；、\n！？\d]{0,15}?(?:问题|方向|建议|假设|思路)",
        direction,
    )
    en = re.search(
        r"\b(?:suggest|recommend|propose|give(?: me)?|list|return)\s+(?:only |just )?"
        r"(one|two|three|four|five|six|seven|eight|nine|ten|\d{1,2})"
        r"(?:\s+[\w-]+){0,4}?\s+(?:follow[- ]?ups?|questions?|directions?|ideas?|suggestions?)\b",
        direction,
        re.I,
    )
    if cn or en:
        count = (cn or en)[1].lower()
        if count.isdigit():
            return int(count) or None
        if cn:
            return "一二三四五六七八九十".index(count.replace("两", "二")) + 1
        return (
            "one two three four five six seven eight nine ten".split().index(count) + 1
        )


def join_checks(datasets, offset):
    """Check the grain of matching columns without materializing a join."""
    matches = {}
    for dataset in datasets:
        for field, stats in dataset["columns"].items():
            matches.setdefault(field, []).append((dataset, stats))
    shared = [(field, items) for field, items in matches.items() if len(items) > 1]
    shared.sort(key=lambda pair: -sum(d["rows"] == s["unique"] > 0 for d, s in pair[1]))
    for i, (field, items) in enumerate(shared[:4], 1):
        counts = [
            dict(
                name=d["name"],
                key=d["key"],
                rows=d["rows"],
                unique=s["unique"],
                missing=s["missing"],
            )
            for d, s in items
        ]
        detail = "，".join(
            f"{x['name']} {x['rows']:,} 行、{x['unique']:,} 个不同非空值、缺失 {x['missing']:,} 行"
            for x in counts
        )
        yield dict(
            id=f"F{offset + i}",
            kind="join",
            source="跨表检查",
            key="",
            fields=[field],
            text=f"同名字段 {field} · {detail}。合并前还需核实含义及匹配关系。",
            metrics={"counts": counts},
        )


def for_model(facts, scope):
    if scope != "summary":
        return facts
    return [
        dict(
            f, text=f["text"].split("「", 1)[0] + "某组" + f["text"].rsplit("」", 1)[1]
        )
        if f["kind"] == "group_missing"
        else f
        for f in facts
    ]


def profile(df, cancelled=lambda: False):
    """Collect just the counts needed for local facts and join checks."""
    cols = []
    for name, series in df.items():
        if cancelled():
            from .sandbox import Cancelled

            raise Cancelled("已取消探索")
        cols.append(
            dict(
                name=name,
                type=str(series.dtype),
                numeric=pd.api.types.is_numeric_dtype(series)
                and not pd.api.types.is_bool_dtype(series),
                missing=int(series.isna().sum()),
                unique=int(series.nunique()),
            )
        )
    return dict(columns=cols, duplicates=int(df.duplicated().sum()) if cols else 0)


def inspect_table(df, profile, name, key, meta, cancelled=lambda: False):
    size = len(df)
    cols = profile["columns"]
    facts = []

    def emit(kind, text, fields=(), **metrics):
        facts.append(
            dict(
                kind=kind,
                source=name,
                key=key,
                rows=size,
                fields=list(fields),
                text=text,
                metrics=metrics,
            )
        )

    dup = profile["duplicates"]
    coverage = meta.get("note") or ""
    emit(
        "scope",
        f"{size:,} 行 · {len(cols)} 列 · {dup:,} 行完全重复。{coverage}",
        duplicates=dup,
        columns=len(cols),
    )
    if not size or not cols or cancelled():
        return facts
    missing = sorted((c for c in cols if c["missing"]), key=lambda c: -c["missing"])
    for c in missing[:4]:
        count = c["missing"]
        emit(
            "missing",
            f"{c['name']} 缺失 {count:,} 行（{count / size:.2%}）",
            [c["name"]],
            missing=count,
            rate=count / size,
        )

    # Compare missingness against the complement, not the count of missing rows alone.
    categories = [c["name"] for c in cols if 2 <= c["unique"] <= min(40, size // 3)]
    categories.sort(key=lambda k: pd.api.types.is_numeric_dtype(df[k]))
    for field in categories[:5]:
        if cancelled():
            return facts
        frequency = df[field].value_counts()
        rare = frequency[(frequency > 0) & (frequency / size < 0.01)]
        if not rare.empty:
            emit(
                "rare",
                f"{field} 有 {len(rare)} 个类别分别不足总行数的 1%，共 {int(rare.sum()):,} 行",
                [field],
                rare_groups=len(rare),
                rare_rows=int(rare.sum()),
            )
    complete = {c["name"] for c in cols if not c["missing"]}
    for c in missing[:3]:
        target = c["name"]
        if c["missing"] == size:
            continue
        for field in categories[:5]:
            if cancelled():
                return facts
            if field == target or field not in complete:
                continue
            counts = (
                df[target]
                .isna()
                .groupby(df[field], observed=True, sort=False)
                .agg(["sum", "size"])
            )
            rates = counts["sum"] / counts["size"]
            if rates.max() - rates.min() < 0.01:
                continue
            index = int(rates.argmax())
            label = counts.index[index]
            part = int(counts["size"].iloc[index])
            lost = int(counts["sum"].iloc[index])
            if min(part, size - part) < 3:
                continue
            other = c["missing"] - lost
            emit(
                "group_missing",
                f"{target}缺失率 · {field}「{str(label)[:48]}」{lost / part:.2%}（{lost}/{part}），"
                f"其余组 {other / (size - part):.2%}（{other}/{size - part}）",
                [target, field],
                group_size=part,
                missing=lost,
                other_size=size - part,
                other_missing=other,
            )
            break

    # Only these few columns need quantiles. No histograms, category lists or row
    # previews are needed to decide what to investigate.
    shown = 0
    for c in cols:
        if shown == 5:
            break
        if cancelled():
            return facts
        field = c["name"]
        if (
            not c["numeric"]
            or c["unique"] <= 2
            or re.search(r"(^id$|_id$|编号$|编码$)", field, re.IGNORECASE)
        ):
            continue
        values = df[field].dropna().astype(float).to_numpy()
        values = values[np.isfinite(values)]
        if not len(values):
            continue
        median = float(np.median(values))
        if not np.isfinite(median):
            continue
        lo, hi = np.percentile(values, [25, 75])
        if not (np.isfinite(lo) and np.isfinite(hi)):
            continue
        shown += 1
        gap = 1.5 * (hi - lo)
        extreme = (
            int(((values < lo - gap) | (values > hi + gap)).sum())
            if gap and len(values) >= 8
            else 0
        )
        detail = (
            f"。四分位距规则标出 {extreme:,} 个潜在异常值，未删除" if extreme else ""
        )
        emit(
            "distribution",
            f"{field} 中位数 {median:.5g}，中间一半在 {lo:.5g} 至 {hi:.5g}{detail}",
            [field],
            median=median,
            q1=float(lo),
            q3=float(hi),
            flagged=extreme,
        )
    for c in cols:
        field = c["name"]
        if pd.api.types.is_datetime64_any_dtype(df[field]) or re.search(
            r"日期|时间|date|timestamp", field, re.IGNORECASE
        ):
            if c["numeric"] or not c["unique"]:
                continue
            dates = pd.to_datetime(df[field], errors="coerce", format="mixed", utc=True)
            if dates.notna().any():
                emit(
                    "dates",
                    f"{field} 可解析记录覆盖 {dates.min():%Y-%m-%d} 至 {dates.max():%Y-%m-%d}（UTC）",
                    [field],
                    parsed=int(dates.count()),
                )
                break
    return facts
