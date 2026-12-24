import json
import shutil
import threading
from datetime import datetime, timedelta
from pathlib import Path

import httpx
import numpy as np
import pandas as pd
import pytest
from scipy import stats

from lab import runner
from lab.agent import Agent
from lab.project import Project
from lab.sandbox import Cancelled, isolation

from .path_fixtures import use_installed_runtime
from .scenarios import make_trials, scripted_client


@pytest.fixture(scope="module")
def study(tmp_path_factory):
    root = tmp_path_factory.mktemp("study")
    make_trials(root)
    return Project(root, scripted_client(root / "localsettings"))


def _survey():
    rng = np.random.default_rng(42)
    x = rng.normal(0, 1, 150)
    q = np.rint(3 + x[:, None] + rng.normal(0, 0.8, (150, 5))).clip(1, 5).astype(int)
    q[:, 2] = 6 - q[:, 2]
    frame = pd.DataFrame(q, columns=["q1", "q2", "q3", "q4", "q5"])
    frame["wellbeing"] = np.round(65 + 9 * x + rng.normal(0, 6, 150), 1)
    return frame


def _prices():
    changes = np.random.default_rng(42).normal(0.0004, 0.015, 240)
    return pd.DataFrame(
        {
            "date": pd.bdate_range("2025-01-02", periods=240),
            "close": (100 * np.exp(changes.cumsum())).round(2),
        }
    )


def _events():
    rows = []
    for user in range(500):
        start = datetime(2025, 6, 1) + timedelta(days=user % 8)
        rows.append((user, "访问", start))
        if user < 275:
            rows.append((user, "注册", start + timedelta(minutes=5)))
        if user < 108:
            rows.append((user, "付费", start + timedelta(hours=1)))
        if user >= 327:
            rows.append((user, "访问", start + timedelta(days=1)))
    return pd.DataFrame(rows, columns=["user_id", "event", "time"])


def select(p, i):
    # Materialize only the input needed by this test, independent of catalog order.
    if i == 0:
        path = p.files[0]["path"]
    else:
        name, build = {1: ("survey", _survey), 2: ("prices", _prices), 3: ("events", _events)}[i]
        path = f"data/{name}.csv"
        file = p.root / path
        if not file.exists():
            file.parent.mkdir(exist_ok=True)
            build().to_csv(file, index=False)
            p.refresh()
    p.info["selected"] = [dict(path=path, key="")]


def calculate(p, n):
    result = p.run(n["id"], threading.Event(), lambda msg: None, [])
    assert result["status"] == "done", result.get("error")
    return result["result"]["metrics"]


@pytest.mark.parametrize("index", range(4), ids=["trials", "survey", "prices", "events"])
def test_all_cases(tmp_path, monkeypatch, index):
    use_installed_runtime(monkeypatch, tmp_path)
    if index == 0:
        make_trials(tmp_path)
    p = Project(tmp_path, scripted_client(tmp_path / "localsettings"))
    select(p, index)
    question = p.suggest()[0]["question"]
    node = p.draft(question)
    assert node["status"] == "pending" and not node.get("folder")
    values = calculate(p, node)
    df = p.load(p.info["selected"][0])[0]
    dest = p.folder(node)
    for file in [
        "analysis.py",
        "run.json",
        "分析报告.md",
        "tables/table_1.xlsx",
        "tables/table_1.csv",
        "figures/chart_1.json",
        "uv.lock",
        "body.py",
    ]:
        assert (dest / file).stat().st_size > 20
    assert len(node["evidence"]) == len(node["ops"]) > 1
    assert not any(
        "api_key" in k.lower() for k in json.loads((dest / "run.json").read_text("utf8"))
    )
    if index == 0:
        diff = []
        for _, sub in df[df.correct.eq(1)].groupby("subject"):
            avg = lambda x: sum(x) / len(x)
            diff.append(
                avg(sub.loc[sub.condition.eq("有提示"), "rt_ms"])
                - avg(sub.loc[sub.condition.eq("无提示"), "rt_ms"])
            )
        assert values["t"] == pytest.approx(np.mean(diff) / stats.sem(diff))
        assert values["平均差值 (ms)"] == pytest.approx(-34.85580791)
        assert values["配对人数"] == 48
    elif index == 1:
        df = df.copy()
        df["q3"] = 6 - df.q3
        cov = df.iloc[:, :5].cov().values
        assert values["Cronbach α"] == pytest.approx(1.25 * (1 - cov.trace() / cov.sum()))
        assert values["Pearson r"] == pytest.approx(
            np.corrcoef(df.iloc[:, :5].mean(axis=1), df.wellbeing)[0, 1]
        )
    elif index == 2:
        assert values["累计收益 (%)"] == pytest.approx(
            100 * (np.prod(df.close.values[1:] / df.close.values[:-1]) - 1)
        )
        assert values["交易日"] == 240
    else:
        assert values == {
            "访问人数": 500,
            "注册人数": 275,
            "付费人数": 108,
            "次日留存 (%)": pytest.approx(34.6),
        }


def test_history_and_branches(study, tmp_path):
    p = study
    select(p, 0)
    first = p.draft("反应时间")
    calculate(p, first)
    count = len(p.info["nodes"])
    p.chat(first["id"], "为什么用这个方法？")
    assert len(p.info["nodes"]) == count
    alternative = p.draft(first["question"], "剔除极端值 200–1500 ms", first["id"])
    vals = calculate(p, alternative)
    assert vals["保留试次"] < first["result"]["metrics"]["保留试次"]
    assert alternative["qid"] == first["qid"] and alternative["parent"] == first["id"]
    next_node = p.draft(
        first["question"],
        "再试试别的方法",
        first["id"],
        True,
        ref={"run_id": first["id"], "op_id": first["ops"][0]["id"]},
    )
    assert "Wilcoxon" in next_node["plan"]["name"]
    assert calculate(p, next_node)["W"] == 110
    replay = p.run(first["id"], threading.Event(), lambda _: None, [])
    assert replay["serial"] > 1 and replay["result"]["metrics"] == first["result"]["metrics"]
    copy = tmp_path / "搬迁 文件夹"
    shutil.copytree(p.root, copy, ignore=shutil.ignore_patterns(".venv"))
    moved = Project(copy, p.agent)
    assert moved.node(first["id"])["messages"] and moved.folder(first).exists()
    with moved.file(first["inputs"][0]["path"]).open("a") as f:
        f.write("\n")
    moved.refresh()
    assert moved.files[0]["changed"]
    with pytest.raises(ValueError, match="已变化"):
        calculate(moved, first)
    assert moved.node(first["id"])["result"] == first["result"]


def test_api_offline_repair(study, monkeypatch):
    p = study
    select(p, 3)
    cfg = p.agent.cfg
    monkeypatch.setattr(p, "agent", Agent(cfg))
    monkeypatch.setitem(cfg.v, "enabled", True)
    monkeypatch.setitem(cfg.v, "model", "mock")
    monkeypatch.setitem(cfg.v, "url", "http://127.0.0.1:8000/v1")
    calls = []

    def post(url, **opts):
        assert url.endswith("/chat/completions")
        req = opts["json"]["messages"]
        data = json.loads(req[1]["content"])
        if "context" in data:
            assert "records" not in data["context"]["datasets"][0]
        msg = req[0]["content"]
        calls.append(msg)
        if "设计一个" in msg:
            obj = {
                "plans": [
                    dict(
                        name="用户数",
                        summary="计算独立用户数量",
                        cleaning="保留全部",
                        focus="用户总人数",
                        steps=[dict(title="去重", detail="按 user_id 计数", why="不重复计算")],
                    )
                ]
            }
        elif "Python 主体" in msg:
            script = "df=tables[0]\nclean=df.copy()\ncheckpoint(df)\nmetrics['独立用户']=df.user_id.nunique()\nanswer='已按用户去重'"
            obj = {"code": script if data["error"] else script + "\nprint(undefined_caption)"}
        elif "追问分类" in msg:
            obj = {"intent": "branch", "answer": "创建新分支"}
        else:
            obj = {"interpretation": "去重后按用户统计。", "next": ["检查复购"]}
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(obj)}}]})

    monkeypatch.setattr(httpx, "post", post)
    node = p.draft("有多少位用户？")
    assert len(calls) == 1
    assert calculate(p, node) == {"独立用户": 500}
    assert node["result"]["interpretation"] == "去重后按用户统计。"
    assert (p.folder(node) / "attempt_1.py").exists()
    assert p.chat(node["id"], "再试试别的方法")["messages"][-1]["intent"] == "branch"
    monkeypatch.setattr(httpx, "post", lambda *a, **k: httpx.Response(401))
    with pytest.raises(RuntimeError, match="401"):
        p.suggest()


def test_unapproved_packages(study):
    with pytest.raises(ValueError):
        runner.safe_package("file://a")
    select(study, 0)
    n = study.draft("demo")
    n["plan"]["packages"] = [dict(name="example", purpose="test")]
    with pytest.raises(ValueError, match="确认新增"):
        calculate(study, n)


def test_protect_decisions():
    same = "df=tables[0]\nmetrics['mean']=df.x.mean()"
    assert runner.repair_is_presentation_only(same + "\nprint(oops)", same)
    assert not runner.repair_is_presentation_only(same, same.replace("mean()", "median()"))
    assert not runner.repair_is_presentation_only(same, same.replace("df.x", "df.dropna().x"))


def test_real_cancel():
    ev = threading.Event()
    with isolation(Path("runtime").resolve(), ev, timeout=12) as (job, run):
        (job / "main.py").write_text("import time\ntime.sleep(200)", "utf8")
        threading.Timer(0.6, ev.set).start()
        with pytest.raises(Cancelled):
            run()
