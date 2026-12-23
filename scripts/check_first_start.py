"""Check an approved Windows archive with a disposable user profile, Python and cache."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import tempfile
import time
import zipfile
from pathlib import Path

if __package__:
    from .release import install_directory, verify
else:
    from release import install_directory, verify


def clean_env(base):
    keep = {
        "SYSTEMROOT",
        "WINDIR",
        "SYSTEMDRIVE",
        "COMSPEC",
        "PATHEXT",
        "OS",
        "PROCESSOR_ARCHITECTURE",
        "NUMBER_OF_PROCESSORS",
        "PROGRAMFILES",
        "PROGRAMFILES(X86)",
        "PROGRAMW6432",
        "PROGRAMDATA",
        "COMMONPROGRAMFILES",
    }
    env = {k.upper(): v for k, v in os.environ.items() if k.upper() in keep}
    env["PATH"] = str(Path(env["SYSTEMROOT"]) / "System32")
    for key, subpath in {
        "APPDATA": "Roaming",
        "LOCALAPPDATA": "Local",
        "USERPROFILE": "User",
        "HOME": "User",
        "TEMP": "Tmp",
        "TMP": "Tmp",
    }.items():
        directory = base / subpath
        directory.mkdir(parents=True, exist_ok=True)
        env[key] = str(directory)
    return env


def extract(archive, sha, target, *, prior=False):
    manifest = verify(archive, sha)
    if "examples/penguins.zip" not in manifest["files"]:
        raise ValueError("测试需要企鹅示例")
    target.mkdir()
    with zipfile.ZipFile(archive) as bundle:
        bundle.extractall(target)
    root = target / install_directory(manifest["version"], manifest["examples"])
    if not prior and b"--check-managed-offline" not in (root / "Start DataLab.cmd").read_bytes():
        raise ValueError("此版本尚未支持隔离自检，不能用于冷启动验收")
    return root


def launch(root, env, flag, *, failure=False):
    if flag not in ("--check-managed-offline", "--check-managed", "--check-offline"):
        raise ValueError("仅允许自检模式")
    cmd = [env["COMSPEC"], "/d", "/c", "call", "Start DataLab.cmd", flag]
    begin = time.monotonic()
    result = subprocess.run(
        cmd,
        cwd=root,
        env=env,
        capture_output=True,
        encoding="utf8",
        errors="replace",
        timeout=900,
        check=False,
    )
    if failure:
        if result.returncode == 0 or "准备失败" not in result.stdout or "重试" not in result.stdout:
            raise RuntimeError("断网冷启动应在下载前停止，并说明如何重试")
        print("OK cold offline failure with retry instructions", flush=True)
        return
    if result.returncode or "OK penguins" not in result.stdout:
        raise RuntimeError(
            f"启动自检失败 {result.returncode}\n{result.stdout[-500:]}\n{result.stderr[-1800:]}"
        )
    print(f"OK {flag} {time.monotonic() - begin:.1f}s", flush=True)


def python(root, env, code, *args):
    result = subprocess.run(
        [str(root / ".venv/Scripts/python.exe"), "-I", "-B", "-X", "utf8", "-c", code, *args],
        cwd=root,
        env=env,
        check=False,
        capture_output=True,
        encoding="utf8",
        errors="replace",
        timeout=90,
    )
    if result.returncode:
        raise RuntimeError(f"隔离启动测试失败 {result.stderr[-1200:]}")
    return json.loads(result.stdout)


def interpreter(root, env, *, managed=True):
    info = python(
        root,
        env,
        "import sys, json;print(json.dumps([sys.version.split()[0],sys.executable,sys.base_prefix]))",
    )
    version, exe, base = info
    if (
        not version.startswith("3.12.")
        or Path(exe).resolve() != (root / ".venv/Scripts/python.exe").resolve()
    ):
        raise RuntimeError("未使用新安装的 Python 环境")
    if managed and not Path(base).resolve().is_relative_to(
        Path(env["LOCALAPPDATA"]) / "DataLab/python"
    ):
        raise RuntimeError("冷启动复用了外部 Python")
    print("OK Python", version, "application-managed" if managed else "local", flush=True)
    return info


def exercise_project(root, env, profile, toggle):
    # Each call runs a new, isolated copy of the desktop bridge. No settings,
    # Windows credentials, or projects from the real user are read.
    code = """
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path.cwd()))
from lab.agent import Settings
from lab.desktop import Bridge
settings = Settings(Path(sys.argv[1]))
settings.secret = lambda: ''
bridge = Bridge(settings)
response = bridge.call('open', {'case':'penguins'})
if not response['ok']:
    raise RuntimeError(response['error'])
data = response['data']
current = next(row for row in data['nodes'] if row['id']==data['current'])
before = bool(current.get('favorite'))
if sys.argv[2]=='toggle':
    changed = bridge.call('favorite', {'id':current['id']})
    if not changed['ok'] or bool(changed['data']['favorite'])==before:
        raise RuntimeError('favorite not saved')
print(json.dumps([current['id'],current['result']['answer'],before]))
"""
    return python(root, env, code, str(profile), "toggle" if toggle else "read")


def rollback(root, env, work, previous, previous_sha):
    prior = extract(previous, previous_sha, work / "上次安装 B", prior=True)
    if b"--check-managed-offline" in (prior / "Start DataLab.cmd").read_bytes():
        launch(prior, env, "--check-managed-offline")
    else:
        # Earlier launchers did not have offline switches. Check their original
        # files, then use their bundled uv and lock in the same isolated cache.
        subprocess.run(
            [env["COMSPEC"], "/d", "/c", "call", "Start DataLab.cmd", "--verify"],
            cwd=prior,
            env=env,
            check=True,
            timeout=90,
        )
        local = Path(env["LOCALAPPDATA"])
        isolated = {
            **env,
            "UV_PYTHON_INSTALL_DIR": str(local / "DataLab/python"),
            "UV_CACHE_DIR": str(local / "uv/cache"),
            "UV_PYTHON_INSTALL_REGISTRY": "0",
            "UV_PYTHON_INSTALL_BIN": "0",
            "UV_CONCURRENT_INSTALLS": "2",
        }
        subprocess.run(
            [
                str(prior / "tools/uv.exe"),
                "sync",
                "--locked",
                "--offline",
                "--no-dev",
                "--no-config",
                "--managed-python",
                "--python",
                "3.12",
                "--link-mode",
                "copy",
            ],
            cwd=prior,
            env=isolated,
            timeout=300,
            check=True,
        )
    interpreter(prior, env)
    profile, backup = work / "Original", work / "Restored"
    first = exercise_project(prior, env, profile, True)
    retained = exercise_project(prior, env, profile, False)
    if retained != [first[0], first[1], not first[2]]:
        raise RuntimeError("重开后项目状态改变")
    shutil.copytree(profile, backup)
    upgraded = exercise_project(root, env, profile, True)
    if upgraded != retained or exercise_project(root, env, profile, False) != first:
        raise RuntimeError("升级后项目状态不一致")
    if exercise_project(prior, env, backup, False) != retained:
        raise RuntimeError("使用备份回退失败")
    print("OK project reopen, side-by-side upgrade and recovery from backup", flush=True)


def check(path, sha, previous=None, previous_sha=None):
    with tempfile.TemporaryDirectory(prefix="DL-") as tmp:
        work = Path(tmp)
        env = clean_env(work)
        local = Path(env["LOCALAPPDATA"])
        cache = local / "uv/cache"
        runtime = local / "DataLab/python"
        if cache.exists() or runtime.exists():
            raise RuntimeError("临时目录不是空白用户环境")
        root = extract(path, sha, work / "本次安装 A")
        launch(root, env, "--check-managed-offline", failure=True)
        if list(runtime.rglob("python.exe")) or (root / ".venv/Scripts/python.exe").exists():
            raise RuntimeError("离线空环境意外发现可用 Python")
        launch(root, env, "--check-managed")
        installed = interpreter(root, env)
        if not cache.exists() or not any(cache.iterdir()):
            raise RuntimeError("未找到本次安装产生的独立 uv 缓存")
        launch(root, env, "--check-managed-offline")
        if previous:
            rollback(root, env, work, previous, previous_sha)
        # Move only this test's new cache within the private temporary directory.
        # Successful restart now requires neither a network nor cached wheels.
        cache.rename(work / "cache-disabled")
        launch(root, env, "--check-managed-offline")
        if interpreter(root, env) != installed:
            raise RuntimeError("离线重启更换了解释器")
        print("OK offline restart with no package cache", flush=True)
        launch(root, env, "--check-offline")
        interpreter(root, env, managed=False)
        print("OK normal Python selection without network or cached wheels", flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("archive", type=Path)
    cli.add_argument("--sha256", required=True)
    cli.add_argument("--previous", type=Path)
    cli.add_argument("--previous-sha256")
    options = cli.parse_args()
    if bool(options.previous) != bool(options.previous_sha256):
        cli.error("--previous and --previous-sha256 must be used together")
    check(options.archive, options.sha256, options.previous, options.previous_sha256)
