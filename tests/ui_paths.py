"""Exercise branch navigation and recovery in a temporary project folder."""

import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import sync_playwright

from . import scenarios
from .test_selection import fixture
from .test_workflow import calculate, select
from .ui_smoke import accept_notice


@patch.dict(os.environ, DATALAB_DISABLE_UPDATE_CHECK="1")
def main():
    dist = Path("ui/dist").resolve()
    assert dist.is_dir()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, sync_playwright() as pw:
        bridge = scenarios.scripted_bridge(Path(tmp), desktop=True)
        root = Path(tmp) / "trials"
        root.mkdir()
        fixture(root)
        bridge._choose = lambda mode, **kw: [
            str(Path(tmp) / kw["save_filename"] if "save_filename" in kw else root)
        ]
        browser = pw.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(viewport=dict(width=1440, height=910))
        page.set_default_timeout(30000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: print("console", m.text[:170]) if m.type == "error" else None)
        page.expose_function("callPython", bridge.call)
        page.expose_function("readPulse", bridge.pulse)
        page.expose_function("cancelRun", bridge.cancel)
        page.add_init_script(
            "window.pywebview={api:{call:window.callPython,pulse:window.readPulse,cancel:window.cancelRun}}"
        )

        def serve(route):
            name = route.request.url.split("localhost/")[1]
            file = dist / (name or "index.html")
            if file.is_file() and file.resolve().is_relative_to(dist):
                route.fulfill(path=file)
            else:
                route.abort()

        page.route("http://localhost/**", serve)

        page.goto("http://localhost/")
        accept_notice(page)
        page.get_by_role("button", name="打开已有文件夹", exact=True).click()
        page.locator(".historyTree").get_by_role("button", name="正确", exact=True).click(
            timeout=6000
        )
        page.locator(".context").filter(has_text="正确").wait_for(timeout=4000)
        page.locator('main [data-step="正确"]').wait_for(timeout=4000)
        assert page.locator(".tabs button").all_inner_texts() == ["分析流程", "数据"]
        assert not page.locator("main").get_by_text("仅在末端显示").count()
        page.locator(".historyTree").get_by_role("button", name="折叠 均值").press("Enter")
        page.locator(".historyTree").get_by_role("button", name="展开 均值").wait_for(timeout=3000)
        assert (
            page.locator(".historyTree").get_by_role("button", name="检验", exact=True).count() == 1
        )
        tree = page.locator(".historyTree")

        def menu(target, name):
            # Scroll first: scrolling the history pane itself closes any open context menu.
            target.scroll_into_view_if_needed()
            target.click(button="right")
            page.get_by_role("menuitem", name=name, exact=True).click(timeout=3000)

        def restore():
            page.get_by_role("button", name="项目回收站").click(timeout=3000)
            page.get_by_role("button", name="恢复", exact=True).first.click()
            page.get_by_role("dialog").wait_for(state="hidden")

        confirm = page.get_by_role("button", name="移入回收站", exact=True)
        mean = tree.get_by_role("button", name="均值", exact=True)
        median = tree.get_by_role("button", name="中位数", exact=True)
        menu(mean, "删除此分支")
        page.get_by_role("button", name="取消", exact=True).click()
        assert mean.is_visible() and median.is_visible()
        tree.get_by_role("checkbox", name="比较 均值", exact=True).check()
        menu(mean, "删除此分支")
        confirm.click()
        mean.wait_for(state="detached", timeout=3000)
        assert (
            median.is_visible() and tree.get_by_role("button", name="正确", exact=True).is_visible()
        )
        assert "0 已选" in page.locator(".compareButton").inner_text()
        assert page.locator(".context").inner_text().endswith("正确")
        restore()
        mean.wait_for(timeout=3000)
        menu(tree.locator(".treeQuestion"), "删除整个问题")
        confirm.wait_for(timeout=3000)
        assert page.get_by_role("dialog").locator(".historyEntry").count() == 3
        confirm.click()
        tree.locator(".treeQuestion").wait_for(state="detached", timeout=3000)
        restore()
        mean.wait_for(timeout=3000)
        for box in page.locator('.historyTree input[type="checkbox"]').all()[:3]:
            box.check()
        page.get_by_text("比较分支").click()
        page.get_by_text("比较 3 条路径").wait_for(timeout=4000)
        assert page.locator(".pathCompare tr").first.locator("td").count() == 3
        page.get_by_text("返回流程").click()
        tree.get_by_role("button", name="正确", exact=True).click()
        page.locator(".context").filter(has_text="正确").wait_for(timeout=4000)
        page.locator('main [data-step="正确"]').wait_for(timeout=3000)
        assert page.locator(".context").inner_text().endswith("正确")
        assert not page.locator("main").get_by_text("仅在末端显示").count()
        # Inspect published evidence while the final operation fails in the sandbox.
        from pytest import MonkeyPatch

        from .path_fixtures import use_installed_runtime

        with MonkeyPatch.context() as patch:
            use_installed_runtime(patch, root)
            original = scenarios.source_block
            patch.setattr(
                scenarios,
                "source_block",
                lambda op: (
                    original(op) + "\nprint('print(third)')\nprint(third)"
                    if op["kind"] == "ttest"
                    else original(op)
                ),
            )
            page.get_by_text("新建分析问题", exact=True).click()
            page.get_by_text("帮我探索数据", exact=True).click()
            page.get_by_text("提示是否缩短了反应时间").first.click()
            page.get_by_text("采纳并运行", exact=True).click()
            try:
                page.locator("main .warning").filter(has_text="NameError").first.wait_for(
                    timeout=60000
                )
            except Exception:
                print(
                    page.locator("body").inner_text()[-900:],
                    errors,
                    bridge._p.info["nodes"][-1].get("error"),
                )
                raise
            assert page.locator("main .outputPreview").count() == 2
            assert page.locator("main .number.complete").count() == 2
            failed = bridge._p.info["nodes"][-1]
            assert failed["retry_count"] == 2 and len(failed["code_attempts"]) == 1
            page.get_by_role("button", name="查看运行记录", exact=True).click()
            log = page.get_by_role("dialog").inner_text()
            assert "NameError" in log and "Traceback" not in log and "print(third)" not in log
            page.keyboard.press("Escape")
            patch.setattr(scenarios, "source_block", original)
            page.get_by_role("button", name="让 AI 修复并重试", exact=True).click(timeout=3500)
            page.locator("main .answer").first.wait_for(timeout=60000)
            fixed = bridge._p.info["nodes"][-1]
            assert fixed["status"] == "done" and failed["status"] == "failed"
            assert fixed["branch"] == failed["branch"] and fixed["serial"] == 2
            assert not page.locator("main .warning").filter(has_text="third").count()
        with MonkeyPatch.context() as patch:
            use_installed_runtime(patch, root)
            p = bridge._p
            select(p, 1)

            def script(op):
                if op["kind"] == "reverse":
                    return (
                        original(op)
                        + "\ncheckpoint(df, 'other')\ntable('原始计分表',df)\n"
                        + "chart('原始计分图',[dict(type='pie',labels=['A','B'],values=[1,2],hole=0.42,"
                        + "marker=dict(colors=['#008888','#eeeeee']))],layout=dict(showlegend=False))"
                    )
                if op["kind"] == "alpha":
                    return (
                        original(op)
                        + "\ntable('子表',df)\nchart('子图',[dict(type='bar',x=['B'],y=[2])])"
                    )
                return original(op)

            patch.setattr(scenarios, "source_block", script)
            survey = p.draft("量表问卷")
            calculate(p, survey)
            reverse = survey["ops"][0]["id"]
            ref = dict(run_id=survey["id"], op_id=reverse, port="other")
            child = p.draft("量表问卷", "反向后只计算信度", survey["id"], True, ref=ref)
            calculate(p, child)

            def reopen():
                page.reload()
                page.locator("button.recent").filter(has_text=str(root)).click()
                page.locator(".historyTree").wait_for()
                return bridge._p

            p = reopen()

            def choose(title):
                page.locator(".historyTree").get_by_role("button", name=title, exact=True).click()
                page.locator(".context").get_by_text(title, exact=False).wait_for(timeout=3000)

            def ask(text):
                before = page.locator(".bubble.assistant").count()
                page.locator(".composer textarea").fill(text)
                page.locator(".composer .send").click()
                page.locator(".bubble.assistant").nth(before).wait_for(timeout=5000)

            choose("计算信度")
            choose("反向计分")
            assert page.locator("main .chart > .sectionTitle h3").all_inner_texts() == [
                "原始计分图"
            ]
            page.locator(".pielayer .slice").first.wait_for(timeout=8000)
            assert page.locator(".plot").evaluate(
                "el => el.data[0].hole === 0.42 && !el.layout.showlegend && el.data[0].marker.colors[0] === '#008888'"
            )
            assert not page.locator(".chart select").count()
            menu(tree.get_by_role("button", name="反向计分", exact=True), "从此分支新建分析")
            dialog = page.get_by_role("dialog")
            dialog.get_by_label("选择输出表").select_option("other")
            dialog.locator("textarea").fill("从反向计分后计算信度")
            dialog.get_by_text("生成新方案", exact=True).click()
            page.get_by_text("采纳并运行", exact=True).wait_for(timeout=6000)
            branch = p.info["nodes"][-1]
            assert branch["parent"] == child["id"] and branch["reuse_ref"]["port"] == "other"
            assert branch["origin_at"]["op_id"] == reverse
            page.get_by_text("取消提案", exact=True).click()
            choose("反向计分")
            assert "原始计分表" in page.locator("main").inner_text()
            assert "子表" not in page.locator("main").inner_text()
            ask("这里影响了哪些结果")
            msg = p.node(child["id"])["messages"][-1]
            assert msg["at"]["op_id"] == reverse and msg["references"]
            before = len(p.info["nodes"])
            ask("保存这里的数据")
            page.get_by_text("另存数据", exact=True).last.click()
            page.get_by_text("选择保存位置", exact=True).wait_for(timeout=5000)
            page.get_by_text("取消", exact=True).last.click()
            assert len(p.info["nodes"]) == before
            ask("在反向计分之后检查信度")
            page.get_by_text("查看新方案", exact=True).last.click()
            page.get_by_text("从中间结果继续", exact=True).wait_for(timeout=5000)
            page.locator("select").filter(has_text="other").last.select_option("other")

            def fail_plan(*args):
                raise ValueError("测试重试")

            with MonkeyPatch.context() as failing:
                failing.setattr(scenarios, "local_plan", fail_plan)
                page.get_by_role("button", name="继续", exact=True).last.click()
                page.get_by_text("重新生成方案", exact=True).wait_for(timeout=5000)
            page.get_by_text("重新生成方案", exact=True).click()
            page.get_by_text("采纳并运行", exact=True).wait_for(timeout=6000)
            d = p.info["nodes"][-1]
            assert d["reuse_ref"]["port"] == "other" and d["origin_at"]["op_id"] == reverse
            # Remove the first version, then inspect a shared figure via the surviving run.
            survey_tree = tree.locator(".treeQuestion").filter(has_text=survey["qid"]).locator("..")
            survey_tree.get_by_role("combobox").first.select_option(survey["id"])
            page.locator("main").get_by_text("分析输入", exact=True).wait_for(timeout=3000)
            assert survey_tree.get_by_role("combobox").first.input_value() == survey["id"]
            menu(survey_tree.get_by_role("button", name="反向计分", exact=True), "删除这次分析")
            confirm.wait_for(timeout=3000)
            assert page.get_by_role("dialog").locator(".historyEntry").count() == 1
            confirm.click()
            confirm.wait_for(state="detached")
            assert survey["id"] not in {n["id"] for n in p.info["nodes"]}
            choose("反向计分")
            page.locator("main .chart > .sectionTitle h3").filter(has_text="原始计分图").wait_for(
                timeout=3000
            )
            assert "原始计分表" in page.locator("main").inner_text()
            assert "子表" not in page.locator("main").inner_text()
            page.get_by_role("button", name="项目回收站").click(timeout=3000)
            page.get_by_role("button", name="彻底删除", exact=True).click(timeout=3000)
            page.get_by_text("确认彻底删除", exact=True).wait_for(timeout=3000)
            assert "analysis.py" in page.get_by_role("dialog").text_content()
            page.get_by_role("button", name="取消", exact=True).click()
            assert (p.folder(survey) / "analysis.py").exists()
            page.get_by_role("button", name="彻底删除", exact=True).click(timeout=3000)
            page.get_by_role("button", name="确认彻底删除", exact=True).click()
            page.get_by_role("dialog").wait_for(state="hidden")
            assert not (p.folder(survey) / "analysis.py").exists()
            assert not p.info["trash"]
            assert (p.folder(survey) / "tables/table_1.csv").exists()
            p = reopen()
            choose("反向计分")
            page.locator("main .chart > .sectionTitle h3").filter(has_text="原始计分图").wait_for(
                timeout=3000
            )
            assert "原始计分表" in page.locator("main").inner_text()
            # Without a fork, the combined score step can be split and merged through chat.
            from .path_fixtures import project

            p = project(root)
            select(p, 1)
            other = p.draft("第二个量表问题")
            calculate(p, other)
            p = reopen()
            before = len(p.info["nodes"])
            ask("拆开反向计分与总分")
            page.get_by_text("确认调整显示", exact=True).last.click()
            new_tree = page.locator(".historyTree > div").last
            new_tree.get_by_role("button", name="计算量表总分", exact=True).click(timeout=3000)
            page.locator(".context").get_by_text("计算量表总分", exact=False).wait_for(timeout=3000)
            ask("与上一步合并")
            page.get_by_text("确认调整显示", exact=True).last.click()
            new_tree.get_by_role("button", name="反向计分与总分", exact=True).wait_for(timeout=4000)
            assert len(p.info["nodes"]) == before
            # Renumbering must affect all visible labels without retargeting a history action.
            numbers = tree.locator(".treeQuestion b")
            assert numbers.all_inner_texts() == ["Q01", "Q02", "Q03", "Q04"]
            original_path = p.folder(other)
            menu(tree.locator(".treeQuestion").first, "删除整个问题")
            confirm.click()
            page.get_by_role("dialog").wait_for(state="hidden")
            assert numbers.all_inner_texts() == ["Q01", "Q02", "Q03"]
            assert page.locator("main .qid").inner_text() == "Q03"
            assert page.locator(".context").inner_text().startswith("Q03 /")
            assert numbers.last.get_attribute("title") == "固定 ID Q04"
            assert p.node(other["id"])["qid"] == "Q04"
            assert p.folder(other) == original_path and original_path.is_dir()
            menu(new_tree.locator(".treeTarget").last, "从此分支新建分析")
            assert page.get_by_role("dialog").locator("h3").inner_text().startswith("Q03 ·")
            page.get_by_role("dialog").get_by_title("关闭").click()
            menu(tree.locator(".treeQuestion").last, "删除整个问题")
            assert "Q03 · 第二个量表问题" in page.get_by_role("dialog").inner_text()
            confirm.click()
            page.get_by_role("dialog").wait_for(state="hidden")
            assert numbers.all_inner_texts() == ["Q01", "Q02"]
            assert p.info["trash"][0]["qid"] == "Q04"
            assert p.node(child["id"])["qid"] == "Q03"
            restore()
            page.get_by_text("新建分析问题", exact=True).click()
            page.locator(".questionBox textarea").fill("新增问题")
            page.get_by_role("button", name="生成方案", exact=True).click()
            page.get_by_text("采纳并运行", exact=True).wait_for(timeout=6000)
            new_id = p.info["nodes"][-1]["id"]
            assert p.node(new_id)["qid"] == "Q05"
            assert numbers.all_inner_texts() == ["Q01", "Q02", "Q03", "Q04"]
            assert page.locator("main .qid").inner_text() == "Q04"
            page.locator(".taskButton").click()
            page.locator(".finishedRow").filter(has_text="Q04 ·").first.wait_for(timeout=5000)
            page.get_by_role("dialog").get_by_title("关闭").click()
            restore()
            assert numbers.all_inner_texts() == ["Q01", "Q02", "Q03", "Q04", "Q05"]
            assert page.locator("main .qid").inner_text() == "Q05"
            assert p.info["current"] == new_id
        assert not errors, errors
        browser.close()
        print("Path UI passed")


if __name__ == "__main__":
    main()
