"""Check the desktop hand-off, including cost boundaries and candidate rejection."""

from pathlib import Path

from lab import redraw, showcase
from lab.project import Project
from .ui_smoke import main


def scenario(page, bridge, tmp, shot):
    root = showcase.open_case(tmp, "flights")
    p = Project(root, bridge._agent)
    run = p.node(p.info["current"])
    axis = "每次观测的起止时间和分组说明" * 7
    chart = dict(
        title="按观测时间比较",
        traces=[dict(type="scatter", x=[1, 2, 3], y=[8, 12, 5], mode="lines+markers")],
        layout=dict(
            height=450,
            xaxis=dict(title=dict(text=axis)),
            legend=dict(title=dict(text="分组"), orientation="h"),
        ),
    )
    run["result"]["charts"] = [chart]
    p.persist()
    bridge._choose = lambda *_, **kwargs: [str(root)]
    attempts = []

    def answer(prompt, payload):
        if prompt == redraw.LAYOUT_PROMPT:
            attempts.append(payload)
            if len(attempts) == 1:
                return {"source": "chart(title,traces,layout)"}
            return {
                "source": """t=layout['xaxis']['title']
s=t['text']
t['text']='<br>'.join(s[k:k+26] for k in range(0,len(s),26))
layout['margin']=dict(l=60,b=150,t=20,r=30)
chart(title,traces,layout)"""
            }
        assert prompt == redraw.PROMPT
        return {"source": "chart(title,traces,layout)"}

    bridge._agent.ask = answer
    page.set_viewport_size({"width": 1240, "height": 900})

    def button(name):
        return page.get_by_role("button", name=name, exact=True).first

    button("打开已有文件夹").click()
    button("查看结果").click()
    bridge._p.runtime = Path("runtime").resolve()
    # An old chart only gets a local check. An identical candidate must be discarded.
    button("让 AI 调整排版").wait_for(timeout=15000)
    assert not attempts
    button("让 AI 调整排版").click()
    page.get_by_text("调整后仍有重叠", exact=False).first.wait_for(timeout=30000)
    assert len(attempts) == 1 and not page.get_by_label("图表版本").count()
    assert not bridge._layouts.pending
    page.evaluate("""()=>{
       const client=window.pywebview.api, call=client.call
       const pause=new Promise(res=>window.finishLayout=res)
       client.call=async (action,args)=>{
         if(action==='repairChart'){
           window.adjusting=true
           await pause
         }
         return call(action,args)
       }
    }""")
    button("重新绘图").click()
    page.get_by_role("dialog").locator("textarea").fill("保留标题和数据，调整视觉效果")
    button("仅更新此图").click()
    page.get_by_text("AI 正在调整排版", exact=False).first.wait_for(timeout=30000)
    try:
        page.wait_for_function("window.adjusting")
        # Model work must not block chart interaction or queue another request on resize.
        button("放大查看").click()
        page.locator('dialog.chartDialog[open] .plotViewport[aria-busy="false"]').wait_for()
        page.keyboard.press("Escape")
        page.set_viewport_size({"width": 1270, "height": 910})
    finally:
        page.evaluate("window.finishLayout()")
    page.get_by_label("图表版本").locator("option").nth(2).wait_for(state="attached", timeout=30000)
    plot = page.locator('main .chart > .plotViewport[aria-busy="false"] .js-plotly-plot').first
    plot.locator(".xtitle tspan.line").nth(2).wait_for()
    assert not page.get_by_text("部分文字可能重叠", exact=False).count()
    assert len(attempts) == 2 and all(axis not in str(call) for call in attempts)
    assert all(i["kind"] == "axis" for i in attempts[0]["issues"])
    assert not bridge._layouts.pending
    version = bridge._p.node(run["id"])["variants"][-1]
    assert version["auto_layout"] and version["base"] == 1
    assert version["chart"]["traces"] == chart["traces"]
    for v in ["1", "0", "2"]:
        page.get_by_label("图表版本").select_option(v)
        plot.wait_for()
    assert len(attempts) == 2
    assert bridge._p.node(run["id"])["result"]["charts"][0] == chart
    print("History is local; rejected candidate discarded; fresh redraw auto-fixed once.")


if __name__ == "__main__":
    main(scenario)
