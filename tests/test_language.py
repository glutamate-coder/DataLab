"""Language switching is local. Existing model settings and identifiers survive it."""

import copy
import json
import os
import threading
import tomllib
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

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
    monkeypatch.setattr(httpx, "stream", reject)
    monkeypatch.delenv("DATALAB_DISABLE_UPDATE_CHECK", raising=False)


def test_first_use_requires_explicit_current_notice_before_desktop_access(tmp_path, monkeypatch):
    from lab.desktop import DesktopBridge

    cfg = Settings(tmp_path)
    bridge = DesktopBridge(cfg)
    info = bridge.call("startup")["data"]
    assert info == {"notice": agent.NOTICE_REVISION, "language": "zh"}
    assert bridge._request_close() is True
    for action in ("open", "settings", "saveSettings", "checkUpdates", "modelWindow", "chat"):
        assert not bridge.call(action, {"notice_revision": agent.NOTICE_REVISION})["ok"]
    confirm = dict(revision=info["notice"], confirmed=True, language="en")
    assert not bridge.call("acceptNotice")["ok"]
    for invalid in (dict(confirmed=1), dict(confirmed=False), dict(revision="old")):
        assert not bridge.call("acceptNotice", {**confirm, **invalid})["ok"]
    assert not cfg.path.exists()

    def read_only(*_):
        raise PermissionError()

    with monkeypatch.context() as m:
        m.setattr(agent, "save", read_only)
        assert not bridge.call("acceptNotice", confirm)["ok"]
        assert bridge.call("startup")["data"] == info
    assert bridge.call("acceptNotice", confirm)["ok"]
    assert json.loads(cfg.path.read_text("utf8")) == {
        "notice_revision": agent.NOTICE_REVISION, "language": "en"
    }
    assert not cfg.v["onboarding_seen"]
    assert not bridge.call("exitBeforeUse")["ok"]
    monkeypatch.setattr(agent, "_credential", lambda target: None)
    cfg.change(dict(url="https://example.test/v1", notice_revision="bad"))
    cfg.set_language("zh")
    cfg.finish_onboarding()
    reopened = DesktopBridge(Settings(tmp_path))
    assert reopened.call("startup")["data"]["settings"]["language"] == "zh"
    assert DesktopBridge(Settings(tmp_path / "other")).call("startup")["data"] == info


def test_existing_settings_are_not_consent_to_a_new_notice(tmp_path):
    from lab.desktop import DesktopBridge

    existing = {"language": "en", "onboarding_seen": True, "recent": ["previous project"]}
    for previous in ({}, {"notice_revision": "old"}, {"notice_revision": True}):
        (tmp_path / "settings.json").write_text(json.dumps({**existing, **previous}), "utf8")
        bridge = DesktopBridge(Settings(tmp_path))
        info = bridge.call("startup")["data"]
        assert info == {"notice": agent.NOTICE_REVISION, "language": "en"}
        assert bridge.call("acceptNotice", {
            "revision": info["notice"], "confirmed": True, "language": "en",
        })["ok"]
        assert json.loads(bridge._cfg.path.read_text("utf8")) == {
            **existing, "notice_revision": agent.NOTICE_REVISION,
        }


def test_about_is_local_and_release_link_is_fixed(tmp_path, monkeypatch):
    from lab.desktop import Bridge

    bridge = Bridge(Settings(tmp_path))
    project = tomllib.loads((Path(__file__).resolve().parents[1] / "pyproject.toml").read_text("utf8"))
    assert bridge.call("about") == {"ok": True, "data": {"version": project["project"]["version"]}}
    monkeypatch.setenv("DATALAB_DISABLE_UPDATE_CHECK", "1")
    for args in ({}, {"manual": True}, {"online": True}):
        status = bridge.call("checkUpdates", args)["data"]
        assert status["status"] == "unavailable" and status["reason"] == "disabled"
    opened = []
    monkeypatch.setattr(os, "startfile", opened.append)
    assert not bridge.call("openReleases", {"url": "https://other.test/"})["ok"]
    assert bridge.call("openReleases") == {"ok": True, "data": True}
    assert opened == ["https://github.com/glutamate-coder/DataLab/releases"]
    assert not list(tmp_path.iterdir())


def test_update_check_uses_public_releases_without_model_or_project_data(tmp_path, monkeypatch):
    from lab.desktop import Bridge

    bridge = Bridge(Settings(tmp_path))
    bridge._cfg.v.update(model="private-model", url="https://private.test/")
    versions = [
        {"tag_name": "v88.10.1", "prerelease": True, "html_url": "https://other.test/"},
        {"tag_name": "v88.9.7"},
        {"tag_name": "v99.0.0", "draft": True},
        {"tag_name": "v99.1.2-rc1"},
        {"tag_name": "v99.2.3\n"},
        None,
    ]

    @contextmanager
    def stream(method, url, **kwargs):
        assert method == "GET" and url == "https://api.github.com/repos/glutamate-coder/DataLab/releases"
        assert kwargs["follow_redirects"] is False and kwargs["timeout"] <= 5
        assert "Authorization" not in kwargs["headers"]
        assert "private" not in str(kwargs) and "params" not in kwargs
        yield httpx.Response(200, json=versions)

    monkeypatch.setattr(httpx, "stream", stream)
    available = bridge.call("checkUpdates")["data"]
    assert available["status"] == "available" and available["latest"] == "88.10.1"
    assert "other.test" not in str(available)
    versions[:] = [{"tag_name": "v0.0.1"}]
    assert bridge.call("checkUpdates", {"online": True})["data"] == available
    current = bridge.call("checkUpdates", {"manual": True})["data"]
    assert current["status"] == "current" and current["latest"] == "0.0.1"
    versions[:] = [{"tag_name": "v" + current["version"]}]
    assert bridge.call("checkUpdates", {"manual": True})["data"]["status"] == "current"
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "bad",
    [
        httpx.Response(302, headers={"Location": "https://other.test/"}),
        httpx.Response(403, text="PRIVATE_INFO"),
        httpx.Response(200, text="PRIVATE_INFO"),
        httpx.Response(200, json={"tag_name": "v99.0.0"}),
        httpx.Response(200, json=[]),
        httpx.Response(200, json=[{"tag_name": "v1.2.3", "draft": True}]),
    ],
)
def test_unusable_release_list_does_not_claim_current(tmp_path, monkeypatch, bad):
    from lab.desktop import Bridge

    @contextmanager
    def stream(*args, **kwargs):
        yield bad

    monkeypatch.setattr(httpx, "stream", stream)
    data = Bridge(Settings(tmp_path)).call("checkUpdates")["data"]
    assert data["status"] == "unavailable" and data["reason"] == "service"
    assert data["latest"] is None and "PRIVATE_INFO" not in str(data)


def test_offline_check_does_not_lock_bridge_and_recovers_on_reconnect(tmp_path, monkeypatch):
    from lab import desktop

    bridge = desktop.Bridge(Settings(tmp_path))
    started, resume = threading.Event(), threading.Event()
    calls = []

    def fetch():
        calls.append(1)
        if len(calls) == 1:
            started.set()
            assert resume.wait(5)
            raise httpx.ConnectTimeout("PRIVATE_INFO")
        return (99, 0, 0)

    monkeypatch.setattr(desktop, "_latest_release", fetch)
    with ThreadPoolExecutor(max_workers=2) as pool:
        work = pool.submit(bridge.call, "checkUpdates")
        try:
            assert started.wait(2)
            assert pool.submit(bridge.call, "finishOnboarding").result(timeout=2)["ok"]
        finally:
            resume.set()
        data = work.result(timeout=2)["data"]
    assert data["status"] == "unavailable" and data["reason"] == "network"
    assert "PRIVATE_INFO" not in str(data)
    assert bridge.call("checkUpdates")["data"] == data and len(calls) == 1
    assert bridge.call("checkUpdates", {"online": True})["data"]["status"] == "available"
    assert len(calls) == 2


def test_automatic_update_checks_share_results_until_due(tmp_path, monkeypatch):
    from lab import desktop

    bridge = desktop.Bridge(Settings(tmp_path))
    now = 0
    monkeypatch.setattr(desktop, "time", SimpleNamespace(monotonic=lambda: now))
    versions = iter(((0, 0, 1), None, (99, 0, 0)))
    monkeypatch.setattr(desktop, "_latest_release", lambda: next(versions))

    def status():
        return bridge.call("checkUpdates")["data"]["status"]

    with ThreadPoolExecutor(max_workers=4) as pool:
        checks = [pool.submit(status) for _ in range(4)]
        assert all(check.result(timeout=2) == "current" for check in checks)
    now += 6 * 3600 - 1
    assert status() == "current"
    now += 1
    assert status() == "unavailable"
    now += 59
    assert status() == "unavailable"
    now += 1
    assert status() == "available"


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
