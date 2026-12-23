"""Check high-DPI navigation, local chart loading and resized panes using real examples."""

from .ui_smoke import main


def scenario(page, bridge, tmp, shot):
    bridge._agent.cfg.v["enabled"] = False
    calls = []

    def block_model(*_args, **_kwargs):
        calls.append("AI")
        raise AssertionError("Viewing an example must never call the model")

    bridge._agent.ask = block_model
    page.set_default_timeout(11000)

    def resize(width, height):
        page.set_viewport_size({"width": width, "height": height})
        page.wait_for_function(
            "w => document.querySelector('main')?.offsetWidth >= 500 && window.innerWidth === w",
            arg=width,
        )

    def panel(title):
        page.get_by_title(title, exact=True).click()

    def plot_scripts():
        return page.evaluate(
            "() => performance.getEntriesByType('resource').filter(r=>r.name.includes('/plotly.')).length"
        )

    def inspect(title, step_count):
        page.locator(".caseList").get_by_text(title, exact=True).click()
        page.locator("main .flowStep").last.wait_for()
        assert page.locator("main .flowStep").count() == step_count
        page.get_by_role("button", name="查看结果", exact=True).first.click()
        page.wait_for_function("document.querySelector('main .mainbody').scrollTop > 0")
        page.get_by_role("button", name="回到流程", exact=True).first.click()

    def home():
        page.locator("header .brand").click()
        page.locator(".caseList").wait_for()

    # A 1024 x 680 window at 125% scaling.
    page.set_viewport_size({"width": 819, "height": 544})
    cases = page.locator(".caseList button")
    cases.last.wait_for()
    available = set(bridge._cfg.public()["available_cases"])
    assert {"penguins", "flights"} <= available
    assert cases.count() == len(available)
    last = cases.last.bounding_box()
    assert last["y"] + last["height"] <= 544
    assert plot_scripts() == 0
    inspect("企鹅体重比较", 1)
    assert plot_scripts() == 0
    assert page.locator("aside.right").count() == 0
    assert page.locator("main").bounding_box()["width"] >= 500
    assert page.locator(".historyTree").is_visible()
    home()

    pending = []
    plot_url = "**/plotly.*.js"
    page.route(plot_url, pending.append)
    inspect("纽约航班延误", 5)
    chart = page.locator(".chart").first
    chart.locator(".plotLoading").wait_for()
    assert len(pending) == 1
    for label in ("放大查看", "PNG", "SVG"):
        assert chart.get_by_role("button", name=label, exact=True).is_disabled()
    pending[0].fallback()
    page.unroute(plot_url)
    plot = chart.locator(".js-plotly-plot").first
    plot.wait_for()
    assert plot_scripts() == 1
    assert plot.evaluate("e => e._fullLayout.xaxis._length") > 80
    chart.get_by_role("button", name="放大查看", exact=True).click()
    larger = page.locator("dialog.chartDialog[open] .js-plotly-plot")
    larger.wait_for()
    assert larger.bounding_box()["width"] > plot.bounding_box()["width"]
    shot("responsive-chart-zoom")
    page.keyboard.press("Escape")
    larger.wait_for(state="hidden")
    assert plot.is_visible() and plot_scripts() == 1
    chart.get_by_title("引用图表").click()
    page.locator(".composer .quote").wait_for()
    assert not page.locator(".historyTree").is_visible()
    assert page.locator("main").bounding_box()["width"] >= 500
    page.locator(".composer textarea").fill("为什么选这些航班？")
    panel("展开项目导航")
    assert page.locator(".historyTree").is_visible()
    assert not page.locator(".composer").is_visible()
    panel("展开助手")
    assert page.locator(".composer textarea").input_value() == "为什么选这些航班？"
    panel("折叠助手")
    assert page.locator(".historyTree").is_visible()

    resize(1440, 850)
    drag = page.locator(".rightdrag")
    drag.wait_for()
    box = drag.bounding_box()
    page.mouse.move(box["x"] + 3, box["y"] + 12)
    page.mouse.down()
    page.mouse.move(1060, box["y"] + 12, steps=3)
    page.mouse.up()
    page.wait_for_function("document.querySelector('aside.right').offsetWidth === 380")
    panel("折叠助手")
    panel("展开助手")
    assert page.locator("aside.right").bounding_box()["width"] == 380
    resize(1024, 600)
    page.locator(".composer").wait_for(state="hidden")
    resize(1440, 850)
    page.locator(".composer").wait_for()
    assert page.locator("aside.right").bounding_box()["width"] == 380
    resize(819, 544)
    page.locator(".composer").wait_for(state="hidden")
    page.locator("main summary").filter(has_text="下一步").first.click()
    home()

    for key, title, steps in [
        ("bearing", "轴承振动信号", 3),
        ("grunfeld", "企业投资与固定效应", 9),
    ]:
        if key not in available:
            continue
        inspect(title, steps)
        if steps == 3:
            page.locator(".js-plotly-plot").first.wait_for()
            assert plot_scripts() == 1
        page.get_by_role("button", name="实测记录", exact=True).click()
        record = page.locator(".caseRecord")
        record.locator(".caseRun").filter(has_text="首次未完成").click()
        page.locator("main .warning").first.wait_for()
        assert page.locator(".stickyActions button").last.is_visible()
        page.get_by_role("button", name="实测记录", exact=True).click()
        record.locator(".caseRun").filter(has_text="查看结果").last.click()
        page.locator("main .runTitle .done").wait_for()
        assert page.locator("main .flowStep").count() == steps
        page.locator("main summary").filter(has_text="下一步").first.click()
        home()
    # A missing optional plotting module must not take the analysis down with it.
    page.route(plot_url, lambda route: route.abort())
    page.reload()
    inspect("纽约航班延误", 5)
    page.locator(".chart .warning").filter(has_text="未能加载本地图表组件").wait_for()
    assert page.locator(".chart").first.get_by_role("button", name="PNG").is_disabled()
    home()
    assert not calls
    print("Responsive examples passed")


if __name__ == "__main__":
    main(scenario)
