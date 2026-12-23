"""Saved examples must work offline with no test project or installed per-case runtime."""

from pathlib import Path
import pytest

from lab import artifacts, showcase
from lab.agent import Settings
from lab.desktop import Bridge


@pytest.mark.parametrize(
    "case,steps,items",
    [("penguins", 1, 4), ("flights", 5, 5), ("grunfeld", 9, 4), ("bearing", 3, 4)],
)
def test_saved_example(tmp_path, case, steps, items, monkeypatch):
    if case in ("bearing", "grunfeld") and not (showcase.BUNDLES / f"{case}.zip").is_file():
        pytest.skip("此源码包未包含可选的内部示例")
    b = Bridge(Settings(tmp_path))
    monkeypatch.setattr(b._agent, "ask", lambda *a, **kw: pytest.fail("示例不能调用模型"))
    first = b.call("open", {"case": case})
    assert first["ok"], first.get("error")
    state = first["data"]
    record = state["showcase"]
    assert record["key"] == case and len(record["items"]) == items
    assert all(not r["raw_records"] for r in record["requests"])
    assert len(state["slice"]["steps"]) == steps
    assert state["slice"]["terminal"]
    assert Path(state["root"]).is_relative_to(tmp_path)
    assert not b._p.runtime.exists()
    current = b._p.node(state["current"])
    assert current["status"] == "done" and current["result"]["answer"] and current["local_only"]
    assert (b._p.folder(current) / "body.py").is_file()
    assert (b._p.folder(current) / "分析报告.md").is_file()
    assert bool(current["result"]["charts"]) == (case in ("flights", "bearing"))
    assert all(not f.get("changed") for f in state["files"])
    for n in b._p.info["nodes"]:
        if n["status"] != "done":
            continue
        for oid, op in n["evidence"].items():
            if "rows" in op.get("ports", {}):
                ref = dict(run_id=n["id"], op_id=oid, port="rows")
                assert artifacts.resolve(b._p, ref)["state"] == "ready"
    b._p.info["dictionary"]["x"] = "保留改动"
    b._p.persist()
    assert b.call("open", {"case": case})["data"]["dictionary"]["x"] == "保留改动"


@pytest.mark.skipif(
    not (showcase.BUNDLES / "bearing.zip").is_file(), reason="仅在内部轴承示例可用时复核"
)
def test_mat_signal_and_exploration_against_raw_file(tmp_path):
    import math
    import numpy as np
    from scipy.io import loadmat
    from scipy.stats import kurtosis

    b = Bridge(Settings(tmp_path))
    state = b.call("open", {"case": "bearing"})["data"]
    result = state["nodes"][-1]["result"]
    raw = loadmat(Path(state["root"]) / "bearing.mat")
    assert float(raw["X097RPM"].item()) == result["metrics"]["X097RPM转速(rpm)"] == 1796
    for index, key in enumerate(("X097_DE_time", "X097_FE_time")):
        x = raw[key].ravel()
        assert np.isfinite(x).all() and len(x) == 243938
        rms = math.sqrt(math.fsum(float(v) ** 2 for v in x) / len(x))
        row = result["tables"][-1]["sample"][index]
        assert row["字段名"] == key and row["有限点数"] == len(x)
        assert row["RMS"] == pytest.approx(rms, abs=1e-9)
        assert row["绝对峰值"] == pytest.approx(max(abs(x)), abs=1e-9)
        trace = result["charts"][0]["traces"][index]
        np.testing.assert_array_equal(trace["x"], np.arange(1, 301))
        np.testing.assert_allclose(trace["y"], x[:300])
        if index == 0:
            facts = [f for f in state["showcase"]["findings"] if f["kind"] == "script"]
            # The saved probe standardized with the sample standard deviation.
            expected = [
                len(x),
                x.mean(),
                x.std(ddof=1),
                max(abs(x)) / rms,
                kurtosis(x, fisher=False) * ((len(x) - 1) / len(x)) ** 2,
            ]
            np.testing.assert_allclose(
                [f["metrics"][f"m{i}"] for i, f in enumerate(facts, 1)], expected
            )


def test_examples_only_known_files_and_never_overwrite(tmp_path):
    with pytest.raises(ValueError):
        showcase.open_case(tmp_path, "../penguins")
    (tmp_path / showcase.CASES["penguins"]).mkdir()
    with pytest.raises(ValueError, match="未覆盖"):
        showcase.open_case(tmp_path, "penguins")
