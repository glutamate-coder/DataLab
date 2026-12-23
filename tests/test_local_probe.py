"""Full sharing must not propagate from settings into the exploration workflow."""

import copy
import json
import threading

import httpx
import pandas as pd
import pytest

from lab import capacity, probe
from lab.agent import Agent, Settings
from lab.project import Project

from .path_fixtures import use_installed_runtime
from .scenarios import scripted_bridge
from .test_adaptive import plan
from .test_interactions import wait_finished


def test_window_autodetect_fallback_and_cache(tmp_path, monkeypatch):
    cfg = Settings(tmp_path)
    monkeypatch.setattr(cfg, "secret", lambda: "")
    urls = []

    def read(url, **kwargs):
        assert not kwargs["follow_redirects"]
        urls.append(url)
        if url.endswith("/models"):
            return httpx.Response(
                200,
                json={
                    "data": [
                        {"id": "other", "context_window": 300000},
                        {
                            "id": "alpha/test",
                            "context_length": "64000",
                            "max_tokens": 900,
                        },
                    ]
                },
            )
        return httpx.Response(404)

    monkeypatch.setattr(httpx, "get", read)
    args = dict(
        model="alpha/test",
        enabled=True,
        url="https://example.test/v1/chat/completions",
        scope="summary",
        documents=False,
        context_window=45000,
    )
    assert cfg.change(args)["context_window"] == 64000
    assert urls == [
        "https://example.test/v1/models/alpha%2Ftest",
        "https://example.test/v1/models",
    ]
    assert copy.deepcopy(cfg).read_window()["context_window"] == 64000 and len(urls) == 2
    assert cfg.change(dict(args, model="beta"))["window_source"] == "estimate"
    assert cfg.public()["context_window"] == 32768
    assert cfg.change(dict(args, enabled=False))["window_source"] == "disabled"
    assert len(urls) == 4
    assert "context_window" not in json.loads(cfg.path.read_text("utf8"))


def test_window_used_before_request(tmp_path, monkeypatch):
    (tmp_path / "settings.json").write_text(
        json.dumps({"enabled": True, "model": "alpha", "context_window": 123456})
    )
    cfg = Settings(tmp_path)
    monkeypatch.setattr(cfg, "secret", lambda: "")
    monkeypatch.setattr(
        httpx,
        "get",
        lambda *a, **k: httpx.Response(200, json={"id": "alpha", "max_model_len": 4096}),
    )
    monkeypatch.setattr(httpx, "post", lambda *a, **k: pytest.fail("不应发送超限请求"))
    with pytest.raises(ValueError, match="必要依据"):
        Agent(cfg).ask("test", {"question": "数据" * 6000})
    assert cfg.public()["window_source"] == "provider"
    assert (
        capacity.capacity({"id": "alpha", "max_tokens": 16384, "max_output_tokens": 4096}, "alpha")
        is None
    )


def test_probe_full_scope_real_sandbox_and_continuation(tmp_path, monkeypatch):
    use_installed_runtime(monkeypatch, tmp_path)
    df = pd.DataFrame(
        {
            "code": ["PRIVATE_ROW"] * 110000,
            "amount": range(110000),
            **{f"x{i}": 1 for i in range(4)},
        }
    )
    df.to_parquet(tmp_path / "orders.parquet")
    (tmp_path / "reference.txt").write_text("PRIVATE_BACKGROUND")
    b = scripted_bridge(tmp_path / "cfg")
    p = b._p = Project(tmp_path, b._agent)
    p.agent.cfg.v.update(scope="full", documents=True)
    seen = []

    def respond(instruction, data):
        seen.append(instruction)
        encoded = json.dumps(data)
        assert "PRIVATE_ROW" not in encoded and '"records"' not in encoded
        if "编写本地探索脚本" in instruction:
            assert "PRIVATE_BACKGROUND" not in encoded
            return {
                "measures": [{"key": "m1", "label": "大额计数", "table": 0, "fields": ["amount"]}],
                "code": "metrics['m1']=int((tables[0]['amount']>=100000).sum())",
            }
        if "设计一个" in instruction:
            assert data["context"]["findings"][0]["metrics"]["m1"] == 10000
            return plan()
        f = data["findings"][0]
        assert f["kind"] == "script" and f["metrics"]["m1"] == 10000
        return {
            "items": [
                {
                    "question": "分布特征",
                    "fields": ["amount"],
                    "evidence_ids": [f["id"]],
                }
            ]
        }

    p.agent.ask = respond
    task = b.call("explore")["data"]["task_id"]
    done = wait_finished(b, task)
    assert done["status"] == "done" and "tables[0]" in done["script"]
    draft = b.call("design", {"question": "分布特征", "exploration_id": task})
    state = b.pulse()
    job = next(x for x in state["jobs"] + state["finished"] if x["id"] == draft["data"]["id"])
    assert wait_finished(b, job["task_id"])["status"] == "pending"
    assert p.node(job["id"])["local_only"] and len(seen) == 3
    assert p.agent.cfg.v["scope"] == "full"
    direct = p.context()
    assert direct["record_scope"] == "summary" and "record_notice" not in direct
    assert "records" not in direct["datasets"][0]


def test_script_output_guard_and_safe_repair(tmp_path, monkeypatch):
    use_installed_runtime(monkeypatch, tmp_path)
    frame = pd.DataFrame({"name": ["SECRET_A", "SECRET_B", "SECRET_A"]})
    frame.to_csv(tmp_path / "table.csv", index=False)
    p = Project(tmp_path, scripted_bridge(tmp_path / "cfg")._agent)
    p.agent.cfg.v["scope"] = "sample"
    calls = []

    def respond(prompt, data):
        assert "SECRET_" not in json.dumps(data)
        calls.append(prompt)
        if len(calls) == 3:
            assert data["findings"][0]["metrics"] == {"m1": 2}
            return {"items": ["检查重复"]}
        expr = "tables[0].name.iloc[0]" if len(calls) == 1 else "tables[0].name.nunique()"
        return {
            "measures": [{"key": "m1", "table": 0, "fields": ["name"], "label": "唯一值"}],
            "code": "metrics['m1']=" + expr,
        }

    p.agent.ask = respond
    assert p.suggest() and len(calls) == 3


def test_invalid_reference_and_cancel(tmp_path):
    with pytest.raises(probe.InvalidProbe):
        probe.validate(
            {
                "measures": [{"key": "m1", "table": 0, "fields": ["missing"], "label": "未知"}],
                "code": "pass",
            },
            [{"columns": {"amount": {}}}],
        )
    event = threading.Event()
    event.set()
    with pytest.raises(probe.sandbox.Cancelled):
        probe.investigate(None, {}, [], 0, event)


def test_exploration_profile_skips_histograms_and_preserves_evidence(tmp_path, monkeypatch):
    from lab import dataio, explore, sandbox

    df = pd.DataFrame(
        {
            "order_id": range(12),
            "segment": ["PRIVATE_A"] * 6 + ["PRIVATE_B"] * 6,
            "amount": pd.array([1, 2, None, 4, 5, None, 10, 11, 12, 13, 14, 15], dtype="Int64"),
            "date": pd.date_range("2026-01-01", periods=12),
            "flag": [True, False] * 6,
        }
    )
    full = dataio.profile(df, {}, 0, 0)
    compact = explore.profile(df)
    assert compact["duplicates"] == full["duplicates"]
    for left, right in zip(compact["columns"], full["columns"], strict=True):
        assert left == {key: right[key] for key in left} and "bars" not in left
    expected = explore.inspect_table(df, full, "source.parquet", "", {})
    assert {"distribution", "group_missing", "dates"} <= {f["kind"] for f in expected}
    assert "PRIVATE" not in str(explore.for_model(expected, "summary"))
    df.to_parquet(tmp_path / "source.parquet", index=False)
    p = Project(tmp_path, scripted_bridge(tmp_path / "cfg")._agent)
    monkeypatch.setattr(dataio, "profile", lambda *_: pytest.fail("unneeded full profile"))
    facts = []
    p.context(exploration=facts)
    assert [{k: v for k, v in f.items() if k != "id"} for f in facts] == expected
    with pytest.raises(sandbox.Cancelled):
        explore.profile(df, lambda: True)


def test_standalone_probe_retries_only_safe_diagnostics(tmp_path, monkeypatch):
    from .test_input_privacy import source

    p = source(tmp_path)
    ctx = p.context(preview_sample=True)
    assert "records" in ctx["datasets"][0]
    requests = []

    def respond(prompt, payload):
        assert "编写本地探索脚本" in prompt and "files[i]" not in prompt
        assert "SYNTH_RAW" not in str(payload) and "records" not in str(payload)
        requests.append(payload)
        if len(requests) == 2:
            assert "单个样本" in payload["exploration"]["error"]
            assert "tables[0]" not in str(payload)
        expr = "tables[0].value.iloc[0]" if len(requests) == 1 else "tables[0].value.sum()"
        return {
            "measures": [{"key": "m1", "label": "合计", "table": 0, "fields": ["value"]}],
            "code": "metrics['m1']=" + expr,
        }

    def execute(runtime, frames, proposal, cancel, sources):
        assert proposal.code.endswith(".sum()")
        return {"m1": int(frames[0]["value"].sum())}

    monkeypatch.setattr(probe, "execute", execute)
    p.agent.ask = respond
    frame = p.load(p.info["selected"][0])[0]
    findings, script = probe.investigate(p, ctx, [frame], 0)
    assert len(requests) == 2 and "error" not in requests[0]["exploration"]
    assert findings[0]["metrics"] == {"m1": 67} and script.endswith(".sum()")
