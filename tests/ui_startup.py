"""Exercise first-run guidance and WebView2's delayed bridge initialization."""

from pathlib import Path
from unittest.mock import Mock

from lab.agent import Settings

from .ui_smoke import main


def first_run(page, bridge, tmp, shot):
    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    bridge._agent.ask = Mock(side_effect=AssertionError("The guide must not call a model"))
    bridge._cfg = bridge._agent.cfg = Settings(tmp)
    page.reload()
    guide = page.get_by_role("region", name="新手指导")
    guide.wait_for()
    assert guide.get_by_text("打开企鹅示例", exact=True).is_visible()
    assert guide.get_by_role("group").get_by_role("button").count() == 3
    assert not bridge._cfg.v["onboarding_seen"]
    shot("first-run-guide")
    page.set_viewport_size({"width": 819, "height": 544})
    button("航班延误").click()
    button("Switch to English").click()
    button("Open flight example").wait_for()
    assert page.get_by_role("region", name="Getting started").is_visible()
    assert not bridge._cfg.v["onboarding_seen"]
    button("Your data").click()
    button("Choose a folder").wait_for()
    shot("first-run-small-en")
    button("切换为中文").click()
    button("跳过指导").click()
    guide.wait_for(state="hidden")
    assert bridge._cfg.v["onboarding_seen"]
    bridge._cfg = bridge._agent.cfg = Settings(tmp)
    page.reload()
    button("新手指导").click()
    button("自己的数据").click()
    button("打开模型设置").click()
    page.get_by_role("dialog").get_by_text("模型与数据").wait_for()
    page.keyboard.press("Escape")
    button("新手指导").click()
    button("收起指导").click()
    button("新手指导").wait_for()

    # Starting either installed example is enough to finish the guide on a fresh profile.
    for key, choice, start in [
        ("penguins", "企鹅体重", "打开企鹅示例"),
        ("flights", "航班延误", "打开航班示例"),
    ]:
        root = tmp / key
        root.mkdir()
        bridge._cfg = bridge._agent.cfg = Settings(root)
        page.reload()
        button(choice).click()
        button(start).click()
        page.locator("main .flowStep").last.wait_for()
        assert bridge._p.info["showcase"]["key"] == key
        assert Settings(root).v["onboarding_seen"]
        button("查看结果").click()
        if key == "penguins":
            page.locator("main .qualityDetails summary").click()
            assert "342" in page.locator("main .qualityDetails").inner_text()
        else:
            page.locator("main .js-plotly-plot").first.wait_for()
            button("回到流程").click()
            assert page.locator("main .flowStep").count() == 5
        page.locator("header .brand").click()
        button("新手指导").wait_for()
        assert not guide.count()
    bridge._agent.ask.assert_not_called()
    print("First-run guide, language switching, skip, reopen and offline examples passed")


def scenario(page, bridge, tmp, shot):
    page.set_default_timeout(10000)
    first_run(page, bridge, tmp, shot)
    html = Path("ui/dist/index.html").read_text(encoding="utf8")
    partial = """<script>
        window.completeBridge = window.pywebview.api
        window.pywebview = {api:{}}
    </script>"""
    page.route(
        "http://localhost/",
        lambda route: route.fulfill(
            content_type="text/html", body=html.replace("<head>", "<head>" + partial)
        ),
    )
    page.reload()
    page.get_by_text("正在连接桌面工作台…").wait_for()
    page.evaluate("""() => {
        window.pywebview.api = window.completeBridge
        window.dispatchEvent(new Event("pywebviewready"))
    }""")
    page.locator(".caseList").wait_for(timeout=3500)
    assert page.get_by_text("打开已有文件夹").is_visible()

    # A transient settings read must be recoverable without restarting Windows.
    page.reload()
    page.get_by_text("正在连接桌面工作台…").wait_for()
    page.evaluate("""() => {
        const api = window.completeBridge
        let count = 0
        window.pywebview.api = {...api, call: (...args) =>
          ++count === 1 ? {ok:false, error:"测试设置暂不可用"} : api.call(...args)}
        window.dispatchEvent(new Event("pywebviewready"))
    }""")
    page.get_by_text("测试设置暂不可用", exact=False).wait_for(timeout=3500)
    page.get_by_role("button", name="重新连接工作台").click()
    page.locator(".caseList").wait_for(timeout=3500)
    print("Delayed bridge and transient settings failure recovered")


if __name__ == "__main__":
    main(scenario)
