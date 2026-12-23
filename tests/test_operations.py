import pytest

from lab.operations import compile_blocks

from .path_fixtures import project, use_installed_runtime
from .test_workflow import calculate, select


def test_step_manifest_recovers_from_windows_rename_lock(tmp_path, monkeypatch):
    import json
    from lab import operations, runner
    from pathlib import Path

    target = tmp_path / "step_0.json"
    node = {"blocks": [{"source": "pass"}]}
    op = {"id": "a"}
    assert operations.record(None, node, op, 0, tmp_path, runner.getfile) is None
    target.write_text(json.dumps({"op_id": "a", "sequence": 0, "ports": []}), "utf8")
    read = Path.read_bytes
    attempts = []

    def busy(path):
        attempts.append(path)
        if len(attempts) <= 2:
            raise PermissionError(13, "temporary sharing violation", str(path))
        return read(path)

    monkeypatch.setattr(Path, "read_bytes", busy)
    event = operations.record(None, node, op, 0, tmp_path, runner.getfile)
    assert len(attempts) == 3 and node["evidence"] == {"a": event}


def test_manifest_retry_is_bounded_and_still_validates_on_every_attempt(tmp_path):
    from lab import operations

    target = tmp_path / "step_0.json"
    target.touch()
    attempts = []

    def locked(folder, name, cap):
        attempts.append((name, cap))
        raise PermissionError("locked")

    with pytest.raises(PermissionError, match="第 1 步"):
        operations.record(None, {}, {"id": "a"}, 0, tmp_path, locked)
    assert attempts == [("step_0.json", 2_000_000)] * 6
    attempts.clear()

    def unsafe(*args):
        attempts.append(args)
        raise ValueError("unsafe")

    with pytest.raises(ValueError, match="unsafe"):
        operations.record(None, {}, {"id": "a"}, 0, tmp_path, unsafe)
    assert len(attempts) == 1


def test_missing_or_unexpected_operation():
    with pytest.raises(ValueError):
        compile_blocks(["a"], [{"op_id": "b", "source": "pass"}])
    with pytest.raises(ValueError):
        compile_blocks(["a"], [{"op_id": "a", "source": "pass"}] * 2)


def test_every_output_has_owner(tmp_path, monkeypatch):
    use_installed_runtime(monkeypatch, tmp_path)
    p = project(tmp_path, True)
    n = p.draft("比较提示")
    values = calculate(p, n)
    assert values["平均差值 (ms)"] == pytest.approx(-34.85580791)
    a, b, c = n["ops"]
    evidence = n["evidence"]
    assert evidence[a["id"]]["ports"]["rows"]["rows"] == 8952
    assert evidence[b["id"]]["ports"]["rows"]["rows"] == 48
    assert evidence[c["id"]]["metrics"] == values
    assert evidence[c["id"]]["charts"] == [0]
    assert not (p.folder(n) / "checkpoint.parquet").exists()


def test_reverse_once(tmp_path, monkeypatch):
    use_installed_runtime(monkeypatch, tmp_path)
    p = project(tmp_path, True)
    select(p, 1)
    n = p.draft("量表")
    calculate(p, n)
    first = p.load(n["inputs"][0])[0].iloc[0]
    assert n["evidence"][n["ops"][0]["id"]]["ports"]["rows"]["sample"][0]["q3"] == 6 - first.q3
