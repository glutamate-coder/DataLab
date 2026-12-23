import json

import pandas as pd
import pytest

from lab import history

from .path_fixtures import make_v1, project, use_installed_runtime
from .test_workflow import calculate, select


def test_windows_and_events(tmp_path, monkeypatch):
    use_installed_runtime(monkeypatch, tmp_path)
    p = project(tmp_path, True)
    select(p, 2)
    main = p.draft("价格")
    calculate(p, main)
    alt = p.draft("价格", "改为 10 日窗口", main["id"])
    assert alt["diff"]["shared"] == 2
    calculate(p, alt)
    for n, w in ((main, 20), (alt, 10)):
        df = pd.read_csv(p.folder(n) / "tables/table_1.csv")
        assert df[f"{w} 日均线"].first_valid_index() == w - 1
        assert df[f"{w} 日均线"].iloc[-1] == pytest.approx(df.close.iloc[-w:].mean())
    select(p, 3)
    funnel = p.draft("用户", "只看漏斗")
    assert calculate(p, funnel) == {"访问人数": 500, "注册人数": 275, "付费人数": 108}
    retention = p.draft("用户", "只看留存", funnel["id"])
    assert retention["diff"]["shared"] == 1
    assert calculate(p, retention)["次日留存 (%)"] == pytest.approx(34.6)


def test_new_question_reuse(tmp_path, monkeypatch):
    use_installed_runtime(monkeypatch, tmp_path)
    p = project(tmp_path, True)
    n = p.draft("提示")
    calculate(p, n)
    linked = p.draft(
        "另一个问题", "中位数", n["id"], True, True, ref=dict(run_id=n["id"], op_id=n["ops"][0]["id"])
    )
    p.edit(linked["id"], linked["plan"], "draft")
    calculate(p, linked)
    assert len(history.tree_view(p.info)[1]["roots"][0]["children"]) == 1
    assert p.node(n["id"])["ops"][0]["id"] != linked["ops"][0]["id"]


def test_ai_change_from_proven_prefix(tmp_path, monkeypatch):
    use_installed_runtime(monkeypatch, tmp_path)
    p = project(tmp_path, True)
    n = p.draft("提示")
    calculate(p, n)
    p.agent.cfg.v["enabled"] = True
    anchor = n["ops"][0]["id"]

    def respond(prompt, data):
        return {
            "plan": dict(
                through=anchor,
                name="其他方法",
                summary="尝试",
                cleaning="正确试次",
                focus="描述",
                steps=[dict(title="描述", detail="检查", why="探索")],
            )
        }

    p.agent.ask = respond
    d = p.draft("提示", "换个方法", n["id"])
    assert d["diff"]["shared"] == 1 and d["reuse_ref"]["op_id"] == anchor


def test_old_missing_mirror(tmp_path):
    make_v1(tmp_path)
    mirror = tmp_path / ".workbench/project.json"
    mirror.unlink()
    p = project(tmp_path)
    assert json.loads(mirror.read_text("utf8"))["version"] == 2
    assert p.node("0")["legacy"]
