"""Long-lived project with several methods, similar titles and repeated windows."""

from .path_fixtures import long_history
from .ui_smoke import main


def assert_bottom_menu(page, pane, shot):
    sidebar = page.locator(".sidebarScroll")
    step = pane.locator(".treeTarget").last
    menu = page.get_by_role("menu")
    sidebar.evaluate("el => el.scrollTop = el.scrollHeight")
    step.hover()
    # Pin to the very bottom with the hover actions visible.
    sidebar.evaluate("el => el.scrollTop = el.scrollHeight")
    assert sidebar.evaluate(
        "el => el.scrollTop > 0 && el.scrollTop + el.clientHeight >= el.scrollHeight - 1"
    )
    height = sidebar.evaluate("el => el.scrollHeight")
    step.click(button="right")
    rename = menu.get_by_role("menuitem", name="修改显示名称")
    rename.hover()
    shot("history-bottom-menu")
    assert sidebar.evaluate("el => el.scrollHeight") == height
    assert menu.evaluate("""el => {
        const r = el.getBoundingClientRect()
        return r.top >= 0 && r.left >= 0 && r.bottom <= innerHeight && r.right <= innerWidth
    }""")
    rename.click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_role("button", name="取消").click()

    # Layout adjustments can emit scroll without any input from the user.
    step.hover()
    pane.locator(".rowMenu").last.click()
    menu.wait_for()
    sidebar.evaluate("el => el.scrollTop -= 1")
    page.evaluate(
        "() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))"
    )
    assert menu.is_visible()
    page.keyboard.press("Escape")
    menu.wait_for(state="hidden")
    assert step.evaluate("el => document.activeElement === el")

    question = pane.locator(".treeQuestion").last
    question.click(button="right")
    menu.get_by_role("menuitem", name="删除整个问题").wait_for()
    search = pane.get_by_role("textbox", name="查找问题或步骤")
    search.click()
    menu.wait_for(state="hidden")
    step.click(button="right")
    menu.wait_for()
    search.hover()
    page.mouse.wheel(0, -80)
    menu.wait_for(state="hidden")


def scenario(page, bridge, tmp, shot):
    bridge._agent.cfg.v["enabled"] = False
    root = tmp / "历史导航验收"
    root.mkdir()
    long_history(root)
    bridge._choose = lambda *a, **k: [str(root)]
    page.set_viewport_size({"width": 1220, "height": 770})
    page.set_default_timeout(6500)
    page.get_by_text("打开已有文件夹", exact=True).click()
    pane = page.locator(".historyTree")
    pane.locator(".selected").wait_for()
    search = pane.get_by_role("textbox", name="查找问题或步骤")
    last = pane.locator(".treeQuestion").last.locator("..")
    methods = last.locator(".treeTarget").filter(has_text="复购率")
    shot("history-many-methods")
    titles = methods.all_inner_texts()
    print("Method labels:", titles, "Search top:", search.bounding_box()["y"], flush=True)
    assert len(titles) == len(set(titles)) == 3
    assert all(str(d) in name for d, name in zip((7, 30, 90), titles))
    assert search.bounding_box()["y"] > 0
    assert page.get_by_role("button", name="项目背景", exact=True).bounding_box()["y"] > 0
    search.fill("30 天")
    search.press("Enter")
    page.locator("main .flowStep").last.filter(has_text="30").wait_for()
    assert bridge._p.info["current"] == "r22-30"
    search.press("Escape")
    pane.get_by_title("只看当前分支").click()
    assert pane.locator(".treeQuestion").count() == 1
    assert pane.locator(".treeTarget").count() == 5
    assert pane.locator(".treeTarget").filter(has_text="复购率").count() == 1
    shot("history-one-method")
    pane.get_by_title("显示全部历史").click()
    assert pane.locator(".treeQuestion").count() == 22
    search.fill("Q22")
    assert pane.locator(".treeQuestion").count() == 1
    search.press("Escape")
    assert pane.locator(".treeQuestion").count() == 22
    assert_bottom_menu(page, pane, shot)
    assert len(bridge._p.info["nodes"]) == 24
    print("Long project navigation passed")


if __name__ == "__main__":
    main(scenario)
