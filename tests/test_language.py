"""Language switching is local. Existing model settings and identifiers survive it."""

import copy
import json

import httpx
import pytest
import win32cred

from lab import agent
from lab.agent import Agent, Settings, Step, short_label
from lab.labels import brief, distinct_titles, valid_label


@pytest.fixture(autouse=True)
def no_provider(monkeypatch):
    def reject(*a, **kw):
        pytest.fail("language settings should not read secrets or issue requests")

    for name in ("CredRead", "CredWrite", "CredDelete"):
        monkeypatch.setattr(win32cred, name, reject)
    monkeypatch.setattr(httpx, "post", reject)
    monkeypatch.setattr(httpx, "get", reject)


def test_onboarding_is_local_persistent_and_separate_from_projects(tmp_path, monkeypatch):
    from lab.desktop import Bridge

    cfg = Settings(tmp_path)
    assert cfg.public(check_credentials=False)["onboarding_seen"] is False
    assert not cfg.path.exists()
    bridge = Bridge(cfg)
    assert bridge.call("finishOnboarding") == {"ok": True, "data": True}
    assert json.loads(cfg.path.read_text("utf8")) == {"onboarding_seen": True}
    assert Settings(tmp_path).public(check_credentials=False)["onboarding_seen"] is True
    assert Settings(tmp_path / "other").v["onboarding_seen"] is False
    assert cfg.set_language("en")["onboarding_seen"] is True
    cfg.remember(tmp_path)
    monkeypatch.setattr(agent, "_credential", lambda target: None)
    cfg.change(dict(url="https://example.test/v1", onboarding_seen=False))
    assert Settings(tmp_path).v["onboarding_seen"] is True
    assert not cfg.v["enabled"]


def test_guide_dismissal_write_failure_can_retry(tmp_path, monkeypatch):
    def failed_write(*args):
        raise OSError("read-only")

    cfg = Settings(tmp_path)
    with monkeypatch.context() as patch:
        patch.setattr(agent, "save", failed_write)
        with pytest.raises(ValueError, match="新手指导"):
            cfg.finish_onboarding()
    assert not cfg.v["onboarding_seen"]
    assert cfg.finish_onboarding() is True


def test_language_only_switch_preserves_settings_and_is_atomic(tmp_path, monkeypatch):
    cfg = Settings(tmp_path)
    assert cfg.v["language"] == "zh"
    assert cfg.set_language("en")["language"] == "en"
    assert json.loads(cfg.path.read_text("utf8")) == {"language": "en"}
    cfg.remember(tmp_path)
    reopened = Settings(tmp_path)
    assert reopened.v["language"] == "en" and reopened.v["recent"] == [str(tmp_path)]
    monkeypatch.setattr(agent, "_credential", lambda target: b"TEST_ONLY")
    saved = reopened.change({"url": "https://model.test/v1", "model": "demo", "scope": "sample"})
    assert saved["language"] == "en" and saved["hasStoredKey"]
    monkeypatch.setattr(agent, "_credential", lambda target: pytest.fail("vault read"))
    public = reopened.set_language("zh")
    assert public == {**saved, "language": "zh"}
    before = cfg.path.read_bytes()
    with pytest.raises(ValueError):
        reopened.set_language("other")

    def fail(*args):
        raise OSError

    monkeypatch.setattr(agent, "save", fail)
    with pytest.raises(ValueError, match="未保存"):
        reopened.set_language("en")
    assert reopened.v["language"] == "zh" and cfg.path.read_bytes() == before


def test_public_language_uses_last_error_without_rereading_key(tmp_path, monkeypatch):
    cfg = Settings(tmp_path)
    calls = []

    def fail(target):
        calls.append(target)
        raise ValueError()

    monkeypatch.setattr(agent, "_credential", fail)
    public = cfg.public()
    assert public["credential_error"] and not public["hasKey"]
    assert cfg.set_language("en") == {**public, "language": "en"} and len(calls) == 1


def test_english_model_instruction_preserves_input_and_snapshot(tmp_path, monkeypatch):
    cfg = Settings(tmp_path)
    cfg.v.update(enabled=True, model="demo")
    monkeypatch.setattr(agent, "_credential", lambda target: None)
    cfg.set_language("en")
    copy_cfg = copy.deepcopy(cfg)
    cfg.set_language("zh")
    seen = []

    def post(url, **kwargs):
        seen.append(kwargs["json"]["messages"])
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"ok":true}'}}]})

    monkeypatch.setattr(httpx, "post", post)
    task = "步骤 字段名 生成中文指标名和简短中文结论，通常 4 至 10 字，最多 12 字"
    payload = {"question": "核对销售额", "op_id": "S1", "fields": ["销售额"]}
    assert Agent(copy_cfg).ask(task, payload)["ok"]
    assert Agent(cfg).ask(task, payload)["ok"]
    system = seen[0][0]["content"]
    assert all(
        k in system
        for k in (
            "English",
            "short_title",
            "22 characters",
            "axis labels",
            "JSON keys",
            "reference IDs",
        )
    )
    assert "中文" not in system and "12 字" not in system
    assert json.loads(seen[0][1]["content"]) == payload
    assert seen[1][0]["content"] == agent.SYSTEM + "\n" + task


def test_english_labels_keep_whole_words_and_chinese_limit():
    assert valid_label("Compare sales trends") == "Compare sales trends"
    assert brief("Full name", "Compare sales trends") == "Compare sales trends"
    assert brief("Please compare sales across multiple regions") == "compare sales"
    assert short_label("Check missing values in customer records") == "Check missing values"
    assert brief("Step 3: Estimate uncertainty") == "Estimate uncertainty"
    assert (
        Step(title="Estimate", short_title="Estimate uncertainty", why="A", detail="B").short_title
        == "Estimate uncertainty"
    )
    assert distinct_titles(
        "Returns",
        [
            "Calculate returns in 7 days after purchase",
            "Calculate returns in 30 days after purchase",
        ],
    ) == ["7 days · Returns", "30 days · Returns"]
    for invalid in ("a" * 23, "复购率" * 5, "检查" + "data" * 3):
        with pytest.raises(ValueError):
            valid_label(invalid)
    assert len(brief("检查" + "data" * 3)) <= 12
