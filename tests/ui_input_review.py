"""Review exact sample rows locally, then grant one direct planning call only."""

import json

import numpy as np
from scipy.io import savemat

from lab import adaptive
from lab.project import Project

from .ui_smoke import main


def scenario(page, bridge, tmp, shot):
    agent = bridge._agent
    # Simulate a leftover preference from an older installation. It does not grant access.
    agent.cfg.v.update(enabled=True, scope="full", documents=False)
    page.reload()
    root = tmp / "设备运行分析"
    root.mkdir()
    (root / "log.csv").write_text(
        "设备,工况\nPrivateRecord1,早班\nPrivateRecord2,中班\nPrivateRecord3,晚班\n",
        encoding="utf8",
    )
    (root / "trace.csv").write_text(
        "Sensor,value\n" + "".join(f"SensorRow{i},{i}\n" for i in range(1, 13)), encoding="utf8"
    )
    (root / "empty.csv").write_text("id,reading\n", encoding="utf8")
    (root / "wide.csv").write_text(
        ",".join(f"sensor_{i}" for i in range(80)) + "\n" + ",".join(map(str, range(80))) + "\n",
        encoding="utf8",
    )
    savemat(
        root / "sample.mat",
        {"vibration": np.arange(120398, 120638).reshape(120, 2), "rpm": np.ones(120)},
    )
    p = Project(root, agent)
    p.info["selected"] = [
        {"path": "log.csv", "key": ""},
        {"path": "sample.mat", "key": "vibration"},
        {"path": "trace.csv", "key": ""},
    ]
    p.persist()
    calls, contexts, submissions = [], [], []
    dispatch = bridge._dispatch

    def trace(action, args):
        if action == "context":
            contexts.append(args.get("preview_sample", False))
        elif action == "design":
            submissions.append(set(args))
        return dispatch(action, args)

    def check(instruction, data):
        calls.append(data)
        adaptive.request_audit.set({"record_scope": data["context"]["record_scope"]})
        return {
            "plan": {
                "name": "分组检查",
                "summary": "核对设备数据",
                "focus": "设备运行",
                "cleaning": "原始数据",
                "steps": [
                    {"title": "检查采样长度", "detail": "按变量查看长度", "why": "核对记录范围"}
                ],
            }
        }

    agent.ask = check
    bridge._dispatch = trace
    bridge._choose = lambda *a, **kw: [str(root)]
    page.set_default_timeout(10000)
    page.set_viewport_size({"width": 1240, "height": 740})
    page.get_by_text("打开已有文件夹", exact=True).click()
    box = page.locator(".questionBox textarea")
    modal = page.get_by_role("dialog")
    open_review = page.get_by_role("button", name="预览模型输入", exact=True)
    preview_sample = modal.get_by_role("button", name="查看本次样例", exact=True)
    confirm_sample = modal.get_by_role("button", name="仅本次附带样例，生成方案", exact=True)
    summary_only = modal.get_by_role("button", name="仅用摘要，生成方案", exact=True)
    raw = modal.get_by_text("查看本次预览的完整内容")

    def inspect_json():
        raw.click()
        payload = json.loads(modal.locator("pre").inner_text())
        assert "sample_token" not in payload and "120398" not in str(payload)
        assert "records" not in payload["datasets"][1]
        raw.click()
        return payload

    def plan_ready(count, scope):
        page.get_by_text("采纳并运行", exact=True).wait_for()
        assert len(calls) == count and len(submissions) == count
        payload = calls[-1]
        assert "120398" not in str(payload) and "sample_token" not in str(payload)
        assert payload["context"]["record_scope"] == scope
        if scope == "summary":
            assert "sample_token" not in submissions[-1]
            assert all("records" not in d for d in payload["context"]["datasets"])
            assert "PrivateRecord" not in str(payload) and "SensorRow" not in str(payload)
            assert bridge._p.info["nodes"][-1]["local_only"]
        else:
            assert submissions[-1] == {"sample_token", "question", "instance"}
        page.locator("main .researchInfo > summary").click()
        page.locator("main .researchInfo").get_by_text(
            "摘要和前 8 行样例" if scope == "sample" else "结构与统计摘要", exact=False
        ).first.wait_for()
        page.get_by_role("button", name="项目概览", exact=True).click()
        box.wait_for()

    def toggle(name):
        checkbox = page.locator("main .source").filter(has_text=name).locator("input")
        checkbox.click()
        page.wait_for_function("() => !document.querySelector('.overlay')")

    box.fill("设备数据有哪些信号？")
    page.get_by_text("默认仅字段与统计摘要", exact=True).wait_for()
    assert not calls and not contexts
    open_review.click()
    modal.get_by_text("只发结构", exact=True).wait_for()
    assert modal.get_by_text("不附加记录", exact=True).count() == 2
    assert "发给模型" in modal.inner_text() and "留在本机" in modal.inner_text()
    assert "参考资料原文共享已关闭" in modal.inner_text()
    assert modal.locator("pre").count() == 0
    assert "PrivateRecord" not in modal.inner_text() and not confirm_sample.count()
    modal.get_by_text("变量目录").click()
    assert "120 × 2" in modal.inner_text() and "rpm" in modal.inner_text()
    assert summary_only.bounding_box()["y"] < 260
    assert "PrivateRecord" not in str(inspect_json())
    shot("input-review")
    page.keyboard.press("Escape")
    modal.wait_for(state="hidden")
    page.keyboard.press("Enter")
    preview_sample.wait_for()
    assert contexts == [False, False]
    preview_sample.click()
    confirm_sample.wait_for()
    assert contexts == [False, False, True] and not calls
    assert modal.locator(".localSampleRows").count() == 2
    assert modal.locator(".localSampleRows tbody tr").count() == 11
    for text in ("样例 3 行", "样例 8 行", "PrivateRecord3", "SensorRow8"):
        assert text in modal.inner_text()
    assert "SensorRow9" not in modal.inner_text()
    preview = inspect_json()
    assert preview["datasets"][0]["records"][2]["设备"] == "PrivateRecord3"
    assert len(preview["datasets"][2]["records"]) == 8
    assert bridge._sample_preview.token not in str(preview)
    modal.get_by_role("button", name="取消", exact=True).click()
    preview_sample.wait_for()
    assert "PrivateRecord" not in modal.inner_text() and not confirm_sample.count()
    assert contexts == [False, False, True] and not calls
    summary_only.click()
    plan_ready(1, "summary")

    # Escape from a sample preview, change the question and submit directly. No grant survives.
    box.fill("第一次查看")
    open_review.click()
    preview_sample.click()
    confirm_sample.wait_for()
    page.keyboard.press("Escape")
    modal.wait_for(state="hidden")
    box.fill("第二次直接询问")
    page.get_by_role("button", name="生成方案", exact=True).click()
    plan_ready(2, "summary")
    assert contexts == [False, False, True, False, True]

    box.fill("只在这个问题查看样例")
    open_review.click()
    preview_sample.click()
    confirm_sample.wait_for()
    assert len(calls) == 2
    shot("input-sample")
    confirm_sample.click()
    plan_ready(3, "sample")
    assert [d.get("records") for d in calls[2]["context"]["datasets"]] == [
        d.get("records") for d in preview["datasets"]
    ]
    box.fill("新问题继续只用摘要")
    box.press("Control+Enter")
    plan_ready(4, "summary")
    assert agent.cfg.v["scope"] == "full"

    box.fill("")
    open_review.click()
    modal.wait_for()
    assert not preview_sample.count() and not confirm_sample.count()
    page.keyboard.press("Escape")
    box.fill("核对采样率")
    toggle("log.csv")
    toggle("trace.csv")
    page.get_by_text("数组和媒体只发结构", exact=True).wait_for()
    open_review.click()
    modal.get_by_text("只发结构", exact=True).wait_for()
    assert not preview_sample.count() and not confirm_sample.count()
    page.keyboard.press("Escape")
    toggle("empty.csv")
    open_review.click()
    preview_sample.click()
    modal.get_by_role("alert").wait_for()
    assert not confirm_sample.count() and len(calls) == 4
    page.keyboard.press("Escape")
    toggle("empty.csv")
    toggle("wide.csv")
    agent.cfg.v.update(documents=True, document_images=True, scope="summary")
    page.reload()
    page.get_by_text("打开已有文件夹", exact=True).click()
    page.get_by_role("button", name="项目概览", exact=True).click()
    box.fill("检查 sensor_79")
    page.set_viewport_size({"width": 820, "height": 580})
    open_review.click()
    modal.get_by_text("查看随附字段与类型", exact=True).wait_for()
    assert "80 个字段" in modal.inner_text() and "按需查阅其余字段" in modal.inner_text()
    assert "探索时仅按需发送相关文字，不附带图片" in modal.inner_text()
    assert "相同副本" in modal.inner_text()
    shot("input-wide")
    preview_sample.click()
    confirm_sample.wait_for()
    assert "样例包含 80 列" in modal.inner_text()
    assert modal.locator(".localSampleRows th").count() == 80
    assert modal.locator(".localSampleRows td").last.inner_text() == "79"
    assert modal.evaluate("(e) => e.scrollWidth <= e.clientWidth + 1")
    assert len(calls) == 4
    print("Local-only review, exact rows, single-use approval, cancel and default summary passed.")


if __name__ == "__main__":
    main(scenario)
