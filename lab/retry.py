"""Bounded code generation and repair within a single approved analysis run."""

import ast
import io
import re
import shutil
import tokenize
from textwrap import indent

from . import operations, runner, script_batches
from .agent import ConfirmationRequired, ModelReplyError
from .contracts import IncompleteReplyError, repair_feedback
from .paths import digest
from .sandbox import Cancelled

MAX_RETRIES = 2


def can_repair(node):
    if (
        not node
        or node.get("retained_exploration")
        or node.get("status") != "failed"
        or not node.get("folder")
    ):
        return False
    if node.get("legacy") or node["plan"].get("engine") == "local":
        return False
    # Old failures have no explicit classification. Only recognize recorded script failures.
    if "failure_kind" in node:
        return node["failure_kind"] == "script"
    return bool(
        node.get("ops")
        and (
            "Traceback (" in node.get("error", "")
            or "受限进程退出" in node.get("error", "")
            or "返回的脚本" in node.get("error", "")
            or "修复涉及计算代码" in node.get("error", "")
        )
    )


def _tokens(source):
    values = []
    try:
        for token in tokenize.generate_tokens(io.StringIO(source).readline):
            if token.type not in (
                tokenize.NEWLINE,
                tokenize.NL,
                tokenize.COMMENT,
                tokenize.ENDMARKER,
            ):
                values.append(token.string)
    except (IndentationError, tokenize.TokenError):
        pass
    return values


def _unique_deletion(source, error):
    """Refuse an extra closer if another deletion could change the expression."""
    match = re.fullmatch(r"unmatched '([)\]}])'", error.msg)
    if not match or not error.lineno or not error.offset or len(source) > 100_000:
        return None
    location = (error.lineno, error.offset - 1)
    seen = []
    # An earlier line may also have a removable closer. Removing it could
    # turn the next line into a keyword argument instead of an assignment.
    try:
        for token in tokenize.generate_tokens(io.StringIO(source).readline):
            if token.type == tokenize.OP and token.string == match[1]:
                seen.append(token.start)
                if len(seen) > 64:
                    return None
                if token.start == location:
                    break
    except (tokenize.TokenError, SyntaxError, ValueError, RecursionError):
        return None
    if not seen or seen[-1] != location:
        return None
    lines = source.split("\n")
    chosen = tree = None
    for row, col in reversed(seen):
        line = lines[row - 1]
        if line[col : col + 1] != match[1]:
            return None
        lines[row - 1] = line[:col] + line[col + 1 :]
        candidate = "\n".join(lines)
        lines[row - 1] = line
        if candidate == chosen:
            continue
        try:
            node = ast.parse(candidate)
            # A different deletion can turn a table index into e.g. 0['field'].
            # Numeric literals cannot be indexed and cannot represent a viable repair.
            if any(
                isinstance(n, ast.Subscript)
                and isinstance(n.value, ast.Constant)
                and isinstance(n.value.value, (int, float, complex))
                for n in ast.walk(node)
            ):
                if not chosen:
                    return None
                continue
            parsed = ast.dump(node)
        except SyntaxError:
            if not chosen:
                return None
            continue
        except (ValueError, RecursionError):
            return None
        if tree is not None and parsed != tree:
            return None
        chosen, tree = chosen or candidate, parsed
    if not chosen or not chosen.strip():
        return None
    # Deleting punctuation between tokens must not merge them into a new name,
    # literal, operator or keyword. The preceding AST check also covers newlines.
    before, after = _tokens(source), _tokens(chosen)
    i = next((i for i, (a, b) in enumerate(zip(before, after)) if a != b), len(after))
    if (
        len(before) != len(after) + 1
        or before[i] != match[1]
        or before[i + 1 :] != after[i:]
    ):
        return None
    try:
        if not ast.parse(chosen).body:
            return None
        compile("def operation(inputs):\n" + indent(chosen, "    "), "block.py", "exec")
    except (SyntaxError, ValueError, RecursionError):
        return None
    return chosen


def _matching_closer(before, after, error):
    """Accept a mismatched right delimiter only at the parser's exact position."""
    match = re.match(
        r"closing parenthesis '([)\]}])' does not match opening parenthesis '([(\[{])'",
        error.msg,
    )
    if not match or not error.lineno or not error.offset or len(before) != len(after):
        return False
    lines = before.split("\n")
    line, pos = error.lineno - 1, error.offset - 1
    if line >= len(lines) or lines[line][pos : pos + 1] != match[1]:
        return False
    expected = {"(": ")", "[": "]", "{": "}"}[match[2]]
    lines[line] = lines[line][:pos] + expected + lines[line][pos + 1 :]
    if after != "\n".join(lines):
        return False
    try:
        ast.parse(after)
    except (SyntaxError, ValueError, RecursionError):
        return False
    return True


def safe_edit(before, after, trace):
    """Allow presentation edits, syntax fixes and a missing import, never arbitrary rewrites."""
    if before == after or runner.repair_is_presentation_only(before, after):
        return True
    try:
        original = ast.parse(before)
    except SyntaxError as exc:
        if "unmatched" in exc.msg:
            return after == _unique_deletion(before, exc)
        if "does not match opening parenthesis" in exc.msg:
            return _matching_closer(before, after, exc)
        if "was never closed" in exc.msg:
            # Do not let a token-only comparison obscure a newline or indentation change.
            if len(after) != len(before) + 1:
                return False
            pos = next(
                (i for i, (a, b) in enumerate(zip(before, after)) if a != b),
                len(before),
            )
            if after[pos] not in ")]}" or after[pos + 1 :] != before[pos:]:
                return False
            try:
                ast.parse(after)
            except (SyntaxError, ValueError, RecursionError):
                return False
            return True
        # Allow a single missing or extra delimiter. Other punctuation (e.g. data slices)
        # and the order of all operands must remain intact.
        short, long = sorted((_tokens(before), _tokens(after)), key=len)
        if not short or len(long) != len(short) + 1:
            return False
        pos = next(
            (i for i, (a, b) in enumerate(zip(short, long)) if a != b), len(short)
        )
        return (
            long[pos] in ("(", ")", "[", "]", "{", "}", ":", ",")
            and long[pos + 1 :] == short[pos:]
        )
    missing = re.search(r"NameError: name '(\w+)' is not defined", trace)
    if not missing:
        return False
    updated = ast.parse(after)
    hint = re.search(
        r"NameError: name '(\w+)' is not defined\. Did you mean: '(\w+)'\?", trace
    )
    if hint:
        # Only substitute the interpreter's suggested local name, keeping every other AST node.
        proposed = ast.parse(before)
        assigned = {
            x.id
            for x in ast.walk(proposed)
            if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store)
        }
        if hint[2] in assigned:
            for name in ast.walk(proposed):
                if (
                    isinstance(name, ast.Name)
                    and isinstance(name.ctx, ast.Load)
                    and name.id == hint[1]
                ):
                    name.id = hint[2]
            if ast.dump(proposed) == ast.dump(updated):
                return True
    for stmt in updated.body:
        if not isinstance(stmt, (ast.Import, ast.ImportFrom)) or len(stmt.names) != 1:
            continue
        alias = stmt.names[0]
        module = stmt.module if isinstance(stmt, ast.ImportFrom) else alias.name
        name = alias.asname or alias.name.split(".")[0]
        if name != missing[1] or (module or "").split(".")[0] not in {
            "math",
            "statistics",
            "datetime",
            "collections",
            "itertools",
            "numpy",
            "pandas",
            "scipy",
            "sklearn",
            "statsmodels",
            "matplotlib",
        }:
            continue
        updated.body.remove(stmt)
        return ast.dump(original) == ast.dump(updated)
    return False


def _remove_extra_closer(blocks):
    """Repair the batch together or leave it entirely unchanged."""
    repaired = list(blocks)
    changed = False
    for index, block in enumerate(blocks):
        source = block["source"]
        try:
            ast.parse(source)
        except SyntaxError as err:
            candidate = _unique_deletion(source, err)
            if not candidate:
                return None
            repaired[index] = {**block, "source": candidate}
            changed = True
        except (ValueError, RecursionError):
            return None
    return repaired if changed else None


def _blocks(node, reply):
    prefix = node.get("prefix_blocks", []) + node.get("resume", {}).get("blocks", [])
    ops = node["ops"][len(prefix) :]
    if isinstance(reply, str) and len(ops) == 1:
        reply = [dict(op_id=ops[0]["id"], source=reply)]
    if not isinstance(reply, list) or len(reply) != len(ops):
        raise ModelReplyError(f"应按 ordered_ops 返回 {len(ops)} 个代码块。")
    blocks = list(prefix)
    for i, (op, block) in enumerate(zip(ops, reply), len(prefix) + 1):
        if not isinstance(block, dict) or block.get("op_id") != op["id"]:
            raise ModelReplyError(
                f"第 {i} 步「{op['title']}」的 op_id 缺失或顺序不符。"
            )
        src = block.get("source")
        if not isinstance(src, str) or not src.strip():
            raise ModelReplyError(f"第 {i} 步「{op['title']}」缺少有效的 source 代码。")
        blocks.append(dict(op_id=op["id"], source=src.strip()))
    completed = node.get("roadmap", {}).get("completed", [])
    if completed and ops and not node.get("resume"):
        blocks[len(prefix)]["stage_metrics"] = [s["metrics"] for s in completed]
    return blocks


def _location(node, trace):
    match = re.findall(r"in _operation_(\d+)\b", trace)
    ops = node["ops"]
    if match and int(match[-1]) < len(ops):
        index = int(match[-1])
        return f"第 {index + 1} 步「{ops[index]['title']}」"
    return "脚本执行"


def _compile_error(body, error):
    """Attribute syntax errors before execution using the host's function boundaries."""
    message = f"{type(error).__name__} · {error}"
    if isinstance(error, SyntaxError) and error.lineno:
        for line in reversed(body.split("\n")[: error.lineno]):
            if match := re.match(r"def _operation_(\d+)\(inputs\):", line):
                return f"第 {int(match[1]) + 1} 步 · {message}"
    return message


def run_generated(agent, ctx, node, previous, dest, emit, cancel, execute):
    """Keep the last executed script as the comparison point even after a bad model reply."""
    start = len(node.get("prefix_blocks", [])) + len(
        node.get("resume", {}).get("blocks", [])
    )
    ordered = [op["id"] for op in node["ops"]]
    last = (previous or {}).get("blocks", [])
    trace = (previous or {}).get("repair_error") or (previous or {}).get("error", "")
    if previous and not previous.get("failure_kind"):
        trace = next(
            (
                line[-1700:]
                for line in reversed(previous.get("log", []))
                if "Traceback (" in line
            ),
            trace,
        )
    feedback = trace
    seen = {digest(last)} if last else set()
    prepared = []
    if last:
        node["blocks"] = last
    for attempt in range(MAX_RETRIES + 1):
        if cancel.is_set():
            raise Cancelled("已取消")
        node["retry_count"] = attempt
        if attempt:
            emit(f"修复脚本错误 · {attempt}/{MAX_RETRIES}")
        try:
            # If the model becomes unavailable mid-repair, the next manual attempt
            # still needs the Python exception rather than the HTTP error.
            if feedback:
                node["repair_error"] = feedback
            # Only the generator sees a combined prefix. The editable plan and
            # the persisted stage boundary still include all of this stage's steps.
            scoped = node
            if node.get("resume"):
                # The retained prefix may include only part of a multi-operation
                # step. Keep the approved rules aligned with the editable suffix.
                skipped = len(node["resume"]["blocks"])
                scoped = dict(
                    node,
                    prefix=node["ops"][:start],
                    prefix_blocks=node.get("prefix_blocks", [])
                    + node["resume"]["blocks"],
                    plan=script_batches.plan_range(
                        node["plan"], skipped, skipped + len(node["ops"]) - start
                    ),
                )
                scoped.pop("resume")
            try:
                # A known one-character correction still passes the same full-program
                # compile and change checks as every model-proposed repair below.
                local_fix = None
                if last and "SyntaxError" in trace and "unmatched" in trace:
                    local_fix = _remove_extra_closer(last[start:])
                reply = local_fix or script_batches.generate(
                    agent,
                    ctx,
                    scoped,
                    feedback[-2200:],
                    last[start:],
                    emit,
                    cancel,
                    _blocks,
                    prepared,
                )
                prepared.clear()
            finally:
                if scoped is not node:
                    for field in (
                        "code_record_scope",
                        "code_attempted_record_scope",
                        "code_repair_record_scope",
                    ):
                        if field in scoped:
                            node[field] = scoped[field]
            node.pop("repair_error", None)
            if cancel.is_set():
                raise Cancelled("已取消")
            blocks = _blocks(node, reply)
            key = digest(blocks)
            if key in seen:
                raise ModelReplyError("返回的脚本与失败版本相同，请根据报错修改代码。")
            seen.add(key)
            body = operations.compile_blocks(ordered, blocks)
            try:
                compile(body, "body.py", "exec")
            except (SyntaxError, ValueError) as err:
                # Invalid Python never enters the worker or replaces a working comparison baseline.
                message = _compile_error(body, err)
                if not last:
                    trace = message
                    last = blocks
                    node["blocks"] = blocks
                if attempt < MAX_RETRIES:
                    (dest / f"attempt_{attempt + 1}.py").write_text(body, "utf8")
                raise ModelReplyError(message) from err
            if last and (
                len(last) != len(blocks)
                or not all(
                    safe_edit(old["source"], new["source"], trace)
                    for old, new in zip(last, blocks)
                )
            ):
                node["failure_detail"] = trace.splitlines()[-1] if trace else ""
                node["failure_summary"] = repair_feedback(trace, node)
                (dest / "proposed_repair.py").write_text(body, "utf8")
                raise ConfirmationRequired(
                    "修复可能改变计算逻辑，已暂停。请核对并重新确认方案。候选脚本已保存到运行目录。"
                )
            last = blocks
            node["blocks"] = blocks
            return execute(body)
        except IncompleteReplyError:
            # A refusal or provider output limit is not a repairable code mistake.
            raise
        except (ModelReplyError, runner.ScriptError) as err:
            if cancel.is_set():
                raise Cancelled("已取消") from err
            if isinstance(err, runner.ScriptError):
                trace = _location(node, str(err)) + " · " + str(err)[-1700:]
                feedback = trace
                if attempt < MAX_RETRIES and (dest / "analysis.py").is_file():
                    shutil.copyfile(
                        dest / "analysis.py", dest / f"attempt_{attempt + 1}.py"
                    )
            else:
                feedback = (
                    (trace + "\n" + str(err)).strip()
                    if trace and trace != str(err)
                    else str(err)
                )
            emit("脚本出错 · " + feedback.splitlines()[-1][:350])
            if attempt == MAX_RETRIES:
                node["repair_error"] = feedback
                reason = (trace or feedback).splitlines()[-1][:450]
                raise runner.ScriptError(
                    f"自动重试 {MAX_RETRIES} 次后仍未完成。{reason}"
                ) from err
