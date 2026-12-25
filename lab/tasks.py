"""Independent analysis tasks with short, project-scoped publication locks."""

from __future__ import annotations

import copy
import hashlib
import json
import statistics
import threading
import time
import uuid
from collections import OrderedDict
from contextlib import contextmanager
from pathlib import Path

from . import dataio, history, runner


class CodeTimer:
    """Only the lifetime of the interpreter counts, including failed attempts."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.start = None
        self.durations = []
        self.lock = threading.Lock()

    @contextmanager
    def measure(self):
        with self.lock:
            self.start = self.clock()
        try:
            yield
        finally:
            with self.lock:
                self.durations.append(round(self.clock() - self.start, 3))
                self.start = None

    def progress(self, estimate):
        with self.lock:
            elapsed = None if self.start is None else max(0, self.clock() - self.start)
            return dict(
                seconds=round(sum(self.durations) + (elapsed or 0), 2),
                elapsed=elapsed,
                estimate=estimate if elapsed is not None else None,
                remaining=max(0, estimate - elapsed)
                if elapsed is not None and elapsed < estimate
                else None,
            )


def estimate(project, node):
    # Durations from a comparable method and input set take priority over a coarse cold start.
    def key(item):
        p = item["plan"]
        return p["method"], p.get("full_name") or p["name"]

    exact, related, others = [], [], []
    for n in project.info["nodes"]:
        if n["status"] != "done" or not n.get("code_attempts"):
            continue
        seconds = n["code_attempts"][-1]
        if seconds <= 0:
            continue
        if key(n) == key(node):
            (exact if n["inputs"] == node["inputs"] else related).append(seconds)
        else:
            others.append(seconds)
    for samples, source in [
        (exact, "相同输入和方法"),
        (related, "同一方法"),
        (others, "项目历史"),
    ]:
        if samples:
            return max(1, round(statistics.median(samples[-7:]), 1)), source
    sizes = {f["path"]: f["size"] for f in project.files}
    mb = sum(sizes.get(f["path"], 0) for f in node["inputs"]) / 1024**2
    return round(min(240, 10 + mb / 15), 1), "首次粗估"


def exploration_basis(p):
    """Match a reopened project to a session result without relying on the view instance."""
    cfg = p.agent.cfg.v
    selected = p.info["selected"]
    paths = {item["path"] for item in selected}
    details = (
        selected,
        p.info["background"][-1:],
        p.info["dictionary"],
        p.info.get("project_facts", []),
        [(f["path"], f["size"], f["mtime"]) for f in p.files if f["path"] in paths],
        {
            k: cfg.get(k)
            for k in (
                "model",
                "url",
                "enabled",
                "documents",
                "document_images",
                "scope",
            )
        },
    )
    return hashlib.sha256(json.dumps(details, sort_keys=True).encode()).hexdigest()


def request_worker(p):
    # Isolate per-call readers and provider settings. Shared project writes
    # still use the original project's lock and history.
    worker = copy.copy(p)
    worker.cache = OrderedDict()
    worker.files = list(p.files)
    worker.agent = copy.deepcopy(p.agent)
    return worker


def input_snapshot(p):
    # Background and exploration read only input metadata and saved-table
    # lineage. Avoid duplicating large result tables and chart arrays.
    saved = p.info["paths"]["saved"]
    return {
        "selected": copy.deepcopy(p.info["selected"]),
        "background": p.info["background"][-1:],
        "dictionary": dict(p.info["dictionary"]),
        "project_facts": list(p.info.get("project_facts", [])),
        "paths": {"saved": dict(saved)},
        "nodes": list(history.all_nodes(p.info)) if saved else [],
    }


class Job:
    def __init__(self, project, node):
        self.task_id = uuid.uuid4().hex
        self.exploring = node is None
        self.node = node if node is not None else {}
        self.id = self.node.get("id", self.task_id)
        self.root = str(project.root)
        self.planning = self.exploring or node.get("incomplete", False)
        if self.exploring:
            self.title = "探索数据"
        else:
            self.title = (
                node["plan"]["question_title"]
                if self.planning
                else node["plan"]["name"]
            )
        self.qid = self.node.get("qid", "项目概览")
        self.serial = self.node.get("serial")
        self.event = threading.Event()
        self.thread = None
        self.stage = (
            "推荐分析问题"
            if self.exploring
            else "设计方案"
            if self.planning
            else "准备数据"
        )
        self.meter = CodeTimer()
        self.estimate, self.source = (
            (None, "") if self.planning else estimate(project, node)
        )
        self.lines = []
        self.findings = []
        self.script = ""
        self.exploration = None
        if self.exploring:
            self.stage = "本地检查数据"
        self.retry = ""
        self.project = project

    def log(self, line):
        self.lines.append(line)
        if line.startswith("修复脚本错误"):
            self.retry = line.partition("·")[2].strip()
            self.stage = line.replace("修复脚本错误", "AI 正在修复脚本")
        elif line in ("已锁定方案与数据指纹", "准备项目共享的 Python 3.12 环境"):
            self.stage = "准备环境"
        elif line == "根据上次报错修复脚本":
            self.stage = "AI 正在修复上次脚本"
        elif (
            line.startswith(("编写脚本 · ", "沿用前 "))
            or line == "输出受限，缩小脚本批次"
        ):
            self.stage = line
        elif line == "生成分析脚本":
            self.stage = "编写脚本"
        elif line in ("使用已保存的脚本重新计算", "准备运行脚本"):
            self.stage = "载入数据"
        elif line == "核对输出与统计表":
            self.stage = "保存图表"
        elif line == "整理图表与解释":
            self.stage = "整理解释"

    def snapshot(self):
        timing = self.meter.progress(self.estimate)
        running = "运行代码" + (" · 重试 " + self.retry if self.retry else "")
        stage = running if timing["elapsed"] is not None else self.stage
        return dict(
            id=self.id,
            task_id=self.task_id,
            project_instance=self.project.instance,
            revision=self.project.info["paths"]["revision"],
            completed_ops=len(self.node.get("evidence", {})),
            active_op=next(
                (
                    o["title"]
                    for o in self.node.get("ops", [])
                    if o["id"] not in self.node.get("evidence", {})
                ),
                "",
            ),
            root=self.root,
            title=self.title,
            qid=self.qid,
            serial=self.serial,
            stage="正在取消" if self.event.is_set() else stage,
            preparation=None if self.event.is_set() else runner.preparation(self.thread),
            planning=self.planning,
            exploring=self.exploring,
            findings=self.findings if not self.event.is_set() else [],
            script=self.script if not self.event.is_set() else "",
            exploration=self.exploration if not self.event.is_set() else None,
            source=self.source,
            log=self.lines[-12:],
            cancelling=self.event.is_set(),
            **timing,
        )


class Tasks:
    def __init__(self):
        self.active = {}
        self.finished = []
        self.lock = threading.RLock()
        self.chats = {}
        # The renderer tracks these calls. Pin their project until the last
        # write, including the interval between a layout trial and acceptance.
        self.requests = {}

    def retain_request(self, project):
        ticket = object()
        with self.lock:
            self.requests[ticket] = project
        return ticket

    def release_request(self, ticket):
        with self.lock:
            self.requests.pop(ticket, None)

    def start_chat(self, p, key, node_id):
        with self.lock:
            if (
                not isinstance(key, str)
                or not key
                or len(key) > 128
                or key in self.chats
                or any(
                    row["project"] is p
                    and row["node_id"] == node_id
                    and not row["cancel"].is_set()
                    for row in self.chats.values()
                )
            ):
                raise ValueError("请求重复，请等待此条追问完成。")
            state = {
                "project": p,
                "node_id": node_id,
                "stage": "正在整理已有证据",
                "cancel": threading.Event(),
                "committing": False,
            }

            def publish(stage, exploration):
                with self.lock:
                    state.update(stage=stage, exploration=copy.deepcopy(exploration))

            def begin_commit():
                # Once persistence starts the UI must wait for the actual result.
                with self.lock:
                    if state["cancel"].is_set():
                        return False
                    state["committing"] = True
                    return True

            state.update(publish=publish, begin_commit=begin_commit)
            self.chats[key] = state
            return state

    def finish_chat(self, key):
        with self.lock:
            self.chats.pop(key, None)

    def chat_status(self, key, cancel=False):
        with self.lock:
            row = self.chats.get(key)
            if not row:
                return {}
            if cancel and not row["committing"]:
                row["cancel"].set()
            stopped = row["cancel"].is_set()
            return dict(
                stage="正在取消" if stopped else row["stage"],
                cancelled=stopped,
                exploration=None if stopped else row.get("exploration"),
            )

    def project_at(self, root):
        path = Path(root).resolve()
        with self.lock:
            for job in self.active.values():
                if job.project.root == path:
                    return job.project
            for row in self.chats.values():
                if row["project"].root == path:
                    return row["project"]
            return next(
                (p for p in self.requests.values() if p and p.root == path), None
            )

    def submit(self, p, node_id, approved, revision=None):
        return self._start(p, lambda: p.reserve(node_id, approved, revision))

    def explore(self, p, direction="", previous=(), *, from_assistant=False):
        if not p.info["selected"]:
            raise ValueError("请先选择参与分析的数据文件")
        return self._start(
            p, direction=direction.strip(), previous=previous, from_assistant=from_assistant
        )

    def design(self, p, args, *, sample_preview=None):
        p.agent.require_enabled()
        args = dict(args)
        args.pop("instance", None)
        exploration_id = args.pop("exploration_id", None)

        def reserve():
            if args.get("advance"):
                return p.advance(args["advance"], args.get("port"))
            if args.get("resume"):
                return p.resume_design(args)
            origin = p.node(args["parent"]) if args.get("parent") else None
            if (
                origin
                and origin["status"] in ("pending", "draft")
                and not args.get("new")
            ):
                original = copy.deepcopy(origin)
                if args.get("summary_only"):
                    origin["local_only"] = True
                origin.update(
                    backup=original,
                    request=args["request"],
                    status="planning",
                    incomplete=True,
                )
                p.info["paths"]["selection"] = {}
                p.info["current"] = origin["id"]
                p.persist()
                return origin
            node = p.begin_plan(**args)
            if exploration_id:
                with self.lock:
                    source = next(
                        (
                            x
                            for x in self.finished
                            if x["task_id"] == exploration_id
                            and x.get("exploring")
                            and x["root"] == str(p.root)
                            and x["status"] == "done"
                        ),
                        None,
                    )
                choice = next(
                    (
                        s
                        for s in (source or {}).get("items", [])
                        if s["question"] == args["question"]
                    ),
                    None,
                )
                if (
                    not choice
                    or source["selection"] != node["inputs"]
                    or source.get("_basis") != exploration_basis(p)
                ):
                    raise ValueError("这条探索建议已失效，请重新探索。")
                for item, digest in zip(node["inputs"], source["digests"], strict=True):
                    item["sha"] = digest
                node.update(
                    local_only=True, exploration_script=source.get("script", "")
                )
                node["findings"] = [
                    f
                    for f in source["findings"]
                    if f["id"] in choice.get("evidence_ids", [])
                ]
            return p.register(node)

        return self._start(p, reserve, sample_preview=sample_preview)

    def _start(
        self, p, reserve=None, *, direction="", previous=(), sample_preview=None, from_assistant=False
    ):
        # Each thread owns its own reader cache, model config, runtime selector and cancellation token.
        with p.lock:
            worker = request_worker(p)
            job = Job(p, reserve() if reserve else None)
            job.from_assistant = from_assistant
            n = job.node
            if job.exploring:
                worker.agent.cancel = job.event
                basis = exploration_basis(p)
                worker.info = input_snapshot(p)
        with self.lock:
            if from_assistant and any(
                active.project is p and active.from_assistant and not active.event.is_set()
                for active in self.active.values()
            ):
                raise ValueError("请求重复，请等待此条追问完成。")
            self.finished = [
                item
                for item in self.finished
                if (item["id"], item["root"]) != (job.id, job.root)
            ]
            self.active[job.task_id] = job

        def work():
            details = {}

            def progress(stage, record):
                with self.lock:
                    if not job.event.is_set():
                        job.stage = stage
                        job.exploration = record
                        if record.get("rounds"):
                            details["exploration"] = record

            try:
                if job.exploring:
                    selection = worker.info["selected"]
                    details.update(
                        _basis=basis,
                        selection=selection,
                        digests=[dataio.sha(worker.file(f["path"])) for f in selection],
                    )

                    def publish(facts, stage="本地检查完成", script=""):
                        with self.lock:
                            if not job.event.is_set():
                                job.findings = list(facts)
                                job.script = script
                                details.update(findings=job.findings, script=script)
                                job.stage = stage

                    details["items"] = worker.suggest(
                        job.event,
                        direction,
                        previous,
                        publish,
                        details["digests"],
                        progress,
                        defer_record=True,
                    )
                    n["status"] = "done"
                elif job.planning:
                    worker.finish_plan(
                        n, job.event, progress, sample_preview=sample_preview
                    )
                    p.persist()
                else:
                    worker.run_reserved(job.id, job.event, job.log, job.meter)
            except Exception as err:
                with p.lock:
                    if job.exploring:
                        n["status"] = "failed"
                        details["error"] = str(err)[:1700] or "未能生成建议，请重试。"
                    elif n.get("backup"):
                        original = n["backup"]
                        n.clear()
                        n.update(original, error=str(err))
                    else:
                        n.update(
                            status="cancelled" if job.event.is_set() else "failed",
                            error=str(err),
                        )
                    if not job.exploring:
                        p.persist()
            finally:
                with self.lock:
                    if self.active.get(job.task_id) is job:
                        self.active.pop(job.task_id, None)
                        if job.exploring and job.event.is_set():
                            n["status"] = "cancelled"
                            details.clear()
                        elif job.exploring and n["status"] == "done" and details.get("exploration"):
                            p.temporary.add(details["exploration"])
                        self.finished.append(
                            dict(
                                id=job.id,
                                task_id=job.task_id,
                                root=job.root,
                                status=n["status"],
                                title=job.title
                                if job.exploring or n.get("incomplete")
                                else n["plan"]["name"],
                                exploring=job.exploring,
                                project_instance=p.instance,
                                qid=job.qid,
                                serial=job.serial,
                                seconds=n.get("code_seconds", 0),
                                **details,
                            )
                        )
                        self.finished = self.finished[-100:]

        job.thread = threading.Thread(target=work, name="analysis-" + job.id, daemon=True)
        try:
            job.thread.start()
        except RuntimeError:
            with self.lock:
                self.active.pop(job.task_id, None)
            if not job.exploring:
                with p.lock:
                    n.update(status="failed", error="内存或线程资源不足，请稍后重试。")
                    p.persist()
            raise
        return {"task_id": job.task_id} if job.exploring else {"id": job.id}

    def cancel(self, node_id):
        with self.lock:
            selected = [self.active[node_id]] if node_id in self.active else []
            if not selected:
                matches = [job for job in self.active.values() if job.id == node_id]
                if len(matches) == 1:
                    selected = matches
            if node_id is None:
                for row in self.chats.values():
                    if not row["committing"]:
                        row["cancel"].set()
                selected = list(self.active.values())
            for job in selected:
                job.event.set()
            return bool(selected)

    def pulse(self):
        with self.lock:
            return dict(
                jobs=[j.snapshot() for j in self.active.values()],
                active_chats=len(self.chats),
                active_requests=len(self.requests),
                finished=[
                    {k: v for k, v in item.items() if k != "_basis"}
                    for item in self.finished
                ],
            )
