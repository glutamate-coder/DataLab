import pytest

from lab import proposals
from lab.history import display_steps, tree_view

from .path_fixtures import project, use_installed_runtime
from .test_workflow import calculate, select


def test_inside_group(tmp_path, monkeypatch):
    use_installed_runtime(monkeypatch, tmp_path)
    p = project(tmp_path, True)
    select(p, 1)
    n = p.draft("量表")
    values = calculate(p, n)
    code = (p.folder(n) / "body.py").read_bytes()
    a, b = [o["id"] for o in n["ops"][:2]]
    assert len(display_steps(p.info, n)) == 2
    proposals.regroup(p, n, [a, b], "split")
    assert len(display_steps(p.info, n)) == 3
    proposals.regroup(p, n, [a, b], "merge")
    ref = dict(run_id=n["id"], op_id=a)
    draft = p.draft("量表", "仅计算信度", n["id"], True, ref=ref)
    assert len(display_steps(p.info, n)) == 2
    p.discard(draft["id"])
    draft = p.draft("量表", "仅计算信度", n["id"], True, ref=ref)
    assert calculate(p, draft)["Cronbach α"] == pytest.approx(values["Cronbach α"])
    assert len(display_steps(p.info, n)) == 3
    assert len(tree_view(p.info)[0]["roots"][0]["children"][0]["children"]) == 2
    assert (p.folder(n) / "body.py").read_bytes() == code
    with pytest.raises(ValueError):
        proposals.regroup(p, n, [a, b], "merge")


def test_diagnosis_routes(tmp_path, monkeypatch):
    use_installed_runtime(monkeypatch, tmp_path)
    p = project(tmp_path, True)
    n = p.draft("提示")
    calculate(p, n)
    for text, count, shared in [
        ("检查所有试次超过1500毫秒的次数", 70, 0),
        ("只看正确试次超过1500毫秒的次数", 63, 1),
    ]:
        d = p.draft("提示", text, n["id"])
        assert d["diff"]["shared"] == shared
        assert calculate(p, d)["慢反应次数"] == count


def test_draft_revise(tmp_path):
    import time

    from lab.tasks import Tasks

    p = project(tmp_path, True)
    n = p.draft("提示")
    tasks = Tasks()
    tasks.design(p, dict(question=n["question"], parent=n["id"], request="改用中位数"))
    until = time.time() + 4
    while tasks.pulse()["jobs"] and time.time() < until:
        time.sleep(0.05)
    assert len(p.info["nodes"]) == 1 and p.node(n["id"])["ops"][1]["title"] == "按被试和条件取中位数"
