"""Exercise first-run guidance and WebView2's delayed bridge initialization."""

import tomllib
from threading import Event
from pathlib import Path
from unittest.mock import Mock, patch

from lab.agent import Settings

from .ui_smoke import accept_notice, main


def check_notice(page, bridge, tmp, shot):
    root = tmp / "notice"
    settings = Settings(root)
    settings.finish_onboarding()  # An existing user upgrading from an earlier release.
    bridge._cfg = bridge._agent.cfg = settings
    page.reload()
    notice = page.get_by_role("region", name="使用须知与风险提示")
    notice.wait_for()
    checkbox = notice.get_by_role("checkbox")
    proceed = notice.get_by_role("button", name="同意并继续")
    assert not checkbox.is_checked() and proceed.is_disabled()
    assert not page.locator(".home, header, .caseList").count()
    for filename in ("README.md", "docs/windows-quickstart.md"):
        guide = Path(filename).read_text(encoding="utf8").replace("**", "").replace("　", "")
        for line in notice.locator(".noticeBody > *").all_text_contents():
            assert line in guide, line
    shot("usage-notice-zh")
    page.keyboard.press("Escape")
    notice.wait_for()
    checkbox.check()
    page.get_by_role("button", name="Switch to English").click()
    page.set_viewport_size({"width": 819, "height": 544})
    assert page.get_by_role("button", name="Agree and continue").is_disabled()
    assert page.locator(".noticeTerms").inner_text().startswith("Disclaimer")
    assert page.locator(".noticeActions").bounding_box()["y"] < 510
    shot("usage-notice-small-en")
    page.get_by_role("button", name="切换为中文").click()
    with patch.object(bridge, "_window") as window:
        closed = Event()
        window.destroy.side_effect = closed.set
        notice.get_by_role("button", name="退出软件").click()
        page.wait_for_function("document.querySelector('.usageNotice input').disabled")
        assert closed.wait(2)
        window.destroy.assert_called_once()
    assert not Settings(root).v["notice_revision"]
    page.reload()
    checkbox.check()
    with patch("lab.agent.save", side_effect=OSError("read-only")):
        proceed.click()
        notice.get_by_role("alert").wait_for()
        assert not settings.v["notice_revision"] and not page.locator(".home").count()
    proceed.click()
    page.locator(".homeFoot").wait_for()
    bridge._cfg = bridge._agent.cfg = Settings(root)
    page.reload()
    page.locator(".homeFoot").wait_for()
    assert not page.locator(".usageNotice").count()
    assert bridge._cfg.v["onboarding_seen"]
    page.set_viewport_size({"width": 1440, "height": 910})
    print("Notice, upgrade, exit, persistence, write failure and retry passed")


def check_about(page, bridge, tmp, shot):
    bridge._cfg = bridge._agent.cfg = Settings(tmp / "about")
    real = bridge._dispatch
    actions = []
    version = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    result = {"version": version, "latest": "0.2.10", "status": "available"}

    def dispatch(action, args):
        if action == "checkUpdates":
            actions.append(args)
            return dict(result)
        if action == "openReleases":
            actions.append("releases")
            return True
        return real(action, args)

    with patch.object(bridge, "_dispatch", dispatch):
        page.reload()
        accept_notice(page)
        page.locator(".homeFoot").wait_for()
        page.locator("header .updateDot").wait_for(timeout=4000)
        assert not page.get_by_role("dialog").count()
        assert len(actions) == 1 and not actions[0].get("manual")
        page.get_by_title("设置", exact=True).click()
        modal = page.get_by_role("dialog")
        modal.get_by_role("button", name="关于", exact=True).click()
        modal.get_by_text("当前版本 " + version).wait_for()
        assert modal.locator(".aboutApp > .muted").inner_text() == "联网自动检查"
        assert "0.2.10" in modal.inner_text()
        shot("about-update")
        modal.get_by_role("button", name="查看新版本").click()
        page.wait_for_timeout(100)
        assert actions[-1] == "releases"
        result.update(status="current", latest=version)
        modal.get_by_role("button", name="检查更新").click()
        modal.get_by_text("未发现新版本").wait_for()
        assert actions[-1].get("manual") and not page.locator("header .updateDot").count()
        result.update(status="unavailable", latest=None, reason="network")
        modal.get_by_role("button", name="检查更新").click()
        modal.get_by_text("暂时无法连接 GitHub", exact=False).wait_for()
        page.context.set_offline(True)
        try:
            modal.get_by_text("当前离线", exact=False).wait_for()
            assert version in modal.inner_text()
            shot("about-offline")
            result.update(status="available", latest="0.3.0")
        finally:
            page.context.set_offline(False)
        modal.get_by_text("0.3.0", exact=False).wait_for()
        assert actions[-1].get("online")
        page.keyboard.press("Escape")
        page.get_by_role("button", name="Switch to English").click()
        page.set_viewport_size({"width": 819, "height": 544})
        page.get_by_title("Settings", exact=True).click()
        modal.get_by_role("button", name="About", exact=True).click()
        modal.get_by_text("Current version " + version).wait_for()
        assert "0.3.0" in modal.inner_text()
        assert not modal.evaluate("(el) => el.scrollWidth > el.clientWidth + 1")
        shot("about-en")
        page.keyboard.press("Escape")
        page.set_viewport_size({"width": 1440, "height": 910})
    print("About, background checks, update hint, offline recovery and manual check passed")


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
        accept_notice(page)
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
    old = [tmp / "示例项目" / n for n in ("AI 研究示例", "四类研究数据")]
    custom = tmp / "work" / "AI 研究示例"
    for path in [*old, custom]:
        path.mkdir(parents=True)
    bridge._cfg.v["recent"] = [str(p) for p in [*old, custom]]
    page.reload()
    page.locator(".recent").first.wait_for()
    assert page.locator(".recent small").all_text_contents() == [str(custom)]
    assert not page.get_by_text("打开示例项目", exact=False).count()
    assert not bridge.call("open", {"demo": True})["ok"]
    assert all(path.is_dir() and not list(path.iterdir()) for path in old)
    shot("home-real-examples")
    check_notice(page, bridge, tmp, shot)
    check_about(page, bridge, tmp, shot)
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
