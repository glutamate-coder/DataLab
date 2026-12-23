from lab.history import path_slice, tree_view

from .path_fixtures import project


def fixture(path):
    p = project(path, True)
    for i, names in enumerate([["正确", "均值", "检验"], ["正确", "中位数", "检验"], ["诊断"]]):
        n = p.draft("测试问题", parent="a" if i else "")
        n.update(
            id="abc"[i],
            folder="分析结果/demo",
            status="done",
            result=dict(answer="仅在末端显示"),
            ops=[
                dict(id="/".join(names[: j + 1]), title=x, step=dict(title=x, detail=x, why=x))
                for j, x in enumerate(names)
            ],
        )
    p.info["current"] = "a"
    p.persist()
    return p


def test_center_ends_at_selection(tmp_path):
    p = fixture(tmp_path)
    tree = tree_view(p.info)
    root = tree[0]["roots"][0]
    assert len(root["children"]) == 2
    assert len(root["children"][0]["children"]) == 2
    at = dict(run_id="a", op_id="正确")
    selected = path_slice(p.info, at)
    assert [x["title"] for x in selected["steps"]] == ["正确"]
    assert "仅在末端显示" not in str(selected)
    assert not path_slice(p.info, dict(run_id="a", op_id=""))["steps"]
    p.info["paths"].update(folded=["正确"], selection=at)
    p.persist()
    assert project(tmp_path).snapshot()["slice"]["steps"] == selected["steps"]
