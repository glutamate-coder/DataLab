"""Build the offline examples from completed, isolated live_real runs, without any API calls."""

import json
import re
import zipfile
from pathlib import Path

from lab import history, showcase
from .live_real import ROOT, URLS, QUESTIONS

NOTES = {
    "penguins": (
        "Palmer Penguins · 344 条记录",
        "342 条体重有效。Gentoo 平均体重最高，约为 5,076 克。三个物种的样本量和平均值均经过独立复算。",
        "首次探索遇到连接超时。重新探索后，脚本自动修正一次并完成。",
    ),
    "flights": (
        "nycflights13 · 336,776 条航班记录，16 家航司",
        "关联航司后没有丢失航班。327,346 条到达延误记录有效，平均晚到 6.895 分钟。16 家航司的样本量、均值及图中数值均已复算。",
        "1,175 条记录有起飞时间却没有到达延误。仅凭这点无法确定取消或改道。探索指标里的速度单位应为英里/小时。",
    ),
    "bearing": (
        "CWRU 轴承数据中心 · 97.mat，正常基线",
        "两路信号各有 243,938 个采样点。按完整信号独立复算，驱动端均方根为 0.073764，风扇端为 0.084673。文件记录的转速为 1,796 rpm。",
        "模型接收变量目录。本机计算使用两路完整信号，图中只画前 300 点。首次设计移除了重复的 Plotly 依赖，运行时因中间结果格式不符而暂停。补充数据表要求后重新采纳方案。",
    ),
    "grunfeld": (
        "Grunfeld · 10 家企业，1935 至 1954 年",
        "企业固定效应下，value 和 capital 的斜率分别为 0.110124 和 0.310065。企业虚拟变量与组内去均值两种算法的斜率和普通标准误一致。",
        "第三阶段首次运行未读到前一阶段的回归指标。修复后重新采纳同一份方案，完成第三和第四阶段。失败记录也保留在历史中。",
    ),
}


def clean(text):
    # Retain tracebacks but remove temporary directories tied to a local account.
    return re.sub(
        r"[A-Za-z]:[\\/]+Users[\\/]+[^\\/]+[\\/]+AppData[\\/]+Local[\\/]+Temp[\\/]+DataLab-[\w-]+[\\/]+",
        "",
        text,
        flags=re.I,
    )


def read(path):
    return json.loads(path.read_text("utf8"))


def build(key):
    base = ROOT.resolve()
    case = base / "cases" / key
    logs = base / "logs"
    state = history.read_state(case / ".workbench/history.sqlite")
    latest = sorted(logs.glob(f"{key}-explore-*/suggestions.json"))[-1]
    facts = read(latest.with_name("facts.json"))
    nodes = state["nodes"]
    if any(n["question"] != QUESTIONS[key] for n in nodes) or nodes[-1]["status"] != "done":
        raise ValueError("只打包原始实测")
    for n in nodes:
        n.update(local_only=True)
        if "request_info" in n:
            n["request_info"].setdefault("record_scope", "summary")
        n.setdefault("code_record_scope", "summary")
    source, finding, note = NOTES[key]
    requests = []
    for path in sorted(logs.glob(f"{key}-*/requests.jsonl")):
        for line in path.read_text("utf8").splitlines():
            row = json.loads(line)
            assert not row["raw_records"]
            requests.append(dict(kind=path.parent.name.split("-")[1], **row))
    state.update(
        name=showcase.CASES[key],
        current=nodes[-1]["id"],
        showcase=dict(
            key=key,
            source=source,
            finding=finding,
            note=note,
            run_ids=[n["id"] for n in nodes],
            sources={name: URLS[Path(name).stem] for name in state["known"]},
            findings=facts,
            script=read(latest.with_name("script.json")),
            items=read(latest),
            requests=requests,
            model=nodes[-1].get("code_model") or nodes[-1]["plan_model"],
        ),
    )
    state["paths"]["selection"] = {}
    state["paths"]["folded"] = []
    files = [case / name for name in state["known"]]
    files.extend((case / ".workbench/checkpoints").glob("*.parquet"))
    for n in nodes:
        files.extend(f for f in (case / n["folder"]).rglob("*") if f.is_file())
    showcase.BUNDLES.mkdir(exist_ok=True)
    dest = showcase.BUNDLES / f"{key}.zip"
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as out:
        doc = clean(json.dumps(state, ensure_ascii=False, allow_nan=False))
        assert "AppData" not in doc and "OPENAI_API_KEY" not in doc
        json.loads(doc)
        out.writestr("state.json", doc)
        for file in sorted(files):
            data = file.read_bytes()
            if file.suffix not in (".parquet", ".xlsx", ".csv", ".mat"):
                data = clean(data.decode("utf8")).encode("utf8")
                assert b"AppData" not in data and b"OPENAI_API_KEY" not in data
            out.writestr(file.relative_to(case).as_posix(), data)
    print(dest, dest.stat().st_size)


if __name__ == "__main__":
    for name in showcase.CASES:
        build(name)
