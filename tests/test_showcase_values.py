"""Recompute sample outcomes from shipped CSVs. No generated code or private evaluation logs."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from lab import showcase

from lab.agent import Settings
from lab.desktop import Bridge


def saved(tmp_path, name):
    reply = Bridge(Settings(tmp_path)).call("open", {"case": name})
    assert reply["ok"], reply.get("error")
    state = reply["data"]
    results = [n["result"] for n in state["nodes"] if n["status"] == "done"]
    log = state["showcase"]
    facts = {fact["id"]: fact for fact in log["findings"]}
    for item in log["items"]:
        assert item["evidence_ids"] and set(item["evidence_ids"]) <= facts.keys()
    metrics = {
        k: v for f in facts.values() if f["kind"] == "script" for k, v in f["metrics"].items()
    }
    values = [metrics[f"m{i + 1}"] for i in range(len(metrics))]
    return Path(state["root"]), results, values


def metric(result, prefix):
    (value,) = [v for k, v in result["metrics"].items() if k.startswith(prefix)]
    return value


def test_penguin_masses_and_exploration(tmp_path):
    root, (result,), findings = saved(tmp_path, "penguins")
    p = pd.read_csv(root / "penguins.csv")
    expected = p.groupby("species").body_mass_g.agg(["count", "mean"])
    table = pd.DataFrame(result["tables"][0]["sample"]).set_index("species").sort_index()
    assert table.index.equals(expected.index)
    np.testing.assert_array_equal(table.n_valid, expected["count"])
    np.testing.assert_allclose(table.mean_body_mass_g, expected["mean"].round(1))
    np.testing.assert_allclose(metric(result, "平均体重最高"), expected["mean"].max())
    np.testing.assert_allclose(
        findings,
        [
            p.bill_length_mm.corr(p.bill_depth_mm),
            np.median(
                [part.bill_length_mm.corr(part.bill_depth_mm) for _, part in p.groupby("species")]
            ),
            np.ptp(p.groupby("species").body_mass_g.median().to_numpy()),
            np.ptp(p.groupby("sex").body_mass_g.median().to_numpy()),
            p.flipper_length_mm.corr(p.body_mass_g),
        ],
    )


def test_flights_all_carriers_and_chart(tmp_path):
    root, (result,), findings = saved(tmp_path, "flights")
    f = pd.read_csv(root / "flights.csv")
    a = pd.read_csv(root / "airlines.csv")
    assert metric(result, "dep_time缺失行数") == f.dep_time.isna().sum()
    assert metric(result, "arr_delay缺失行数") == f.arr_delay.isna().sum()
    assert metric(result, "有效到达延误记录数") == f.arr_delay.count()
    np.testing.assert_allclose(metric(result, "全量有效航班平均"), f.arr_delay.mean())
    expected = (
        f.groupby("carrier").arr_delay.agg(["count", "mean"]).join(a.set_index("carrier").name)
    )
    tab = pd.DataFrame(result["tables"][-1]["sample"]).set_index("carrier").sort_index()
    assert tab.index.equals(expected.index) and tab.name.equals(expected.name)
    np.testing.assert_array_equal(tab.n, expected["count"])
    np.testing.assert_allclose(tab.mean_arr_delay, expected["mean"])
    bars = [
        (label, value)
        for s in result["charts"][0]["traces"]
        for label, value in zip(s["y"], s["x"], strict=True)
    ]
    assert len(bars) == len(expected) == 16
    for code, row in expected.iterrows():
        np.testing.assert_allclose(dict(bars)[code + " " + row["name"]], row["mean"])
    np.testing.assert_allclose(
        findings,
        [
            np.ptp(f.groupby("carrier").arr_delay.median().to_numpy()),
            (~f.carrier.isin(a.carrier)).sum(),
            (f.dep_time.notna() & f.arr_delay.isna()).sum(),
            f.dep_delay.corr(f.arr_delay),
            (f.distance * 60 / f.air_time.where(f.air_time > 0)).median(),
        ],
    )


@pytest.mark.skipif(
    not (showcase.BUNDLES / "grunfeld.zip").is_file(), reason="仅在内部企业面板示例可用时复核"
)
def test_grunfeld_slopes_and_standard_errors(tmp_path):
    root, (summary, pooled, fixed, within), findings = saved(tmp_path, "grunfeld")
    g = pd.read_csv(root / "grunfeld.csv")
    assert len(g) == 200 and g.firm.nunique() == 10 and g.year.nunique() == 20
    assert not g.duplicated(["firm", "year"]).any()
    assert summary["metrics"]["平衡面板判定"] == "是"
    y = g.inv.to_numpy()
    x = g[["value", "capital"]].to_numpy()
    for result, prefix in [(pooled, "合并 OLS"), (fixed, "企业固定效应"), (within, "组内复核")]:
        # One intercept per firm is an independent check of the saved within transformation.
        add = (
            np.ones((len(y), 1))
            if result is pooled
            else pd.get_dummies(g.firm, dtype=float).to_numpy()
        )
        design = np.column_stack((x, add))
        slopes, _, rank, _ = np.linalg.lstsq(design, y, rcond=None)
        residuals = y - design @ slopes
        variance = (residuals @ residuals) / (len(y) - rank)
        errors = np.sqrt(np.diag(np.linalg.inv(design.T @ design)) * variance)
        for j, k in enumerate(["value", "capital"]):
            np.testing.assert_allclose(metric(result, f"{prefix} {k} 斜率（"), slopes[j])
            np.testing.assert_allclose(metric(result, f"{prefix} {k} 斜率普通标准误"), errors[j])
    d = g[["inv", "capital"]] - g.groupby("firm")[["inv", "capital"]].transform("mean")
    means = g.groupby("firm").inv.mean()
    np.testing.assert_allclose(
        findings,
        [
            100
            * g[["firm", "year"]].drop_duplicates().shape[0]
            / (g.firm.nunique() * g.year.nunique()),
            means.max() / means.min(),
            g.inv.corr(g.capital),
            d.inv.corr(d.capital),
        ],
    )
