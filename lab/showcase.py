"""Restore a private, editable copy of a recorded run. Opening it never executes a script."""

import json
import shutil
import tempfile
import zipfile
from pathlib import Path
from types import SimpleNamespace

from . import dataio, history

BUNDLES = Path(__file__).resolve().parents[1] / "examples"
CASES = {
    "penguins": "企鹅体重比较",
    "flights": "纽约航班延误",
    "bearing": "轴承振动信号",
    "grunfeld": "企业投资与固定效应",
}


# Display copy for the four archived runs. Their original operation titles were
# already truncated when recorded. Never re-label a user's new analysis.
CAPTIONS = {
    "penguins": ("哪种企鹅最重", ["分组算体重"]),
    "flights": (
        "航司延误对比",
        ["检查缺失", "匹配航司", "计算平均延误", "比较两端航司", "绘制延误图"],
    ),
    "bearing": ("两路振动对比", ["核对信号", "计算均方根与峰值", "绘制波形"]),
    "grunfeld": (
        "企业投资分析",
        [
            "检查主键",
            "核对面板覆盖",
            "整理建模数据",
            "合并回归",
            "估计固定效应",
            "比较回归系数",
            "组内去均值",
            "分解变异",
            "汇总局限",
        ],
    ),
}


def add_captions(info):
    record = info.get("showcase")
    if not record or record.get("key") not in CAPTIONS:
        return
    question, names = CAPTIONS[record["key"]]
    captions = {}
    for node in info["nodes"]:
        if node["id"] not in record.get("run_ids", []):
            continue
        captions[node["qid"]] = question
        for op, title in zip(node.get("ops", []), names):
            captions[op["id"]] = title
    record["captions"] = captions


def open_case(parent, key):
    if key not in CASES:
        raise ValueError("未知实测示例")
    parent.mkdir(parents=True, exist_ok=True)
    root = dataio.guard(parent, CASES[key])
    if root.exists():
        if not (root / ".workbench/history.sqlite").is_file():
            raise ValueError("示例所在的同名目录已存在，未覆盖。请先检查该目录。")
        saved = history.read_state(root / ".workbench/history.sqlite")
        if saved.get("showcase", {}).get("key") != key:
            raise ValueError("同名项目不是此示例，未覆盖。")
        return root
    bundle = BUNDLES / f"{key}.zip"
    if not bundle.is_file():
        raise ValueError("缺少实测示例包，请检查应用目录下的 examples 文件夹。")
    with tempfile.TemporaryDirectory(dir=parent) as tmp, zipfile.ZipFile(bundle) as archive:
        project = Path(tmp) / "project"
        project.mkdir()
        state = json.loads(archive.read("state.json"))
        if state["showcase"]["key"] != key or state["name"] != CASES[key]:
            raise ValueError("示例包与项目不匹配")
        for entry in archive.infolist():
            name = entry.filename
            if name == "state.json":
                continue
            if not (
                name in state["known"] or name.startswith(("分析结果/", ".workbench/checkpoints/"))
            ):
                raise ValueError("示例包包含未识别的文件")
            target = dataio.guard(project, name)
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(entry) as src, target.open("xb") as dest:
                shutil.copyfileobj(src, dest)
        for name, digest in state["known"].items():
            if dataio.sha(dataio.guard(project, name)) != digest:
                raise ValueError("示例数据与实测时不一致，未打开")
        history.store(
            SimpleNamespace(info=state, db=project / ".workbench/history.sqlite", readonly="")
        )
        project.rename(root)
    return root
