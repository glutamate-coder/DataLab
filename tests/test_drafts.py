"""Recovery copies are confined to the original project and its current Windows user."""

import json
import shutil
import sys
import threading
from unittest.mock import Mock

import pytest

from lab import drafts
from lab.project import Project
from lab.tasks import Tasks

from .scenarios import scripted_bridge

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows DPAPI")
KEY = '["question"]'
UNSENT = "Do not send unique marker 7c4f2ba3"


@pytest.fixture
def sample(tmp_path):
    root = tmp_path / "drafts"
    root.mkdir()
    bridge = scripted_bridge(tmp_path / "config")
    project = bridge._p = Project(root, bridge._agent)
    return bridge, project


def store(project, revision="", text=UNSENT):
    return drafts.save(
        project, {"revision": revision, "entries": {KEY: text} if text else {}, "enabled": True}
    )


def test_private_atomic_recovery_outside_history(sample, tmp_path):
    bridge, p = sample
    assert not drafts.read(p)["entries"] and not drafts._file(p).exists()
    revision = store(p)
    assert UNSENT.encode() not in drafts._file(p).read_bytes()
    assert UNSENT.encode() not in p.db.read_bytes()
    assert UNSENT not in json.dumps(p.snapshot())
    assert UNSENT not in json.dumps(bridge._cfg.v)
    assert UNSENT not in json.dumps(bridge.pulse())
    reopened = Project(p.root, bridge._agent)
    assert reopened.instance != p.instance
    assert drafts.read(reopened)["entries"][KEY] == UNSENT
    assert store(reopened, revision, "") == ""
    assert not drafts._file(p).exists()


def test_copied_project_cannot_restore_private_content(sample, tmp_path):
    bridge, p = sample
    store(p)
    copy = Project(shutil.copytree(p.root, tmp_path / "copy"), bridge._agent)
    result = drafts.read(copy)
    assert result["blocked"] and not result["entries"]
    store(copy, result["revision"], "")
    assert not drafts._file(copy).exists()
    assert drafts.read(p)["entries"][KEY] == UNSENT


def test_conflict_readonly_and_atomic_failure(sample, monkeypatch):
    _, p = sample
    revision = store(p)
    with pytest.raises(ValueError, match="另一窗口"):
        store(p, "", "another")
    p.readonly = "只读模式"
    with pytest.raises(ValueError, match="只读"):
        store(p, revision, "edited")
    p.readonly = ""
    monkeypatch.setattr(drafts.os, "replace", Mock(side_effect=OSError("no disk space")))
    with pytest.raises(OSError):
        store(p, revision, "interrupted")
    assert drafts.read(p)["entries"][KEY] == UNSENT
    assert drafts.read(p)["revision"] == revision


def test_opt_out_keeps_no_content(sample):
    bridge, p = sample
    revision = store(p)
    result = bridge.call(
        "saveDrafts",
        {"revision": revision, "entries": {KEY: "new"}, "enabled": False, "instance": p.instance},
    )
    assert result["ok"] and not drafts.read(p)["enabled"]
    assert drafts.read(p)["entries"] == {}
    assert drafts._file(p).read_bytes() == drafts._DISABLED
    assert not bridge.call("readDrafts", {"instance": "unrelated"})["ok"]


def test_delayed_save_uses_original_project_even_after_switch(sample, tmp_path):
    bridge, p = sample
    assert bridge.call("readDrafts", {"instance": p.instance})["ok"]
    other = tmp_path / "other"
    other.mkdir()
    active = bridge._p = Project(other, bridge._agent)
    write = {"entries": {KEY: UNSENT}, "revision": "", "enabled": True}
    assert not bridge.call("saveDrafts", write)["ok"]
    assert not bridge.call("saveDrafts", {**write, "instance": "not-authorized"})["ok"]
    assert bridge.call("saveDrafts", {**write, "instance": p.instance})["ok"]
    assert not drafts._file(active).exists()
    assert drafts.read(p)["entries"][KEY] == UNSENT


def test_window_close_flushes_renderer_before_stopping_tasks():
    window, tasks = Mock(), Mock(spec=Tasks)
    tasks.pulse.return_value = {"jobs": ["running"]}
    sent = threading.Event()

    def notify(_script):
        sent.set()
        return True

    window.evaluate_js.side_effect = notify
    guard = drafts.CloseGuard(window, tasks)
    assert not guard.request() and sent.wait(2)
    token = guard.token
    assert not guard.finish("another")
    window.create_confirmation_dialog.return_value = False
    assert not guard.finish(token)
    tasks.cancel.assert_not_called()
    window.destroy.assert_not_called()
    sent.clear()
    assert not guard.request() and sent.wait(2)
    window.create_confirmation_dialog.return_value = True
    assert guard.finish(guard.token)
    tasks.cancel.assert_called_once_with(None)
    window.destroy.assert_called_once()
    assert guard.request()
