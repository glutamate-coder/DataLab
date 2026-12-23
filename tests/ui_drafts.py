"""Interrupt the real UI, re-open its project, then test private and unsaved exit paths."""

from unittest.mock import Mock

from lab import drafts

from .ui_smoke import main


def scenario(page, bridge, tmp, shot):
    page.set_default_timeout(8000)
    page.set_viewport_size({"width": 1340, "height": 820})
    bridge._agent.cfg.v["enabled"] = False
    bridge._agent.ask = Mock(side_effect=AssertionError("No model calls"))
    bridge._closing = Mock()
    bridge._closing.finish.return_value = True

    def button(name):
        return page.get_by_role("button", name=name, exact=True).first

    def open_project():
        page.locator(".caseList").get_by_text("企鹅体重比较", exact=True).click()
        page.locator("main .flowStep").last.wait_for()

    def saved(count):
        page.locator("footer").get_by_text(f"本机草稿 · {count} 份").wait_for()

    def close(token):
        assert page.evaluate("t => window.dataLabClose(t)", token)

    def start_again():
        # Simulate a process exit by dropping the cached project and its entire browser state.
        bridge._p = None
        page.reload()
        open_project()

    case = "体重是否存在跨物种偏差？"
    note = "成年个体，体重单位克，未确认"
    comment = "请进一步解释物种内差异"
    plan_name = "保留三个物种的未完成草稿"
    composer = page.locator(".composer textarea")
    question = page.locator(".questionBox textarea")
    background = page.locator("main textarea").first
    open_project()
    button("项目概览").click()
    question.fill(case)
    button("项目背景").click()
    background.fill(note)
    page.locator(".treeTarget").last.click()
    page.locator("main .flowStep").last.wait_for()
    composer.fill(comment)
    button("修改方案").click()
    page.get_by_label("方案名称").fill(plan_name)
    saved(4)
    project = bridge._p
    assert not project.info["background"] and not project.info["nodes"][0]["messages"]
    raw = drafts._file(project).read_bytes()
    for s in (case, note, comment, plan_name):
        assert s.encode() not in raw and s.encode() not in project.db.read_bytes()
    start_again()
    saved(4)
    assert composer.input_value() == comment
    page.locator("footer").get_by_title("管理未提交草稿与本机恢复设置").click()
    shot("draft-recovery")
    page.get_by_text("方案修改", exact=False).first.locator("..").get_by_role(
        "button", name="继续编辑"
    ).click()
    assert page.get_by_label("方案名称").input_value() == plan_name
    button("取消").click()
    button("放弃修改").click()
    saved(3)
    button("项目背景").click()
    assert background.input_value() == note
    button("项目概览").click()
    assert question.input_value() == case
    question.fill("关闭前最后一次输入")
    close("flush")
    page.wait_for_timeout(260)
    bridge._closing.finish.assert_called_once_with("flush")
    assert drafts.read(bridge._p)["entries"]['["question"]'] == "关闭前最后一次输入"
    page.locator("footer").get_by_title("管理未提交草稿与本机恢复设置").click()
    page.get_by_label("在此项目保留本机草稿").click()
    button("关闭恢复").click()
    page.get_by_role("dialog").get_by_title("关闭", exact=True).click()
    page.locator("footer").get_by_text("仅当前窗口", exact=False).wait_for()
    assert drafts.read(bridge._p)["entries"] == {}
    assert question.input_value() == "关闭前最后一次输入"
    close("cancel")
    button("返回编辑").click()
    assert bridge._closing.finish.call_count == 1
    close("save")
    button("开启恢复并保留后退出").click()
    page.wait_for_timeout(260)
    bridge._closing.finish.assert_called_with("save")
    start_again()
    saved(3)
    button("项目概览").click()
    assert question.input_value() == "关闭前最后一次输入"
    other = drafts.read(bridge._p)
    drafts.save(
        bridge._p, {"revision": other["revision"], "entries": {'["question"]': "另一个窗口的草稿"}}
    )
    question.fill("存在冲突时的输入")
    page.locator("footer").get_by_text("草稿未同步", exact=False).wait_for()
    close("conflict")
    button("返回编辑").click()
    assert question.input_value() == "存在冲突时的输入"
    close("discard")
    button("放弃未保存内容并退出").click()
    page.wait_for_timeout(180)
    bridge._closing.finish.assert_called_with("discard")
    start_again()
    button("项目概览").click()
    assert question.input_value() == "另一个窗口的草稿"
    # Persist exactly the reservation state left by an interruption during plan generation.
    bridge._agent.cfg.v["enabled"] = True
    pending = bridge._p.register(bridge._p.begin_plan("中断时尚未生成的方案"))
    bridge._agent.cfg.v["enabled"] = False
    bridge._p = None
    page.reload()
    page.locator(".caseList").get_by_text("企鹅体重比较", exact=True).click()
    button("重新生成方案").wait_for()
    assert bridge._p.node(pending["id"])["status"] == "failed"
    assert "中断时尚未生成的方案" in page.locator("main").inner_text()
    assert "意外中断" in page.locator("main").inner_text()
    assert not bridge._agent.ask.called
    print("Draft recovery and interruption scenarios passed")


if __name__ == "__main__":
    main(scenario)
