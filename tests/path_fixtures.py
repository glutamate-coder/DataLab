import copy
import json
import sqlite3
from contextlib import closing

from lab import examples
from lab.project import Project

from .scenarios import scripted_client


def project(root, example=False):
    if example:
        examples.make(root)
    return Project(root, scripted_client(root / ".testing"))


def make_v1(root):
    base = root / ".workbench"
    base.mkdir()
    nodes = []
    for i in range(4):
        folder = f"分析结果/test/Run_{i}"
        n = dict(
            id=str(i),
            question="旧问题",
            qid="Q01",
            parent="",
            inputs=[],
            messages=[{"text": "旧消息"}],
            favorite=True,
            plan=dict(name="旧分析", steps=[dict(title="步骤")]),
            status="done",
            folder=folder,
            result={"answer": "结果"},
        )
        if i == 3:
            del n["folder"]
            n["status"] = "draft"
        elif i != 2:
            path = root / folder
            path.mkdir(parents=True)
            (path / "analysis.py").write_text("print(1)")
        if i == 1:
            n["run_source"] = "0"
        nodes.append(n)
    info = dict(
        name="旧",
        nodes=nodes,
        version=1,
        background=[],
        dictionary={},
        known={},
        current="0",
        selected=[],
    )
    with closing(sqlite3.connect(base / "history.sqlite")) as db, db:
        db.execute("CREATE TABLE workspace (id integer primary key,state text)")
        db.execute("INSERT INTO workspace VALUES(1,?)", (json.dumps(info),))
    (base / "project.json").write_text("{}")
    return info


def use_installed_runtime(monkeypatch, root):
    """Use the locked test runtime in AppContainer without copying a venv per test."""
    import shutil
    from pathlib import Path

    from lab import runner

    env = root / ".workbench/test-environment"
    env.mkdir(parents=True, exist_ok=True)
    for name in ["pyproject.toml", "uv.lock"]:
        shutil.copyfile(Path("runtime", name), env / name)
    (env / "approved.json").write_text("[]")
    original = runner.isolation
    monkeypatch.setattr(runner, "prepare", lambda *a, **kw: None)
    monkeypatch.setattr(runner, "select_environment", lambda *a, **kw: env)
    monkeypatch.setattr(
        runner,
        "isolation",
        lambda path, cancel, **kwargs: original(Path("runtime").resolve(), cancel, **kwargs),
    )


def long_history(root):
    (root / "支付订单.csv").write_text(
        "客户,支付时间,退款状态\nA,2026-07-01,未退款\nA,2026-07-18,未退款\n", encoding="utf8"
    )
    p = project(root)
    source = p.draft("比较不同复购窗口")
    p.info["nodes"].clear()
    for i in range(1, 23):
        for days in [7, 30, 90] if i == 22 else [7]:
            n = copy.deepcopy(source)
            run = f"r{i}-{days}"
            qid = f"Q{i:02d}"
            question = f"客户群 {i} 的退款和复购情况"
            n.update(
                id=run,
                qid=qid,
                question=question,
                status="done",
                folder=f"分析结果/{run}",
                serial=1,
                result=dict(answer=f"核对第 {i} 组 {days} 天的复购率"),
            )
            (root / n["folder"]).mkdir(parents=True)
            n["plan"].update(
                name=f"{days} 天复购",
                full_name=f"按支付时间核对 {days} 天内复购",
                question_title=f"第 {i} 组复购",
            )
            stages = [
                (f"p{i}", "检查订单", "检查订单的支付时间与退款状态"),
                (f"g{i}", "合并客户", "按客户合并记录"),
                (run + "-window", "计算复购率", f"核对客户首次购买后 {days} 天内有效订单的复购率"),
                (run + "-plot", "绘图", "绘制复购率图"),
            ]
            n["ops"] = [
                dict(
                    id=oid,
                    title=short,
                    step=dict(title=full, short_title=short, detail=full, why="核对时间窗口"),
                )
                for oid, short, full in stages
            ]
            n["evidence"] = {
                op["id"]: dict(
                    op_id=op["id"], ports={}, metrics={}, checks=[], tables=[], charts=[]
                )
                for op in n["ops"]
            }
            p.info["nodes"].append(n)
    p.info.update(current="r22-90")
    p.persist()
    return p
