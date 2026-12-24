"""Check the run card with real job tracking and a simulated package download."""

import threading
from unittest.mock import patch

from lab import runner
from lab.sandbox import Cancelled

from .scenarios import respond
from .ui_smoke import main, open_trials


def scenario(page, bridge, tmp, shot):
    start, finish = threading.Event(), threading.Event()
    progress = []
    select = runner.select_environment

    def choose(*args, **kwargs):
        assert start.wait(30)
        return select(*args, **kwargs)

    def install(runtime, raw, resolve, repair, view):
        if not view.extras:
            return
        view.start("sync", "mirror", 50)
        view.observe("Downloading scipy (20 MiB)")
        view.observe("Downloaded scipy")
        progress.append(view)
        assert finish.wait(40)
        raise Cancelled("已取消")

    def service(instruction, data):
        reply = respond(instruction, data)
        if "plan" in reply:
            reply["plan"]["packages"] = [dict(name="scikit-learn", purpose="交叉验证")]
        return reply

    def click(name):
        page.get_by_role("button", name=name, exact=True).first.click()

    def bounds():
        return [el.bounding_box() for el in (card, bar, card.locator(".cancelButton"))]

    bridge._agent.ask = service
    page.set_default_timeout(8000)
    page.set_viewport_size({"width": 1280, "height": 760})
    with patch.object(runner, "_install", install), patch.object(runner, "select_environment", choose):
        try:
            open_trials(page, bridge, tmp)
            page.locator(".questionBox textarea").fill("按条件比较反应时")
            click("生成方案")
            click("采纳并运行")
            assert "scikit-learn" in page.get_by_role("dialog").inner_text()
            assert not progress
            click("确认并运行")
            card = page.locator("main .activeRun")
            bar = card.get_by_role("progressbar")
            card.get_by_text("尚未开始计算").wait_for()
            baseline = bounds()
            start.set()
            card.get_by_text("scikit-learn", exact=False).wait_for()
            assert bounds() == baseline
            assert not page.locator(".environmentProgress").count()
            assert bar.get_attribute("aria-valuenow") == "44"
            assert "44%" in card.inner_text() and "尚未开始计算" not in card.inner_text()
            assert "清华" not in card.inner_text() and "已用" not in card.inner_text()
            shot("install-inline")
            progress[0].observe("Downloading " + "long-library-" * 5 + " (12 MiB)")
            card.get_by_text("long-library-", exact=False).wait_for()
            assert bounds() == baseline
            assert not card.evaluate("(el) => el.scrollWidth > el.clientWidth")
            page.set_viewport_size({"width": 820, "height": 620})
            click("Switch to English")
            card.get_by_text("Downloading", exact=False).wait_for()
            assert not card.evaluate("(el) => el.scrollWidth > el.clientWidth")
            page.get_by_title("Project environment", exact=True).click()
            page.get_by_role("dialog").locator(".environmentProgress").wait_for()
            page.keyboard.press("Escape")
            assert not page.locator(".environmentProgress").count()
            card.locator(".cancelButton").click()
            card.get_by_text("Cancelling", exact=False).wait_for()
            assert not bar.get_attribute("aria-valuenow")
        finally:
            start.set()
            finish.set()
        card.wait_for(state="hidden")
    print("Package approval, inline progress, run card size and cancellation passed.")


if __name__ == "__main__":
    main(scenario)
