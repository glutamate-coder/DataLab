"""Opt-in paid integration run on public datasets. No project files are read."""

import argparse
import json
import threading
import time
from pathlib import Path
from unittest.mock import patch

import httpx
import pandas as pd

from lab import dataio
from lab.agent import Agent, Settings
from lab.project import Project

ROOT = Path(".local/real-eval")
BASE = "https://vincentarelbundock.github.io/Rdatasets/csv/"
URLS = {
    "bearing": "https://engineering.case.edu/sites/default/files/97.mat",
    "penguins": "https://raw.githubusercontent.com/allisonhorst/palmerpenguins/main/inst/extdata/penguins.csv",
    "flights": BASE + "nycflights13/flights.csv",
    "airlines": BASE + "nycflights13/airlines.csv",
    "grunfeld": BASE + "plm/Grunfeld.csv",
}
QUESTIONS = {
    "bearing": "核对凯斯西储大学轴承试验正常基线 97.mat 的两路振动信号。直接用 scipy.io.loadmat 从本地原文件读取 X097_DE_time（驱动端）和 X097_FE_time（风扇端），按向量处理。核对两个通道的点数、非有限值数和文件中的 X097RPM 转速。用各通道所有有限点计算未去均值的均方根 RMS 和绝对峰值，做一张小表。用前 300 个采样点画一张可交互双折线图，横轴为从 1 开始的采样序号，不假设采样率及信号单位，不做故障诊断。简单直接，一次完成。",
    "penguins": "快速看一下，哪种企鹅最重？给出每个物种体重有效样本数和平均克数，只排除缺少物种或体重的记录。只要一张小表和结论。",
    "flights": "给运营团队核对全年航班情况。先分别统计 dep_time 和 arr_delay 的缺失数，再按 carrier 关联航司名称，检查合并有没有丢失或重复航班。比较各航司有到达延误记录的航班的平均到达延误分钟数，报告最高和最低的航司及对应有效样本数。不要把缺失当零，不设航班数门槛。给我一张航司对比图。",
    "grunfeld": "复现 Grunfeld 企业投资面板的常用分析，用 inv 作因变量、value 和 capital 作解释变量。先核实企业年份面板是否平衡、是否有重复和缺失，比较带截距的合并 OLS 和只控制企业固定效应的线性回归，不加年份效应。报告两个斜率、普通非稳健标准误，并用另一种等价的企业固定效应算法验证斜率，解释为什么估计不同以及局限。请先列阶段大纲，再分阶段执行。只使用内置包。",
}


def setup(name, cfg):
    base = ROOT / "cases" / name
    base.mkdir(parents=True, exist_ok=True)
    names = [name, "airlines"] if name == "flights" else [name]
    for table in names:
        src = ROOT / "sources" / (table + (".mat" if table == "bearing" else ".csv"))
        if not src.exists():
            src.parent.mkdir(parents=True, exist_ok=True)
            res = httpx.get(URLS[table], follow_redirects=True, timeout=90)
            res.raise_for_status()
            src.write_bytes(res.content)
        if table == "bearing":
            from scipy.io import whosmat

            print(table, whosmat(src), dataio.sha(src), flush=True)
            target = base / src.name
            if not target.exists():
                target.write_bytes(src.read_bytes())
            continue
        frame = pd.read_csv(src).drop(columns="rownames", errors="ignore")
        print(table, frame.shape, dataio.sha(src), flush=True)
        target = base / src.name
        if not target.exists():
            frame.to_csv(target, index=False)
    p = Project(base, Agent(cfg))
    p.info["selected"] = [
        dict(path="bearing.mat", key="X097_DE_time")
        if n == "bearing"
        else dict(path=n + ".csv", key="")
        for n in names
    ]
    p.persist()
    return p


def run(name, mode, resume=None):
    cfg = Settings()
    if not cfg.v["enabled"] or not cfg.v["model"]:
        raise RuntimeError("需要先配置并启用测试模型")
    # Deliberately exercise the most permissive setting for autonomous exploration.
    cfg.v.update(
        scope="full" if mode == "explore" else "summary", documents=False, document_images=False
    )
    p = setup(name, cfg)
    trace = ROOT / "logs" / f"{name}-{mode}-{time.time_ns()}"
    trace.mkdir(parents=True)
    print(trace, cfg.v["model"], flush=True)
    post = httpx.post

    def observe(url, **kw):
        messages = kw["json"]["messages"]
        payload = messages[1]["content"]
        assert isinstance(payload, str)

        def records(obj):
            if isinstance(obj, list):
                return any(map(records, obj))
            if not isinstance(obj, dict):
                return False
            return any(
                key in {"records", "sample", "_pictures"} or records(v) for key, v in obj.items()
            )

        if records(json.loads(payload)):
            raise RuntimeError("意外附加记录，已阻止请求")
        if name == "bearing":
            ctx = json.loads(payload)
            for ds in ctx.get("context", ctx).get("datasets", []):
                assert ds.get("preview_only") and not ds["columns"]
                assert ds["meta"]["variable_count"] == 3
        start = time.monotonic()
        res = post(url, **kw)
        audit = {
            "seconds": round(time.monotonic() - start, 2),
            "http": res.status_code,
            "user_bytes": len(payload.encode()),
            "raw_records": False,
        }
        if res.is_success:
            data = res.json()
            usage = data.get("usage", {})
            audit.update(
                model=data.get("model"),
                input=usage.get("prompt_tokens"),
                output=usage.get("completion_tokens"),
            )
        print("request", audit, flush=True)
        with (trace / "requests.jsonl").open("a", encoding="utf8") as f:
            print(json.dumps(audit, ensure_ascii=False), file=f)
        return res

    def save(key, result):
        (trace / (key + ".json")).write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf8"
        )

    with patch.object(httpx, "post", observe):
        if mode == "explore":
            facts = []

            def publish(observations, **detail):
                facts[:] = observations
                save("facts", facts)
                if detail.get("script"):
                    save("script", detail["script"])
                print("progress", len(facts), detail.get("stage", ""), flush=True)

            items = p.suggest(publish=publish)
            save("suggestions", items)
            print(items, flush=True)
            if not any(f["kind"] == "script" for f in facts):
                raise RuntimeError("没有实算的脚本指标")
            return
        if resume:
            prior = p.node(resume)
            if prior["status"] not in ("failed", "draft") or prior["question"] != QUESTIONS[name]:
                raise ValueError("只能重新采纳同一实测问题的未完成阶段")
            node = (
                prior
                if prior["status"] == "draft"
                else p.node(
                    p.manual_plan(prior["id"], prior["plan"], revision=prior["revision"])["id"]
                )
            )
        else:
            node = p.draft(QUESTIONS[name])
        for stage in range(1 + node.get("roadmap", {}).get("index", 0), 7):
            if node["status"] == "outlined":
                print("outline", node["roadmap"], flush=True)
                p.resume_design({"resume": node["id"]})
                p.finish_plan(node)
                p.persist()
            save(f"plan-{stage}", node)
            if node["status"] not in ("pending", "draft") or node["plan"]["packages"]:
                raise RuntimeError(str(node.get("clarification") or node["plan"]["packages"]))
            print("plan", node["id"], [s["title"] for s in node["plan"]["steps"]], flush=True)
            result = p.run(
                node["id"], threading.Event(), lambda msg: print(msg[-180:], flush=True), []
            )
            save(f"run-{stage}", result)
            if result["status"] != "done":
                raise RuntimeError(result.get("error", "未完成"))
            print("answer", result["result"]["answer"], result["result"]["metrics"], flush=True)
            road = result.get("roadmap")
            if not road or road["index"] + 1 == len(road["stages"]):
                return
            node = p.advance(result["id"])
            p.finish_plan(node)
            p.persist()
        raise RuntimeError("超出本次实测的阶段预算")


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("name", choices=QUESTIONS)
    cli.add_argument("mode", choices=["analysis", "explore"])
    cli.add_argument("--resume", help="re-approve the same failed test plan by ID")
    args = cli.parse_args()
    run(args.name, args.mode, args.resume)
