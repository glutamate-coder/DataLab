"""Exercise a real WebView2 desktop window and its native Python bridge entirely offline."""

import tempfile
import time
from pathlib import Path

import webview
from pytest import MonkeyPatch

from .path_fixtures import use_installed_runtime
from .scenarios import make_trials, scripted_bridge


def main():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        root = Path(tmp) / "trials"
        make_trials(root)
        with MonkeyPatch.context() as patch:
            patch.setenv("DATALAB_DISABLE_UPDATE_CHECK", "1")
            use_installed_runtime(patch, root)
            bridge = scripted_bridge(Path(tmp), desktop=True)
            bridge._choose = lambda mode, **kw: [str(root)]
            exercise(bridge)


def exercise(api):
    errors = []
    w = webview.create_window(
        "DataLab UI test",
        str(Path("ui/dist/index.html").resolve()),
        js_api=api,
        hidden=True,
        width=1440,
        height=900,
    )
    api._window = w

    def wait(expression):
        for _ in range(155):
            if w.evaluate_js(expression):
                return
            time.sleep(0.2)
        raise AssertionError((expression, w.evaluate_js("document.body.innerText")[-300:]))

    def click(text, selector="button"):
        button = f"Array.from(document.querySelectorAll({selector!r})).find(b=>b.innerText.includes({text!r})&&!b.disabled)"
        wait(f"!!{button}")
        w.evaluate_js(f"{button}.click()")

    def send(text):
        w.evaluate_js(f"""(() => {{
            const input=document.querySelector('.composer textarea')
            Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(input,{text!r})
            input.dispatchEvent(new Event('input',{{bubbles:true}}))
        }})()""")
        wait("!!document.querySelector('.composer .send:enabled')")
        w.evaluate_js("document.querySelector('.composer .send').click()")

    def test():
        try:
            wait("!!document.querySelector('.usageNotice .primary:disabled')")
            w.evaluate_js("document.querySelector('.usageNotice input').click()")
            click("同意并继续")
            click("EN", ".languageToggle")
            wait(
                "document.documentElement.lang==='en' && document.body.innerText.includes('Open folder')"
            )
            click("中文", ".languageToggle")
            wait("document.documentElement.lang==='zh-CN'")
            click("打开已有文件夹")
            click("帮我探索数据")
            click("提示是否缩短了反应时间")
            wait("document.querySelectorAll('main .flowStep').length===3")
            assert len(api._p.info["nodes"]) == 1
            assert not api._p.info["nodes"][0].get("folder")
            click("采纳并运行")
            wait("!!document.querySelector('main .answer')")
            n = api._p.info["nodes"][0]
            assert n["status"] == "done" and n["result"]["metrics"]["配对人数"] == 48
            click("筛选正确试次", ".treeTarget")
            wait("document.querySelector('.context')?.innerText.endsWith('筛选正确试次')")
            assert w.evaluate_js("document.querySelectorAll('main .flowStep').length") == 1
            assert not w.evaluate_js("!!document.querySelector('main .answer')")
            send("为什么使用这种方法")
            wait("!!document.querySelector('.bubble.assistant')")
            assert n["messages"][-1]["at"]["op_id"] == n["ops"][0]["id"]
            send("能不能再试试别的方法")
            click("查看新方案", ".assistant button")
            wait("!!document.querySelector('.pathDiff')")
            click("采纳并运行")
            wait("!!document.querySelector('main .answer')")
            other = api._p.info["nodes"][-1]
            assert other["id"] != n["id"] and other["result"]["metrics"]["W"] == 110
            for name in ("配对样本 t 检验", "Wilcoxon 秩检验"):
                w.evaluate_js(
                    f"document.querySelector('input[aria-label=\"比较 {name}\"]').click()"
                )
            click("比较分支")
            wait("!!document.querySelector('.pathCompare')")
            w.evaluate_js("""document.querySelector('button[aria-label="Wilcoxon 秩检验"]')
                .dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,cancelable:true,clientX:90,clientY:400}))""")
            click("删除此分支", "[role=menuitem]")
            click("移入回收站", ".modal button")
            wait(
                "!document.querySelector('.pathCompare') && !!document.querySelector('button[title=项目回收站]')"
            )
            assert [x["id"] for x in api._p.info["nodes"]] == [n["id"]]
            w.evaluate_js("document.querySelector('button[title=项目回收站]').click()")
            click("恢复", ".historyEntry button")
            wait("""!!document.querySelector('button[aria-label="Wilcoxon 秩检验"]')""")
            assert api._p.node(other["id"])["result"]["metrics"]["W"] == 110
            w.evaluate_js("""document.querySelector('.treeQuestion')
                .dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,cancelable:true,clientX:90,clientY:400}))""")
            click("删除整个问题", "[role=menuitem]")
            click("移入回收站", ".modal button")
            wait("!!document.querySelector('button[title=项目回收站]')")
            w.evaluate_js("document.querySelector('button[title=项目回收站]').click()")
            click("彻底删除", ".historyEntry button")
            click("确认彻底删除", ".modal button")
            wait("!document.querySelector('button[title=项目回收站]')")
            assert not api._p.info["trash"]
            assert not api._p.folder(n).exists() and not api._p.folder(other).exists()
            assert api._p.file(n["inputs"][0]["path"]).exists()
            print("Native WebView2 passed, including restore and permanent deletion")
        except BaseException as e:
            errors.append(e)
        finally:
            w.destroy()

    webview.start(test, gui="edgechromium", private_mode=True)
    if errors:
        raise errors[0]


if __name__ == "__main__":
    main()
