"""Switch application language without replacing user work or model content."""

import threading

from pytest import MonkeyPatch

from .path_fixtures import use_installed_runtime
from .scenarios import respond, scripted_client
from .ui_smoke import main


def scenario(page, bridge, tmp, shot):
    page.set_default_timeout(15000)
    page.set_viewport_size({"width": 1280, "height": 770})

    def button(name):
        return page.get_by_role("button", name=name, exact=True).first

    def switch(lang):
        button("Switch to English" if lang == "en" else "切换为中文").click()
        page.wait_for_function("lang => document.documentElement.lang === lang", arg=lang)
        assert bridge._cfg.v["language"] == lang[:2]

    def restart(lang):
        # The bindings point to this Bridge. Reload its settings from the temporary
        # directory before creating a fresh React tree, never from a browser cache.
        bridge._agent = scripted_client(tmp)
        bridge._cfg = bridge._agent.cfg
        assert bridge._cfg.v["language"] == lang[:2]
        page.reload()
        page.locator(".caseList").wait_for()
        assert page.locator("html").get_attribute("lang") == lang

    def home_en():
        page.get_by_role("heading", name="Data Science Workbench").wait_for()
        button("New project").wait_for()
        button("Open folder").wait_for()
        page.get_by_text("Penguin body mass", exact=True).wait_for()
        assert not page.get_by_text("打开示例项目", exact=True).count()
        assert "open source" not in page.locator(".home").inner_text().lower()
        assert "charges" in page.locator(".homeFoot").inner_text()

    assert page.locator("html").get_attribute("lang") == "zh-CN"
    switch("en")
    home_en()
    restart("en")
    home_en()
    shot("home-en")
    page.get_by_title("Set up model", exact=True).click()
    page.get_by_role("dialog").get_by_text("Model and data", exact=True).first.wait_for()
    settings = page.get_by_role("dialog")
    assert "open source" not in settings.inner_text().lower()
    assert "provider may charge" in settings.inner_text()
    page.keyboard.press("Escape")

    gate = threading.Event()
    question = "按条件比较反应时，保留这句原文"
    draft = "尚未提交 / Keep my words"
    calls = []

    def service(instruction, data):
        calls.append(instruction)
        if "设计一个" in instruction:
            assert data["question"] == question
            assert gate.wait(25)
        return respond(instruction, data)

    bridge._agent.ask = service
    with MonkeyPatch.context() as patch:
        use_installed_runtime(patch, tmp / "language-runtime")
        page.get_by_text("Open practice project", exact=True).click()
        button("Project overview").wait_for()
        button("Explore my data").wait_for()
        box = page.locator(".questionBox textarea")
        box.fill(question)
        button("Preview model input").click()
        dialog = page.get_by_role("dialog")
        dialog.get_by_text("Local preview · No model call", exact=True).wait_for()
        assert "Structure and statistics" in dialog.inner_text()
        assert (
            "Kept on this device" in dialog.inner_text()
            and "Reference sharing is off" in dialog.inner_text()
        )
        dialog.get_by_role("button", name="Preview sample rows", exact=True).click()
        dialog.get_by_role("button", name="Include samples for this plan only").wait_for()
        assert dialog.locator(".localSampleRows tbody tr").count() == 8
        dialog.get_by_role("button", name="Cancel", exact=True).click()
        dialog.get_by_role("button", name="Create plan with summaries only").wait_for()
        assert not dialog.locator(".localSampleRows").count()
        page.keyboard.press("Escape")
        page.locator(".file button").first.click()
        page.locator(".tableWrap").first.wait_for()
        page.get_by_role("heading", name="Source data preview").wait_for()
        assert page.get_by_title("Sort this page").count()
        button("Project overview").click()
        assert box.input_value() == question
        chat = page.locator(".composer textarea")
        chat.fill(draft)
        switch("zh-CN")
        button("生成方案").wait_for()
        assert box.input_value() == question
        assert chat.input_value() == draft
        switch("en")
        assert not calls
        shot("overview-en")

        button("Create plan").click()
        try:
            page.locator("main .activeRun").wait_for()
            page.locator(".pathDraft small").filter(has_text="Planning").wait_for()
            button("Cancel").wait_for()
            shot("planning-en")
        finally:
            gate.set()
        page.locator("main .tag.pending").filter(has_text="Review").wait_for()
        assert page.locator("main .tabs button").all_inner_texts() == ["Analysis", "Data"]
        title = page.locator("main h1").first.inner_text()
        assert "配对" in title
        shot("plan-en")
        switch("zh-CN")
        page.locator("main .tag.pending").filter(has_text="待确认").wait_for()
        assert page.locator("main h1").first.inner_text() == title
        button("项目概览").click()
        assert chat.input_value() == draft
        assert len(calls) == 1
        page.locator("header .brand").click()
        page.locator(".caseList").wait_for()
        restart("zh-CN")
        button("打开已有文件夹").wait_for()
    print("Language switching, persisted settings, input preview, draft and plan status passed.")


if __name__ == "__main__":
    main(scenario)
