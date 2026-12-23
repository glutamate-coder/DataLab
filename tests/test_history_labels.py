"""Display-only edits must survive reopening without affecting the experiment."""

from copy import deepcopy

import pytest

from lab import history, showcase
from lab.agent import Settings
from lab.desktop import Bridge
from lab.labels import brief, distinct_titles, valid_label

from .path_fixtures import project
from .test_recycle import client, remove


@pytest.mark.parametrize("name", ["  ", "。", "\u200d\u202e", "…", "#*@", "长标题" * 6, 42])
def test_label_validation(name):
    with pytest.raises(ValueError):
        valid_label(name)


def test_disambiguate_windows_without_cutting_signs_or_guessing():
    assert distinct_titles("回购率", ["七天回购", "全年回购"]) == ["七天回购", "全年回购"]
    for values in [("7 天", "30 天", "90 天"), ("< 1.5%", "≥ 1.5%"), ("−5元", "+7元")]:
        names = [f"筛选阈值为 {v} 的所有符合条件的订单" for v in values]
        assert distinct_titles("检查订单", names) == [
            f"{v.replace(' ', '')}·检查订单" for v in values
        ]
    assert distinct_titles("复购率", ["计算 7 天复购率"] * 2) is None
    assert (
        distinct_titles("复购率", ["比较 7 天的订单和 5 天的订单", "比较 30 天的订单和 8 天的订单"])
        is None
    )
    assert (
        distinct_titles("统计", ["核算订单 101 的全部收入和支出", "核算订单 202 的全部收入和支出"])
        is None
    )


def test_disambiguated_titles_yield_to_manual_name_and_restore(tmp_path):
    from .path_fixtures import long_history

    p = long_history(tmp_path)
    original = deepcopy(p.info["nodes"])
    key = "r22-90-window"
    assert p.snapshot()["slice"]["steps"][2]["title"] == "90天·计算复购率"
    state = history.rename(p, key, "季度回购", "")
    assert state["slice"]["steps"][2]["title"] == "季度回购"
    assert state["slice"]["steps"][2]["id"] == key
    restored = history.rename(p, key, "", "季度回购")
    assert restored["slice"]["steps"][2]["title"] == "90天·计算复购率"
    assert p.info["nodes"] == original


def test_fallback_removes_boilerplate_preserves_difference():
    assert brief("步骤 32：检查缺失，报告数量") == "检查缺失"
    assert brief("第一步：按组比较总分", "  \u200e组间\n比较  ") == "组间 比较"
    before, after = (
        brief("按诊断与处理状态汇总所有门店" + end) for end in ["销售收入", "商品退货"]
    )
    assert before != after and max(len(before), len(after)) <= 12
    assert brief("采样频率", {"bad": True}) == "采样频率"


def test_legacy_question_with_broken_filename_uses_authored_method_label(tmp_path):
    p = project(tmp_path, True)
    n = p.draft("核对 97.mat 中的振动数据并绘制波形")
    n["plan"].update(question_title="核对 97.m…00 点波形", short_title="双通道基本核对")
    question = p.snapshot()["tree"][0]
    assert question["title"] == "双通道基本核对"
    assert question["full_title"] == n["question"]
    state = history.rename(p, n["qid"], "振动波形", "")
    assert state["tree"][0]["title"] == "振动波形"


def test_rename_is_local_only(tmp_path, monkeypatch):
    b = Bridge(Settings(tmp_path))
    monkeypatch.setattr(b._agent, "ask", lambda *a, **kw: pytest.fail("版本导航不应调用模型"))
    state = b.call("open", {"case": "flights"})["data"]
    p = b._p
    original = deepcopy(p.info["nodes"])
    key = state["slice"]["steps"][2]["id"]
    qid = state["tree"][0]["id"]
    renamed = history.rename(p, key, "按航司比较", "")
    assert renamed["slice"]["steps"][2]["title"] == "按航司比较"
    with pytest.raises(ValueError, match="名称已被修改"):
        history.rename(p, key, "别的名称", "")
    with pytest.raises(ValueError, match="步骤已变更"):
        history.rename(p, "unknown", "没有这个步骤", "")
    history.rename(p, qid, "航司效率", "")
    restored = b.call("open", {"case": "flights"})["data"]
    assert restored["tree"][0]["title"] == "航司效率"
    assert restored["tree"][0]["full_title"] == original[0]["question"]
    assert restored["slice"]["steps"][2]["title"] == "按航司比较"
    reset = history.rename(b._p, key, "", "按航司比较")
    assert reset["slice"]["steps"][2]["title"] == "计算平均延误"
    assert b._p.info["nodes"] == original


def test_names_survive_trash_until_purged_and_rollback_on_failure(tmp_path, monkeypatch):
    p = project(tmp_path, True)
    qid = p.draft("先看数据")["qid"]
    call = client(p)
    history.rename(p, qid, "初查记录", "")
    with monkeypatch.context() as m:

        def fail():
            raise OSError("只读")

        m.setattr(p, "persist", fail)
        with pytest.raises(OSError):
            history.rename(p, qid, "未保存", "初查记录")
    assert p.info["paths"]["labels"][qid] == "初查记录"
    state = remove(call, "question", qid, qid)
    restored = call("restoreHistory", id=state["trash"][0]["id"])
    assert restored["tree"][0]["title"] == "初查记录"
    batch = remove(call, "question", qid, qid)["trash"][0]["id"]
    preview = call("previewPurge", id=batch)
    call("purgeHistory", id=batch, token=preview["token"])
    assert qid not in p.info["paths"]["labels"]


def test_resuming_a_failed_stage_preserves_long_method_name(tmp_path):
    p = project(tmp_path, True)
    name = "不同方案下的成本与收益变化及敏感性分析"
    plan = dict(
        name=name,
        short_title="成本敏感性",
        summary="比较方案",
        focus="成本",
        cleaning="原始数据",
        steps=[dict(title="按分组计算投入产出", detail="不去重", why="保留全部订单")],
    )
    p.agent.ask = lambda *_: {"plan": plan}
    n = p.draft("成本变化")
    assert n["plan"]["name"] == "成本敏感性"
    p.manual_plan(n["id"], n["plan"], n["revision"])
    assert n["plan"]["full_name"] == name
    p.manual_plan(n["id"], {**n["plan"], "name": "总额比较"}, n["revision"])
    assert n["plan"]["full_name"] == n["plan"]["name"] == "总额比较"
    assert not n["plan"]["short_title"]


def test_discarding_the_last_draft_does_not_rename_the_next_question(tmp_path):
    p = project(tmp_path, True)
    first = p.draft("研究生注册人数")
    qid = first["qid"]
    history.rename(p, qid, "去年的新生", "")
    p.info["paths"]["folded"].append(qid)
    p.discard(first["id"])
    second = p.draft("工具采购")
    assert qid not in p.info["paths"]["folded"]
    assert p.snapshot()["tree"][0]["id"] == second["qid"]
    assert p.snapshot()["tree"][0]["title"] != "去年的新生"


def test_home_offers_only_installed_examples(tmp_path, monkeypatch):
    monkeypatch.setattr(showcase, "BUNDLES", tmp_path)
    (tmp_path / "flights.zip").touch()
    assert Settings(tmp_path).public()["available_cases"] == ["flights"]
