"""Opt-in, billable, public-data exercise of the three bounded local exploration entry points."""

import argparse
import json
from pathlib import Path
import time
from unittest.mock import patch

import httpx

from lab import showcase
from lab.agent import Agent, Settings
from lab.project import Project


CASES = {
    "penguins": (
        "explore",
        "我想了解喙长与喙深的关系是否可能被分组误导。第一轮先只看整体关系，拿到结果后再决定第二轮如何按物种验证，依据真实的分组结果推荐后续问题。",
    ),
    "bearing": (
        "plan",
        "请先用本地探索逐轮核实 MAT 数据，再制定两路振动信号的对比方案。第一轮只检查两路长度、非有限值数和转速。看到实算结果后，如两路长度一致，再单独用下一轮计算两路未去均值的 RMS 和绝对峰值来判断是否要统一纵轴。不要假设采样率和单位，不做故障诊断。",
    ),
    "flights": (
        "chat",
        "只做临时核查，先本地实算延误超过 60 分钟的航班数和有效记录数，再依据实际结果，在第二轮核算排除这些航班后的平均到达延误和变化。每轮根据上一轮再决定，报告可核对的数字，不改变当前分析。",
    ),
}


def exercise(case, base, question=None, language="zh", *, reference=False):
    cfg = Settings()
    if not (cfg.v["enabled"] and cfg.v["model"]):
        raise RuntimeError("需要先启用测试模型。")
    mode, default = CASES[case]
    cfg.v.update(scope="summary", documents=False, document_images=False, language=language)
    base.mkdir(parents=True, exist_ok=False)
    project = Project(showcase.open_case(base / "cases", case), Agent(cfg))
    if reference:
        assert case == "flights"
        mode = "explore"
        # A deliberately created test definition, not a claim about an airline's policy.
        (project.root / "DelayRule.md").write_text(
            "In this test project, VioletDelay means recorded arr_delay strictly greater "
            "than 95 minutes. The denominator excludes missing arrival delays.",
            "utf8",
        )
        cfg.v["documents"] = True
        project.refresh()
        default = (
            "Check the project reference library for the definition of VioletDelay first, "
            "then use local scripts to measure its prevalence. Once you know that, "
            "check its impact on mean arrival delay in a second round and suggest a follow-up."
        )
    before = len(project.info["nodes"])
    prompt = question or default
    post = httpx.post
    calls = []

    def send(url, **kw):
        payload = kw["json"]["messages"][-1]["content"]
        assert isinstance(payload, str)

        def records(obj):
            if isinstance(obj, list):
                return any(map(records, obj))
            if not isinstance(obj, dict):
                return False
            return any(
                key in ("records", "sample", "_pictures") or records(v) for key, v in obj.items()
            )

        content = json.loads(payload)
        if records(content) or len(calls) >= 7:
            raise RuntimeError("测试请求含原始记录或超出轮次预算，已阻止发送。")
        resp = post(url, **kw)
        entry = dict(status=resp.status_code, raw_records=False, bytes=len(payload.encode()))
        if resp.is_success:
            response = resp.json()
            usage = response.get("usage", {})
            entry.update(
                model=response.get("model"),
                input=usage.get("prompt_tokens"),
                output=usage.get("completion_tokens"),
            )
        calls.append(entry)
        print(case, "request", len(calls), entry, flush=True)
        (base / "calls.json").write_text(json.dumps(calls, indent=2), "utf8")
        return resp

    def progress(stage, record):
        print(case, stage, flush=True)
        if record and record["rounds"]:
            (base / "progress.json").write_text(
                json.dumps(record, ensure_ascii=False, indent=2), "utf8"
            )

    with patch("httpx.post", side_effect=send):
        if mode == "explore":
            answer = project.suggest(direction=prompt, on_exploration=progress)
        elif mode == "plan":
            pending = project.register(project.begin_plan(prompt, summary_only=True))
            n = project.finish_plan(pending, publish=progress)
            project.persist()
            answer = n.get("plan")
        else:
            rid = project.info["current"]
            n = project.chat(rid, prompt, at=dict(run_id=rid, op_id=""), publish=progress)
            answer = n["messages"][-1]["text"]
    assert len(project.info["nodes"]) == before + (mode == "plan")
    result = next(iter(project.temporary.entries.values()), None)
    report = dict(
        mode=mode,
        question=prompt,
        answer=answer,
        exploration=result,
        requests=calls,
        initial_nodes=before,
    )
    (base / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), "utf8")
    print(
        "Verified no automatic analysis branches",
        case,
        "rounds",
        len((result or {}).get("rounds", [])),
        flush=True,
    )
    if result:
        for r in result["rounds"]:
            print([f["text"] for f in r["findings"]], flush=True)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=CASES)
    parser.add_argument("--language", default="zh", choices=["zh", "en"])
    parser.add_argument("--question")
    parser.add_argument("--reference", action="store_true")
    args = parser.parse_args()
    folder = Path(".local/multi-real") / f"{args.case}-{time.time_ns()}"
    print(folder, flush=True)
    exercise(args.case, folder, args.question, args.language, reference=args.reference)
