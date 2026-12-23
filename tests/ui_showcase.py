"""Browse all recorded analyses with the model disabled."""

from .ui_smoke import main


def scenario(page, bridge, tmp, shot):
    bridge._agent.cfg.v["enabled"] = False

    def no_api(*args, **kwargs):
        raise AssertionError("不应调用模型")

    bridge._agent.ask = no_api
    page.set_default_timeout(12000)
    page.set_viewport_size({"width": 1280, "height": 760})
    shot("showcase-home")
    available = set(bridge._cfg.public()["available_cases"])
    assert {"penguins", "flights"} <= available
    for key, title, steps in [
        ("penguins", "企鹅体重比较", 1),
        ("flights", "纽约航班延误", 5),
        ("grunfeld", "企业投资与固定效应", 9),
        ("bearing", "轴承振动信号", 3),
    ]:
        if key not in available:
            assert not page.locator(".caseList").get_by_text(title, exact=True).count()
            continue
        page.locator(".caseList").get_by_text(title, exact=True).click()
        page.locator("main .flowStep").last.wait_for()
        assert page.locator("main .flowStep").count() == steps
        if key in ("flights", "bearing"):
            page.locator(".js-plotly-plot").wait_for()
            page.locator(".js-plotly-plot").first.scroll_into_view_if_needed()
            # The sidebar resize handle must not narrow Plotly's SVG drag surface.
            surface = page.locator("main .js-plotly-plot .nsewdrag").first
            surface.wait_for()
            assert surface.evaluate(
                "el => el.getBoundingClientRect().width >= Number(el.getAttribute('width')) - 1"
            )
        shot("showcase-" + key)
        page.get_by_role("button", name="查看结果", exact=True).click()
        results = page.locator("main .runResults")
        quality = results.locator(".qualityDetails")
        assert (
            quality.locator("summary").is_visible() and not quality.locator("li").first.is_visible()
        )
        assert not results.locator(".insight").is_visible()
        if key in ("flights", "penguins"):
            # The named primary figure is already present in the answer.
            assert not results.locator(".highlights").count()
            results.locator(".numberLink.primaryValue").first.click()
            metrics = results.locator(".reportFold").filter(has_text="全部统计指标")
            assert metrics.locator("tbody").is_visible()
            metrics.locator("summary").click()
        if key == "penguins":
            # A small, chartless comparison stays visible alongside the answer.
            table = results.locator(".resultTable")
            assert table.locator("tbody tr").count() == 3
            assert table.get_by_role("button", name="Excel").is_visible()
            table.locator("summary").click()
            table.locator("tbody").wait_for(state="detached")
            table.locator("summary").click()
            table.locator("tbody").wait_for()
            quality.locator("summary").click()
            assert "剔除" in quality.inner_text() and "方案预期风险" in quality.inner_text()
        if key == "grunfeld":
            assert not results.locator(".resultTable tbody").count()
            results.locator(".resultTables > summary").click()
            results.locator(".resultTable > summary").first.click()
            results.locator(".resultTable tbody").first.wait_for()
        page.get_by_role("button", name="实测记录", exact=True).click()
        record = page.locator(".caseRecord")
        assert record.locator(".caseRun").count() == (
            5 if steps == 9 else 2 if key == "bearing" else 1
        )
        record.get_by_text("自主探索", exact=True).click()
        record.locator(".caseItem").first.locator("summary").click()
        shot("showcase-explore-" + key)
        record.get_by_text("全部检查与计算指标", exact=True).click()
        record.locator(".caseItem").last.locator("p").first.wait_for()
        assert "本地探索脚本" not in record.text_content()
        assert not record.locator("pre").count()
        record.get_by_text("请求记录", exact=True).click()
        assert record.locator("tbody tr").count() == len(bridge._p.info["showcase"]["requests"])
        record.get_by_text("结果复核", exact=True).click()
        if key == "grunfeld":
            shot("showcase-stages")
            record.locator(".caseRun").first.click()
            page.wait_for_function("document.querySelectorAll('main .flowStep').length===3")
        elif key == "bearing":
            record.locator(".caseRun").first.click()
            tree = page.locator(".historyTree")
            tree.locator(".failedLabel").first.wait_for()
            assert tree.locator(".statusDot.failed").count() == 1
            assert tree.locator(".statusDot.skipped").count() == 2
            tree.locator(".treeTarget").filter(has_text="失败").get_by_text("核对信号").click()
            page.get_by_role("button", name="查看本次运行并处理").click()
            page.get_by_role("button", name="调整并重新确认方案").wait_for()
            page.get_by_role("button", name="实测记录", exact=True).click()
            record.locator(".caseRun").last.click()
            page.locator("main .runResults").wait_for()
        else:
            page.get_by_role("dialog").get_by_title("关闭", exact=True).click()
        assert page.locator("main .tabs button").all_inner_texts() == ["分析流程", "数据"]
        run = {"id": bridge._p.info["current"]}
        assert not bridge.call("code", run)["ok"]
        assert not bridge.call("export", {**run, "name": "analysis.py"})["ok"]
        if key == "bearing":
            page.locator("main .tabs").get_by_text("数据", exact=True).click()
            page.get_by_text("变量目录", exact=False).first.click()
            page.locator("main details p").filter(has_text="X097_FE_time").first.wait_for()
            shot("showcase-mat-variables")
        page.locator("header .brand").click()
        page.locator(".caseList").wait_for()
    print("All real example views passed")


if __name__ == "__main__":
    main(scenario)
