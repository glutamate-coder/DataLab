"""Trace real local calculations through overview, design and concurrent follow-up chat."""

import threading
from concurrent.futures import ThreadPoolExecutor

from pytest import MonkeyPatch

from .path_fixtures import use_installed_runtime
from .scenarios import respond
from .ui_smoke import main, open_trials


def probe(index):
    label, expression = [
        ("有效反应时数量", "int(tables[0]['rt_ms'].notna().sum())"),
        ("反应时中位数", "float(tables[0]['rt_ms'].median())"),
    ][index]
    return {
        "probe": {
            "purpose": "核对" + label,
            "measures": [
                {
                    "key": "m1",
                    "table": 0,
                    "label": label,
                    "fields": ["rt_ms"],
                    "unit": "毫秒" if index else "条",
                }
            ],
            "code": "metrics['m1']=" + expression,
        }
    }


def concurrent_chat(page, bridge, pool):
    # Playwright's synchronous binding would block all other bridge calls during a
    # chat. Keep the real Bridge.call and give it a WebView-style worker thread.
    replies = {}

    def start(args):
        token = args["request_id"]
        assert token and token not in replies
        replies[token] = pool.submit(bridge.call, "chat", args)

    def poll(token):
        pending = replies[token]
        return pending.result() if pending.done() else None

    page.expose_function("beginTestChat", start)
    page.expose_function("pollTestChat", poll)
    page.evaluate("""() => {
        const api = window.pywebview.api, call = api.call
        api.call = async (action, args) => {
            if (action !== 'chat') return call(action, args)
            await window.beginTestChat(args)
            while (true) {
                const result = await window.pollTestChat(args.request_id)
                if (result) return result
                await new Promise(resolve => setTimeout(resolve, 80))
            }
        }
    }""")


def scenario(page, bridge, tmp, shot):
    started_topic = threading.Event()
    release_topic = threading.Event()
    release_plan = threading.Event()
    release_chat = threading.Event()
    topic = "帮我探索反应时的分布"
    question = "请复核反应时的有效数量和中位数"

    def service(prompt, data):
        if data.get("direction") == topic:
            started_topic.set()
            assert release_topic.wait(35)
            return respond(prompt, data)
        chat = "追问分类" in prompt
        plan = "设计一个" in prompt
        if chat and data["text"] != question:
            # Legacy or non-compliant model replies can mix findings and source.
            reply = respond(prompt, data)
            reply["answer"] = "核对字段 `rt_ms`。\n\n```python\nprint('internal-only')\n```"
            return reply
        state = data.get("context", data).get("exploration")
        if not state:
            return respond(prompt, data)
        assert not state.get("error"), state
        completed = state["rounds"]
        if completed == 1:
            if plan:
                assert release_plan.wait(35)
            if chat:
                assert release_chat.wait(35)
        if completed < 2:
            return probe(completed)
        return respond(prompt, data)

    def button(name):
        return page.get_by_role("button", name=name, exact=True).first

    def verify(card):
        summary = card.locator(":scope > details > summary")
        summary.filter(has_text="2 轮").wait_for()
        assert not card.locator(".probeRound").first.is_visible()
        summary.click()
        assert not card.locator("pre, .probeScript").count()
        assert "查看本地探索脚本" not in card.inner_text()
        for i in range(2):
            row = card.locator(".probeRound").nth(i)
            spec = probe(i)["probe"]
            assert spec["purpose"] in row.locator("h4").inner_text()
            assert spec["measures"][0]["label"] in row.locator(".probeFinding p").inner_text()
            assert spec["code"] not in row.text_content()
        summary.click()

    def save(card, count):
        card.get_by_role("button", name="保存为分支").click()
        page.locator("main .flowStep").last.wait_for()
        assert len(bridge._p.info["nodes"]) == count
        node = bridge._p.info["nodes"][-1]
        assert node["retained_exploration"] and node["status"] == "done"
        assert node["blocks"], "Saved calculations still support replay"
        assert "本地探索脚本" not in page.locator("main").text_content()
        assert probe(0)["probe"]["code"] not in page.locator("main").text_content()
        assert bridge._p.info["current"] == node["id"]
        return node["id"]

    def send(text):
        page.locator(".composer textarea").fill(text)
        page.locator(".composer .send").click()

    bridge._agent.ask = service
    page.set_default_timeout(15000)
    page.set_viewport_size({"width": 1260, "height": 750})
    with MonkeyPatch.context() as patch, ThreadPoolExecutor(1) as pool:
        use_installed_runtime(patch, tmp / "exploration-runtime")
        concurrent_chat(page, bridge, pool)
        open_trials(page, bridge, tmp)
        # The first message is an exploration job, before any analysis exists.
        composer = page.locator(".composer textarea")
        progress = page.locator(".chatProgress")
        first_message = page.locator(".bubble.user").filter(has_text=topic)
        composer.fill(topic)
        composer.press("Enter")
        try:
            first_message.wait_for(timeout=2500)
            assert first_message.count() == 1 and not composer.input_value()
            assert not composer.is_editable() and page.locator(".composer .send").is_disabled()
            progress.get_by_role("status").wait_for()
            page.locator("main .questionBox button:enabled").filter(has_text="取消探索").wait_for()
            assert started_topic.wait(30)
            progress.get_by_role("button", name="取消", exact=True).click()
            page.get_by_text("已取消探索，输入已保留。").wait_for(timeout=4000)
            assert composer.is_editable() and composer.input_value() == topic
            assert not first_message.count() and not progress.count()
            assert not bridge._p.info["nodes"]
        finally:
            release_topic.set()
        button("帮我探索数据").click()
        page.locator("main .promptItem").first.wait_for(timeout=90000)
        assert composer.input_value() == topic and not first_message.count()
        composer.fill("")
        overview = page.locator("main .localRounds")
        assert not bridge._p.info["nodes"]
        verify(overview)
        shot("local-facts")
        saved = save(overview, 1)
        button("项目概览").click()
        overview.get_by_role("button", name="查看分支").click()
        page.locator("main .flowStep").last.wait_for()
        assert bridge._p.info["current"] == saved and len(bridge._p.info["nodes"]) == 1
        button("项目概览").click()
        page.locator("main .promptItem").first.click()
        try:
            plan_progress = page.locator("main .activeRun .localRounds")
            plan_progress.get_by_text("本机探索 · 1 轮").wait_for()
            assert not plan_progress.locator("button").count()
            assert not page.locator(".overlay").count()
        finally:
            release_plan.set()
        button("采纳并运行").wait_for()
        verify(page.locator("main .localRounds"))
        assert len(bridge._p.info["nodes"]) == 2
        plan = bridge._p.info["nodes"][-1]
        assert plan["status"] == "pending"
        send("解释一下当前方案")
        page.locator(".bubble.assistant").first.wait_for()
        assert not page.locator(".bubble.assistant .localRounds").count()
        reply = page.locator(".bubble.assistant").first.text_content()
        assert "rt_ms" in reply and "internal-only" not in reply
        assert page.locator(".bubble.assistant").first.evaluate(
            "(b) => b.clientHeight < b.closest('.thread').clientHeight / 2"
        ), "A short reply must not occupy the entire conversation panel."
        send(question)
        pending = page.locator(".bubble.user").filter(has_text=question)
        try:
            pending.wait_for(timeout=2500)
            assert pending.count() == 1 and not composer.input_value()
            assert not composer.is_editable() and page.locator(".composer .send").is_disabled()
            progress.get_by_text("本机探索 · 1 轮").wait_for()
            assert not progress.locator(".probeAction").count()
            assert not page.locator(".overlay").count()
            button("项目概览").click()
            assert not progress.count()
            assert not page.locator(".composer textarea").input_value()
            page.locator(".pathDraft").filter(has_text="配对样本").last.click()
            progress.get_by_text("本机探索 · 1 轮").wait_for()
            assert pending.count() == 1 and not composer.is_editable()
            shot("chat-progress")
            progress.get_by_role("button", name="取消").click()
            page.get_by_text("已取消追问，输入已保留。").wait_for(timeout=4000)
            assert composer.is_editable() and composer.input_value() == question
            assert not pending.count() and not progress.count()
        finally:
            release_chat.set()
        page.get_by_text("已取消追问，输入已保留。").wait_for()
        assert page.locator(".composer textarea").input_value() == question
        assert len(plan["messages"]) == 2
        send(question)
        answer = page.locator(".bubble.assistant .localRounds")
        answer.get_by_role("button", name="保存为分支").wait_for(timeout=90000)
        assert len(bridge._p.info["nodes"]) == 2
        assert len(plan["messages"]) == 4
        assert pending.count() == 1 and composer.is_editable() and not composer.input_value()
        verify(answer)
        shot("chat-result")
        page.get_by_role("button", name="Switch to English").click()
        page.set_viewport_size({"width": 765, "height": 615})
        page.get_by_title("Show assistant", exact=True).click()
        answer.get_by_role("button", name="Save branch").wait_for()
        answer.locator(":scope > details > summary").click()
        page.wait_for_function("""() => {
            const thread = document.querySelector('.thread')
            const fact = thread.querySelector('.probeFinding')
            return fact.getBoundingClientRect().bottom <= thread.getBoundingClientRect().bottom
        }""")
        assert "Round 2" in answer.inner_text()
        assert probe(1)["probe"]["purpose"] in answer.inner_text()
        assert question in page.locator(".thread").inner_text()
        assert "View local script" not in answer.text_content()
        assert probe(1)["probe"]["code"] not in answer.text_content()
        assert answer.locator("b").first.evaluate(
            "(b) => b.getBoundingClientRect().right < b.closest('.localRounds').querySelector('.probeAction').getBoundingClientRect().left"
        )
        assert not page.locator(".thread").evaluate("(t) => t.scrollWidth > t.clientWidth + 1")
        shot("chat-result-en")
        page.set_viewport_size({"width": 1260, "height": 750})
        page.get_by_role("button", name="切换为中文").click()
        answer.get_by_role("button", name="保存为分支").wait_for()
        save(answer, 3)
        page.locator(".pathDraft").filter(has_text="配对样本").last.click()
        answer.get_by_role("button", name="查看分支").wait_for()
        save(page.locator("main .localRounds"), 4)
        print("Overview, planning, chat, cancellation and saved branches passed.")


if __name__ == "__main__":
    main(scenario)
