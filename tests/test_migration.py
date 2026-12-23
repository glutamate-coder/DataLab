import pytest

from lab import history

from .path_fixtures import make_v1, project


def test_upgrade_twice(tmp_path):
    old = make_v1(tmp_path)
    a = project(tmp_path)
    b = project(tmp_path)
    assert a.info["version"] == 2 and b.node("0")["messages"] == old["nodes"][0]["messages"]
    assert b.node("0")["favorite"] and b.node("3")["status"] == "draft"
    assert b.folder(b.node("1")).joinpath("analysis.py").read_text() == "print(1)"
    (backup,) = list((a.base / "backups").iterdir())
    restored = history.restore_copy(backup, tmp_path / "copy")
    assert history.read_state(restored / ".workbench/history.sqlite") == old
    with pytest.raises(ValueError):
        history.restore_copy(backup, tmp_path)


def test_interrupted_upgrade(tmp_path, monkeypatch):
    info = make_v1(tmp_path)
    with monkeypatch.context() as m:
        m.setattr(history, "backup_v1", lambda *_: (_ for _ in ()).throw(OSError("full")))
        p = project(tmp_path)
        assert p.readonly and history.read_state(p.db) == info
    assert project(tmp_path).info["version"] == 2


def test_legacy_missing_run(tmp_path):
    make_v1(tmp_path)
    assert project(tmp_path).node("2")["missing_folder"]
