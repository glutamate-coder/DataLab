"""Navigate the four saved cases as a customer. Reopen after renaming without re-running."""

from .ui_smoke import main


def assert_tree_indent(tree):
    # Check the rendered label, not the nested markup. A straight run of operations
    # should be a staircase too, and two alternatives should start in the same column.
    rows = tree.locator(".treeTarget .truncate").evaluate_all(
        """labels => labels.map(el => {
            const branch = el.closest('.pathBranch')
            const parent = branch.parentElement.closest('.pathBranch')
            const left = element => element.querySelector('.treeTarget .truncate')
                .getBoundingClientRect().left
            return {
                name: el.innerText,
                x: left(branch),
                parent: parent ? left(parent) : null,
                sibling: branch.previousElementSibling?.matches('.pathBranch')
                    ? left(branch.previousElementSibling) : null
            }
        })"""
    )
    assert len(rows) >= 2
    for row in rows:
        if row["parent"] is not None:
            assert row["x"] >= row["parent"] + 5, rows
        if row["sibling"] is not None:
            assert row["x"] == row["sibling"], rows


def scenario(page, bridge, tmp, shot):
    bridge._agent.cfg.v["enabled"] = False
    page.set_default_timeout(9000)
    page.set_viewport_size({"width": 1190, "height": 768})

    def open_flights():
        page.locator(".caseList").get_by_text("纽约航班延误", exact=True).click()
        page.locator("main .flowStep").last.wait_for()

    def more(target):
        target.click(button="right")
        page.get_by_role("menuitem", name="修改显示名称").click()

    tree = page.locator(".historyTree")
    search = tree.get_by_role("textbox", name="查找问题或步骤")
    open_flights()
    assert tree.locator(".treeTarget").all_inner_texts() == [
        "2 份输入",
        "检查缺失",
        "匹配航司",
        "计算平均延误",
        "比较两端航司",
        "绘制延误图",
    ]
    assert_tree_indent(tree)
    shot("history-flights-before")
    page.get_by_role("button", name="查看结果", exact=True).click()
    page.get_by_text("回到流程", exact=True).wait_for()
    page.wait_for_function("document.querySelector('main .flowStep').getBoundingClientRect().top<0")
    answer = page.locator(".runResults .answer")
    assert "Frontier Airlines" in answer.inner_text() and "Alaska Airlines" in answer.inner_text()
    assert "dep_time" not in answer.inner_text()
    page.get_by_role("button", name="展开完整结论").click()
    assert "dep_time" in answer.inner_text()
    page.get_by_role("button", name="收起结论").click()
    shot("history-flights-results")
    page.get_by_role("button", name="回到流程", exact=True).click()
    page.wait_for_function(
        "document.querySelector('main .flowStep').getBoundingClientRect().top>90"
    )
    search.fill("航司延误对比")
    assert tree.locator(".treeTarget").count() == 6
    search.press("Escape")
    original = tree.get_by_role("button", name="计算平均延误", exact=True)
    original.click()
    page.wait_for_function("document.querySelectorAll('main .flowStep').length===3")
    more(original)
    field = page.locator("[role=dialog] input")
    field.fill("一二三四五六七八九十十一十二十三")
    assert page.get_by_role("button", name="保存名称").is_disabled()
    field.fill("按航司求均值")
    field.press("Enter")
    label = tree.get_by_role("button", name="按航司求均值", exact=True)
    label.wait_for()
    page.locator("main .flowStep").get_by_text("按航司求均值").first.wait_for()
    more(tree.locator(".treeQuestion"))
    field.fill("航司准点情况")
    field.press("Enter")
    tree.get_by_text("航司准点情况").wait_for()
    page.get_by_title("折叠所有问题", exact=True).click()
    label.wait_for(state="hidden")
    search.fill("按航司求均值")
    label.wait_for()
    assert tree.locator(".pathRow.matched").count() == 1
    assert tree.locator(".treeTarget").count() == 4
    assert_tree_indent(tree)
    search.fill("ZZZNOTPRESENT")
    tree.get_by_text("未找到匹配的分析").wait_for()
    search.press("Escape")
    page.get_by_title("展开所有问题").click()
    label.wait_for()
    shot("history-rename")
    page.locator("header .brand").click()
    open_flights()
    label.wait_for()
    assert len(bridge._p.info["nodes"]) == 1
    more(label)
    page.get_by_role("button", name="恢复默认").click()
    original.wait_for()
    page.locator("header .brand").click()
    if "grunfeld" not in bridge._cfg.public()["available_cases"]:
        page.locator(".caseList").get_by_text("企鹅体重比较", exact=True).click()
        page.locator("main .flowStep").last.wait_for()
        assert tree.locator(".treeTarget").count() == 2
        assert not tree.get_by_text("航司准点情况").count()
        print("History navigation, renaming, search and reopening passed with CC0 examples")
        return
    page.locator(".caseList").get_by_text("企业投资与固定效应", exact=True).click()
    page.locator("main .flowStep").last.wait_for()
    final = tree.get_by_role("button", name="汇总局限", exact=True)
    final.wait_for()
    assert_tree_indent(tree)
    assert all("…" not in title for title in tree.locator(".treeTarget").all_inner_texts())
    assert page.locator("main .flowStep").count() == 9
    tree.locator(".failedLabel").get_by_text("失败", exact=True).first.wait_for()
    page.locator(".toast").wait_for(state="hidden")
    shot("history-panel")
    choices = tree.locator(".runChoice")
    assert choices.count() >= 2
    first = choices.first
    first.select_option(index=0)
    page.wait_for_function("document.querySelector('.versionPicker > span').innerText==='v1'")
    assert page.locator(".versionPicker > span").first.inner_text() == "v1"
    assert all(
        item["fits"]
        for item in tree.locator(".treeTarget .truncate").evaluate_all(
            "(list)=>list.map(el=>({fits:el.scrollWidth<=el.clientWidth+1,text:el.innerText}))"
        )
    )
    tree.get_by_title("只看当前分支").click()
    assert_tree_indent(tree)
    tree.get_by_title("显示全部历史").click()
    drag = page.locator(".drag.left").bounding_box()
    page.mouse.move(drag["x"] + 2, drag["y"] + 10)
    page.mouse.down()
    page.mouse.move(196, drag["y"] + 10)
    page.mouse.up()
    page.mouse.move(500, 50)
    page.wait_for_function("document.querySelector('.historyTree').clientWidth < 180")
    assert_tree_indent(tree)
    assert tree.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    assert tree.locator(".treeTarget .truncate").evaluate_all(
        "els => els.every(label => label.clientWidth >= 36 && label.scrollHeight <= label.clientHeight + 1)"
    )
    print("History navigation, renaming, search, reopening, deep branch labels passed")


if __name__ == "__main__":
    main(scenario)
