"""Run a single new plotting script against a saved figure, never the analysis."""

import ast
import copy
import math
import re
import tempfile
import threading
import uuid
from pathlib import Path

from . import contracts, runner
from .tasks import CodeTimer

PROMPT = """只写一张交互图的 Python 绘图脚本。按 request 要求编辑选中的图，不要设计方案、重新分析或输出说明。
脚本在本地已有 title（当前图名）、traces（当前 Plotly.js 3 系列字典列表，含实际数据）、layout（当前布局字典）、np 和 pd。
series 只描述各系列的名称、类型和字段结构，数组长度不是数据。实际值必须从 traces 读取。只改样式时就地更新指定属性，保留其他配置。换图形类型时按原数据和字段含义重建系列和布局，同步更新标题或注释中过时的图名，确保维度、单位、标签、分组对应，不编造数值，不改变筛选、统计口径或分析结论。
不要重写数据或把实际数组放进脚本。注意嵌套配置可能未定义，用 setdefault 初始化字典。layout_info 提供子图范围、边距、轴标题长度和注释位置。series 的 placement 描述系列归属及是否有误差棒。修改重叠时逐个子图检查，主动改变冲突元素的位置，不要只放大画布。数值不要压在误差棒上，可移至柱内或悬停。为图注和坐标标题分别预留空间，去掉重复的轴标题，长图注可分行。多行子图中，把行间说明放在上排所有横轴标题下方，确保不碰到下一排图，空间不够时增大行距。保留原有区间、单位和限定说明。
只调用一次 chart(title, 新系列列表, 新布局字典)。每个系列写明 type，自适应宽高。只操作已有字典和列表，不导入 plotly 或其他绘图库，不使用文件、网络、链接、HTML、外部资源、其他输出或系统命令。
返回 {"source":"可直接执行的多行 Python 代码，不要代码围栏"}。若现有数据不足或需要重新计算，返回 {"reason":"简述原因和所需数据"}。"""


def _numbers(obj, keys):
    return {
        k: obj[k]
        for k in keys
        if type(obj.get(k)) in (float, int) and math.isfinite(obj[k])
    }


def _ref(value, axis):
    if isinstance(value, str) and re.fullmatch(rf"{axis}\d*(?: domain)?|paper", value):
        return value
    return axis


def _series_layout(trace):
    info = {axis + "axis": _ref(trace.get(axis + "axis"), axis) for axis in "xy"}
    for key, choices in (
        ("orientation", ("h", "v")),
        ("textposition", ("inside", "outside", "auto", "none")),
    ):
        if trace.get(key) in choices:
            info[key] = trace[key]
    for axis in "xy":
        error = trace.get("error_" + axis)
        if isinstance(error, dict) and error.get(
            "visible", "array" in error or "value" in error
        ):
            info["error_" + axis] = True
    return info


def _layout_info(layout):
    # Only transmit geometry. Annotation text, data coordinates, tick values
    # and axis ranges can contain the actual observations.
    info = _numbers(layout, ("height", "width"))
    if isinstance(layout.get("margin"), dict):
        info["margin"] = _numbers(layout["margin"], "ltrb")
    axes = {}
    for key, axis in layout.items():
        if not re.fullmatch(r"[xy]axis\d*", key) or not isinstance(axis, dict):
            continue
        meta = _numbers(axis, ("tickangle",))
        domain = axis.get("domain")
        if (
            isinstance(domain, list)
            and len(domain) == 2
            and all(type(x) in (float, int) and 0 <= x <= 1 for x in domain)
        ):
            meta["domain"] = domain
        title = axis.get("title")
        if isinstance(title, dict):
            meta.update(_numbers(title, ("standoff",)))
            title = title.get("text")
        meta["title_chars"] = len(title) if isinstance(title, str) else 0
        axes[key] = meta
        if len(axes) >= 24:
            break
    info["axes"] = axes
    notes = layout.get("annotations")
    if isinstance(notes, list):
        info["annotation_count"] = len(notes)
        info["annotations"] = []
        for index, note in enumerate(notes[:24]):
            if not isinstance(note, dict):
                continue
            meta = _numbers(note, ("xshift", "yshift", "textangle"))
            meta.update(
                index=index,
                text_chars=len(str(note.get("text", ""))),
                showarrow=bool(note.get("showarrow", True)),
            )
            for axis in "xy":
                ref = _ref(note.get(axis + "ref"), axis)
                meta[axis + "ref"] = ref
                if ref == "paper" or ref.endswith(" domain"):
                    meta.update(_numbers(note, (axis,)))
                anchor = note.get(axis + "anchor")
                if anchor in (
                    "auto",
                    "left",
                    "center",
                    "right",
                    "top",
                    "middle",
                    "bottom",
                ):
                    meta[axis + "anchor"] = anchor
            info["annotations"].append(meta)
    return info


def script_for(agent, figure, request, *, runtime=None):
    series = [
        {
            "type": t.get("type"),
            "name": t.get("name"),
            "placement": _series_layout(t),
            "fields": {
                k: f"数组，长度 {len(v)}" if isinstance(v, list) else type(v).__name__
                for k, v in t.items()
            },
        }
        for t in figure["traces"]
    ]
    reply = agent.ask(
        PROMPT,
        {
            "title": figure["title"],
            "series": series,
            "layout_keys": list(figure.get("layout", {})),
            "layout_info": _layout_info(figure.get("layout", {})),
            **({"environment": runner.environment_info(runtime)} if runtime else {}),
            "request": request,
        },
    )
    return _script(reply)


def _script(reply):
    reply = contracts.object_reply(reply)
    if reply.get("reason") not in (None, ""):
        raise ValueError(contracts.required(reply["reason"], "绘图修改说明"))
    source = contracts.python_source(reply.get("source"))
    try:
        tree = ast.parse(source, "chart.py")
        # Some providers add an unused Plotly Python import to a pure dictionary edit.
        # Remove only standalone, unused imports. Never rewrite any user expression.
        used = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
        lines = source.split("\n")
        for stmt in tree.body:
            if not isinstance(stmt, (ast.Import, ast.ImportFrom)):
                continue
            if isinstance(stmt, ast.ImportFrom):
                modules = [(stmt.module or "").split(".")[0]]
                names = {alias.asname or alias.name for alias in stmt.names}
            else:
                modules = [alias.name.split(".")[0] for alias in stmt.names]
                names = {
                    alias.asname or alias.name.split(".")[0] for alias in stmt.names
                }
            if (
                set(modules) == {"plotly"}
                and "*" not in names
                and names.isdisjoint(used)
                and stmt.lineno == stmt.end_lineno
                and lines[stmt.lineno - 1].strip()
                == ast.get_source_segment(source, stmt)
            ):
                lines[stmt.lineno - 1] = ""
        source = "\n".join(lines).strip()
        compile(source, "chart.py", "exec")
    except (SyntaxError, ValueError, OverflowError, RecursionError):
        raise contracts.ModelReplyError(
            "绘图脚本语法无效。原图已保留，请重试。"
        ) from None
    return source


def render(runtime, figure, source):
    # No data files, checkpoints or previous script are passed to the worker.
    body = (
        f"title = {figure['title']!r}\ntraces = {figure['traces']!r}\n"
        f"layout = {figure.get('layout', {})!r}\n{source}"
    )
    if (runtime / ".sync-pending").exists() or not (runtime / ".venv/Lib/site-packages/numpy").is_dir():
        runner.prepare(runtime)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        result = runner.execute(
            runtime,
            [],
            [],
            body,
            Path(tmp),
            42,
            "",
            threading.Event(),
            lambda _: None,
            CodeTimer(),
        )
    if len(result["charts"]) != 1 or any(
        result.get(k) for k in ("metrics", "tables", "answer", "checks", "checkpoint")
    ):
        raise ValueError("绘图脚本必须只输出一张图。原图和计算结果已保留。")
    chart = result["charts"][0]
    if (
        not chart.get("title")
        or not chart["traces"]
        or any(
            not isinstance(t.get("type"), str) or not t["type"].strip()
            for t in chart["traces"]
        )
    ):
        raise ValueError("新图缺少标题、数据系列或图形类型。原图已保留。")
    return {
        "title": chart["title"],
        "traces": chart["traces"],
        "layout": chart.get("layout", {}),
    }


def _versions(node, origin, index):
    return [
        v
        for v in node.get("variants", [])
        if v.get("source_run") == origin and v["index"] == index and v.get("chart")
    ]


def _select(project, args, *, latest=False):
    node = project.node(args["id"])
    index = args["index"]
    origin = args.get("source_run") or node["id"]
    if node["status"] != "done" or type(index) is not int or index < 0:
        raise ValueError("请选择已完成分析中的图表")
    if origin != node["id"] and not any(
        e.get("source_run") == origin and index in e.get("charts", [])
        for e in node.get("evidence", {}).values()
    ):
        raise ValueError("图表不属于当前分析")
    charts = project.source(origin)["result"]["charts"]
    if index >= len(charts) or not charts[index] or not charts[index].get("traces"):
        raise ValueError("没有可用的绘图数据")
    versions = _versions(node, origin, index)
    base = args.get("base", len(versions))
    if type(base) is not int or not 0 <= base <= len(versions):
        raise ValueError("图表版本不存在")
    if latest and (
        args.get("base") != len(versions) or (base and versions[-1].get("auto_layout"))
    ):
        raise ValueError("图表版本已更新，请查看最新图表。")
    figure = versions[base - 1]["chart"] if base else charts[index]
    return node, dict(index=index, source_run=origin, base=base), figure


def _save(project, node, version):
    if project.node(node["id"]) is not node:
        raise ValueError("分析已变更，请重新选择图表")
    old = node.get("variants")
    node["variants"] = [*(old or []), version]
    try:
        project.persist()
    except Exception:
        if old is None:
            del node["variants"]
        else:
            node["variants"] = old
        raise


def redraw(project, args, layouts=None):
    request = args["request"].strip()
    if not request:
        raise ValueError("请填写绘图修改要求")
    with project.lock:
        agent = copy.deepcopy(project.agent)
        agent.require_enabled()
        node, ref, figure = _select(project, args)
    source = script_for(agent, figure, request, runtime=project.runtime)
    chart = render(project.runtime, figure, source)
    version = dict(
        **ref, request=request, model=agent.cfg.v["model"], source=source, chart=chart
    )
    with project.lock:
        _save(project, node, version)
        if layouts is not None:
            origin, index = ref["source_run"], ref["index"]
            layouts.drawn.add(
                (node["id"], origin, index, len(_versions(node, origin, index)))
            )
    return version


LAYOUT_PROMPT = """只修复一张现有交互图的排版。工作台已在本地尝试调整，issues 是仍然重叠或越界的元素，单位为像素。
width、height 是当前可用画布尺寸。kind、other 是元素类型，edge 是越界方向，trace、index 等从零开始。series 和 layout_info 只含排版元数据，不含标签原文与数据。
本地 Python 环境已有 title、traces、layout，分别为当前图名、Plotly.js 3 系列字典列表和布局字典。直接使用它们，根据实际字段编写简短修改脚本，最后只调用一次 chart(title, traces, layout)。
只调整导致冲突的排版属性。散点图的 point 与 marker 或 point 冲突时优先按 trace 和 index 调整标签的 textposition，可用与数据点等长的位置列表，只移动冲突标签，不改无关坐标轴或图例。系列排版只改 textposition、textangle 或 domain，勿改 cliponaxis、mode 或可见性，保留无关点的位置。布局按需修改高度、margin、legend 的位置与方向、子图 domain、坐标标题间距、tickangle、automargin、注释的 xshift/yshift 与锚点、系列 textposition 与 textangle、色条位置。检查留白能否容纳文字和图例。可按需读取本地标签长度，在注释或标题中插入 <br> 换行，但不能删除、隐藏、缩短文字或减小到难以阅读。
保留所有标题、标签、注释、单位、图例、系列及其顺序、类型、数据、误差区间、颜色映射、轴范围、分组及统计含义。不要更改筛选或重新分析。禁止导入 plotly、使用文件、网络、外部资源、链接、系统命令或生成其他输出。
用最少的改动直接调整，不编写通用碰撞算法。仅返回 {"source":"可执行的 Python 多行代码"}。代码字符串尽量用单引号，换行按 JSON 转义，不用围栏。无法只通过排版解决时返回 {"reason":"无法调整的原因"}。"""

_ELEMENTS = (
    "tick",
    "axis",
    "title",
    "legend",
    "annotation",
    "point",
    "marker",
    "bar",
    "slice",
    "cell",
    "colorbar",
    "other",
)
# Unknown/new trace types still render and can be repaired. Do not transmit
# arbitrary strings, field names or any of the original data as a diagnostic.
_TYPES = """bar barpolar box candlestick carpet choropleth choroplethmap choroplethmapbox
    cone contour contourcarpet densitymap densitymapbox funnel funnelarea heatmap histogram
    histogram2d histogram2dcontour icicle image indicator isosurface mesh3d ohlc parcats parcoords
    pie sankey scatter scatter3d scattercarpet scattergeo scattergl scattermap scattermapbox
    scatterpolar scatterpolargl scattersmith scatterternary splom streamtube sunburst surface
    table treemap violin volume waterfall""".split()


def _diagnostic(issue):
    if not isinstance(issue, dict) or issue.get("kind") not in _ELEMENTS:
        return None
    if issue.get("other") in _ELEMENTS:
        result = {"other": issue["other"]}
    elif issue.get("edge") in ("left", "right", "top", "bottom"):
        result = {"edge": issue["edge"]}
    else:
        return None
    result["kind"] = issue["kind"]
    for key in ("axis", "otherAxis"):
        if isinstance(issue.get(key), str) and re.fullmatch(
            r"[xy]axis\d{0,4}", issue[key]
        ):
            result[key] = issue[key]
    for key in ("index", "otherIndex", "trace", "otherTrace"):
        if type(issue.get(key)) is int and 0 <= issue[key] < 100_000_000:
            result[key] = issue[key]
    pixels = issue.get("pixels")
    if type(pixels) in (int, float) and 0 < pixels <= 100_000:
        result["pixels"] = math.ceil(pixels)
    return result


def _layout_request(figure, args):
    issues = args.get("issues")
    if not isinstance(issues, list):
        raise ValueError("缺少图表排版诊断。")
    details = [item for issue in issues[:24] if (item := _diagnostic(issue))]
    size = _numbers(args, ("width", "height"))
    if not details or len(size) < 2 or not all(0 < x <= 100_000 for x in size.values()):
        raise ValueError("没有可处理的排版诊断。")
    series = []
    for i, t in enumerate(figure["traces"][:64]):
        series.append(
            dict(
                index=i,
                type=t["type"] if t.get("type") in _TYPES else "other",
                placement=_series_layout(t),
                name_chars=len(str(t.get("name", ""))),
                lengths={
                    k: len(t[k])
                    for k in ("x", "y", "z", "text", "labels", "values")
                    if isinstance(t.get(k), list)
                },
            )
        )
    layout = figure.get("layout", {})
    info = _layout_info(layout)
    legend = layout.get("legend")
    if isinstance(legend, dict):
        info["legend"] = _numbers(legend, ("x", "y"))
        if legend.get("orientation") in ("h", "v"):
            info["legend"]["orientation"] = legend["orientation"]
    return dict(
        **size,
        issues=details,
        series=series,
        series_count=len(figure["traces"]),
        layout_info=info,
    )


def _without(obj, fields):
    skip = fields.split()
    return {k: v for k, v in obj.items() if k not in skip}


def _unwrapped(text, separator=""):
    if isinstance(text, list):
        return [_unwrapped(t, separator) for t in text]
    return (
        re.sub(r"<br\s*/?>", separator, text, flags=re.I)
        if isinstance(text, str)
        else text
    )


def _title(obj, separator=""):
    if "title" not in obj:
        return
    value = obj["title"]
    if isinstance(value, dict):
        value = _without(value, "x y xanchor yanchor automargin font pad standoff side")
        if not value:
            del obj["title"]
            return
        if value.keys() == {"text"}:
            value = value["text"]
    obj["title"] = _unwrapped(value, separator)


def _colorbar(obj):
    if not isinstance(obj.get("colorbar"), dict):
        return
    bar = _without(
        obj.pop("colorbar"),
        "x y xanchor yanchor xpad ypad len lenmode thickness thicknessmode orientation tickangle tickfont",
    )
    _title(bar)
    if bar:
        obj["colorbar"] = bar


def _content(figure, separator=""):
    """Compare all fields except editable geometry. New trace types need no data schema."""
    traces = []
    for item in figure["traces"]:
        trace = _without(
            item,
            "domain automargin textposition textangle insidetextanchor constraintext textfont insidetextfont outsidetextfont insidetextorientation",
        )
        position = item.get("textposition")
        if position == "none" or (isinstance(position, list) and "none" in position):
            trace["textposition"] = position
        for key in ("text", "name"):
            if key in trace:
                trace[key] = _unwrapped(trace[key])
        _colorbar(trace)
        if isinstance(trace.get("marker"), dict):
            marker = trace.pop("marker").copy()
            _colorbar(marker)
            if marker:
                trace["marker"] = marker
        traces.append(trace)
    layout = _without(figure.get("layout", {}), "height width margin autosize font")
    _title(layout, separator)
    for key, item in list(layout.items()):
        if not isinstance(item, dict):
            continue
        if re.fullmatch(r"[xy]axis\d*", key):
            item = _without(
                item,
                "domain automargin tickangle tickfont ticklabelstandoff ticklabelposition ticklabelshift titlefont",
            )
        elif key == "legend":
            item = _without(
                item,
                "orientation font x y xanchor yanchor entrywidth entrywidthmode tracegroupgap bgcolor bordercolor borderwidth",
            )
        elif re.fullmatch(r"coloraxis\d*", key):
            item = item.copy()
            _colorbar(item)
        elif key == "grid":
            item = _without(item, "xgap ygap")
        else:
            continue
        _title(item, separator)
        if item:
            layout[key] = item
        else:
            del layout[key]
    if layout.get("annotations"):
        notes = []
        for note in layout["annotations"]:
            data = _without(
                note,
                "font xshift yshift xanchor yanchor textangle align valign width height",
            )
            if "text" in data:
                data["text"] = _unwrapped(data["text"], separator)
            for axis in "xy":
                ref = note.get(axis + "ref")
                if ref == "paper" or str(ref).endswith(" domain"):
                    data.pop(axis, None)
                if (
                    note.get("showarrow", True)
                    and note.get("a" + axis + "ref", "pixel") == "pixel"
                ):
                    data.pop("a" + axis, None)
            notes.append(data)
        layout["annotations"] = notes
    return figure["title"], traces, layout


def _same_content(original, candidate):
    # A word-wrap may replace one space between words. This alternative
    # applies only to axis/plot titles and notes, never to data arrays.
    return _content(original) == _content(candidate) or _content(
        original, " "
    ) == _content(candidate, " ")


class LayoutRepairs:
    """Per-open-project state. Never make historical plots eligible on load."""

    def __init__(self):
        self.runs = set()
        self.drawn = set()
        self.attempted = set()
        self.pending = {}

    def propose(self, project, args):
        with project.lock:
            node, ref, figure = _select(project, args, latest=True)
            origin, index, base = ref["source_run"], ref["index"], ref["base"]
            key = (node["id"], origin, index, base)
            fresh = base == 0 and node["id"] == origin and origin in self.runs
            if args.get("manual") is not True and not fresh and key not in self.drawn:
                raise ValueError("历史图表请手动选择优化排版。")
            if key in self.attempted:
                raise ValueError("本版图表已尝试优化排版。")
            agent = copy.deepcopy(project.agent)
            agent.require_enabled()
            payload = _layout_request(figure, args)
            self.attempted.add(key)
        try:
            payload["environment"] = runner.environment_info(project.runtime)
            source = _script(agent.ask(LAYOUT_PROMPT, payload))
            chart = render(project.runtime, figure, source)
            if not _same_content(figure, chart):
                raise ValueError("排版修改改变了图表内容。")
        except Exception:
            # Script diagnostics may include data or source code.
            raise ValueError(
                "未能在保留原图内容的情况下完成排版优化。原图已保留。"
            ) from None
        version = dict(
            **ref,
            request="自动优化图表排版",
            model=agent.cfg.v["model"],
            source=source,
            chart=chart,
            auto_layout=True,
        )
        with project.lock:
            if _select(project, args, latest=True)[2] is not figure:
                raise ValueError("图表已变更，请查看最新版本。")
            token = uuid.uuid4().hex
            # A closed window may never send discardChartRepair.
            if len(self.pending) >= 8:
                del self.pending[next(iter(self.pending))]
            self.pending[token] = (node, figure, version)
        return {"token": token, "chart": copy.deepcopy(chart)}

    def finish(self, project, token, *, accept):
        with project.lock:
            pending = self.pending.pop(token, None)
            if not accept:
                return None
            if pending is None:
                raise ValueError("排版预览已失效。")
            node, figure, version = pending
            if (
                _select(project, dict(id=node["id"], **version), latest=True)[2]
                is not figure
            ):
                raise ValueError("图表已变更，请查看最新版本。")
            _save(project, node, version)
            return project.snapshot()
