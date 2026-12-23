"""One local inquiry sees summaries, never mutable scripts or raw preview records."""

import json
import threading

import pandas as pd
import pytest

from lab import artifacts, dataio, probe, sandbox

from .path_fixtures import use_installed_runtime
from .test_input_privacy import source, protected_run


def inputs(p):
    return [{**item, "sha": dataio.sha(p.file(item["path"]))} for item in p.info["selected"]]


def spec(expression="tables[0].value.sum()", field="value"):
    return {
        "purpose": "核对汇总",
        "measures": [{"key": "m1", "table": 0, "fields": [field], "label": "实算"}],
        "code": "metrics['m1']=" + expression,
    }


def test_temporary_probe_sandbox_roundtrip_and_one_safe_correction(tmp_path, monkeypatch):
    p = source(tmp_path)
    use_installed_runtime(monkeypatch, tmp_path)
    p.runtime.mkdir(exist_ok=True)
    (p.runtime / "uv.lock").write_bytes(b"synthetic lock")
    published = []
    session = probe.Session(
        p,
        inputs(p),
        offset=5,
        publish=lambda phase, rounds: published.append(rounds),
        datasets=p.context()["datasets"],
    )
    assert session.run(spec())[0]["id"] == "F6"
    assert session.run(spec("int(tables[0].tag.min())")) == []
    assert session.request()["available"] and session.request()["error"]
    assert session.run(spec("np.asarray(tables[0].value.mean())"))[0]["id"] == "F7"
    request = session.request()
    assert "error" not in request and request["remaining"] == 2
    assert [r["metrics"]["m1"] for r in request["findings"]] == [67, 33.5]
    encoded = json.dumps(request)
    assert all(k not in encoded for k in ["SYNTH_RAW_", "records", "code", "tables[0]", "sha"])
    assert session.rounds[0]["runtime_lock"] == dataio.sha(p.runtime / "uv.lock")
    assert len(published[0]) == 0 and len(published[-1]) == 2
    published[-1].clear()
    request["findings"][0].clear()
    assert len(session.rounds) == 2 and session.request()["findings"][0]["id"] == "F6"
    assert not p.info["nodes"]


def test_probe_reused_table_restored_only_when_requested(tmp_path, monkeypatch):
    p = source(tmp_path)
    use_installed_runtime(monkeypatch, tmp_path)
    n = protected_run(p)
    ref = dict(run_id=n["id"], op_id="step1", port="rows")
    original = artifacts.port(p, ref)
    path = tmp_path / "different.parquet"
    pd.DataFrame({"derived": [4, 7]}).to_parquet(path, index=False)
    sha = dataio.sha(path)
    original.update(sha=sha, columns=["derived"])
    calls = []

    def restore(project, selected, cancel):
        assert selected == ref
        calls.append(selected)
        path.rename(project.base / "checkpoints" / (sha + ".parquet"))

    monkeypatch.setattr(artifacts, "restore", restore)
    monkeypatch.setattr(p, "load", lambda *a: pytest.fail("must not read source table"))
    session = probe.Session(p, n["inputs"], ref=ref)
    desc = session.request()["inputs"][0]
    assert desc["reused"] and desc["fields"] == ["derived"] and not calls
    assert "SYNTH_RAW" not in json.dumps(session.request())
    check = spec("tables[0].derived.sum()", "derived")
    check["code"] = "assert keys[0]=='' and files[0] is None\n" + check["code"]
    assert session.run(check)[0]["metrics"] == {"m1": 11}
    assert calls == [ref] and session.rounds[0]["ref_sha"] == sha
    original["sha"] = "d" * 64
    with pytest.raises(ValueError, match="中间表已改变"):
        session.run(spec())


def test_four_successes_plus_one_repair_and_no_duplicates(tmp_path, monkeypatch):
    p = source(tmp_path)
    calls = []

    def fake(*args):
        calls.append(True)
        if len(calls) == 2:
            raise probe.InvalidProbe("SYNTH_RAW_A")
        return {"m1": len(calls)}

    monkeypatch.setattr(probe, "execute", fake)
    session = probe.Session(p, inputs(p))
    for i in range(5):
        session.run(spec(f"len(tables[0])+{i}"))
        assert "SYNTH_RAW_A" not in json.dumps(session.request())
    assert len(calls) == 5 and len(session.rounds) == 4
    assert not session.available and session.request()["remaining"] == 0
    with pytest.raises(ValueError, match="结束"):
        session.run(spec())
    session = probe.Session(p, inputs(p))
    assert session.run(spec())
    assert session.run(spec(" tables[0].value.sum()  # same")) == []
    assert len(calls) == 6 and not session.available
    assert len(session.rounds) == 1 and "重复" in session.request()["error"]


def test_repeated_failure_uses_fixed_diagnostics_and_keeps_successes(tmp_path, monkeypatch):
    p = source(tmp_path)
    monkeypatch.setattr(probe, "execute", lambda *a: {"m1": 23})
    session = probe.Session(p, inputs(p))
    assert session.run(spec())
    assert session.run(spec("pass bad syntax")) == []
    assert "语法" in session.request()["error"]
    assert session.run(spec("len(tables[0])", "SYNTH_RAW_A")) == []
    assert not session.available and session.request()["remaining"] == 0
    assert len(session.rounds) == 1 and "SYNTH_RAW" not in json.dumps(session.request())


@pytest.mark.parametrize(
    "case", ["changed_before", "changed_after", "cancel_before", "cancel_after"]
)
def test_input_fingerprint_and_cancellation(tmp_path, monkeypatch, case):
    p = source(tmp_path)
    cancel = threading.Event()
    session = probe.Session(p, inputs(p), cancel)

    def change():
        if case.startswith("cancel"):
            cancel.set()
        else:
            (tmp_path / "ledger.csv").write_text("value\\n0", "utf8")

    def fake(*a):
        assert case.endswith("after")
        change()
        return {"m1": 1}

    monkeypatch.setattr(probe, "execute", fake)
    if case.endswith("before"):
        change()
    with pytest.raises(sandbox.Cancelled if "cancel" in case else ValueError):
        session.run(spec())
    assert not session.rounds and not session.available


@pytest.mark.parametrize(
    "unsafe", [True, float("nan"), float("inf"), "SYNTH_RAW_A", 10**120, [1, 2]]
)
def test_reject_non_scalar_and_non_finite_values(tmp_path, monkeypatch, unsafe):
    p = source(tmp_path)
    monkeypatch.setattr(probe, "execute", lambda *a: {"m1": unsafe})
    session = probe.Session(p, inputs(p))
    assert session.run(spec()) == []
    assert not session.rounds and "SYNTH_RAW" not in json.dumps(session.request())


@pytest.mark.parametrize(
    "code",
    [
        "metrics['m1'] = float(tables[0].value.iloc[0])",
        "df=tables[0]\nx=df.at[0,'value']\nmetrics.update(m1=x)",
        "metrics={'m1':tables[0]['value'][0]}",
    ],
)
def test_direct_numeric_samples_are_not_accepted(tmp_path, monkeypatch, code):
    p = source(tmp_path)
    monkeypatch.setattr(probe, "execute", lambda *a: pytest.fail("not an aggregate"))
    session = probe.Session(p, inputs(p))
    assert session.run({**spec(), "code": code}) == []
    assert "单个样本" in session.request()["error"] and not session.rounds


def test_named_mat_scalar_and_correlation_are_not_raw_samples():
    probe._script_key("metrics['m1']=loadmat(files[0])[keys[0]].item()")
    probe._script_key("metrics['m1']=float(np.corrcoef(tables[0].values)[0,1])")


def test_real_mat_whole_file_not_preview(tmp_path, monkeypatch):
    import numpy as np
    from scipy.io import savemat

    use_installed_runtime(monkeypatch, tmp_path)
    savemat(
        tmp_path / "signal.mat",
        {"sensor": np.arange(120000, dtype=float).reshape(-1, 1)},
    )
    p = source(tmp_path)
    p.info["selected"] = [{"path": "signal.mat", "key": "sensor"}]
    session = probe.Session(p, inputs(p), datasets=p.context()["datasets"])
    entry = session.request()["inputs"][0]
    assert entry["preview_only"] and entry["key"] == "sensor" and entry["rows"] is None
    check = spec("data.mean()", "sensor")
    check["code"] = (
        "from scipy.io import loadmat\ndata=loadmat(files[0],variable_names=[keys[0]])[keys[0]]\n"
        + check["code"]
    )
    assert session.run(check)[0]["metrics"] == {"m1": 59999.5}
    assert "119999" not in json.dumps(session.request())


def test_single_measure_scalar_fields_keep_exact_field_names(tmp_path, monkeypatch):
    p = source(tmp_path)
    calls = []

    def fake(_runtime, _frames, measure, _cancel, _sources):
        calls.append(measure)
        return {"m1": 67}

    monkeypatch.setattr(probe, "execute", fake)
    session = probe.Session(p, inputs(p))
    request = spec()
    request["measures"] = dict(key="m1", fields="value", label="合计", unit=None)
    original = json.dumps(request)
    assert session.run(request)[0]["metrics"] == {"m1": 67}
    assert len(calls) == 1 and calls[0].measures[0].fields == ["value"]
    assert json.dumps(request) == original
    assert session.rounds[0]["measures"] == [
        dict(key="m1", fields=["value"], label="合计", unit="", table=0)
    ]
    request["measures"].update(table="1", fields="a,b")
    schemas = [{"columns": ["a", "b"]}, {"columns": ["a,b"]}]
    assert probe.validate(request, schemas).measures[0].fields == ["a,b"]
    for table in [None, 0, True, -1, 2, "foo"]:
        request["measures"]["table"] = table
        with pytest.raises(probe.InvalidProbe):
            probe.validate(request, schemas)
    del request["measures"]["table"]
    with pytest.raises(probe.InvalidProbe):
        probe.validate(request, schemas)


def test_invalid_request_does_not_load_table_and_worker_errors_are_actionable(
    tmp_path, monkeypatch
):
    p = source(tmp_path)
    session = probe.Session(p, inputs(p))
    with monkeypatch.context() as patch:
        patch.setattr(p, "load", lambda *_: pytest.fail("invalid measures, no table needed"))
        assert not session.run({**spec(), "measures": []})
        assert "1 到 10" in session.request()["error"]

    session = probe.Session(p, inputs(p))

    def fail(*args):
        raise probe.InvalidProbe("KeyError")

    monkeypatch.setattr(probe, "execute", fail)
    assert not session.run(spec())
    message = session.request()["error"]
    assert "KeyError" in message and "分组索引" in message
    assert "SYNTH_RAW" not in message and "tables[0]" not in message
