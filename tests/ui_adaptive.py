"""Exercise outline, confirmation, adoption, continuation and stage edits in the desktop UI."""

from pytest import MonkeyPatch

from lab import examples

from .path_fixtures import use_installed_runtime
from .ui_smoke import main


def reply(prompt, data):
    if "设计一个" in prompt:
        ctx = data["context"]
        if "stage" not in ctx:
            return {
                "outline": {
                    "goal": "检查试次并计算典型反应时间",
                    "stages": ["筛选试次", "估计中位数"],
                }
            }
        if not ctx["branch_decisions"]:
            return {
                "clarification": {
                    "question": "如何处理错误试次？",
                    "impact": "这会改变纳入的试次范围。",
                    "options": ["只分析正确试次"],
                }
            }
        title = ctx["stage"]["current"]["title"]
        return {
            "plan": {
                "name": title,
                "summary": "核对保留试次的反应时间",
                "focus": "典型反应时间",
                "cleaning": "仅正确试次",
                "steps": [{"title": title, "detail": title, "why": "确认样本范围及中心位置"}],
            }
        }
    if "Python 主体" in prompt:
        if data["context"]["stage"]["position"] == 1:
            return {
                "code": "kept=tables[0].loc[tables[0].correct==1].copy()\ncheckpoint(kept)\nmetrics['正确试次数']=len(kept)\nanswer='已筛选正确试次'"
            }
        return {
            "code": "metrics['中位数（毫秒）']=float(tables[0].rt_ms.median())\nanswer='已计算反应时间中位数'"
        }
    return {"interpretation": "已计算本阶段指标"}


def revise_reply(prompt, data):
    assert "设计一个" in prompt
    stage = data["context"]["stage"]
    assert stage["position"] == 3 and stage["revision"]
    assert len(stage["completed"]) == 2
    # Deliberately omit through. The application must preserve the stage boundary.
    return {
        "plan": {
            "name": "无截距固定效应",
            "summary": "为每家企业单独估计截距，再与合并回归对照。",
            "focus": "检验两种模型中企业价值和资本的斜率差异。",
            "cleaning": "沿用已核对的企业面板。",
            "steps": [
                {
                    "title": "拟合无截距回归",
                    "detail": "为每家企业生成虚拟变量，以 inv 为因变量，加入 value 和 capital，不另设截距或年份效应。",
                    "why": "保留所有企业水平，避免截距与虚拟变量共线。",
                },
                {
                    "title": "对照两模型斜率",
                    "detail": "与第二阶段的合并回归对照两个斜率及普通标准误。",
                    "why": "检查控制企业差异后斜率的变化。",
                },
            ],
        }
    }


def edit_prior_stage(page, bridge, tmp, shot):
    if "grunfeld" not in bridge._cfg.public()["available_cases"]:
        return
    bridge._agent.ask = revise_reply
    page.locator("header .brand").click()
    page.locator(".caseList").get_by_text("企业投资与固定效应", exact=True).click()
    page.locator(".historyTree").get_by_role("button", name="汇总局限", exact=True).click()
    page.locator("main .flowStep").nth(8).wait_for()
    project = bridge._p
    assert project.root.is_relative_to(tmp.resolve())
    fourth = project.node(project.info["current"])
    assert fourth["roadmap"]["index"] == 3
    # There is also a failed third stage. Only this branch's completed run is valid.
    third = project.node(fourth["roadmap"]["completed"][2]["run_id"])
    page.get_by_role("button", name="修改方案", exact=True).click()
    dialog = page.get_by_role("dialog")
    selector = dialog.get_by_label("修改阶段", exact=True)
    assert selector.input_value() == fourth["id"]
    selector.select_option(value=third["id"])
    dialog.locator("textarea").fill("用全部企业虚拟变量，不再单独加截距，保留斜率对照。")
    dialog.get_by_role("button", name="生成新方案", exact=True).click()
    changes = page.locator("main .planChanges")
    changes.get_by_text("仅重算第 3 阶段", exact=True).wait_for()
    preview = changes.inner_text()
    for label in ("仅重算第 3 阶段", "第 1–2 阶段", "200 行", "拟合无截距回归", "对照两模型斜率"):
        assert label in preview, preview
    proposal = project.node(project.info["current"])
    assert proposal["parent"] == third["id"]
    assert proposal["reuse_ref"]["run_id"] == third["roadmap"]["completed"][1]["run_id"]
    assert proposal["prefix"] == third["prefix"]
    assert third["status"] == fourth["status"] == "done"
    page.locator(".toast").wait_for(state="hidden")
    shot("stage-plan")
    changes.locator(".ruleDiff > summary").click()
    rules = changes.locator(".ruleDiff[open]")
    rules.wait_for()
    assert third["plan"]["steps"][0]["title"] in rules.inner_text()
    assert proposal["plan"]["steps"][0]["detail"] in rules.inner_text()
    shot("stage-rules")

    # Keep the original operation names and change only a confidence level by hand.
    page.locator(".historyTree").get_by_role("button", name="汇总局限", exact=True).click()
    page.locator("main .flowStep").nth(8).wait_for()
    page.get_by_role("button", name="修改方案", exact=True).click()
    selector.select_option(value=third["id"])
    dialog.get_by_role("button", name="手动修改", exact=True).click()
    dialog.locator(".planEditor nav").get_by_text(
        third["plan"]["steps"][0]["title"], exact=True
    ).click()
    rule = dialog.get_by_label("字段、计算规则和参数")
    original = rule.input_value()
    assert "95%" in original
    rule.fill(original.replace("95%", "90%"))
    dialog.get_by_role("button", name="另存为新草稿", exact=True).click()
    changes.get_by_text("仅重算第 3 阶段", exact=True).wait_for()
    assert "95% → 90%" in changes.inner_text()
    changes.locator(".ruleDiff > summary").click()
    assert changes.locator("mark").all_text_contents() == ["95%", "90%"]
    manual = project.node(project.info["current"])
    assert manual["parent"] == third["id"] and manual["reuse_ref"] == third["reuse_ref"]
    assert len(manual["diff"]["changes"]) == 1 and len(manual["diff"]["changed"]) == 2
    assert third["plan"]["steps"][0]["detail"] == original
    # Change only the final operation. The earlier operation of this stage
    # should now be reused too, including its named model output.
    page.locator(".historyTree").get_by_role("button", name="汇总局限", exact=True).click()
    page.locator("main .flowStep").nth(8).wait_for()
    page.get_by_role("button", name="修改方案", exact=True).click()
    selector.select_option(value=third["id"])
    dialog.get_by_role("button", name="手动修改", exact=True).click()
    dialog.locator(".planEditor nav").get_by_text(
        third["plan"]["steps"][1]["title"], exact=True
    ).click()
    rule.fill(rule.input_value() + "增加斜率差值的水平条形图。")
    dialog.get_by_role("button", name="另存为新草稿", exact=True).click()
    changes.get_by_text("第 3 阶段 · 只重算最后一步", exact=True).wait_for()
    assert "共 5 个操作" in changes.inner_text()
    assert page.locator("main .flowStep .reuseText").count() == 1
    assert "固定效应模型" not in changes.locator(".computeRow").inner_text()
    assert page.get_by_role("button", name="采纳并运行", exact=True).is_enabled()
    page.locator(".toast").wait_for(state="hidden")
    shot("intent-last-step")
    print("Stage revision UI passed")


def scenario(page, bridge, tmp, shot):
    root = tmp / "示例项目" / examples.DEMO_NAME
    root.mkdir(parents=True)
    examples.make(root)
    bridge._agent.ask = reply

    def click(name):
        page.get_by_text(name, exact=True).first.click()

    with MonkeyPatch.context() as patch:
        use_installed_runtime(patch, root)
        click("打开示例项目")
        page.locator(".questionBox textarea").fill("分析正确试次的典型反应时间")
        click("生成方案")
        page.get_by_text("细化第一阶段").wait_for()
        shot("adaptive-outline")
        click("细化第一阶段")
        click("只分析正确试次")
        shot("adaptive-confirm")
        click("确认并继续")
        click("采纳并运行")
        click("根据结果细化下一阶段")
        click("沿用此表，细化下一阶段")
        page.locator("main .roadmap").filter(has_text="估计中位数").wait_for()
        page.get_by_text("采纳并运行", exact=True).first.wait_for()
        shot("adaptive-stage")
        click("采纳并运行")
        page.get_by_text("重新运行", exact=True).first.wait_for()
        first, second = bridge._p.info["nodes"]
        assert first["status"] == second["status"] == "done"
        assert second["decisions"][0]["answer"] == "只分析正确试次"
        assert second["stage_parent"] == first["id"]
        assert second["result"]["metrics"]["中位数（毫秒）"] > 0
        shot("adaptive-complete")
        print("Adaptive UI passed")
    edit_prior_stage(page, bridge, tmp, shot)


if __name__ == "__main__":
    main(scenario)
