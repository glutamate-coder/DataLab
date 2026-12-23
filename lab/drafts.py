"""Private, project-local recovery for unsubmitted editor inputs on Windows."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path

from . import dataio

_DISABLED = b"DataLab recovery disabled"
_KINDS = {
    "question",
    "background",
    "chat",
    "explore",
    "clarification",
    "plan",
    "redraw",
}


def _file(project, suffix="bin"):
    import win32api

    user = win32api.GetUserNameEx(2).casefold()
    tag = hashlib.sha256(user.encode()).hexdigest()[:20]
    return dataio.guard(project.root, f".workbench/drafts-{tag}.{suffix}")


def _entropy(project):
    path = os.path.normcase(str(project.root))
    return hashlib.sha256(("DataLab / drafts / 1\n" + path).encode()).digest()


def _revision(path):
    return dataio.sha(path) if path.exists() else ""


def _validate(entries):
    if not isinstance(entries, dict):
        raise TypeError("缺少草稿内容")
    for key, value in entries.items():
        parts = json.loads(key)
        if (
            not isinstance(parts, list)
            or not 1 <= len(parts) <= 3
            or parts[0] not in _KINDS
            or any(v is not None and not isinstance(v, str) for v in parts)
        ):
            raise ValueError("草稿类型无效")
        if parts[0] == "question":
            if not isinstance(value, str):
                raise ValueError("问题草稿应为文本")
        elif not isinstance(value, dict):
            raise ValueError("草稿内容无效")
        elif parts[0] == "redraw":
            if (
                not isinstance(value.get("text"), str)
                or not isinstance(value.get("source"), str)
                or any(
                    type(value.get(k)) is not int or value[k] < 0
                    for k in ("index", "base")
                )
            ):
                raise ValueError("绘图草稿关联的图表版本无效")
        elif parts[0] == "plan":
            if not isinstance(value.get("plan", {}).get("steps"), list):
                raise ValueError("方案草稿缺少分析步骤")
        elif not isinstance(
            value.get("answer" if parts[0] == "clarification" else "text", ""), str
        ):
            raise ValueError("草稿应为文本")
    return entries


def read(project):
    """No file is created until the first edit or an explicit opt-out."""
    import pywintypes
    import win32crypt

    path = _file(project)
    result = {"entries": {}, "revision": "", "enabled": True}
    if not path.exists():
        return result
    # Calculate the revision from the same bytes we decrypt, even during other writes.
    raw = path.read_bytes()
    result["revision"] = hashlib.sha256(raw).hexdigest()
    if raw == _DISABLED:
        result["enabled"] = False
        return result
    try:
        _, data = win32crypt.CryptUnprotectData(raw, _entropy(project), None, None, 1)
        result["entries"] = _validate(json.loads(data))
    except (ValueError, AttributeError, TypeError, pywintypes.error):
        result["blocked"] = "这份恢复副本无法读取。项目可能已移动，或副本已损坏。"
    return result


@contextmanager
def _writer(project):
    import msvcrt

    with _file(project, "lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise ValueError("另一窗口正在保存草稿，请稍后重试。") from exc
        try:
            yield
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


def save(project, args):
    import pywintypes
    import win32crypt

    if project.readonly:
        raise ValueError("项目只读，无法写入恢复副本。")
    path = _file(project)
    entries = _validate(args["entries"])
    raw = b""
    if args.get("enabled") is False:
        raw = _DISABLED
    elif entries:
        try:
            raw = win32crypt.CryptProtectData(
                json.dumps(entries, ensure_ascii=False).encode(),
                "DataLab drafts",
                _entropy(project),
                None,
                None,
                1,
            )
        except pywintypes.error as exc:
            raise ValueError("Windows 加密不可用，未保存本机草稿。") from exc
    with _writer(project):
        if args["revision"] != _revision(path):
            raise ValueError(
                "另一窗口已更改这些草稿。未覆盖已有副本，请先保留当前输入。"
            )
        if not raw:
            path.unlink(missing_ok=True)
            return ""
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
                temp_path = Path(temp.name)
                temp.write(raw)
                temp.flush()
                os.fsync(temp.fileno())
            os.replace(temp_path, path)
        finally:
            if temp_path:
                temp_path.unlink(missing_ok=True)
        return hashlib.sha256(raw).hexdigest()


class Target:
    """An old window's project may still have a pending draft flush after switching."""

    def __init__(self, project):
        self.root, self.readonly = project.root, project.readonly
        self.original = self.root.stat()

    def save(self, args):
        if not os.path.samestat(self.original, self.root.stat()):
            raise ValueError("原项目目录已被替换，未写入草稿。")
        return save(self, args)


class CloseGuard:
    """Ask the renderer to flush private drafts without blocking the WinForms UI thread."""

    def __init__(self, window, tasks, config=None):
        self.config = config
        self.window = window
        self.tasks = tasks
        self.token = None
        self.approved = False

    def _text(self, zh, en):
        return en if self.config and self.config.v.get("language") == "en" else zh

    def request(self):
        if self.approved:
            return True
        token = self.token = secrets.token_hex(16)

        def deliver():
            try:
                acknowledged = self.window.evaluate_js(
                    f'Boolean(window.dataLabClose && window.dataLabClose("{token}"))'
                )
            except Exception:  # noqa: BLE001 - a lost renderer still needs a native exit path.
                acknowledged = False
            if (
                not acknowledged
                and self.token == token
                and self.window.create_confirmation_dialog(
                    self._text("关闭工作台", "Close DataLab"),
                    self._text(
                        "未能检查草稿，未保存的输入可能丢失。仍要退出吗？",
                        "Drafts could not be checked. Unsaved changes may be lost. Close anyway?",
                    ),
                )
            ):
                self.finish(token)

        threading.Thread(target=deliver, daemon=True).start()
        return False

    def finish(self, token):
        if not self.token or self.token != token:
            return False
        self.token = None
        progress = self.tasks.pulse()
        if (
            progress["jobs"]
            or progress.get("active_chats")
            or progress.get("active_requests")
        ):
            if not self.window.create_confirmation_dialog(
                self._text("仍有任务正在运行", "Work in progress"),
                self._text(
                    "关闭工作台会停止后台分析和追问。确定关闭吗？",
                    "Closing DataLab stops running analyses and follow-up questions. Close anyway?",
                ),
            ):
                return False
            self.tasks.cancel(None)
        self.approved = True
        self.window.destroy()
        return True
