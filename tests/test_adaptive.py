import json
import threading

import pandas as pd
import pytest

from lab.project import Project

from .path_fixtures import use_installed_runtime
from .scenarios import probe_reply, scripted_bridge
from .test_interactions import wait_finished


def test_backup_before_adaptive_upgrade(tmp_path):
    from lab import history

    _, p = orders(tmp_path)
    p.info.pop("adaptive_version")
    p.persist()
    previous = history.read_state(p.db)
    assert Project(tmp_path, p.agent).info["adaptive_version"] == 1
    assert Project(tmp_path, p.agent).info["adaptive_version"] == 1
    (backup,) = (p.base / "backups").glob("pre-adaptive-*/history.sqlite")
    assert history.read_state(backup) == previous


def test_multi_table_checks_and_summary_scope(tmp_path, monkeypatch):
    use_installed_runtime(monkeypatch, tmp_path)
    pd.DataFrame({"渠道": ["A", "B", "C"], "代号": [1, 2, 3]}).to_csv(
        tmp_path / "code.csv", index=False
    )
    _, p = orders(tmp_path)
    p.info["selected"] = [dict(path=name, key="") for name in ["orders.csv", "code.csv"]]

    def ask(prompt, data):
        if "编写本地探索脚本" in prompt:
            return probe_reply(data)
        facts = data["findings"]
        assert any(f["kind"] == "join" and f["fields"] == ["渠道"] for f in facts)
        assert "「A」" not in str(facts)
        return {"items": ["渠道是否可以用作关联键"]}

    p.agent.ask = ask
    assert p.suggest()


def test_picture_transport_falls_back_to_text(tmp_path, monkeypatch):
    from lab import adaptive, agent

    cfg = agent.Settings(tmp_path)
    cfg.v.update(documents=True, document_images=True, enabled=True, url="https://example.test/v1")
    monkeypatch.setattr(cfg, "secret", lambda: "")
    sent = []

    def post(url, **kwargs):
        assert url == "https://example.test/v1/chat/completions"
        sent.append(kwargs["json"]["messages"][1]["content"])
        return agent.httpx.Response(
            415 if len(sent) == 1 else 200,
            json={"choices": [{"message": {"content": '{"text":"ok"}'}}]},
        )

    monkeypatch.setattr(agent.httpx, "post", post)
    data = {
        "context": {
            "documents": [
                {
                    "name": "说明.pptx",
                    "location": "第 2 页",
                    "part": 1,
                    "image_status": "含图",
                    "_pictures": ["data:image/jpeg;base64,AAAA"],
                    "text": "退款",
                }
            ]
        }
    }
    assert agent.Agent(cfg).ask("解释", data) == {"text": "ok"}
    assert "base64" in str(sent[0]) and "base64" not in sent[1] and "图片未核实" in sent[1]
    assert adaptive.request_audit.get()["limits"]
    cfg.v.update(documents=False)
    agent.Agent(cfg).ask("解释", data)
    assert "退款" not in sent[-1] and "base64" not in sent[-1]


def orders(tmp_path):
    table = pd.DataFrame(
        {
            "渠道": ["A"] * 3000 + ["B"] * 7000,
            "地区": [None] * 540 + ["东"] * 2460 + [None] * 60 + ["西"] * 6940,
            "金额": list(range(9999)) + [999999],
        }
    )
    table.to_csv(tmp_path / "orders.csv", index=False)
    bridge = scripted_bridge(tmp_path / "app")
    p = bridge._p = Project(tmp_path, bridge._agent)
    return bridge, p


def test_evidence_first_and_survives_timeout(tmp_path):
    bridge, p = orders(tmp_path)
    ready, release = threading.Event(), threading.Event()

    def ask(prompt, data):
        ready.set()
        assert release.wait(5)
        raise RuntimeError("超时")

    p.agent.ask = ask
    task = bridge.call("explore")["data"]
    try:
        assert ready.wait(4)
        facts = bridge.pulse()["jobs"][0]["findings"]
        assert any("18.00%" in f["text"] and "0.86%" in f["text"] for f in facts)
        assert any(f["metrics"].get("flagged") == 1 for f in facts)
    finally:
        release.set()
    item = wait_finished(bridge, task["task_id"])
    assert item["status"] == "failed" and item["findings"] == facts


def test_recommendations_cite_local_checks(tmp_path, monkeypatch):
    use_installed_runtime(monkeypatch, tmp_path)
    bridge, p = orders(tmp_path)

    def ask(prompt, data):
        if "编写本地探索脚本" in prompt:
            return probe_reply(data)
        ref = next(x["id"] for x in data["findings"] if x["kind"] == "missing")
        return {
            "items": [
                {"question": "遗漏", "fields": ["无此列"]},
                {"question": "假数据", "evidence_ids": ["bad"]},
                {
                    "question": "地区排名是否可靠？",
                    "fields": ["地区"],
                    "evidence_ids": [ref],
                },
            ]
        }

    p.agent.ask = ask
    items = p.suggest()
    assert len(items) == 1 and items[0]["evidence_ids"]


def plan(count=1):
    return {
        "plan": dict(
            name="检查",
            summary="比较",
            cleaning="原始",
            focus="金额",
            steps=[dict(title=f"步骤{i}", detail="核对", why="检查") for i in range(count)],
        )
    }


@pytest.mark.parametrize("legacy_scope", [{}, {"scope": "project"}])
def test_clarification_resumes_once_and_is_scoped(tmp_path, legacy_scope):
    bridge, p = orders(tmp_path)
    calls = []

    def ask(prompt, data):
        calls.append(data)
        if len(calls) == 1:
            return {
                "clarification": {"question": "是否扣除退款？", "impact": "影响净额", **legacy_scope}
            }
        return plan()

    p.agent.ask = ask
    n = p.draft("变化")
    assert n["status"] == "waiting"
    bridge._p = p = Project(tmp_path, p.agent)
    n = p.node(n["id"])
    # An older client or a previously saved question cannot opt into project knowledge.
    args = dict(resume=n["id"], answer="扣除退款", token=n["clarification"]["token"], **legacy_scope)
    assert bridge.call("design", args)["ok"]
    assert not bridge.call("design", args)["ok"]
    job = next(x for x in bridge.pulse()["jobs"] + bridge.pulse()["finished"] if x["id"] == n["id"])
    assert wait_finished(bridge, job["task_id"])["status"] == "pending"
    assert not p.info.get("project_facts")
    assert calls[-1]["context"]["branch_decisions"][0]["answer"] == "扣除退款"
    p.draft("另一问题", parent=n["id"], new=True, from_root=True)
    assert "扣除退款" not in str(calls[-1])


def test_manage_project_facts_preserves_old_plans_and_other_entries(tmp_path):
    bridge, p = orders(tmp_path)
    legacy = dict(question="金额单位？", answer="元", source="old", time="2025-01-01", after=0)
    p.info["project_facts"] = [legacy, legacy.copy()]
    p.persist()
    bridge._p = p = Project(tmp_path, p.agent)

    def change(action, **kwargs):
        result = bridge.call(action, dict(instance=p.instance, **kwargs))
        assert result["ok"], result
        return result["data"]["project_facts"]

    first, second = bridge.call("state")["data"]["project_facts"]
    assert first["id"] != second["id"]
    p.agent.ask = lambda *_: plan()
    original = p.draft("核对")
    assert original["project_facts"] == [first, second]
    facts = change("addProjectFact", question="  ", answer="  只统计已结算订单  ")
    assert facts[:2] == [first, second]
    assert facts[2]["answer"] == "只统计已结算订单" and not facts[2]["question"]
    updated = change("editProjectFact", original=second, question=" 金额单位 ", answer="分")
    assert updated[0] == first and updated[2] == facts[2]
    assert updated[1]["id"] == second["id"] and updated[1]["source"] == "old"
    assert updated[1]["question"] == "金额单位" and updated[1]["answer"] == "分"
    assert not bridge.call("deleteProjectFact", dict(instance=p.instance, original=second))["ok"]
    remaining = change("deleteProjectFact", original=first)
    assert remaining == updated[1:]
    assert p.context()["project_facts"] == remaining
    reopened = Project(tmp_path, p.agent)
    assert reopened.info["project_facts"] == remaining
    assert reopened.node(original["id"])["project_facts"] == [first, second]
    assert reopened.draft("另一问题")["project_facts"] == remaining


def test_project_fact_validation_and_failed_write(tmp_path, monkeypatch):
    bridge, p = orders(tmp_path)
    args = dict(instance=p.instance, answer="仅限本地订单")
    assert bridge.call("addProjectFact", args)["ok"]
    before = p.snapshot()["project_facts"]
    for invalid in (dict(answer="  "), dict(answer=5), dict(question=[]), dict(instance="old")):
        assert not bridge.call("addProjectFact", {**args, **invalid})["ok"]
    assert not bridge.call("editProjectFact", {**args, "original": None})["ok"]
    assert not bridge.call("deleteProjectFact", args)["ok"]
    assert not bridge.call("editProjectFact", {**args, "answer": "", "original": before[0]})["ok"]
    assert p.info["project_facts"] == before

    def fail_save():
        raise OSError("磁盘已满")

    monkeypatch.setattr(p, "persist", fail_save)
    assert not bridge.call("deleteProjectFact", {**args, "original": before[0]})["ok"]
    assert p.info["project_facts"] == before


def test_window_protects_required_decisions():
    from lab.adaptive import pack

    ctx = {
        "question": "计算",
        "context": {
            "branch_decisions": ["扣除退款"],
            "project_overview": ["x" * 20000],
        },
    }
    packed = json.loads(pack("system", ctx, 4096))
    assert packed["context"]["branch_decisions"] and packed["context_limits"]
    assert "project_overview" in ctx["context"]
    with pytest.raises(ValueError, match="必要依据"):
        pack("system", {"question": "项目" * 5000}, 4096)
    contents = {
        "context": {
            "background": "介绍。" + "一般记录。" * 2000 + "排除退款订单。",
            "project_facts": ["仅限 2024 年"],
        }
    }
    selected = json.loads(pack("system", contents, 4096))
    assert "排除退款订单" in selected["context"]["background"]
    assert "仅限 2024 年" in selected["context"]["project_facts"]
    with pytest.raises(ValueError, match="完整请求未发送"):
        pack("system", {"datasets": [{"records": ["record" * 5000]}]}, 4096)
    columns = {
        str(i): {"type": "int64", "median": 123, "max": 45678, "mean": 456} for i in range(150)
    }
    columns["退款额"] = {"type": "float64", "mean": 33.2}
    wide = {"question": "核对退款额", "datasets": [{"columns": columns}]}
    compact = json.loads(pack("检查", wide, 4096))["datasets"][0]["columns"]
    assert compact.keys() == columns.keys() and compact["退款额"]["mean"] == 33.2
    assert "mean" not in compact["10"] and "mean" in columns["10"]


def test_offline_local_exploration(tmp_path):
    bridge, p = orders(tmp_path)
    p.agent.cfg.v.update(enabled=False)
    p.agent.ask = lambda *_: pytest.fail("离线检查不应调用模型")
    task = bridge.call("explore")["data"]
    done = wait_finished(bridge, task["task_id"])
    assert done["status"] == "done" and done["findings"] and not done["items"]


def test_selected_suggestion_carries_verified_facts(tmp_path, monkeypatch):
    use_installed_runtime(monkeypatch, tmp_path)
    bridge, p = orders(tmp_path)
    received = []

    def ask(prompt, data):
        if "编写本地探索脚本" in prompt:
            return probe_reply(data)
        if "items" in prompt:
            return {
                "items": [
                    {"question": "缺失是否集中？", "fields": ["地区"], "evidence_ids": ["F2"]}
                ]
            }
        received.append(data["context"])
        return plan()

    p.agent.ask = ask
    task = bridge.call("explore")["data"]
    done = wait_finished(bridge, task["task_id"])
    args = dict(
        instance=p.instance, question=done["items"][0]["question"], exploration_id=task["task_id"]
    )

    def submit():
        res = bridge.call("design", args)
        assert res["ok"], res
        key = res["data"]["id"]
        snapshot = bridge.pulse()
        job = next(x for x in snapshot["jobs"] + snapshot["finished"] if x["id"] == key)
        wait_finished(bridge, job["task_id"])
        return p.node(key)

    n = submit()
    assert n["status"] == "pending" and n["findings"] == received[0]["findings"]
    assert n["findings"][0]["metrics"]["missing"] == 600
    (tmp_path / "orders.csv").write_text("地区,金额\n西,1", "utf8")
    assert submit()["status"] == "failed" and len(received) == 1


def test_restore_draft_while_waiting_for_confirmation(tmp_path):
    bridge, p = orders(tmp_path)
    p.agent.ask = lambda *_: plan(2)
    node = p.draft("统计")
    p.agent.ask = lambda *_: {"clarification": {"question": "是否去除缺失？"}}
    response = bridge.call(
        "design", {"parent": node["id"], "request": "处理缺失", "question": "统计"}
    )
    assert response["ok"], response
    state = bridge.pulse()
    job = (state["jobs"] + state["finished"])[0]
    assert wait_finished(bridge, job["task_id"])["status"] == "waiting"
    p = Project(tmp_path, p.agent)
    p.discard(node["id"])
    draft = p.node(node["id"])
    assert draft["status"] == "pending" and len(draft["ops"]) == 2 and "clarification" not in draft


def test_stage_progress_and_long_manual_edit(tmp_path):
    bridge, p = orders(tmp_path)
    p.agent.ask = lambda *_: {"outline": {"goal": "核对销售", "stages": ["检查质量", "分析销售"]}}
    node = p.draft("做一份经营报告")
    assert node["status"] == "outlined"
    p = bridge._p = Project(tmp_path, p.agent)
    p.agent.ask = lambda *args: plan(30)
    p.resume_design({"resume": node["id"]})
    n = p.finish_plan(p.node(node["id"]))
    assert len(n["ops"]) == 30
    edited = bridge.call(
        "manualPlan", {"node_id": n["id"], "plan": n["plan"], "revision": n["revision"]}
    )
    assert edited["ok"], edited
    n.update(
        status="done",
        result={"answer": "没有缺失", "metrics": {"行数": 10000}},
        evidence={n["ops"][-1]["id"]: {"ports": {}}},
    )
    result = bridge.call("design", {"advance": n["id"]})
    assert result["ok"], result
    n2 = p.node(result["data"]["id"])
    task = next(
        x for x in bridge.pulse()["jobs"] + bridge.pulse()["finished"] if x["id"] == n2["id"]
    )
    assert wait_finished(bridge, task["task_id"])["status"] == "pending"
    assert n2["roadmap"]["completed"][0]["metrics"]["行数"] == 10000
    with pytest.raises(ValueError, match="已经建立"):
        p.advance(n["id"])
    assert n2["roadmap"]["index"] == 1
    assert Project(tmp_path, p.agent).node(n2["id"])["status"] == "pending"


def test_late_ppt_page_and_versioned_sources(tmp_path):
    from zipfile import ZipFile

    from docx import Document

    from lab import library

    path = tmp_path / "销售.pptx"
    with ZipFile(path, "w") as z:
        for i in range(1, 81):
            content = "退款净额按月计算" if i == 62 else "历史资料" * 70
            z.writestr(f"ppt/slides/slide{i}.xml", f"<slide><p><t>{content}</t></p></slide>")
    doc = Document()
    doc.add_table(rows=1, cols=1).cell(0, 0).text = "折扣规则"
    doc.save(tmp_path / "业务.docx")
    bridge, p = orders(tmp_path)
    preview = p.inspect({"path": path.name})["preview"]
    assert preview["kind"] == "text" and "第 62 页\n退款净额按月计算" in preview["text"]
    assert "折扣规则" in p.inspect({"path": "业务.docx"})["preview"]["text"]
    assert not p.context(query="退款净额")["documents"]
    p.agent.cfg.v["documents"] = True
    assert library.lookup(p, "折扣规则")[0]["location"] == "表 1"
    first = p.context(query="退款净额")["documents"][0]
    assert first["location"] == "第 62 页"
    assert "退款净额" in library.reference(p, first)["text"]
    assert "退款净额" in p.context(references=[first])["documents"][0]["text"]
    path.write_bytes(b"version two")
    with pytest.raises(ValueError, match="已更新"):
        p.context(references=[first])
    with pytest.raises(ValueError, match="版本"):
        library.reference(p, first)


def test_read_picture_only_with_permission(tmp_path, monkeypatch):
    from io import BytesIO

    from docx import Document
    from PIL import Image

    from lab import adaptive

    image = BytesIO()
    Image.new("RGB", (30, 30)).save(image, "PNG")
    doc = Document()
    doc.add_picture(image)
    doc.save(tmp_path / "说明.docx")
    _, p = orders(tmp_path)
    cfg = p.agent.cfg.v
    cfg.update(documents=True)
    assert "_pictures" not in p.context(query="图片", pictures=True)["documents"][0]
    cfg.update(document_images=True)
    payload = p.context(query="图片", pictures=True)
    safe, pics = adaptive.detach_pictures(payload, cfg)
    assert pics[0][1].startswith("data:image/jpeg;base64,") and "base64" not in str(safe)
    assert not adaptive.detach_pictures(payload, dict(documents=False))[1]


def test_thirty_operations_across_reopen_and_cache_replay(tmp_path, monkeypatch):
    from lab import artifacts

    from .test_workflow import calculate

    bridge, p = orders(tmp_path)
    use_installed_runtime(monkeypatch, tmp_path)
    explanations = []

    def ask(prompt, data):
        if "设计一个" in prompt:
            if "stage" not in data["context"]:
                return {"outline": {"stages": ["筛选", "复核"]}}
            return plan(15)
        if "Python 主体" in prompt:
            current = data["context"]["stage"]["position"]
            blocks = []
            batch = data["batch"]
            assert batch["total"] == 15 and 1 <= len(data["ordered_ops"]) <= 3
            assert batch["end"] - batch["start"] + 1 == len(data["ordered_ops"])
            for i, op in enumerate(data["ordered_ops"], start=batch["start"] - 1):
                frame = "tables[0].iloc[:5000]" if i == 0 and current == 1 else "tables[0]"
                source = f"checkpoint({frame})"
                if current == 2 and i == 0:
                    source += (
                        "\nassert not metrics and stage_metrics[0]['本阶段行数']==len(tables[0])"
                    )
                if i == 14:
                    source += "\nmetrics['本阶段行数']=len(tables[0])\nanswer=str(len(tables[0]))"
                blocks.append({"op_id": op["op_id"], "source": source})
            return {"blocks": blocks}
        explanations.append(data["stage"])
        return {"interpretation": "已按输入计算"}

    p.agent.ask = ask
    n = p.draft("检查")
    p.resume_design({"resume": n["id"]})
    p.finish_plan(n)
    assert calculate(p, n)["本阶段行数"] == 5000
    p = Project(tmp_path, p.agent)
    ref = {"run_id": n["id"], "op_id": n["ops"][-1]["id"], "port": "rows"}
    artifacts.evict(p, 0)
    assert artifacts.resolve(p, ref)["state"] == "replay_required"
    artifacts.restore(p, ref, threading.Event())
    n2 = p.advance(n["id"])
    p.finish_plan(n2)
    assert len(n2["prefix"]) == 15 and len(n2["ops"]) == 30
    assert calculate(p, n2)["本阶段行数"] == 5000
    assert len(n2["evidence"]) == 30
    assert [(s["position"], s["total"], s["current"]["title"]) for s in explanations] == [
        (1, 2, "筛选"),
        (2, 2, "复核"),
    ]
    assert all("completed" not in s for s in explanations)
    assert "筛选" in (p.folder(n2) / "分析报告.md").read_text("utf8")


@pytest.fixture
def third_stage_orders(tmp_path, monkeypatch):
    from .test_workflow import calculate

    bridge, p = orders(tmp_path)
    use_installed_runtime(monkeypatch, tmp_path)
    designs, generated = [], []

    def ask(prompt, data):
        stage = data.get("context", {}).get("stage")
        if "设计一个" in prompt:
            if not stage:
                return {"outline": {"stages": ["抽样", "换算", "汇总", "核查"]}}
            designs.append(data)
            title = {1: "抽取订单", 2: "换算金额", 3: "金额总和", 4: "核查结果"}[stage["position"]]
            if "改用均值" in data["request"]:
                title = "金额均值"
            proposal = plan()
            proposal["plan"]["steps"][0].update(title=title, detail=title)
            return proposal  # Deliberately no through field.
        if "Python 主体" not in prompt:
            return {"interpretation": "已核对"}
        (op,) = data["ordered_ops"]
        generated.append(stage["position"])
        if stage["position"] == 1:
            code = (
                "assert len(tables[0]) == 10000\n"
                "subset = tables[0].head(12)\n"
                "metrics['样本量'] = len(subset)\ncheckpoint(subset)"
            )
        elif stage["position"] == 2:
            code = (
                "assert '换算值' not in tables[0]\n"
                "df = tables[0].assign(换算值=tables[0]['金额'] * 2)\n"
                "metrics['换算总和'] = int(df['换算值'].sum())\n"
                "checkpoint(tables[0])\ncheckpoint(df, 'prepared')"
            )
        else:
            method = {"金额总和": "sum", "金额均值": "mean", "金额最大值": "max"}[op["detail"]]
            code = (
                "amount = tables[0]['换算值']\n"
                "assert not metrics and len(amount) == stage_metrics[0]['样本量']\n"
                "assert amount.sum() == stage_metrics[1]['换算总和']\n"
                f"metrics['结果'] = float(amount.{method}())\ncheckpoint(tables[0])"
            )
        return {"blocks": [{"op_id": op["op_id"], "source": code + "\nanswer = str(metrics)"}]}

    p.agent.ask = ask
    first = p.draft("分阶段汇总订单")
    p.resume_design({"resume": first["id"]})
    assert calculate(p, p.finish_plan(first)) == {"样本量": 12}
    second = p.finish_plan(p.advance(first["id"]))
    assert calculate(p, second) == {"换算总和": 132}
    third = p.finish_plan(p.advance(second["id"], port="prepared"))
    return bridge, (first, second, third), designs, generated


def test_edit_third_stage_keeps_prior_results_and_forks_next_stage(tmp_path, third_stage_orders):
    """Both edit paths must start at the stored stage-two table, even without model hints."""
    from copy import deepcopy

    from .test_workflow import calculate

    bridge, (first, second, third), designs, generated = third_stage_orders
    p = bridge._p
    assert calculate(p, third) == {"结果": 132}
    fourth = p.finish_plan(p.advance(third["id"]))
    previous = {n["id"]: deepcopy(n["result"]) for n in (first, second, third)}

    p = bridge._p = Project(tmp_path, p.agent)
    original = p.node(third["id"])
    response = bridge.call(
        "design",
        {
            "question": original["question"],
            "parent": original["id"],
            "request": "只修改第三阶段，改用均值",
        },
    )
    assert response["ok"], response
    key = response["data"]["id"]
    state = bridge.pulse()
    task = next(j for j in state["jobs"] + state["finished"] if j["id"] == key)
    assert wait_finished(bridge, task["task_id"])["status"] == "pending"
    assert designs[-1]["original"]["plan"] == original["plan"]
    reused = designs[-1]["context"]["reused"]
    assert reused["rows"] == 12 and "换算值" in reused["columns"]
    edited = deepcopy(original["plan"])
    edited["steps"][0].update(title="金额最大值", short_title="", detail="金额最大值")
    manual = bridge.call(
        "manualPlan", {"node_id": original["id"], "plan": edited, "revision": original["revision"]}
    )
    assert manual["ok"], manual

    for branch, expected in [(p.node(key), 11), (p.node(manual["data"]["id"]), 22)]:
        assert branch["reuse_ref"] == original["reuse_ref"]
        assert branch["reuse_ref"]["run_id"] == second["id"]
        assert branch["reuse_ref"]["port"] == "prepared"
        assert branch["prefix"] == second["ops"]
        assert branch["roadmap"]["completed"] == original["roadmap"]["completed"]
        diff = branch["diff"]
        assert diff["kind"] == "revision" and diff["shared"] == 2 and diff["recompute"]
        assert diff["original"] == diff["removed"] == ["金额总和"]
        assert diff["changed"] == [branch["ops"][-1]["title"]]
        (change,) = diff["changes"]
        assert change["before"]["detail"] == "金额总和"
        assert change["after"]["detail"] == branch["plan"]["steps"][0]["detail"]
        assert calculate(p, branch) == {"结果": expected}
        assert branch["blocks"][:2] == original["blocks"][:2]
        assert branch["blocks"][2]["stage_metrics"] == [{"样本量": 12}, {"换算总和": 132}]
        following = p.finish_plan(p.advance(branch["id"]))
        assert following["roadmap"]["index"] == 3
        assert following["roadmap"]["completed"][-1]["metrics"] == {"结果": expected}
        assert following["reuse_ref"]["run_id"] == branch["id"]
    assert generated == [1, 2, 3, 3, 3]
    reopened = Project(tmp_path, p.agent)
    assert reopened.node(fourth["id"])["roadmap"]["completed"][-1]["metrics"] == {"结果": 132}
    for run_id, result in previous.items():
        assert reopened.node(run_id)["result"] == result


def test_legacy_third_stage_draft_recovers_selected_port_from_parent(tmp_path, third_stage_orders):
    from .test_workflow import calculate

    bridge, (_, second, third), _, _ = third_stage_orders
    p = bridge._p
    assert calculate(p, third) == {"结果": 132}
    draft = p.draft(third["question"], "改用均值", parent=third["id"])
    # Older revisions dropped the selected stage-two port and all inherited operations.
    for field in ("stage_edit", "reuse_ref", "prefix", "prefix_blocks", "inherited"):
        draft.pop(field, None)
    draft.update(reuse="", ops=draft["ops"][-1:])
    draft["plan"]["through"] = ""
    p.persist()
    p = Project(tmp_path, p.agent)
    draft = p.node(draft["id"])
    p.manual_plan(draft["id"], draft["plan"], draft["revision"])
    assert draft["reuse_ref"] == third["reuse_ref"]
    assert draft["reuse_ref"]["port"] == "prepared"  # not the default rows port
    assert draft["plan"]["through"] == second["ops"][-1]["id"]
    assert draft["prefix"] == second["ops"]
    assert draft["diff"]["shared"] == 2
    assert draft["diff"]["original"] == ["金额总和"]
    assert draft["diff"]["changed"] == ["金额均值"]
    assert calculate(p, draft) == {"结果": 11}


def test_third_stage_draft_requires_explicit_replay_for_missing_table(third_stage_orders):
    from copy import deepcopy

    from lab import artifacts

    from .test_workflow import calculate

    bridge, (_, second, third), _, generated = third_stage_orders
    p = bridge._p
    ref = third["reuse_ref"]
    artifacts.file_for(p, ref).unlink()
    assert third["stage_parent"] == second["id"]
    edited = deepcopy(third["plan"])
    edited["steps"][0].update(title="金额均值", short_title="", detail="金额均值")
    p.manual_plan(third["id"], edited, third["revision"])
    assert third["diff"]["shared"] == 2
    assert third["diff"]["removed"] == ["金额总和"]
    assert third["diff"]["changed"] == ["金额均值"]
    replay = artifacts.resolve(p, ref)
    assert replay["state"] == "replay_required" and replay["steps"] == ["换算金额"]
    with pytest.raises(ValueError, match="确认复算"):
        p.reserve(third["id"], [], third["revision"])
    assert third["status"] == "draft" and not third.get("folder")
    assert artifacts.resolve(p, ref) == replay and generated == [1, 2]
    artifacts.restore(p, ref, threading.Event())
    assert artifacts.resolve(p, ref)["state"] == "ready"
    assert calculate(p, third) == {"结果": 11}
    assert generated == [1, 2, 3]
