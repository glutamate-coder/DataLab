"""BYOK tests. The credential store and all HTTP calls are isolated test doubles."""

import copy
import json
import threading
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
import win32cred

from lab import agent, capacity
from lab.agent import Agent, Settings


@pytest.fixture(autouse=True)
def vault(monkeypatch):
    store = {}

    def read(target, *args):
        if target not in store:
            err = OSError("absent")
            err.winerror = 1168
            raise err
        return {"CredentialBlob": store[target]}

    def write(item, *args):
        # pywin32 accepts text in CredWrite but returns UTF-16LE bytes in CredRead.
        text = item["CredentialBlob"]
        if not isinstance(text, str):
            raise TypeError("CredWrite requires a Unicode string")
        store[item["TargetName"]] = text.encode("utf-16-le")

    def denied(*args, **kwargs):
        pytest.fail("No real network calls permitted")

    monkeypatch.setattr(win32cred, "CredRead", read)
    monkeypatch.setattr(win32cred, "CredWrite", write)
    monkeypatch.setattr(win32cred, "CredDelete", lambda target, *a: store.pop(target, None))
    monkeypatch.setattr(httpx, "get", denied)
    monkeypatch.setattr(httpx, "post", denied)
    return store


def values(**params):
    return {
        "url": "https://one.test/v1",
        "model": "alpha",
        "enabled": False,
        "documents": False,
        "scope": "summary",
        **params,
    }


@pytest.mark.parametrize(
    "url",
    [
        "https://:SYNTH_KEY" + "@one.test/v1",
        "https://@one.test/v1",
        "https://one.test:bad/v1",
        "https://one.test:65536",
        "https://one.test:0",
        "https://one.test:/v1",
        "https://one.test\\other.com",
        "https://one.test/../other",
        "https://one.test//v1",
        "https://one.test/?",
        "https://one.test/#",
        "https://one.test/v1?key=SYNTH_KEY",
        "http://127.0.0.1.other.test:8000",
        "http://localhost:8000" + "@other.test",
        "https://one.test/%2f..",
        "https://one.test\r\n/v1",
        "https://example .test",
    ],
)
def test_ambiguous_endpoint_is_rejected_before_credentials(tmp_path, vault, url):
    cfg = Settings(tmp_path)
    for method in (cfg.test_provider, cfg.change):
        with pytest.raises(ValueError) as err:
            method(values(url=url, key="SYNTH_KEY"))
        assert "SYNTH_KEY" not in str(err.value)
    assert not vault and not cfg.path.exists()


@pytest.mark.parametrize(
    "invalid",
    [
        {"scope": "anything"},
        {"key": "    "},
        {"key": "one\nanother"},
        {"enabled": "false"},
        {"key": "value", "clear": True},
        {"model": "."},
    ],
)
def test_invalid_settings_do_not_activate(tmp_path, vault, invalid):
    cfg = Settings(tmp_path)
    before = cfg.public()
    with pytest.raises(ValueError):
        cfg.change(values(**invalid))
    assert cfg.public() == before and not cfg.path.exists() and not vault


@pytest.mark.parametrize(
    "url",
    ["http://127.0.0.1:8080/v1", "http://[::1]:8123", "http://localhost", "https://host.test/api"],
)
def test_probe_is_metadata_only_and_never_persists(tmp_path, vault, monkeypatch, url):
    cfg = Settings(tmp_path)
    calls = []

    def read(endpoint, **kw):
        calls.append(endpoint)
        assert kw["headers"] == {"Authorization": "Bearer NEW_KEY"}
        assert not kw["follow_redirects"] and "json" not in kw
        if endpoint.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "org/test", "context_length": 12345}]})
        return httpx.Response(404)

    monkeypatch.setattr(httpx, "get", read)
    before = cfg.public()
    result = cfg.test_provider(
        values(url=url + "/chat/completions/", model="org/test", key="NEW_KEY")
    )
    assert result["model_found"] and result["context_window"] == 12345
    assert "未验证对话" in result["message"] and "NEW_KEY" not in str(result)
    assert calls == [url + "/models/org%2Ftest", url + "/models"]
    assert cfg.public() == before and not cfg.path.exists() and not vault


def test_vault_and_env_are_separate_and_scoped(tmp_path, vault, monkeypatch):
    cfg = Settings(tmp_path)
    cfg._dev = {"OPENAI_BASE_URL": "https://one.test/v1", "OPENAI_API_KEY": "ENV_ONLY"}
    saved = cfg.change(values(key="VAULT_ONLY"))
    assert saved["hasStoredKey"] and not saved["usesEnvKey"]
    seen = []

    def read(url, **kw):
        seen.append(kw["headers"].get("Authorization"))
        return httpx.Response(200, json={"data": [{"id": "other"}]})

    monkeypatch.setattr(httpx, "get", read)
    for args, expected in [
        (values(), "Bearer VAULT_ONLY"),
        (values(clear=True), "Bearer ENV_ONLY"),
        (values(url="https://two.test/v1"), None),
        (values(key="DRAFT_KEY"), "Bearer DRAFT_KEY"),
    ]:
        answer = cfg.test_provider(args)
        assert answer["ok"] and not answer["model_found"]
        assert seen[-1] == expected and cfg.secret() == "VAULT_ONLY"
    assert "VAULT_ONLY" not in str(saved) + cfg.path.read_text("utf8")
    result = cfg.change(values(clear=True))
    assert result["hasKey"] and not result["hasStoredKey"] and result["usesEnvKey"]
    assert cfg.secret() == "ENV_ONLY" and not vault


def test_key_survives_restart_replacement_and_removal(tmp_path):
    cfg = Settings(tmp_path)
    for key in ("demo-A1", "demo-B2!"):
        saved = cfg.change(values(key=key))
        assert saved["hasStoredKey"] and not saved["credential_error"]
        assert key not in str(saved) + cfg.path.read_text("utf8")
        cfg = Settings(tmp_path)
        assert cfg.secret() == key
    cfg.change(values(clear=True))
    assert not Settings(tmp_path).public()["hasKey"]


@pytest.mark.parametrize("blob", [b"OLD", b"O\x00L\x00D\x00"])
def test_existing_key_is_read_in_both_formats(tmp_path, vault, blob):
    cfg = Settings(tmp_path)
    cfg.change(values())
    vault[cfg.target()] = blob
    assert cfg.secret() == "OLD"


@pytest.mark.parametrize("failure", ["settings", "credential", "replace"])
def test_failed_save_never_activates_or_loses_previous_key(tmp_path, monkeypatch, vault, failure):
    cfg = Settings(tmp_path)
    before = cfg.change(values(key="OLD_SECRET"))
    raw = cfg.path.read_bytes()

    def fail(*a, **kw):
        raise OSError("diagnostic NEW_SECRET")

    if failure == "settings":
        monkeypatch.setattr(agent, "save", fail)
    elif failure == "credential":
        monkeypatch.setattr(win32cred, "CredWrite", fail)
    else:
        replace = type(cfg.path).replace

        def staging(path, target):
            if target == cfg.path:
                fail()
            return replace(path, target)

        monkeypatch.setattr(type(cfg.path), "replace", staging)
    with pytest.raises(ValueError) as err:
        cfg.change(values(model="new", key="NEW_SECRET"))
    assert "NEW_SECRET" not in str(err.value)
    assert ("凭据" in str(err.value)) == (failure == "credential")
    assert ("设置文件" in str(err.value)) == (failure != "credential")
    assert cfg.public() == before and cfg.path.read_bytes() == raw and cfg.secret() == "OLD_SECRET"
    assert Settings(tmp_path).secret() == "OLD_SECRET"


def test_request_keeps_one_provider_across_concurrent_changes(tmp_path, monkeypatch):
    cfg = Settings(tmp_path)
    cfg.change(values(key="FIRST"))
    cfg.v.update(enabled=True)
    cfg.window = capacity.Window()
    entered, release = threading.Event(), threading.Event()

    def get(url, **kw):
        assert kw["headers"]["Authorization"] == "Bearer FIRST"
        assert url == "https://one.test/v1/models/alpha"
        entered.set()
        assert release.wait(5)
        return httpx.Response(200, json={"id": "alpha", "context_length": 64000})

    sent = []

    def post(url, **kw):
        sent.append((url, kw["headers"]["Authorization"], kw["json"]["model"]))
        return httpx.Response(
            200, json={"choices": [{"message": {"content": json.dumps({"ok": True})}}]}
        )

    monkeypatch.setattr(httpx, "get", get)
    monkeypatch.setattr(httpx, "post", post)
    worker = copy.deepcopy(cfg)
    with ThreadPoolExecutor(max_workers=1) as pool:
        result = pool.submit(Agent(cfg).ask, "test", {})
        assert entered.wait(5)
        cfg.change(values(key="REPLACED"))
        cfg.change(values(url="https://two.test/v1", key="SECOND", model="beta"))
        release.set()
        assert result.result(timeout=5) == {"ok": True}
    assert sent == [("https://one.test/v1/chat/completions", "Bearer FIRST", "alpha")]
    assert cfg.secret() == "SECOND" and worker.secret() == "FIRST"
    assert (
        worker.read_window()["context_window"] == 64000
        and cfg.public()["window_source"] == "disabled"
    )


@pytest.mark.parametrize("status", [301, 401, 403, 429, 500, 200])
def test_failed_metadata_does_not_echo_secrets(tmp_path, monkeypatch, status):
    cfg = Settings(tmp_path)
    monkeypatch.setattr(httpx, "get", lambda *a, **kw: httpx.Response(status, text="SYNTH_KEY"))
    with pytest.raises(ValueError) as err:
        cfg.test_provider(values(key="SYNTH_KEY"))
    assert "SYNTH_KEY" not in str(err.value)


@pytest.mark.parametrize("legacy", ["sample", "full"])
def test_legacy_grants_are_never_activated_or_persisted_when_changing_language(tmp_path, legacy):
    path = tmp_path / "settings.json"
    before = values(scope=legacy, enabled=True, documents=True, language="zh")
    path.write_text(json.dumps(before), "utf8")
    cfg = Settings(tmp_path)
    public = cfg.public()
    assert public["enabled"] and public["documents"] and public["model"] == before["model"]
    assert cfg.v["scope"] == public["scope"] == cfg._snapshot().v["scope"] == "summary"
    assert cfg.set_language("en")["scope"] == "summary"
    assert json.loads(path.read_text("utf8")) == {**before, "scope": "summary", "language": "en"}
    assert Settings(tmp_path).v["scope"] == "summary"


@pytest.mark.parametrize("legacy", ["sample", "full"])
def test_recent_project_update_cannot_restore_legacy_grant(tmp_path, legacy):
    path = tmp_path / "settings.json"
    before = values(scope=legacy, enabled=True, documents=True)
    path.write_text(json.dumps(before), "utf8")
    cfg = Settings(tmp_path)
    cfg.remember(tmp_path)
    assert json.loads(path.read_text("utf8")) == {
        **before,
        "scope": "summary",
        "recent": [str(tmp_path)],
    }
    assert cfg.public()["scope"] == "summary"


@pytest.mark.parametrize("legacy", ["summary", "sample", "full"])
def test_legacy_client_saves_only_summary_even_after_one_time_sample(tmp_path, legacy):
    cfg = Settings(tmp_path)
    request = copy.deepcopy(cfg)
    request.v["scope"] = "sample"
    assert request._snapshot().v["scope"] == "sample"
    assert cfg.v["scope"] == "summary"
    assert cfg._candidate(values(scope=legacy), testing=True).v["scope"] == "summary"
    saved = cfg.change(values(scope=legacy))
    assert saved["scope"] == cfg.v["scope"] == "summary"
    assert json.loads(cfg.path.read_text("utf8"))["scope"] == "summary"
    assert Settings(tmp_path).v["scope"] == "summary"


def test_unknown_legacy_scope_disables_settings_and_is_rejected_on_update(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps(values(scope="unknown", enabled=True)), "utf8")
    cfg = Settings(tmp_path)
    assert not cfg.v["enabled"] and cfg.v["scope"] == "summary"
    for action in (cfg.test_provider, cfg.change):
        with pytest.raises(ValueError, match="共享范围"):
            action(values(scope="unknown"))
    assert not cfg.v["enabled"] and cfg.v["scope"] == "summary"
    cfg.set_language("en")
    assert not Settings(tmp_path).v["enabled"]


def test_invalid_legacy_credentials_never_reach_public_view(tmp_path):
    (tmp_path / "settings.json").write_text(
        json.dumps(values(enabled=True, url="https://:SECRET" + "@one.test", key="SECRET")), "utf8"
    )
    public = Settings(tmp_path).public()
    assert not public["enabled"] and "SECRET" not in str(public)


@pytest.mark.parametrize("enabled", [True, False])
@pytest.mark.parametrize("problem", ["missing_access", "invalid_blob"])
def test_unreadable_credentials_do_not_block_local_access(
    tmp_path, vault, monkeypatch, enabled, problem
):
    cfg = Settings(tmp_path)
    cfg.v.update(values(enabled=enabled))
    cfg._dev = {"OPENAI_API_KEY": "ENV_MUST_SKIP", "OPENAI_BASE_URL": cfg.v["url"]}
    if problem == "invalid_blob":
        vault[cfg.target()] = b"\xff"
    else:

        def denied(*a, **kw):
            raise OSError("PRIVATE_DIAGNOSTIC")

        monkeypatch.setattr(win32cred, "CredRead", denied)
    public = cfg.public()
    assert public["credential_error"] and not public["hasKey"]
    assert not public["hasStoredKey"] and not public["usesEnvKey"]
    assert "PRIVATE" not in str(public) and "ENV_MUST" not in str(public)
    with pytest.raises(ValueError):
        Agent(cfg).ask("check", {})


def test_echoed_key_is_not_accepted(tmp_path, vault, monkeypatch):
    cfg = Settings(tmp_path)
    cfg.v.update(values(enabled=True))
    vault[cfg.target()] = b"SYNTH_ONLY_CREDENTIAL"
    reply = {"choices": [{"message": {"content": json.dumps({"text": "SYNTH_ONLY_CREDENTIAL"})}}]}
    monkeypatch.setattr(httpx, "post", lambda *a, **kw: httpx.Response(200, json=reply))
    with pytest.raises(agent.ModelReplyError) as err:
        Agent(cfg).ask("check", {})
    assert "SYNTH_ONLY_CREDENTIAL" not in str(err.value)


def test_system_preferences_are_local_editable_and_omitted_fields_survive(tmp_path):
    cfg = Settings(tmp_path)
    prefs = dict(common="多用对照图", explore="先比较同期", plan="说明单位", revise="沿用配色")
    saved = cfg.change(values(system_prompts=prefs))
    assert saved["system_prompts"] == prefs
    saved["system_prompts"]["common"] = "uncommitted"
    cfg.remember(tmp_path)
    cfg.set_language("en")
    cfg.change(values(model="other"))
    reopened = Settings(tmp_path)
    assert reopened.public()["system_prompts"] == prefs
    assert reopened.public()["language"] == "en"
    reopened.change(values(system_prompts={"plan": " "}))
    assert not any(Settings(tmp_path).v["system_prompts"].values())


@pytest.mark.parametrize("invalid", [{"common": ["a"]}, {"unknown": "test"}, "wrong", None])
def test_invalid_prompts_are_not_saved(tmp_path, invalid):
    cfg = Settings(tmp_path)
    with pytest.raises(ValueError, match="提示词"):
        cfg.change(values(system_prompts=invalid))
    assert not cfg.path.exists()


def test_prompt_cannot_persist_api_key(tmp_path):
    cfg = Settings(tmp_path)
    with pytest.raises(ValueError, match="提示词") as error:
        cfg.change(
            values(key="SECRET_CREDENTIAL", system_prompts={"explore": "Use SECRET_CREDENTIAL"})
        )
    assert "SECRET_CREDENTIAL" not in str(error.value)
    assert not cfg.path.exists()


def test_preference_scopes_across_probe_planning_and_revision(tmp_path, monkeypatch):
    from lab import probe

    from .test_adaptive import plan
    from .test_input_privacy import source
    from .test_probe_session import spec

    p = source(tmp_path, scope="summary")
    prefs = dict(
        common="USE_GRAPHS", explore="CHECK_GROUPS", plan="DESIGN_CONTROLS", revise="KEEP_COLORS"
    )
    p.agent = Agent(p.agent.cfg)
    p.agent.cfg.v.update(system_prompts=prefs, language="en", documents=False)
    monkeypatch.setattr(probe, "execute", lambda *a: {"m1": 67})
    sent = []

    def post(url, **kwargs):
        system, payload = kwargs["json"]["messages"]
        assert system["role"] == "system"
        assert all(value not in payload["content"] for value in prefs.values())
        assert "SYNTH_RAW" not in payload["content"]
        sent.append(system["content"])
        if len(sent) == 1:
            reply = spec()
        elif len(sent) == 2:
            finding = json.loads(payload["content"])["findings"][0]
            assert finding["metrics"] == {"m1": 67}
            reply = {
                "items": [
                    {"question": "Compare groups?"},
                    {"question": "Inspect quality?"},
                    {"question": "Check trend?", "evidence_ids": [finding["id"]]},
                ]
            }
        else:
            reply = plan()
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(reply)}}]})

    monkeypatch.setattr(httpx, "post", post)
    suggestions = p.suggest(previous=["compare groups？"])
    assert [s["question"] for s in suggestions] == ["Check trend?", "Inspect quality?"]
    p.draft("Measure trends")
    p.agent.plan({"design_mode": "revise"}, "Update", "Add a chart", None)
    p.agent.ask("Unrelated call", {})
    for instruction, mode in zip(sent, ("explore", "explore", "plan", "revise", None), strict=True):
        assert "Write all user-facing content in English" in instruction
        for field, preference in prefs.items():
            assert (preference in instruction) == (mode is not None and field in ("common", mode))
    assert "观察单位" in sent[0] and "量级" in sent[1]
    assert "KEEP_COLORS" not in str(p.info)
