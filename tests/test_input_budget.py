"""One-use samples respect the final input budget. Native arrays never become prompt rows."""

import json

import h5py
import httpx
import numpy as np
import pandas as pd
import pytest
from scipy.io import savemat

from lab import adaptive
from lab.agent import Settings, Agent
from lab.project import Project
from .path_fixtures import use_installed_runtime
from .scenarios import scripted_bridge


def test_multiple_tables_and_final_prompt(tmp_path):
    p = Project(tmp_path, scripted_bridge(tmp_path / "cfg")._agent)
    p.agent.cfg.v.update(scope="full", context_window=4096)
    for name in ("a", "b"):
        pd.DataFrame({"x": ["a" * 270] * 70}).to_csv(tmp_path / f"{name}.csv", index=False)
    p.refresh()
    p.info["selected"] = [{"path": name + ".csv", "key": ""} for name in ("a", "b")]
    assert p.context()["record_scope"] == "summary"
    ctx = p.context(preview_sample=True)
    assert ctx["record_scope"] == "sample" and all(len(t["records"]) == 8 for t in ctx["datasets"])
    data = {"context": ctx, "question": "保留明确条件", "steps": "a" * 1800}
    sent, _ = adaptive.prepare("instruction", data, {"context_window": 4096})
    decoded = json.loads(sent)
    assert decoded["context"]["record_scope"] == "summary" and '"records"' not in sent
    assert decoded["question"] == "保留明确条件" and decoded["steps"] == data["steps"]
    assert adaptive.request_audit.get()["limits"] and "records" in ctx["datasets"][0]
    p.agent.cfg.v.update(scope="sample")
    assert "records" not in p.context()["datasets"][0]
    assert len(p.context(preview_sample=True)["datasets"][0]["records"]) == 8
    p.agent.cfg.v.update(scope="summary")
    assert all("records" not in t for t in p.context()["datasets"])


def test_image_rejection_never_expands_row_scope(monkeypatch, tmp_path):
    cfg = Settings(tmp_path)
    cfg.v.update(enabled=True, model="test", scope="full", documents=True, document_images=True)
    monkeypatch.setattr(cfg, "secret", lambda: "")
    monkeypatch.setattr(cfg, "read_window", lambda: {"context_window": 8192})
    sent = []

    def post(url, **kw):
        sent.append(kw["json"]["messages"][1]["content"])
        if len(sent) == 1:
            return httpx.Response(415)
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"ok":true}'}}]})

    monkeypatch.setattr(httpx, "post", post)
    data = dict(
        record_scope="full",
        datasets=[{"records": [{"x": "Z" * 8650}]}],
        documents=[
            dict(
                name="a", part=1, location="b", text="c", _pictures=["data:image/jpeg;base64,AAAA"]
            )
        ],
    )
    Agent(cfg).ask("说明", data)
    assert len(sent) == 2 and "records" not in str(sent)
    assert "base64" in str(sent[0]) and "base64" not in str(sent[1])


def test_rejection_removes_rows_once(monkeypatch, tmp_path):
    cfg = Settings(tmp_path)
    cfg.v.update(enabled=True, model="test", scope="full")
    monkeypatch.setattr(cfg, "secret", lambda: "")
    payloads = []

    def post(url, **kw):
        payloads.append(json.loads(kw["json"]["messages"][1]["content"]))
        if len(payloads) == 1:
            return httpx.Response(400, json={"error": {"code": "context_length_exceeded"}})
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"ok":1}'}}]})

    monkeypatch.setattr(httpx, "post", post)
    ctx = dict(record_scope="full", datasets=[{"records": [{"amount": 77}], "rows": 1}])
    assert Agent(cfg).ask("核查", {"context": ctx})["ok"] == 1
    assert "records" in payloads[0]["context"]["datasets"][0]
    assert "records" not in payloads[1]["context"]["datasets"][0] and len(payloads) == 2
    assert "服务商拒绝" in adaptive.request_audit.get()["limits"][0]
    assert adaptive.request_audit.get()["attempted_record_scope"] == "full"
    assert adaptive.request_audit.get()["record_scope"] == "summary"


@pytest.mark.parametrize("v73", [False, True])
def test_mat_uses_native_shape_and_full_values(tmp_path, monkeypatch, v73):
    use_installed_runtime(monkeypatch, tmp_path)
    source = tmp_path / "recording.mat"
    x = np.zeros((2, 3, 200))
    x[1, 2, 199] = 987654.0
    if v73:
        with h5py.File(source, "w") as f:
            f.create_dataset("signals", data=x)
            f.create_dataset("time", data=np.arange(200))
    else:
        savemat(source, {"signals": x, "time": np.arange(200), "info": {"memo": "PRIVATE"}})
    p = Project(tmp_path, scripted_bridge(tmp_path / "cfg")._agent)
    p.info["selected"] = [{"path": "recording.mat", "key": "signals"}]
    p.agent.cfg.v.update(scope="full")
    ctx = p.context()
    d = ctx["datasets"][0]
    assert d["meta"]["shape"] == [2, 3, 200] and d["key"] == "signals" and not d["columns"]
    assert "time" in [v["name"] for v in d["meta"]["variables"]]
    assert "records" not in d and "987654" not in str(ctx) and "PRIVATE" not in str(ctx)
    assert p.load(p.info["selected"][0])[0].shape == (2, 512)

    def ask(prompt, data):
        if "编写本地探索脚本" in prompt:
            assert "987654" not in str(data)
            cmd = (
                "import h5py\nwith h5py.File(files[0],'r') as f:\n    a=f[keys[0]][()]"
                if v73
                else "from scipy.io import loadmat\na=loadmat(files[0],variable_names=[keys[0]])[keys[0]]"
            )
            return dict(
                measures=[dict(key="m1", table=0, fields=["signals"], label="全数组均值")],
                code=cmd + "\nassert a.shape==(2,3,200)\nmetrics['m1']=np.mean(a)",
            )
        item = data["findings"][0]
        assert item["metrics"] == {"m1": x.mean()}
        return {
            "items": [{"question": "复核均值", "fields": ["signals"], "evidence_ids": [item["id"]]}]
        }

    p.agent.ask = ask
    assert p.suggest()[0]["fields"] == "signals"
    if not v73:
        struct = p.context([{"path": "recording.mat", "key": "info"}])
        assert "PRIVATE" not in str(struct) and "memo" in str(struct)
