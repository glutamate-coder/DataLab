"""End-to-end smoke test against the real bridge in a disposable project."""

import os
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import sync_playwright

from .scenarios import make_trials, scripted_bridge


def accept_notice(page):
    notice = page.locator(".usageNotice")
    notice.get_by_role("checkbox").check()
    notice.get_by_role("button", name="同意并继续").click()
    notice.wait_for(state="hidden")


def open_trials(page, bridge, tmp):
    root = tmp / "trials"
    if not root.exists():
        make_trials(root)
    button = "Open folder" if page.locator("html").get_attribute("lang") == "en" else "打开已有文件夹"
    with patch.object(bridge, "_choose", return_value=[str(root)]):
        page.get_by_role("button", name=button, exact=True).first.click()
        page.locator("header .env").wait_for()
    assert bridge._p.root == root
    return root


@patch.dict(os.environ, DATALAB_DISABLE_UPDATE_CHECK="1")
def main(scenario=None):
    dist = Path("ui/dist").resolve()
    assert dist.is_dir()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, sync_playwright() as pw:
        bridge = scripted_bridge(Path(tmp), desktop=True)
        bridge._choose = lambda mode, **kw: [str(Path(tmp) / kw["save_filename"])]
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

        def shot(n):
            page.wait_for_timeout(350)
            page.screenshot(path=".local/" + n + ".png")

        def click(text):
            page.get_by_text(text, exact=False).first.click()

        try:
            page.goto("http://localhost/")
            accept_notice(page)
            page.locator(".homeFoot").wait_for()
            if scenario:
                scenario(page, bridge, Path(tmp), shot)
                assert not errors, errors
                return
            shot("home")
            open_trials(page, bridge, Path(tmp))
            assert page.get_by_text("提示是否缩短了反应时间").count() == 0
            ask = bridge._agent.ask
            release = threading.Event()

            def slow_exploration(instruction, data):
                if "items" in instruction:
                    assert release.wait(15)
                return ask(instruction, data)

            bridge._agent.ask = slow_exploration
            page.set_viewport_size({"width": 1280, "height": 690})
            click("帮我探索数据")
            try:
                page.get_by_text("正在后台探索", exact=False).first.wait_for(timeout=5000)
                page.locator("main .findings > summary").wait_for(timeout=5000)
                assert not page.locator(".overlay").count()
                page.locator(".questionBox textarea").fill("还没写完的问题")
                page.locator(".file button").first.click()
                page.locator(".tableWrap").first.wait_for(timeout=5000)
                page.get_by_text("项目概览", exact=True).click()
                assert page.locator(".questionBox textarea").input_value() == "还没写完的问题"
                shot("exploring")
            finally:
                release.set()
                bridge._agent.ask = ask
            page.get_by_text("提示是否缩短了反应时间").first.wait_for(timeout=120000)
            page.locator("main .findings > summary").click()
            page.locator("main .findings .probeFinding").first.wait_for()
            assert not page.locator("main .findings pre").count()
            assert "tables[0]" not in page.locator("main .findings").text_content()
            page.locator("main .findings > summary").click()
            first_question = page.locator("main .promptItem").first
            assert first_question.bounding_box()["y"] < 630, first_question.bounding_box()
            assert page.locator(".questionBox textarea").input_value() == "还没写完的问题"
            page.locator(".composer textarea").fill("帮我生成关于正确率的问题")
            page.locator(".composer .send").click()
            # The message appears immediately. Local exploration runs in a separate interpreter.
            page.locator(".thread .bubble.user").filter(
                has_text="帮我生成关于正确率的问题"
            ).wait_for(timeout=2500)
            page.get_by_text("正确率在各组间有何差异？", exact=True).wait_for(timeout=90000)
            assert page.locator(".questionBox textarea").input_value() == "还没写完的问题"
            assert "帮我生成关于正确率的问题" in page.locator(".assistant .thread").inner_text()
            page.set_viewport_size({"width": 1440, "height": 910})
            shot("overview")
            # The directed round removes questions already suggested. Request
            # another round before selecting the reaction-time comparison.
            assert (
                not page.locator("main .promptItem")
                .filter(has_text="提示是否缩短了反应时间")
                .count()
            )
            click("换一批问题")
            page.locator("main .promptItem").filter(has_text="提示是否缩短了反应时间").first.click(
                timeout=90000
            )
            page.locator("main [data-step]").first.wait_for()
            shot("plan")
            page.locator("main").get_by_role("button", name="按被试和条件取均值").click()
            assert not page.get_by_text("改用中位数").count()
            click("预览数据变化")
            page.get_by_text("截至本步").wait_for()
            click("修改方案")
            click("手动修改")
            page.get_by_label("方案名称").fill("按条件比较反应时间")
            click("添加步骤")
            page.get_by_label("步骤名称").fill("新步骤")
            page.get_by_title("上移步骤").click()
            page.get_by_title("下移步骤").click()
            click("删除步骤")
            shot("editor")
            page.get_by_role("button", name="保存草稿", exact=True).click()
            page.locator("main h1").filter(has_text="按条件比较反应时间").wait_for(timeout=5000)
            assert len(bridge._p.info["nodes"]) == 1
            click("修改方案")
            page.get_by_role("dialog").locator("textarea").fill("重新核对计算规则")
            click("生成新方案")
            page.locator("main h1").filter(has_text="配对样本 t 检验").wait_for(timeout=5000)
            assert bridge._p.info["nodes"][0]["request"] == "重新核对计算规则"
            click("采纳并运行")
            page.locator(".activeRun .jobProgress").wait_for()
            shot("active")
            click("继续提问")
            page.locator(".questionBox textarea").fill("我的下一个问题")
            page.locator(".treeTarget").filter(has_text="配对样本 t 检验").locator(
                ".statusDot.done"
            ).wait_for(timeout=90000)
            assert page.locator(".questionBox textarea").input_value() == "我的下一个问题"
            page.locator(".taskButton").click()
            page.locator(".finishedRow").filter(has_text="配对样本 t 检验").first.click()
            page.locator(".js-plotly-plot").wait_for(timeout=90000)
            page.locator(".toast").wait_for(state="hidden")
            tree_label = page.locator(".treeTarget").filter(has_text="配对样本 t 检验").first
            assert tree_label.inner_text().strip() == "配对样本 t 检验"
            step = page.locator("main .flowStep").filter(has_text="配对样本 t 检验").first
            collapsed = step.inner_text()
            assert "平均差值" in collapsed and "-34.856 ms" in collapsed, collapsed
            assert not any(x in collapsed for x in ("实际结果", "张表", "张图", "→")), collapsed
            shot("results")
            assert not page.locator("main .outputPreview").count()
            page.locator("main .flowStep").first.click()
            page.get_by_text("保存为项目数据").first.click()
            click("选择保存位置")
            page.locator(".toast").wait_for()
            assert list(Path(tmp).glob("*.parquet"))
            page.locator(".toast").wait_for(state="hidden")
            for ext in ("PNG", "SVG"):
                click(ext)
                page.get_by_text("图表已导出").wait_for()
                page.locator(".toast").wait_for(state="hidden")
                assert (Path(tmp) / ("chart." + ext.lower())).stat().st_size > 600
            assert not page.locator(".chart select").count()
            click("重新绘图")
            dialog = page.get_by_role("dialog")
            assert "反应时间" in dialog.inner_text() and "生成新方案" not in dialog.inner_text()
            dialog.locator("textarea").fill("换成小提琴图")
            shot("redraw-dialog")
            dialog.get_by_role("button", name="仅更新此图").click()
            page.locator(".chart .violinlayer .trace").first.wait_for(timeout=20000)
            shot("redrawn")
            assert len(bridge._p.info["nodes"]) == 1
            click("本次重绘要求")
            page.locator(".chart").get_by_text("换成小提琴图", exact=True).wait_for()
            assert not page.locator(".chart pre, .chart .code").count()
            assert "查看绘图脚本" not in page.locator(".chart").text_content()
            page.get_by_label("图表版本").select_option("0")
            page.locator(".chart .boxlayer .trace").first.wait_for()
            click("修改方案")
            click("手动修改")
            page.get_by_label("方案名称").fill("自定义计算")
            click("另存为新草稿")
            page.locator("main h1").filter(has_text="自定义计算").wait_for(timeout=5000)
            assert len(bridge._p.info["nodes"]) == 2
            assert bridge._p.info["nodes"][0]["status"] == "done"
            click("取消提案")
            page.locator(".js-plotly-plot").wait_for()
            page.locator(".composer textarea").fill("能不能再试试别的方法？")
            page.locator(".composer .send").click()
            click("查看新方案")
            page.locator("main [data-step]").first.wait_for()
            click("采纳并运行")
            page.locator(".js-plotly-plot").wait_for(timeout=90000)
            page.get_by_role("checkbox", name="比较 配对样本 t 检验").check()
            page.get_by_role("checkbox", name="比较 Wilcoxon 秩检验").check()
            click("比较分支")
            page.locator(".comparison").wait_for()
            shot("compare")
            page.get_by_text("返回流程").click()
            first, second = bridge._p.info["nodes"]
            page.locator(".treeTarget").filter(has_text="配对样本 t 检验").click(button="right")
            page.get_by_role("menuitem", name="从此分支新建分析").click()
            dlg = page.get_by_role("dialog")
            dlg.get_by_text("本步没有完整表", exact=False).wait_for(timeout=4000)
            dlg.locator("textarea").fill("沿用上一步结果重新分析")
            shot("fork")
            click("生成新方案")
            page.get_by_text("采纳并运行", exact=True).wait_for(timeout=6000)
            fork = bridge._p.info["nodes"][-1]
            assert fork["parent"] == first["id"] != second["id"]
            assert fork["origin_at"]["op_id"] == first["ops"][-1]["id"]
            assert fork["reuse_ref"]["op_id"] == first["ops"][-2]["id"]
            page.locator(".file button").first.click()
            page.locator(".tableWrap").first.wait_for()
            shot("data")
            # Synchronize the two interpreter starts in this test only. Otherwise a
            # short rerun can finish while the second environment is still opening.
            from contextlib import contextmanager
            from unittest.mock import patch
            from lab.tasks import CodeTimer

            both_ready = threading.Barrier(2, timeout=40)
            original_measure = CodeTimer.measure

            @contextmanager
            def synchronized_start(timer):
                both_ready.wait()
                with original_measure(timer):
                    yield

            with patch.object(CodeTimer, "measure", synchronized_start):
                for index in (0, 1):
                    page.locator(".treeTarget").filter(has_text="检验").nth(index).click()
                    page.locator(".tabs").get_by_text("分析流程").click()
                    click("重新运行")
                    page.locator(".activeRun").wait_for()
                page.locator(".taskButton").filter(has_text="2 项运行中").click()
                page.locator(".taskEntry .eta").nth(1).wait_for(timeout=45000)
                shot("parallel")
                page.locator(".taskEntry .cancelButton").last.click()
            page.locator(".finishedRow").filter(has_text="已取消").first.wait_for(timeout=30000)
            page.locator(".taskEntry").first.wait_for(state="hidden", timeout=60000)
            assert (
                page.locator(".finishedRow")
                .filter(has_text="检验")
                .filter(has_text="已完成")
                .count()
                == 3
            )
            assert not errors, errors
            print("UI passed")
        except Exception:
            shot("failure")
            print("errors", errors, page.locator("body").inner_text()[-850:])
            raise
        finally:
            browser.close()


if __name__ == "__main__":
    main()
