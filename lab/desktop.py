from __future__ import annotations

import base64
import copy
import json
import time
import tomllib
import uuid
from collections import OrderedDict
from contextlib import nullcontext
from functools import cache
from weakref import WeakKeyDictionary
import os
import re
import shutil
import threading
import traceback
from pathlib import Path

import httpx
import webview

from . import (
    artifacts,
    datasets,
    history,
    proposals,
    purge,
    recycle,
    runner,
    showcase,
)
from . import contracts, drafts, sharing
from .sandbox import Cancelled
from . import dataio as io
from .agent import NOTICE_REVISION, PING, Agent, Settings
from .comparison import compare_paths, comparison_context
from .project import Project, now
from .redraw import LayoutRepairs, redraw
from .tasks import Tasks, input_snapshot, request_worker


_MODEL_REQUESTS = {
    "background",
    "suggest",
    "explainComparison",
    "ping",
    "chat",
    "redraw",
    "repairChart",
}

_RELEASES_API = "https://api.github.com/repos/glutamate-coder/DataLab/releases"
_RELEASES_PAGE = "https://github.com/glutamate-coder/DataLab/releases"


@cache
def _app_version():
    # Both the source tree and verified Windows bundle include this exact file.
    with (Path(__file__).resolve().parents[1] / "pyproject.toml").open("rb") as stream:
        return tomllib.load(stream)["project"]["version"]


def _latest_release():
    # Numeric preview releases are often marked prerelease on GitHub. Inspect
    # the public list, never an API URL or download link from a release body.
    start = time.monotonic()
    data = bytearray()
    with httpx.stream(
        "GET",
        _RELEASES_API,
        headers={"Accept": "application/vnd.github+json", "User-Agent": "DataLab"},
        timeout=4,
        follow_redirects=False,
        trust_env=False,
    ) as response:
        if response.status_code != 200:
            return None
        for chunk in response.iter_bytes():
            if len(data) + len(chunk) > 2 * 1024 * 1024 or time.monotonic() - start > 6:
                return None
            data.extend(chunk)
    releases = json.loads(data)
    if not isinstance(releases, list):
        return None
    versions = []
    for item in releases:
        if not isinstance(item, dict) or item.get("draft"):
            continue
        tag = item.get("tag_name")
        if isinstance(tag, str) and re.fullmatch(r"v[0-9]{1,9}\.[0-9]{1,9}\.[0-9]{1,9}", tag):
            versions.append(tuple(map(int, tag[1:].split("."))))
    return max(versions, default=None)


class _UpdateCheck:
    def __init__(self):
        self.lock = threading.Lock()
        self.result = None
        self.expiry = 0

    def check(self, *, manual, online):
        version = _app_version()
        result = {"version": version, "latest": None, "status": "unavailable"}
        if os.environ.get("DATALAB_DISABLE_UPDATE_CHECK") == "1":
            return {**result, "reason": "disabled"}
        # Share an in-flight check, but allow explicit retries and retry a
        # failed check when the browser reports connectivity has returned.
        previous = self.result
        with self.lock:
            if self.result is not None:
                retry = manual or (online and self.result["status"] == "unavailable")
                if previous is not self.result or (not retry and time.monotonic() < self.expiry):
                    return self.result.copy()
            try:
                latest = _latest_release()
            except (httpx.TransportError, OSError):
                result["reason"] = "network"
            except (httpx.HTTPError, ValueError, RecursionError):
                result["reason"] = "service"
            else:
                if latest is None:
                    result["reason"] = "service"
                else:
                    local = tuple(map(int, version.split(".")))
                    result["status"] = "available" if latest > local else "current"
                    result["latest"] = ".".join(map(str, latest))
            self.expiry = time.monotonic() + (60 if result["status"] == "unavailable" else 6 * 3600)
            self.result = result
            return result.copy()


def _window_title(cfg):
    return (
        "DataLab · Data workspace"
        if cfg.v.get("language") == "en"
        else "DataLab · 数据科学工作台"
    )


class Bridge:
    def __init__(self, config=None):
        self._cfg = config or Settings()
        self._agent = Agent(self._cfg)
        self._p = None
        self._window = None
        self._closing = None
        self._draft_targets = {}
        self._draft_lock = threading.Lock()
        self._lock = threading.Lock()
        self._updates = _UpdateCheck()
        self._tasks = Tasks()
        self._layouts = LayoutRepairs()
        self._project_layouts = WeakKeyDictionary()
        self._pending_repairs = OrderedDict()
        self._sessions = OrderedDict()
        self._sample_preview = None
        self._env = "idle"
        self._env_error = ""

    def pulse(self):
        p = self._p
        return dict(
            **self._tasks.pulse(), env=self._env, error=self._env_error,
            preparation_instance=p.instance if p else None,
            preparations=runner.preparations(p.base) if p else [],
        )

    def cancel(self, node_id):
        return self._tasks.cancel(node_id)

    def _open(self, path):
        self._sample_preview = None
        if self._p is not None:
            self._project_layouts[self._p] = self._layouts
        p = self._p = self._tasks.project_at(path) or Project(path, self._agent)
        self._layouts = self._project_layouts.get(p) or LayoutRepairs()
        p.temporary = self._sessions.setdefault(p.root, p.temporary)
        self._sessions.move_to_end(p.root)
        while len(self._sessions) > 12:
            self._sessions.popitem(last=False)
        self._cfg.remember(p.root)
        if (
            p.readonly
            or p.info["nodes"]
            or p.info.get("trash")
            or p.info.get("cleanup")
        ):
            self._env = (
                "ready" if (p.runtime / ".venv/Scripts/python.exe").exists() else "idle"
            )
            self._env_error = ""
            return p.snapshot()
        self._env = "loading"
        self._env_error = ""

        def init():
            try:
                runner.prepare(p.runtime)
            except Exception as e:
                if self._p is p:
                    self._env = "failed"
                    self._env_error = str(e)
            else:
                if self._p is p:
                    self._env = "ready"

        threading.Thread(target=init, daemon=True).start()
        return p.snapshot()

    def _choose(self, mode, **kw):
        choice = self._window.create_file_dialog(mode, **kw)
        return ([choice] if isinstance(choice, str) else list(choice)) if choice else []

    def call(self, action, args=None):
        # Model calls own a fixed project reference and never monopolize the UI bridge.
        lock = self._lock
        if action in _MODEL_REQUESTS or action in (
            "about",
            "checkUpdates",
            "openReleases",
            "modelWindow",
            "testProvider",
            "finishClose",
            "chatProgress",
            "cancelChat",
        ):
            lock = nullcontext()
        elif action in ("readDrafts", "saveDrafts"):
            lock = self._draft_lock
        with lock:
            try:
                result = self._dispatch(action, args or {})
                return {"ok": True, "data": result}
            except Exception as exc:
                if os.environ.get("DATALAB_DEBUG"):
                    traceback.print_exc()
                return {
                    "ok": False,
                    "error": str(exc)[:1700] or "操作失败，请查看输入和运行状态。",
                }

    def _model_request(self, action, a):
        # Attach to the project atomically with respect to open(). Never hold
        # the bridge lock while reading data, querying a model or drawing.
        with self._lock:
            if action == "ping":
                p = None
                agent = copy.deepcopy(self._agent)
            else:
                p, layouts = self._p, self._layouts
                if not p:
                    raise ValueError("请先打开项目")
                if a.get("instance", p.instance) != p.instance or (
                    action == "repairChart" and "instance" not in a
                ):
                    raise ValueError("项目已切换")
                if p.readonly:
                    raise ValueError(p.readonly)
                with p.lock:
                    if action == "explainComparison":
                        agent = copy.deepcopy(self._agent)
                        if not agent.online:
                            raise ValueError("请先启用 AI 接口")
                        context = comparison_context(
                            compare_paths(p.info, a["selections"])
                        )
                    elif action in ("chat", "background", "suggest"):
                        worker = request_worker(p)
                        if action != "chat":
                            worker.info = input_snapshot(p)
            if action == "chat":
                request_id = a.get("request_id") or uuid.uuid4().hex
                running = self._tasks.start_chat(p, request_id, a["node_id"])
            else:
                ticket = self._tasks.retain_request(p)
        if action == "chat":
            try:
                worker.agent.cancel = running["cancel"]
                return worker.chat(
                    a["node_id"],
                    a["text"],
                    a.get("at"),
                    cancel=running["cancel"],
                    publish=running["publish"],
                    request_id=request_id,
                    begin_commit=running["begin_commit"],
                )
            except Exception as exc:
                # A provider may time out or fail after the user has already cancelled.
                if isinstance(exc, Cancelled) or running["cancel"].is_set():
                    return {"cancelled": True}
                raise
            finally:
                self._tasks.finish_chat(request_id)
        try:
            if action == "ping":
                return contracts.ping(agent.ask(PING, {"test": "DataLab"}, 20))
            if action == "background":
                return worker.background(a.get("draft", ""))
            if action == "suggest":
                return worker.suggest()
            if action == "redraw":
                version = redraw(p, a, layouts)
                with p.lock:
                    number = 0
                    for item in p.node(a["id"]).get("variants", []):
                        if (
                            item.get("source_run") == version["source_run"]
                            and item["index"] == version["index"]
                        ):
                            number += 1
                        if item is version:
                            return {**version, "version_number": number}
                    raise ValueError("图表版本不存在")
            if action == "repairChart":
                result = layouts.propose(p, a)
                # The browser verifies the candidate asynchronously. Keep its
                # owner available even after switching away and reopening it.
                with self._lock:
                    self._pending_repairs[result["token"]] = (ticket, p, layouts)
                    ticket = None
                    while len(self._pending_repairs) > 8:
                        token, (old, owner, manager) = self._pending_repairs.popitem(
                            last=False
                        )
                        manager.finish(owner, token, accept=False)
                        self._tasks.release_request(old)
                return result
            reply = agent.ask(
                "给分支比较页写一段简短说明。对照各列完整 path 的操作顺序。common 是每列均已完成的公共前段，first_addition 为空表示在公共前段结束，其他路径从这里继续。两三句概括新增步骤和影响。"
                "按操作或方法指代分支。不要重复清单、复述共同步骤或回答原分析问题。遵守 warnings，"
                "仅 comparable_metrics 内的指标可算差值。不可比时只说明原因，不列数值或猜测样本差异。"
                '返回 {"text":"可直接显示的对比结论"}',
                context,
            )
            return contracts.text(reply, "路径对比说明")
        finally:
            if ticket is not None:
                self._tasks.release_request(ticket)

    def _finish_repair(self, a, accept):
        token = a["token"]
        pending = self._pending_repairs.get(token)
        if not pending or a.get("instance") != pending[1].instance:
            raise ValueError("排版预览已失效。")
        ticket, owner, layouts = self._pending_repairs.pop(token)
        try:
            return layouts.finish(owner, token, accept=accept)
        finally:
            self._tasks.release_request(ticket)

    def _dispatch(self, action, a):
        if action == "about":
            return {"version": _app_version()}
        if action == "checkUpdates":
            return self._updates.check(manual=a.get("manual") is True, online=a.get("online") is True)
        if action == "openReleases":
            if a:
                raise ValueError("仅支持打开 DataLab 官方发布页。")
            os.startfile(_RELEASES_PAGE)
            return True
        if action in _MODEL_REQUESTS:
            return self._model_request(action, a)
        if action in ("acceptChartRepair", "discardChartRepair"):
            return self._finish_repair(a, action == "acceptChartRepair")
        cfg, p, layouts = self._cfg, self._p, self._layouts
        if action in ("chatProgress", "cancelChat"):
            return self._tasks.chat_status(a.get("request_id"), action == "cancelChat")
        if action == "finishClose":
            return self._closing and self._closing.finish(a["token"])
        if action == "settings":
            return cfg.public()
        if action == "finishOnboarding":
            return cfg.finish_onboarding()
        if action == "setLanguage":
            settings = cfg.set_language(a.get("language"))
            if self._window:
                self._window.set_title(_window_title(cfg))
            return settings
        if action == "modelWindow":
            return cfg.read_window()
        if action == "testProvider":
            return cfg.test_provider(a)
        if action == "saveSettings":
            return cfg.change(a, detect_window=False)
        if action == "open":
            if a.keys() - {"recent", "case", "name"}:
                raise ValueError("无法识别项目打开方式。")
            if a.get("recent"):
                if a["recent"] not in cfg.v["recent"]:
                    raise ValueError("未知的最近项目")
                return self._open(a["recent"])
            if a.get("case"):
                root = showcase.open_case(
                    cfg.path.parent / "示例项目" / "实测", a["case"]
                )
                return self._open(root)
            choice = self._choose(webview.FileDialog.FOLDER)
            if not choice:
                return None
            path = Path(choice[0])
            if a.get("name"):
                raw = a["name"].strip()
                if not raw or raw in (".", "..") or raw != runner.slug(raw):
                    raise ValueError(
                        "请使用不超过 24 个字的项目名称，可含中文、字母、数字和下划线。"
                    )
                path = path / raw
                path.mkdir(exist_ok=False)
                (path / "data").mkdir()
                (path / "materials").mkdir()
            return self._open(path)
        if not p:
            raise ValueError("请先打开项目")
        if action in ("readDrafts", "saveDrafts") and not a.get("instance"):
            raise ValueError("缺少草稿所属项目")
        if a.get("instance", p.instance) != p.instance:
            target = (
                self._draft_targets.get(a.get("instance"))
                if action == "saveDrafts"
                else None
            )
            if target and target.root != p.root:
                return target.save(a)
            raise ValueError("项目已切换")
        if action == "readDrafts":
            self._draft_targets = {
                key: target
                for key, target in self._draft_targets.items()
                if target.root != p.root
            }
            self._draft_targets[p.instance] = drafts.Target(p)
            return drafts.read(p)
        if action == "saveDrafts":
            return drafts.save(p, a)
        if p.readonly and action not in (
            "state",
            "inspect",
            "lookup",
            "reference",
            "context",
            "export",
            "folder",
            "tree",
            "selectPath",
            "setFold",
            "foldQuestions",
            "stepOutput",
            "compare",
            "focus",
        ):
            raise ValueError(p.readonly)
        if action == "renameHistory":
            return history.rename(p, a["key"], a["value"], a["expected"])
        if action == "previewDelete":
            return recycle.preview(p, a)
        if action == "deleteHistory":
            return recycle.delete(p, a)
        if action == "restoreHistory":
            return recycle.restore(p, a["id"])
        if action == "previewPurge":
            return purge.preview(p, a["id"])
        if action == "purgeHistory":
            return purge.execute(p, a["id"], a.get("token"))
        if action == "retryCleanup":
            return purge.retry(p)
        if action == "regroup":
            return proposals.regroup(p, p.node(a["id"]), a["ops"], a["mode"])
        if action == "proposeFrom":
            return self._tasks.design(
                p, proposals.fork_at(p, a["at"], a["boundary"], a["side"], a["request"])
            )
        if action in ("resolveOutput", "restoreOutput") and a.get("stage_draft"):
            # A stage may still depend on an archived run. Only allow the
            # specific output bound to this visible draft.
            draft = p.node(a["stage_draft"])
            if draft.get("folder") or a["ref"] not in artifacts.required_refs(draft):
                raise ValueError("来源版本不符")
            p._checked_inputs(draft)
            if action == "resolveOutput":
                checks = [
                    artifacts.resolve(p, r) for r in artifacts.required_refs(draft)
                ]
                for ref, check in zip(artifacts.required_refs(draft), checks):
                    if check["state"] != "ready":
                        return {**check, "ref": ref}
                return checks[0]
        elif action in ("saveDataset", "resolveOutput", "restoreOutput", "stepOutput"):
            p.node(a["ref"]["run_id"])
        if action == "saveDataset":
            fmt = a["format"]
            if fmt not in ("parquet", "csv", "xlsx"):
                raise ValueError("不支持此格式")
            name = runner.slug(a.get("suggested_name", "步骤数据")) + "." + fmt
            output = self._choose(
                webview.FileDialog.SAVE, save_filename=name, directory=str(p.root)
            )
            return (
                datasets.save_dataset(p, a["ref"], Path(output[0]), fmt)
                if output
                else None
            )
        if action == "resolveOutput":
            return artifacts.resolve(p, a["ref"])
        if action == "restoreOutput":
            return artifacts.restore(p, a["ref"], threading.Event())
        if action == "stepOutput":
            ref = a["ref"]
            offset = max(0, int(a.get("offset", 0)))
            return io.records(
                artifacts.frame(p, ref).iloc[offset:],
                min(200, max(1, int(a.get("limit", 50)))),
            )
        if action == "clearStepCache":
            if "budget" in a:
                p.info["paths"]["cache_budget"] = max(0, int(a["budget"]))
                p.persist()
            artifacts.evict(p, int(a.get("budget", 0)))
            return p.snapshot()
        if action == "tree":
            return history.tree_view(p.info)
        if action in ("selectPath", "setFold", "foldQuestions", "focus"):
            with p.lock:
                if action == "foldQuestions":
                    keys = set(history.question_numbers(p.info))
                    folded = set(p.info["paths"]["folded"])
                    p.info["paths"]["folded"] = sorted(
                        folded | keys if a["collapsed"] else folded - keys
                    )
                elif action == "setFold":
                    folded = set(p.info["paths"]["folded"])
                    (folded.add if a["collapsed"] else folded.discard)(a["group_id"])
                    p.info["paths"]["folded"] = sorted(folded)
                else:
                    at = a.get("at") or {"run_id": a["id"]}
                    selected = history.path_slice(p.info, at)["at"]
                    p.info["current"] = selected["run_id"]
                    p.info["paths"]["selection"] = selected if "op_id" in at else {}
                if not p.readonly:
                    p.persist()
                return p.snapshot()
        if action == "state":
            return p.snapshot()
        if action == "refresh":
            files = p.refresh()
            p.info["selected"] = [
                f for f in p.info["selected"] if f["path"] in {x["path"] for x in files}
            ]
            p.persist()
            return p.snapshot()
        if action == "import":
            choices = self._choose(webview.FileDialog.OPEN, allow_multiple=True)
            for name in choices:
                src = Path(name).resolve()
                kind = io.KINDS.get(src.suffix.lower())
                if not kind:
                    raise ValueError("不支持 " + src.suffix)
                if src.is_relative_to(p.root):
                    continue
                folder = io.guard(p.root, "materials" if kind == "文本" else "data")
                folder.mkdir(exist_ok=True)
                dest = folder / src.name
                num = 2
                while dest.exists():
                    dest = folder / f"{src.stem}_{num}{src.suffix}"
                    num += 1
                with src.open("rb") as f, dest.open("xb") as output:
                    shutil.copyfileobj(f, output)
            p.refresh()
            if not p.info["selected"] and p.files and p.files[0]["kind"] != "文本":
                p.info["selected"] = [{"path": p.files[0]["path"], "key": ""}]
            p.persist()
            return p.snapshot()
        if action == "select":
            for f in a["items"]:
                p.file(f["path"])
            p.info["selected"] = [
                {"path": f["path"], "key": f.get("key", "")} for f in a["items"]
            ]
            p.persist()
            return p.snapshot()
        if action == "saveBackground":
            p.info["background"].append(dict(text=a["text"], time=now()))
            p.persist()
            return p.snapshot()
        if action in ("addProjectFact", "editProjectFact", "deleteProjectFact"):
            return p.change_project_fact(action, a)
        if action == "dictionary":
            p.info["dictionary"][a["name"]] = a["value"]
            p.persist()
            return p.snapshot()
        if action == "inspect":
            try:
                return p.inspect(a["file"], a.get("offset", 0), a.get("indices"))
            except Exception as exc:
                members = io.members(p.file(a["file"]["path"]))
                if len(members) > 1:
                    return dict(
                        error=str(exc),
                        members=members,
                        key=a["file"].get("key") or members[0],
                    )
                raise
        if action == "context":
            self._sample_preview = None
            query = a.get("query", "")
            samples = a.get("preview_sample") is True
            ctx = p.context(query=query, preview_sample=samples)
            if samples:
                self._sample_preview = sharing.SamplePreview.create(p, query, ctx)
                if self._sample_preview:
                    ctx["sample_token"] = self._sample_preview.token
            return ctx
        if action == "lookup":
            from .library import lookup

            return lookup(p, a.get("query", ""))
        if action == "reference":
            from .library import reference

            return reference(p, a["source"])
        if action == "explore":
            return self._tasks.explore(
                p, a.get("direction", ""), a.get("previous", []),
                from_assistant=a.get("from_assistant") is True,
            )
        if action == "design":
            preview, self._sample_preview = self._sample_preview, None
            if "sample_token" in a:
                if not preview:
                    raise ValueError(sharing.EXPIRED)
                preview.verify(p, a)
                return self._tasks.design(
                    p,
                    {k: v for k, v in a.items() if k != "sample_token"},
                    sample_preview=preview,
                )
            return self._tasks.design(p, a)
        if action == "draft":
            return p.draft(**a)
        if action == "discard":
            p.discard(a["id"])
            return p.snapshot()
        if action == "edit":
            return p.edit(**a)
        if action == "manualPlan":
            return p.manual_plan(**{k: v for k, v in a.items() if k != "instance"})
        if action == "retainExploration":
            from .retained import retain

            if a.get("instance") != p.instance:
                raise ValueError("请在原项目中保存探索。")
            record = p.temporary.get(a.get("id"))
            if not record:
                raise ValueError("这次临时探索已结束或不在当前项目。请重新探索。")
            node = retain(p, record)
            with p.lock:
                if p.info["current"] != node["id"] or p.info["paths"]["selection"]:
                    p.info["current"] = node["id"]
                    p.info["paths"]["selection"] = {}
                    p.persist()
                return p.snapshot()
        if action == "run":
            job = self._tasks.submit(p, a["id"], a["approved"], a.get("revision"))
            with p.lock:
                layouts.runs.add(job["id"])
            return job
        if action == "compare":
            with p.lock:
                return compare_paths(p.info, a["selections"])
        if action == "star":
            n = p.node(a["at"]["run_id"])
            n["favorite"] = bool(a["value"])
            p.persist()
            return p.snapshot()
        if action in ("repair", "clearCache") and self._tasks.project_at(p.root):
            raise ValueError("该项目仍在运行，请在任务完成后维护环境。")
        if action == "repair":
            try:
                runner.prepare(p.runtime, repair=True)
            except Exception as exc:
                self._env = "failed"
                self._env_error = str(exc)
                raise
            self._env = "ready"
            self._env_error = ""
            return p.snapshot()
        if action == "clearCache":
            p.cache.clear()
            folder = io.guard(p.root, ".workbench/runtime/.venv/Lib/site-packages")
            count = 0
            with runner.runtime_lock(p.runtime).write():
                if folder.exists():
                    for f in folder.rglob("*.pyc"):
                        if f.parent.name == "__pycache__" and f.resolve().is_relative_to(
                            folder
                        ):
                            f.unlink(missing_ok=True)
                            count += 1
            return count
        if action == "folder" and not a.get("id"):
            os.startfile(p.root)
            return
        shared = (
            history.shared_outputs(p.info).get(a["id"]) if action == "export" else None
        )
        if shared:
            if a["name"] not in ("chart.png", "chart.svg") and not any(
                t
                and a["name"]
                in (
                    "tables/" + t["file"],
                    "tables/" + t["file"].replace(".csv", ".xlsx"),
                )
                for t in shared["result"]["tables"]
            ):
                raise ValueError("请先从回收站恢复此分析")
            n = p.source(a["id"])
        else:
            n = p.node(a["id"])
        if action == "favorite":
            n["favorite"] = not n.get("favorite")
            p.persist()
            return n
        if action == "preview":
            f = n["inputs"][0]
            if io.sha(p.file(f["path"])) != f["sha"]:
                raise ValueError("数据已变化，不能预览旧方案")
            if n.get("reuse_ref"):
                df = artifacts.frame(p, n["reuse_ref"])
            elif n.get("reuse"):
                import pandas as pd

                df = pd.read_parquet(
                    p.folder(p.source(n["reuse"])) / "checkpoint.parquet"
                )
            else:
                df = p.load(f)[0]
            return io.preview_at(df, a["steps"])
        d = p.folder(n)
        if action == "folder":
            if d.is_dir():
                os.startfile(d)
            return
        if action == "export":
            name = a["name"]
            if name == "分析报告.md" and a.get("at") and n.get("ops"):
                if a["at"]["run_id"] != n["id"]:
                    raise ValueError("运行版本不符")
                view = history.path_slice(p.info, a["at"])
                count = sum(len(g["items"]) for g in view["steps"])
                data = runner.report_at(n, count).encode("utf8")
            elif name in ("chart.png", "chart.svg"):
                data = base64.b64decode(a["data"], validate=True)
            elif name == "分析报告.md" or re.fullmatch(
                r"tables/table_\d+\.(csv|xlsx)", name
            ):
                data = io.guard(d, name).read_bytes()
            else:
                raise ValueError("不支持导出此文件")
            selected = self._choose(
                webview.FileDialog.SAVE, save_filename=Path(name).name, directory=str(d)
            )
            if selected:
                path = Path(selected[0])
                if path.suffix.lower() != Path(name).suffix:
                    path = path.with_suffix(Path(name).suffix)
                runner.write_export(path, data)
                return str(path)
            return None
        raise ValueError("未知操作")


class DesktopBridge(Bridge):
    """Gate the WebView before exposing projects, credentials or network actions."""

    def _needs_notice(self):
        return self._cfg.v.get("notice_revision") != NOTICE_REVISION

    def _dispatch(self, action, a):
        if self._needs_notice():
            if action == "startup":
                return {"notice": NOTICE_REVISION, "language": self._cfg.v["language"]}
            if action == "acceptNotice":
                self._cfg.accept_notice(a.get("revision"), a.get("confirmed"), a.get("language"))
                if self._window:
                    self._window.set_title(_window_title(self._cfg))
                return True
            if action == "exitBeforeUse":
                self._window.destroy()
                return True
            raise ValueError("请阅读并确认当前版本的使用须知。")
        if action == "startup":
            return {"settings": self._cfg.public()}
        return super()._dispatch(action, a)

    def _request_close(self):
        # No drafts or jobs exist before the workbench is available.
        return self._needs_notice() or self._closing.request()


def main(on_ready=None):
    bridge = DesktopBridge()
    page = Path(__file__).resolve().parents[1] / "ui/dist/index.html"
    if not page.exists():
        raise RuntimeError("请先构建前端")
    window = webview.create_window(
        _window_title(bridge._cfg),
        str(page),
        js_api=bridge,
        width=1480,
        height=940,
        min_size=(1024, 680),
        background_color="#F7F9FA",
    )
    bridge._window = window

    bridge._closing = drafts.CloseGuard(window, bridge._tasks, bridge._cfg)
    window.events.closing += bridge._request_close
    if on_ready is not None:
        window.events.loaded += on_ready
    webview.start(gui="edgechromium", private_mode=True)


if __name__ == "__main__":
    main()
