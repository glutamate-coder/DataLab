from lab.comparison import compare_paths

from .test_selection import fixture


def test_three_paths(tmp_path):
    p = fixture(tmp_path)
    selections = [dict(run_id="a", op_id="正确"), dict(run_id="a"), dict(run_id="b")]
    result = compare_paths(p.info, selections + selections)
    assert len(result["columns"]) == 3
    assert result["common_ops"] == ["正确"]
    assert not result["columns"][0]["suffix"]
    assert "仅在末端显示" not in str(result["columns"][0])


def test_incompatible_estimands(tmp_path):
    p = fixture(tmp_path)
    for key in ("a", "b"):
        p.node(key)["result"]["metrics"] = {"人数": 5, "差值": 34}
    p.node("b")["plan"]["focus"] = "另一个统计目标"
    data = compare_paths(p.info, [dict(run_id="a"), dict(run_id="b")])
    assert not data["comparable_metrics"] and data["warnings"]


def test_same_path_different_runs(tmp_path):
    from copy import deepcopy

    p = fixture(tmp_path)
    a = p.node("a")
    a["favorite"] = True
    a["result"]["metrics"] = {"人数": 48}
    other = deepcopy(a)
    other.update(id="d", favorite=False)
    other["result"]["metrics"]["人数"] = 45
    p.info["nodes"].append(other)
    data = compare_paths(p.info, [dict(run_id="a"), dict(run_id="d")])
    assert len(data["columns"]) == 2 and len(data["common_ops"]) == 3
    assert data["columns"][0]["metrics"]["人数"] == 48
    assert data["columns"][1]["metrics"]["人数"] == 45
    assert data["columns"][0]["favorite"] and not data["columns"][1]["favorite"]
