"""Generate long approved stages in bounded batches. No partial program is executable."""

from __future__ import annotations

import re

from . import adaptive, contracts
from .sandbox import Cancelled

# A conservative default for providers that advertise context length but no generation limit.
MAX_BATCH = 3


def instructions(ctx, node, repairing, *, has_previous=False):
    """Describe only the runtime features available for this particular request."""
    count = len(node["ops"]) - len(node.get("prefix", []))
    if has_previous:
        return (
            '按 error 修复 previous 中的 Python 主体。只返回 {"blocks":[{"op_id":"原ID","source":"完整函数体"}],"needs_confirmation":""}。'
            "严格遵循 ordered_ops，逐字保留与故障无关的语句。括号报错按给出的行列只增、删或替换一个指定的括号，复制其余全部字符（包括空格和引号）。禁止抽取变量或重构表达式。若仅缺导入，只加一条 import，其余逐字复制。"
            "禁止补写 answer、checks、表或图，不能改变计算逻辑、筛选条件或口径。禁止跳过失败处、捕获后忽略、联网、读取凭据和文件、系统命令。"
            "按 context.environment.installed_packages 中的包版本修复，禁止安装依赖。"
            "如无法在原计算逻辑下修复，返回空 blocks，在 needs_confirmation 说明原因。"
        )
    parts = [
        """为已采纳的方案编写 Python 主体。只返回 {"blocks":[{"op_id":"原样复制ID","source":"多行函数体字符串"}],"needs_confirmation":""}。
按 ordered_ops 的顺序和 op_id 一一对应。approved 说明计算规则，不按其标题或子项另拆块。source 用 JSON 转义换行，首行无缩进，不写外层 def、解释或围栏。
优先简短直接的向量计算，省略重复读取、与目标无关的防御性代码和长注释。逐步执行，每块有独立局部变量。全局已有 pd、np、Path、files、keys、tables。其他库在使用它的块内导入，只使用批准的依赖。不得联网、启动子进程、读取环境变量、安装软件、写文件或读取衍生文件。
表格已按 context.datasets 顺序完整载入 DataFrame 列表 tables，直接使用 tables[i]，不得按文件名或路径重读。按 context.environment.installed_packages 中的发行包名和版本选用兼容 API，缺少必需依赖时用 needs_confirmation 说明。按实际列名和类型处理。数据先检查缺失、空组和分母。没有足够样本就说明局限，不虚构结果。只把确认的设计参数、固定随机种子作为常数，样本量、检验量及临界值等由实际输入动态计算。优先使用标准库函数和 scipy.stats、statsmodels。改变样本、模型、参数或口径须返回空 blocks 和具体 needs_confirmation。""",
    ]
    parts.append(f"本次恰好返回 {count} 个块。")
    if node.get("reuse") or ctx.get("reused"):
        parts.append(
            "tables[0] 已载入复用的中间表，字段以 context.reused.columns 为准，不能按原始数据重复处理。"
        )
    native = [d for d in ctx.get("datasets", []) if d.get("preview_only")]
    if native:
        from .probe import reader_instructions

        parts.append(
            "preview_only 且未替换成中间表的 tables[i] 只是预览。files 是路径列表，非字典。用 files[i] 的本地原件和 keys[i] 的选中项读取，"
            "核对原始形状和通道。向量先按指定维度汇总再转标量，只有 size==1 时可用 .item()。"
            + reader_instructions(
                [
                    {
                        "name": d.get("name", ""),
                        "container": d.get("meta", {}).get("container"),
                    }
                    for d in native
                ]
            )
        )
        if any(d.get("kind") in ("数组", "音频") for d in native):
            parts.append(
                "多通道等长信号用 pd.DataFrame({通道名: 向量.ravel(), ...}) 登记，保留后续需要的通道。"
            )
    if batch := node.get("_code_batch"):
        parts.append(
            "本批只生成 batch.start 到 batch.end 的操作。"
            + (
                "incoming 为紧邻的上一步代码，尚未实跑。沿用其列名、表名和指标键。"
                if batch.get("incoming")
                else ""
            )
            + (
                "为 next_step 传递所需数据，本批不写最终总结。"
                if batch.get("next_step")
                else ""
            )
        )
    if ctx.get("resumed"):
        parts.append(
            "已恢复本阶段前段的 metrics、checks 和中间表。按 context.resumed.metrics 的原键取 metrics，"
            "按 context.resumed.ports 从 inputs 取表，保留已有记录。"
        )
    if ctx.get("stage", {}).get("completed"):
        parts.append(
            "前序阶段结果只在 stage_metrics 中，stage_metrics[i] 对应 context.stage.completed[i].metrics，"
            "从 0 开始，逐字使用其键名及标点。不得从本阶段 metrics 读取或硬编码历史值。"
        )
    if ctx.get("stage", {}).get("remaining"):
        parts.append("本阶段结束时用 checkpoint 登记供后续阶段沿用的完整中间表。")
    parts.append(
        """下一步要用的主表必须用 checkpoint(df) 无名称登记，下一块从 tables[0] 读取。只有一张表时别加第二个参数。额外表可用 checkpoint(df,'other')，只能从紧邻下一块 inputs['other'] 读取，不会更新 tables[0]。继续传递须重新登记。每块每个名称只能登记一次。名称以英文字母开头，限 32 个字母数字或下划线。不要传数组、Series、字典或带重复列名的表。
全阶段至少有一个可核对结果。共享 metrics.update({'中文指标名（单位）':标量}) 记录本阶段关键指标，重要的在前，跨块逐字复用键名。批量结果用 table('标题',df)，要展示的索引先转成列。用 checks.append('文字') 写实际样本、剔除情况或关键诊断。表、图、指标和结论共用计算结果。
需要交互图时按任务设计 chart('标题',traces,layout)。traces 是 Plotly.js 3 的字典列表，每项明确 type。layout 是自适应布局字典，轴标题用 title={'text':文字}。只用本地 JSON 值，不导入 plotly，不加外部资源或 HTML。按量纲、分组和顺序取数，只对有序数据连线。密集数据按需抽样并说明。图内标签简短，避开误差棒，精度与长说明放悬停，分隔图例、图注和轴标题，勿重复标题。默认只传三个参数，不另画静态图。仅当用户要求静态配图才传 figure，且必须是 Matplotlib Figure，禁止传 SVG、字符串或路径。不用 plt.show。"""
    )
    if not node.get("_code_batch", {}).get("next_step"):
        parts.append(
            "末块把 answer 赋为简短中文结论字符串，直接回答问题，给有参照的数值、单位与关键限制，不复述流程或表格。正负、增减、大小、各组样本量是否相等与显著性须用实算变量动态判断，不能预写方向或假定分组样本不等。缺失与异常须有本次计算依据，不能把可能风险当实际发现。"
        )
    if repairing:
        parts.append(
            "按 error 修正上轮无效输出，重新提供本次 ordered_ops 的完整块。"
            "检查变量作用域、缺失导入、列名、类型和输出格式，不原样重提交，不捕获异常跳过检查。"
            "无法保持计算逻辑时填写 needs_confirmation。"
        )
    return "\n".join(parts)


def _width(ops, agent):
    cfg = getattr(getattr(agent, "cfg", None), "v", {})
    budget = min(3600, max(900, int(cfg.get("context_window") or 32768) // 4))
    for i, op in enumerate(ops[:MAX_BATCH]):
        detail = op.get("step", {}).get("detail", "")
        budget -= 950 + adaptive.estimate(detail)
        if budget < 0:
            return max(1, i)
    return min(len(ops), MAX_BATCH)


def plan_range(plan, begin, end):
    """Select a half-open range of operations, preserving their parent step rules."""
    # An operation may be one of several operations under a single user-facing step.
    steps = []
    cursor = 0
    for step in plan.get("steps", []):
        parts = step.get("operations") or []
        limit = cursor + max(1, len(parts))
        if limit > begin and cursor < end:
            active = dict(step)
            if parts:
                active["operations"] = parts[max(begin - cursor, 0) : end - cursor]
            steps.append(active)
        cursor = limit
        if cursor >= end:
            break
    return {**plan, "steps": steps}


def _subset(node, ops, begin, end, incoming):
    scoped = dict(node, ops=ops[begin:end], prefix=[], prefix_blocks=[])
    scoped["plan"] = plan_range(node.get("plan", {}), begin, end)
    batch = dict(start=begin + 1, end=end, total=len(ops))
    if incoming:
        batch["incoming"] = incoming["source"]
    if end < len(ops):
        nxt = ops[end]
        batch["next_step"] = dict(
            title=nxt.get("title"), detail=nxt.get("step", {}).get("detail")
        )
    scoped["_code_batch"] = batch
    return scoped


def _failed_index(error, prefix, count):
    stack = re.findall(r"\bin _operation_(\d+)\b", error)
    step = re.match(r"第 (\d+) 步", error)
    index = (int(stack[-1]) if stack else int(step[1]) - 1 if step else -1) - prefix
    return index if 0 <= index < count else None


def generate(agent, ctx, node, error, previous, emit, cancel, validate, prepared):
    prefix = len(node.get("prefix_blocks", []))
    ops = node["ops"][prefix:]
    count = len(ops)
    # Reuse validated, unexecuted batches only within this generation attempt. Any
    # later execution repair must start from the exact program which was run.
    result = [] if previous else prepared
    begin = len(result)
    width = _width(ops[begin:], agent)
    failing = _failed_index(error, prefix, count) if previous else None
    stop = count
    if failing is not None and count > 1 and len(previous) == count:
        # An attributed exception needs just the affected function. The outer repair gate
        # still compares the complete amended program to the one that actually ran.
        begin, stop = failing, failing + 1
        result = list(previous[:begin])
        error = f"第 1 步 · {error}"
    first = not result
    while begin < stop:
        if cancel.is_set():
            raise Cancelled("已取消")
        end = min(begin + width, stop)
        split = begin != 0 or end != count
        if split:
            positions = str(end) if begin + 1 == end else f"{begin + 1}–{end}"
            emit(f"编写脚本 · 第 {positions} 步，共 {count} 步")
        scoped = (
            _subset(node, ops, begin, end, result[-1] if result else None)
            if split
            else node
        )
        current = ctx if first else adaptive.followup(ctx)
        first = False
        try:
            reply = agent.code(current, scoped, error, previous[begin:end])
        except (contracts.OutputLimitError, adaptive.ContextBudgetError) as exc:
            if end - begin == 1:
                if count == 1 or isinstance(exc, adaptive.ContextBudgetError):
                    raise
                raise contracts.OutputLimitError(
                    f"第 {begin + 1} 步「{ops[begin]['title']}」的输出仍被截断。请将这一步拆开后再运行。"
                ) from exc
            width = max(1, (end - begin) // 2)
            emit("输出受限，缩小脚本批次")
            continue
        finally:
            if scoped is not node:
                for key in (
                    "code_record_scope",
                    "code_attempted_record_scope",
                    "code_repair_record_scope",
                ):
                    if scoped.get(key):
                        node[key] = adaptive.widest_scope(node.get(key), scoped[key])
        if cancel.is_set():
            raise Cancelled("已取消")
        if not split:
            return reply
        # Confirm each ID and order locally before using a reply as context for another call.
        blocks = validate({"ops": scoped["ops"]}, reply)
        result.extend(blocks)
        if not previous:
            error = ""
        begin = end
        width = min(width, _width(ops[begin:], agent))
    return result + list(previous[stop:])
