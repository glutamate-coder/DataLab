"""Keep an unfinished investigation intact while navigating and recovering from service errors."""

import threading

from pytest import MonkeyPatch

from .path_fixtures import use_installed_runtime
from .scenarios import respond
from .ui_smoke import main


def project_notes(page, bridge, shot):
    area = page.get_by_role("region", name="项目知识")
    dialog = page.get_by_role("dialog")

    def click(container, label):
        container.get_by_role("button", name=label, exact=True).click()

    def add(text, title=""):
        click(area, "新增知识")
        assert dialog.get_by_role("button", name="保存知识").is_disabled()
        dialog.get_by_label("标题（选填）").fill(title)
        dialog.get_by_label("知识内容").fill(text)
        click(dialog, "保存知识")
        area.get_by_text(text, exact=True).wait_for()

    add("原始测量值以克为单位。", "体重单位")
    add("保留全部岛屿的记录。")
    search = area.get_by_role("searchbox")
    search.fill("体重")
    assert area.get_by_role("listitem").count() == 1
    click(area, "编辑")
    dialog.get_by_label("知识内容").fill("body_mass_g 的单位为克。")
    click(dialog, "保存知识")
    area.get_by_text("body_mass_g 的单位为克。").wait_for()
    search.fill("不存在")
    area.get_by_text("没有匹配的项目知识。").wait_for()
    search.fill("BODY_MASS_G")
    click(area, "删除")
    click(dialog, "取消")
    assert len(bridge._p.info["project_facts"]) == 2
    search.fill("")
    area.scroll_into_view_if_needed()
    shot("journey-project-notes")
    search.fill("单位")
    click(area, "删除")
    click(dialog, "确认删除")
    area.get_by_text("没有匹配的项目知识。").wait_for()
    search.fill("")
    assert area.get_by_role("listitem").count() == 1
    assert bridge._p.info["project_facts"][0]["answer"] == "保留全部岛屿的记录。"
    click(area, "删除")
    click(dialog, "确认删除")
    search.wait_for(state="hidden")
    assert not bridge._p.info["project_facts"]


def scenario(page, bridge, tmp, shot):
    page.set_default_timeout(10000)
    page.set_viewport_size({"width": 1340, "height": 820})
    check_failures = []

    def check(condition, description):
        if not condition:
            check_failures.append(description)
            print("FAIL", description, flush=True)

    def button(name):
        return page.get_by_role("button", name=name, exact=True).first

    def open_case(title):
        page.locator(".caseList").get_by_text(title, exact=True).click()
        page.locator("main .flowStep").last.wait_for()

    def home():
        page.locator("header .brand").click()
        page.locator(".caseList").wait_for()

    challenge = "请检查不同物种的分布是否会掩盖体重差异"
    note = "体重单位为克。核查重复采样，不删除合法重复观察。"
    reply = "如何解读这个检验的前提？"
    topic = "身长和体重是否相关？"
    entered, release = threading.Event(), threading.Event()
    asks = []

    def service(prompt, payload):
        if "结合用户草稿" in prompt:
            return {"text": "模拟整理后内容"}
        if "设计一个" in prompt and payload.get("question") == topic:
            return {
                "plan": {
                    "name": "体重与身长相关分析",
                    "summary": "核对可用字段并检查两项测量是否相关。",
                    "focus": "测量值之间的关系",
                    "cleaning": "仅使用两项读数均有效的记录",
                    "steps": [
                        {
                            "title": "核对测量字段",
                            "detail": "检查记录单位和缺失值。",
                            "why": "避免误用不同的测量单位。",
                        }
                    ],
                }
            }
        if (
            "设计一个" in prompt
            and payload.get("question") == challenge
            and not payload["context"]["branch_decisions"]
        ):
            return {
                "clarification": {
                    "question": "需要控制物种差异吗？",
                    "impact": "合并后可能掩盖物种差异",
                    "options": ["按物种分组", "合并整理"],
                }
            }
        if "追问分类" in prompt:
            asks.append(payload["text"])
            if len(asks) == 1:
                raise RuntimeError("模拟服务暂时不可用")
        if "items" in prompt and "findings" in payload:
            entered.set()
            assert release.wait(30)
            if payload.get("previous_questions"):
                raise RuntimeError("模拟推荐失败")
            return {
                "items": [{"question": topic, "fields": ["body_mass_g"], "evidence_ids": ["F1"]}]
            }
        return respond(prompt, payload)

    bridge._agent.ask = service
    with MonkeyPatch.context() as patch:
        use_installed_runtime(patch, tmp / "runtime-fixture")
        open_case("企鹅体重比较")
        box = page.locator(".questionBox textarea")
        background = page.locator("main textarea").first
        composer = page.locator(".composer textarea")
        button("项目概览").click()
        box.fill(challenge)
        button("项目背景").click()
        background.fill(note)
        project_notes(page, bridge, shot)
        check(background.input_value() == note, "编辑知识丢失背景草稿")
        check(not bridge._p.info["background"], "编辑知识提交了背景草稿")
        page.locator(".file button").first.click()
        page.locator("main .tableWrap").first.wait_for()
        button("项目背景").click()
        check(background.input_value() == note, "切换数据后未确认的背景消失")
        check(not bridge._p.info["background"], "未确认的背景提前用于项目")
        background.fill(note)
        button("AI 整理背景").click()
        button("恢复 AI 整理前的内容").wait_for()
        check(background.input_value() == "模拟整理后内容", "未显示整理结果")
        button("恢复 AI 整理前的内容").click()
        check(background.input_value() == note, "AI 整理前的草稿无法找回")
        button("确认并继续").click()
        check(box.input_value() == challenge, "确认背景清空了已经输入的问题")
        page.locator(".treeTarget").last.click()
        page.locator("main .flowStep").last.wait_for()
        composer.fill(reply)
        page.locator(".treeTarget").first.click()
        page.locator("main .flowStep").last.wait_for(state="hidden")
        check(composer.input_value() == "", "同一分支的其他步骤带出了草稿")
        page.locator(".treeTarget").last.click()
        page.locator("main .flowStep").last.wait_for()
        check(composer.input_value() == reply, "未找回原步骤追问")
        page.get_by_title("折叠助手", exact=True).click()
        composer.wait_for(state="hidden")
        page.get_by_title("展开助手", exact=True).click()
        check(composer.input_value() == reply, "收起助手丢失未发送文字")
        composer.fill(reply)
        page.locator(".botIntro").wait_for()
        page.locator(".composer .send").click()
        page.get_by_text("模拟服务暂时不可用", exact=False).first.wait_for()
        if button("知道了").count():
            button("知道了").click()
        check(composer.input_value() == reply, "失败追问无法恢复输入")
        composer.fill(reply)
        page.locator(".composer .send").click()
        page.get_by_text("测试答复", exact=True).first.wait_for()
        check(not page.locator(".botIntro").count(), "已开始对话后仍显示引导语")
        check(asks == [reply, reply] and not composer.input_value(), "重试后未清除已发送的追问")
        check(len(bridge._p.info["nodes"][0]["messages"]) == 2, "失败追问写入历史或重复发布")
        page.locator(".treeTarget").first.click()
        page.locator("main .flowStep").last.wait_for(state="hidden")
        page.get_by_role("button", name="回到提问位置", exact=False).first.click()
        page.locator("main .flowStep").last.wait_for()
        button("修改方案").click()
        button("手动修改").click()
        title = page.get_by_label("方案名称")
        original = title.input_value()
        title.fill("保留核对范围")
        page.keyboard.press("Escape")
        page.wait_for_timeout(150)
        check(bool(page.get_by_role("dialog").count()), "按 Escape 会直接丢弃修改")
        if page.get_by_role("dialog").count():
            button("继续编辑").click()
            check(title.input_value() == "保留核对范围", "确认框意外重置编辑内容")
            button("取消").click()
            button("放弃修改").click()
        button("修改方案").click()
        button("手动修改").click()
        check(title.input_value() == original, "放弃修改更改了历史")
        button("取消").click()
        button("项目概览").click()
        box.fill(challenge)
        try:
            button("帮我探索数据").click()
            page.locator("main .findings").first.wait_for()
            # A clean checkout must grant the sandbox read access to the fresh runtime once.
            page.wait_for_function(
                "document.body.innerText.includes('根据本机计算结果推荐问题')", timeout=90000
            )
            assert entered.is_set()
            home()
            open_case("纽约航班延误")
            button("项目概览").click()
            check(box.input_value() == "", "另一个项目中出现前一个项目的问题")
            check(not page.locator(".promptItem").count(), "另一个项目中出现前一个项目的建议")
        finally:
            release.set()
        page.wait_for_function("!document.body.innerText.includes('项运行中')")
        home()
        open_case("企鹅体重比较")
        button("项目概览").click()
        check(box.input_value() == challenge, "项目切换后原问题消失")
        if page.locator(".promptItem").count() == 0:
            page.wait_for_timeout(2400)
        check(bool(page.locator(".promptItem").count()), "项目切换后后台生成的建议丢失")
        if page.locator(".promptItem").count():
            button("换一批问题").click()
            page.get_by_text("模拟推荐失败", exact=False).first.wait_for()
            check(bool(page.locator(".promptItem").count()), "刷新建议失败后丢失上一批建议")
            if page.locator(".promptItem").count():
                page.locator(".promptItem").first.click()
                button("采纳并运行").wait_for()
                node = bridge._p.info["nodes"][-1]
                check(
                    node["question"] == topic and node.get("local_only"),
                    "恢复建议后未能从原数据生成方案",
                )
                check(
                    node.get("findings") and node.get("exploration_script"),
                    "恢复建议后未保留探索依据",
                )
        shot("journey-return")
        button("项目概览").click()
        check(box.input_value() == challenge, "采纳探索建议清除了原问题草稿")
        box.fill(challenge)
        button("生成方案").click()
        answer = page.get_by_placeholder("填写或修改答案")
        answer.fill("按物种和性别分组")
        check(not page.locator("main input[type=checkbox]").count(), "澄清问题仍能选择项目范围")
        button("稍后再答").click()
        box.wait_for()
        check(not box.input_value(), "提交后问题没有清空")
        page.locator(".pathDraft").filter(has_text="待答复").last.click()
        answer.wait_for()
        check(answer.input_value() == "按物种和性别分组", "稍后再答丢失输入")
        check(not bridge._p.info.get("project_facts"), "未确认的答案提前用于项目")
        button("确认并继续").click()
        button("采纳并运行").wait_for()
        decision = bridge._p.info["nodes"][-1]["decisions"][-1]
        check(
            decision["answer"] == "按物种和性别分组" and not bridge._p.info.get("project_facts"),
            "本次回答的适用范围不正确",
        )
    print("Journey checks complete", check_failures, flush=True)
    if check_failures:
        raise AssertionError(check_failures)


if __name__ == "__main__":
    main(scenario)
