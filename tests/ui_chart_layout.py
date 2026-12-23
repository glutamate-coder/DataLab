"""Layout checks for two panels with uncertainty intervals and a figure note."""

from unittest.mock import patch

from lab import showcase
from lab.project import Project


def sample():
    layout = dict(height=330, showlegend=False, margin=dict(t=65, b=80, l=76, r=22), annotations=[])
    traces = []
    for suffix, domain, name, values, err, color in [
        ("", [0, 0.425], "value", [0.115562, 0.110124], [0.011438, 0.023239], "#4c78a8"),
        ("2", [0.575, 1], "capital", [0.230678, 0.310065], [0.049932, 0.034015], "#f58518"),
    ]:
        x, y = "x" + suffix, "y" + suffix
        traces.append(
            dict(
                type="bar",
                name=name,
                xaxis=x,
                yaxis=y,
                x=["合并 OLS", "企业固定效应"],
                y=values,
                marker=dict(color=color),
                error_y=dict(type="data", array=err, visible=True),
                text=[f"{v:.4f}" for v in values],
                textposition="outside",
                cliponaxis=False,
            )
        )
        layout["xaxis" + suffix] = dict(domain=domain, anchor=y, title=dict(text="模型"))
        layout["yaxis" + suffix] = dict(anchor=x, title=dict(text=f"斜率（inv 单位/{name} 单位）"))
        layout["annotations"].append(
            dict(
                text=f"差值（FE−合并 OLS） {values[1] - values[0]:.6f}<br>相对变化 {(values[1] / values[0] - 1) * 100:.2f}%",
                x=sum(domain) / 2,
                y=1.03,
                xref="paper",
                yref="paper",
                yanchor="bottom",
                xanchor="center",
                showarrow=False,
            )
        )
    layout["annotations"].append(
        dict(
            text="误差棒为 ±1.96 × 普通非稳健标准误（95% 正态近似），未聚类，不做稳健推断",
            x=0.5,
            y=-0.23,
            xanchor="center",
            yanchor="top",
            xref="paper",
            yref="paper",
            showarrow=False,
        )
    )
    return dict(title="两个模型的斜率与置信区间", traces=traces, layout=layout)


def multi_row():
    """A paper note between two coefficient panels and a full-width bar chart."""
    chart = sample()
    layout = chart["layout"]
    layout.update(
        height=800,
        margin=dict(t=110, b=150, l=80, r=40),
        barmode="stack",
        bargap=0.28,
        hovermode="closest",
        xaxis3=dict(anchor="y3", domain=[0, 1], range=[0, 100], title=dict(text="所占比例（%）")),
        yaxis3=dict(anchor="x3", domain=[0.07, 0.39], title=dict(text="变量")),
    )
    notes = layout["annotations"]
    for i, (suffix, domain) in enumerate((("", [0, 0.44]), ("2", [0.56, 1]))):
        layout["xaxis" + suffix]["domain"] = domain
        layout["yaxis" + suffix]["domain"] = [0.58, 0.93]
        notes[i].update(
            xref="x" + suffix + " domain",
            yref="y" + suffix + " domain",
            x=0.5,
            y=1.15,
            yanchor="auto",
        )
    notes[2].update(y=0.49, yanchor="auto", font=dict(size=11))
    for values, color, name in [
        ([24, 6.7, 59.7], "#72b7b2", "企业内"),
        ([76, 93.3, 40.3], "#e45756", "企业间"),
    ]:
        chart["traces"].append(
            dict(
                type="bar",
                orientation="h",
                name=name,
                xaxis="x3",
                yaxis="y3",
                x=values,
                y=["inv", "value", "capital"],
                text=[f"{v:.1f}%" for v in values],
                textposition="inside",
                marker=dict(color=color),
                hovertemplate="变量=%{y}<br>" + name + "占比=%{x:.2f}%<extra></extra>",
            )
        )
    return chart


def assert_row_spacing(plot):
    # Use printed elements only, so the same test works on exported SVG.
    metrics = plot.evaluate("""el=>{
        const boxes=q=>Array.from(el.querySelectorAll(q),e=>e.getBoundingClientRect())
        const titles=boxes('.xtitle,.x2title'), [caption]=boxes('g.annotation[data-index="2"]')
        const bars=boxes('.x3y3 .point path'), labels=boxes('.x3y3 .bartext')
        return {
          titles:titles.length, bars:bars.length, labels:labels.length,
          above:caption.top-Math.max(...titles.map(b=>b.bottom)),
          below:Math.min(...bars.map(b=>b.top))-caption.bottom,
          rotated:labels.some(b=>b.width<b.height),
          whiskers:boxes('.errorbar path').length
        }
    }""")
    assert metrics["titles"] == 2 and metrics["bars"] == metrics["labels"] == 6, metrics
    assert min(metrics["above"], metrics["below"]) >= 7, metrics
    assert metrics["whiskers"] == 4 and not metrics["rotated"], metrics


def check_row_layout(page, plot, button, tmp, ready):
    page.add_style_tag(content=".chart > .plotViewport {width:573px;max-width:100%}")
    page.set_viewport_size({"width": 1260, "height": 1040})
    plot.locator(".x3y3 .bartext").nth(5).wait_for()
    plot.scroll_into_view_if_needed()
    page.wait_for_timeout(350)
    assert_row_spacing(plot)
    # Point at the outer segment via Plotly's transparent drag layer.
    plot.locator(".x3y3 .trace.bars").nth(1).locator(".point path").first.hover(force=True)
    plot.locator(".hoverlayer .hovertext").wait_for(timeout=4000)
    assert plot.evaluate("""el=>{
       const tip=el.querySelector('.hoverlayer .hovertext').getBoundingClientRect()
       return Array.from(el.querySelectorAll('.x3y3 .bartext')).every(t=>{
          const r=t.getBoundingClientRect()
          return r.right<=tip.left||r.left>=tip.right||r.bottom<=tip.top||r.top>=tip.bottom
       })
    }""")
    page.mouse.move(3, 4)
    page.set_viewport_size({"width": 960, "height": 544})
    button("放大查看").click()
    expanded = page.locator("dialog.chartDialog[open] " + ready)
    expanded.wait_for()
    assert_row_spacing(expanded)
    page.set_viewport_size({"width": 1360, "height": 1040})
    page.wait_for_timeout(400)
    assert_row_spacing(expanded)
    page.keyboard.press("Escape")
    page.locator(".toast").wait_for(state="hidden")
    button("SVG").click()
    page.get_by_text("图表已导出", exact=True).wait_for(timeout=8000)
    preview = page.context.browser.new_page()
    try:
        preview.set_content((tmp / "chart.svg").read_text(encoding="utf8"))
        assert_row_spacing(preview.locator("svg").first)
    finally:
        preview.close()


def assert_legible(plot):
    limits = plot.evaluate("""el => {
        const boxes=sel=>Array.from(el.querySelectorAll(sel),e=>e.getBoundingClientRect())
        const labels=boxes('.bartext'), errors=boxes('.errorbar path')
        const titles=boxes('.xtitle,.x2title'), notes=boxes('g.annotation')
        const frame=el.getBoundingClientRect()
        const hits=(a,b)=>a.left < b.right+2 && b.left < a.right+2 && a.top < b.bottom+2 && b.top < a.bottom+2
        const clipped=r=>r.width<1||r.left<frame.left-1||r.right>frame.right+1||r.top<frame.top-1||r.bottom>frame.bottom+1
        const text=[...labels,...titles,...notes]
        return {labels:labels.length, errors:errors.length, titles:titles.length, notes:notes.length,
            clipped:text.filter(clipped).length,
            overlaps:text.filter((r,i)=>[...errors,...text.slice(i+1)].some(b=>hits(r,b))).length}
    }""")
    assert limits == dict(labels=4, errors=4, titles=2, notes=3, clipped=0, overlaps=0), limits


def scenario(page, bridge, tmp, shot):
    key = "grunfeld" if (showcase.BUNDLES / "grunfeld.zip").exists() else "flights"
    path = showcase.open_case(tmp, key)
    p = Project(path, bridge._agent)
    run = p.info["nodes"][3] if key == "grunfeld" else p.node(p.info["current"])
    p.info["current"] = run["id"]
    p.info["paths"]["selection"] = {}
    run["result"]["charts"] = [sample()]
    run["evidence"][run["ops"][-1]["id"]]["charts"] = [0]
    p.persist()
    bridge._choose = lambda mode, **kw: [
        str(tmp / kw["save_filename"] if "save_filename" in kw else path)
    ]
    bridge._agent.ask = lambda *_: {"source": "chart(title, traces, layout)"}

    def button(name):
        return page.get_by_role("button", name=name, exact=True).first

    page.set_viewport_size({"width": 1260, "height": 960})
    button("打开已有文件夹").click()
    button("查看结果").click()
    ready = '.plotViewport[aria-busy="false"] .js-plotly-plot'
    plot = page.locator("main .chart > " + ready).first
    plot.wait_for(timeout=10000)
    assert_legible(plot)
    plot.scroll_into_view_if_needed()
    shot("dual-fixed")
    plot.screenshot(path=".local/dual-chart.png")
    # Even an unchanged script should not bring back overlapping labels.
    button("重新绘图").click()
    page.get_by_role("dialog").locator("textarea").fill(
        "让数值和误差棒分开，底部图注不要压在横轴标题上"
    )
    with patch("lab.redraw.render", side_effect=lambda _, figure, source: figure):
        button("仅更新此图").click()
        page.get_by_label("图表版本").wait_for(timeout=10000)
    assert_legible(plot)
    saved = bridge._p.node(run["id"])
    assert saved["result"]["charts"][0] == saved["variants"][0]["chart"] == sample()
    button("放大查看").click()
    expanded = page.locator("dialog.chartDialog[open] " + ready)
    expanded.wait_for()
    assert_legible(expanded)
    page.keyboard.press("Escape")
    for width in (1550, 1130):
        page.set_viewport_size({"width": width, "height": 830})
        page.wait_for_timeout(500)
        assert_legible(plot)
    button("SVG").click()
    page.get_by_text("图表已导出", exact=True).wait_for(timeout=8000)
    svg = (tmp / "chart.svg").read_text(encoding="utf8")
    preview = page.context.browser.new_page()
    preview.set_content(svg)
    assert_legible(preview.locator("svg").first)
    preview.close()
    # Other models use numeric data annotations rather than bar.text.
    annotated = sample()
    notes = annotated["layout"]["annotations"]
    notes[-1].update(y=0, yshift=-35)
    notes[-1]["text"] += (
        "。两个面板采用不同的纵坐标刻度。差值只作描述性对照，不表示系数差异已通过检验。"
    )
    for trace in annotated["traces"]:
        trace.pop("textposition")
        for x, y, text in zip(trace["x"], trace["y"], trace.pop("text")):
            notes.append(
                dict(
                    x=x,
                    y=y,
                    text=text,
                    xref=trace["xaxis"],
                    yref=trace["yaxis"],
                    showarrow=False,
                    yanchor="bottom",
                )
            )
    button("重新绘图").click()
    page.get_by_role("dialog").locator("textarea").fill("给每个柱子标数值，添加解释")
    with patch("lab.redraw.render", return_value=annotated):
        button("仅更新此图").click()
        page.get_by_label("图表版本").locator("option").nth(2).wait_for(state="attached")
    plot.locator("g.annotation").nth(6).wait_for()
    assert plot.evaluate("""el=>{
       const rects=q=>Array.from(el.querySelectorAll(q),e=>e.getBoundingClientRect())
       const errors=rects('.errorbar path'), caption=rects('g.annotation')[2]
       const canvas=el.getBoundingClientRect()
       return caption.width<canvas.width && caption.bottom<canvas.bottom &&
         !rects('g.annotation').slice(3).some(l=>errors.some(e=>e.right>l.left && e.left<l.right && e.bottom>l.top && e.top<l.bottom))
    }""")
    button("重新绘图").click()
    page.get_by_role("dialog").locator("textarea").fill("在下方加一组对照图")
    with patch("lab.redraw.render", return_value=multi_row()):
        button("仅更新此图").click()
        page.get_by_label("图表版本").locator("option").nth(3).wait_for(state="attached")
    export_dir = tmp / "multi-row"
    export_dir.mkdir()
    bridge._choose = lambda mode, **kw: [str(export_dir / kw["save_filename"])]
    check_row_layout(page, plot, button, export_dir, ready)
    print("Single and multi-row panels, error bars, captions, hover, resize and SVG passed")


if __name__ == "__main__":
    from .ui_smoke import main

    main(scenario)
