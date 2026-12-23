"""Win32 low-integrity AppContainer runner. Never fall back to a normal subprocess."""

from __future__ import annotations

import ctypes as c
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from contextlib import contextmanager
from ctypes import wintypes as w
from pathlib import Path

NO_WINDOW = 0x08000000
# Reserve an independent AppContainer identity for each concurrent worker. Only
# identity allocation and ACL updates serialize; process lifetimes never do.
PROFILE_LOCK = threading.Lock()
PROFILE_SLOTS = set()
ACL_LOCK = threading.Lock()


@contextmanager
def identity_slot():
    with PROFILE_LOCK:
        slot = 0
        while slot in PROFILE_SLOTS:
            slot += 1
        PROFILE_SLOTS.add(slot)
    try:
        name = os.environ["LOCALAPPDATA"] + (f".{slot}" if slot else "")
        yield "DataLab.Analysis." + uuid.uuid5(uuid.NAMESPACE_URL, name).hex
    finally:
        with PROFILE_LOCK:
            PROFILE_SLOTS.remove(slot)


class Cancelled(Exception):
    pass


class Security(c.Structure):
    _fields_ = [("sid", w.LPVOID), ("caps", w.LPVOID), ("count", w.DWORD), ("reserved", w.DWORD)]


class Startup(c.Structure):
    _fields_ = [
        ("cb", w.DWORD),
        ("reserved", w.LPWSTR),
        ("desktop", w.LPWSTR),
        ("title", w.LPWSTR),
        ("options", w.DWORD * 8),
        ("show", w.WORD),
        ("reservedSize", w.WORD),
        ("reservedBytes", w.LPVOID),
        ("stdin", w.HANDLE),
        ("stdout", w.HANDLE),
        ("stderr", w.HANDLE),
        ("attr", w.LPVOID),
    ]


class Process(c.Structure):
    _fields_ = [("process", w.HANDLE), ("thread", w.HANDLE), ("pid", w.DWORD), ("tid", w.DWORD)]


def grant(path, sid, permission):
    # Apply only to newly created, app-owned trees. Never alter source ACLs.
    result = subprocess.run(
        ["icacls", str(path), "/grant:r", f"*{sid}:(OI)(CI){permission}"],
        capture_output=True,
        creationflags=NO_WINDOW,
    )
    if result.returncode:
        raise OSError("无法设置受限环境目录权限。请在本机 NTFS 磁盘上创建项目。")


def fn(lib, name, result, *args):
    f = getattr(lib, name)
    f.argtypes, f.restype = list(args), result
    return f


@contextmanager
def profile(identity):
    import win32security

    lib = c.WinDLL("userenv", use_last_error=True)
    sid = w.LPVOID()
    derive = fn(lib, "DeriveAppContainerSidFromAppContainerName", w.LONG, w.LPCWSTR, w.LPVOID)
    create = fn(
        lib,
        "CreateAppContainerProfile",
        w.LONG,
        w.LPCWSTR,
        w.LPCWSTR,
        w.LPCWSTR,
        w.LPVOID,
        w.DWORD,
        w.LPVOID,
    )
    hr = create(identity, "DataLab", "DataLab isolated worker", None, 0, c.byref(sid))
    if hr < 0 and (hr & 0xFFFF) != 183:
        raise OSError(f"创建 AppContainer 失败 {hr:#x}")
    if hr < 0 and derive(identity, c.byref(sid)) < 0:
        raise RuntimeError("无法创建 AppContainer 身份")
    try:
        length = fn(c.windll.advapi32, "GetLengthSid", w.DWORD, w.LPVOID)(sid)
        yield sid, win32security.ConvertSidToStringSid(win32security.SID(c.string_at(sid, length)))
    finally:
        fn(c.windll.advapi32, "FreeSid", w.LPVOID, w.LPVOID)(sid)


def launch(exe, argv, cwd, env, sid, cancel, timeout, poll=None):
    import win32api
    import win32job
    import win32process

    k = c.WinDLL("kernel32", use_last_error=True)
    P, D, S = w.LPVOID, w.DWORD, c.c_size_t
    init = fn(k, "InitializeProcThreadAttributeList", w.BOOL, P, D, D, P)
    update = fn(k, "UpdateProcThreadAttribute", w.BOOL, P, D, S, P, S, P, P)
    create = fn(k, "CreateProcessW", w.BOOL, w.LPCWSTR, w.LPWSTR, P, P, w.BOOL, D, P, w.LPCWSTR, P, P)
    info, pi, size = Startup(), Process(), S()
    info.cb = c.sizeof(info)
    init(None, 1, 0, c.byref(size))
    attrs = c.create_string_buffer(size.value)
    if not init(attrs, 1, 0, c.byref(size)):
        raise c.WinError(c.get_last_error())
    info.attr = c.addressof(attrs)
    security = Security(sid, None, 0, 0)
    proc_job = win32job.CreateJobObject(None, "")
    try:
        kind = win32job.JobObjectExtendedLimitInformation
        limits = win32job.QueryInformationJobObject(proc_job, kind)
        limits["BasicLimitInformation"]["LimitFlags"] = (
            win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            | win32job.JOB_OBJECT_LIMIT_ACTIVE_PROCESS
            | win32job.JOB_OBJECT_LIMIT_JOB_MEMORY
        )
        limits["BasicLimitInformation"]["ActiveProcessLimit"] = 1
        limits["JobMemoryLimit"] = 6 * 1024**3
        win32job.SetInformationJobObject(proc_job, kind, limits)
        if not update(attrs, 0, 0x20009, c.byref(security), c.sizeof(security), None, None):
            raise c.WinError(c.get_last_error())
        command = c.create_unicode_buffer(subprocess.list2cmdline([str(exe), *argv]))
        block = c.create_unicode_buffer("\0".join(f"{k}={v}" for k, v in sorted(env.items())) + "\0")
        if not create(
            str(exe),
            command,
            None,
            None,
            False,
            NO_WINDOW | 0x80000 | 0x400 | 4,
            block,
            str(cwd),
            c.byref(info),
            c.byref(pi),
        ):
            raise c.WinError(c.get_last_error())
        try:
            win32job.AssignProcessToJobObject(proc_job, pi.process)
            if fn(k, "ResumeThread", D, P)(pi.thread) == 0xFFFFFFFF:
                raise c.WinError(c.get_last_error())
            deadline = time.monotonic() + timeout
            wait = fn(k, "WaitForSingleObject", D, P, D)
            while wait(pi.process, 100) == 258:
                if poll:
                    poll()
                if cancel.is_set():
                    raise Cancelled("已取消运行")
                if time.monotonic() > deadline:
                    raise TimeoutError("脚本超时，已结束运行")
            return win32process.GetExitCodeProcess(pi.process)
        except BaseException:
            win32api.TerminateProcess(pi.process, 1)
            fn(k, "WaitForSingleObject", D, P, D)(pi.process, 3000)
            raise
        finally:
            win32api.CloseHandle(pi.thread)
            win32api.CloseHandle(pi.process)
    finally:
        proc_job.Close()
        fn(k, "DeleteProcThreadAttributeList", None, P)(attrs)


def private_python(runtime, sid):
    # No user site, no .pth imports and no interpreter from the project folder.
    root = Path(os.environ["LOCALAPPDATA"]) / "DataLab" / "execution" / sid
    base = root / sys.version.split()[0]
    if not (base / "python312._pth").is_file():
        base.mkdir(parents=True, exist_ok=True)
        grant(base, sid, "RX")
        src = Path(sys.base_prefix)
        for f in [src / "python.exe", *src.glob("*.dll")]:
            shutil.copyfile(f, base / f.name)
        for name in ["DLLs", "Lib"]:
            shutil.copytree(
                src / name,
                base / name,
                dirs_exist_ok=True,
                ignore=shutil.ignore_patterns(
                    "site-packages", "__pycache__", "test", "tests", "idlelib", "tkinter", "ensurepip"
                ),
            )
        (base / "python312._pth").write_text("Lib\nDLLs\n.\n", encoding="ascii")
    return base / "python.exe"


@contextmanager
def isolation(runtime, cancel, timeout=300):
    if sys.platform != "win32":
        raise RuntimeError("仅支持 Windows AppContainer")
    with identity_slot() as ident:
        with (
            profile(ident) as (ptr, sid),
            tempfile.TemporaryDirectory(prefix="DataLab-", ignore_cleanup_errors=True) as tmp,
        ):
            exe = private_python(runtime, sid)
            sites = runtime / ".venv/Lib/site-packages"
            if not sites.is_dir():
                raise RuntimeError("项目环境尚未准备好")
            with ACL_LOCK:
                if not (runtime / (".acl-" + sid)).exists():
                    grant(sites, sid, "RX")
                    (runtime / (".acl-" + sid)).touch()
            job = Path(tmp)
            grant(job, sid, "RX")
            out = job / "out"
            out.mkdir()
            grant(out, sid, "M")
            env = {
                "LOCALAPPDATA": os.environ["LOCALAPPDATA"],
                "APPDATA": os.environ["APPDATA"],
                "SystemRoot": os.environ["SystemRoot"],
                "WINDIR": os.environ["SystemRoot"],
                "PATH": str(exe.parent) + ";" + os.environ["SystemRoot"] + "\\System32",
                "TEMP": str(out),
                "TMP": str(out),
                "USERPROFILE": str(out),
                "HOME": str(out),
                "MPLCONFIGDIR": str(out),
                "MPLBACKEND": "Agg",
                "OPENBLAS_NUM_THREADS": "2",
                "OMP_NUM_THREADS": "2",
                "LOKY_MAX_CPU_COUNT": "2",
            }

            def run(poll=None):
                if cancel.is_set():
                    raise Cancelled("已取消运行")
                code = launch(
                    exe,
                    ["-I", "-B", "-X", "utf8", str(job / "main.py"), str(sites)],
                    out,
                    env,
                    ptr,
                    cancel,
                    timeout,
                    poll,
                )
                if code:
                    raise RuntimeError(f"受限进程退出，状态码 {code:#x}")

            yield job, run
