"""Recover a partially edited figure request and preserve it through one failed redraw."""

from unittest.mock import patch

from .ui_smoke import main


def scenario(page, bridge, tmp, shot):
    page.set_default_timeout(9000)
    change = "把图例移到底部，保留各航司的颜色。"
    asked = []

    def service(_prompt, values):
        asked.append(values["request"])
        if len(asked) == 1:
            raise RuntimeError("模拟绘图接口不可用")
        return {"source": "chart(title, traces, layout)"}

    bridge._agent.ask = service

    def inspect():
        page.locator(".caseList").get_by_text("纽约航班延误", exact=True).click()
        page.locator("main .js-plotly-plot").first.wait_for()

    def button(name):
        return page.get_by_role("button", name=name, exact=True).first

    dialog = page.get_by_role("dialog")
    text = dialog.locator("textarea")
    inspect()
    button("重新绘图").click()
    text.fill(change)
    dialog.get_by_title("关闭", exact=True).click()
    button("重新绘图").click()
    assert text.input_value() == change, "误关重绘弹窗后输入消失"
    page.keyboard.press("Escape")
    text.wait_for(state="hidden")
    page.locator("footer").get_by_text("本机草稿", exact=False).wait_for()
    bridge._p = None
    page.reload()
    inspect()
    assert not asked
    page.locator("footer").get_by_title("管理未提交草稿与本机恢复设置").click()
    button("继续编辑").click()
    assert text.input_value() == change
    button("仅更新此图").click()
    page.get_by_text("模拟绘图接口不可用", exact=False).first.wait_for()
    assert not button("知道了").count(), "重绘失败不应阻塞继续浏览"
    button("重新绘图").click()
    assert text.input_value() == change, "模型失败后重绘请求被清除"
    with patch("lab.redraw.render", side_effect=lambda _, figure, source: figure):
        button("仅更新此图").click()
        page.get_by_label("图表版本").wait_for()
    assert asked == [change, change]
    page.locator("footer").get_by_text("草稿自动保存在本机", exact=True).wait_for()
    assert len(bridge._p.info["nodes"][-1]["variants"]) == 1
    # Requests for a new version must not silently apply to the original figure.
    page.get_by_label("图表版本").select_option("1")
    button("重新绘图").click()
    text.fill("仅修改新版的图例")
    button("稍后继续").click()
    page.get_by_label("图表版本").select_option("0")
    button("重新绘图").click()
    assert text.input_value() == ""
    text.fill("仅修改原图的颜色")
    button("稍后继续").click()
    page.locator("footer").get_by_text("本机草稿 · 2 份", exact=False).wait_for()
    page.get_by_label("图表版本").select_option("1")
    button("重新绘图").click()
    assert text.input_value() == "仅修改新版的图例"
    assert len(asked) == 2
    print("Redraw draft recovery passed")


if __name__ == "__main__":
    main(scenario)
