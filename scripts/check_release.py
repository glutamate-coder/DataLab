"""Install a trusted local build into a fresh, short-lived directory, then exercise WebView2."""

import argparse
import os
import subprocess
import tempfile
import time
import zipfile
from pathlib import Path

from release import install_directory, verify


def native_check(count):
    import runpy
    import uuid
    from unittest.mock import patch

    import webview
    import win32event

    from lab import desktop

    with tempfile.TemporaryDirectory() as tmp:
        settings = desktop.Settings(Path(tmp))
        settings.secret = lambda: ""
        errors = []
        window = None
        bridge = None
        create = webview.create_window
        start = webview.start

        def unexpected_dialog(title, _message):
            # A failed hidden-window test must never leave a visible prompt
            # waiting for the desktop user. Only this test's disposable window
            # can call this stub, and any request is a failed assertion.
            errors.append(RuntimeError(f"关闭自检窗口时意外要求用户确认 {title}"))
            return True

        def create_hidden(*args, **kwargs):
            nonlocal window, bridge
            bridge = kwargs["js_api"]
            window = create(*args, hidden=True, **kwargs)
            window.create_confirmation_dialog = unexpected_dialog
            return window

        def wait(expression):
            for _ in range(120):
                if window.evaluate_js(expression):
                    return
                time.sleep(0.25)
            status = window.evaluate_js(
                "({state:document.readyState, cases:document.querySelectorAll('.caseList button').length,"
                "bridge:typeof window.pywebview?.api?.call, body:document.body.innerText.slice(0,300)})"
            )
            raise RuntimeError(f"WebView2 验证超时 {expression} {status}")

        def visit():
            try:
                cases = settings.public().get("available_cases", [])
                if len(cases) != count:
                    raise RuntimeError(f"示例目录与清单不匹配 {cases} 预期 {count} 个示例")
                wait("!!document.querySelector('.usageNotice .primary:disabled')")
                wait("!document.querySelector('.caseList')")
                window.evaluate_js("document.querySelector('.usageNotice input').click()")
                wait("!!document.querySelector('.usageNotice .primary:enabled')")
                window.evaluate_js("document.querySelector('.usageNotice .primary').click()")
                print("OK first-use notice", flush=True)
                wait(f"document.querySelectorAll('.caseList button').length==={count}")
                window.evaluate_js("document.querySelector('.caseList button').click()")
                wait("!!document.querySelector('main .flowStep')")
                if not bridge._p or bridge._p.info["showcase"]["key"] != "penguins":
                    raise RuntimeError("示例打开失败")
                print("OK WebView2 and Python bridge", flush=True)
            except Exception as exc:  # noqa: BLE001 - Report errors across the GUI boundary.
                errors.append(exc)
            finally:
                window.destroy()

        with (
            patch.object(desktop, "Settings", return_value=settings),
            patch.object(webview, "create_window", create_hidden),
            patch.object(webview, "start", lambda **kwargs: start(visit, **kwargs)),
        ):
            if Path("DataLab.exe").exists():
                name = "Local\\DataLab-" + uuid.uuid4().hex
                event = win32event.CreateEvent(None, True, False, name)
                launch = runpy.run_path("DataLab.pyw")
                launch["require_x64_python"]()
                launch["open_desktop"](name)
                if win32event.WaitForSingleObject(event, 0) != win32event.WAIT_OBJECT_0:
                    raise RuntimeError("WebView2 未向启动器报告就绪")
                print("OK launcher readiness signal", flush=True)
            else:
                desktop.main()
        if errors:
            raise errors[0]


def check_runtime():
    import threading

    import pandas as pd

    from lab import probe

    with tempfile.TemporaryDirectory() as tmp:
        spec = probe.Probe(
            measures=[probe.Measure(key="m1", label="平均数", table=0, fields=["x"])],
            code="metrics['m1'] = float(tables[0].x.mean())",
        )
        values = probe.execute(
            Path(tmp) / "runtime",
            [pd.DataFrame({"x": [1, 3, 8]})],
            spec,
            threading.Event(),
            [(None, "")],
        )
        if values.get("m1") != 4.0:
            raise RuntimeError("真实计算未通过")
        print("OK isolated AppContainer computation", flush=True)


def check(path, expected):
    import inspect

    manifest = verify(path, expected)
    count = sum(
        file.startswith("examples/") and file.endswith(".zip") for file in manifest["files"]
    )
    system = Path(os.environ["SystemRoot"]) / "System32"
    with tempfile.TemporaryDirectory(prefix="DataLab 试用 ") as tmp:
        with zipfile.ZipFile(path) as archive:
            archive.extractall(tmp)
        root = Path(tmp) / install_directory(manifest["version"], manifest["examples"])
        cmd = [str(system / "cmd.exe"), "/d", "/c", "call", "Start DataLab.cmd"]
        if (root / "DataLab.exe").is_file():
            local = Path(tmp) / "Local"
            local.mkdir()
            checked = subprocess.run(
                [root / "DataLab.exe", "--check"], cwd=root, timeout=600,
                env={**os.environ, "LOCALAPPDATA": str(local)}, check=False,
            )
            log = local / "DataLab/logs/startup.log"
            output = log.read_text("utf8") if log.exists() else ""
            if checked.returncode or not all(token in output for token in (
                "OK x64 CPython", "OK flights", "OK penguins", "WebView2 ",
            )):
                raise RuntimeError(f"启动器自检失败 {checked.returncode}\n{output[-1600:]}")
            print("OK DataLab.exe, x64 Python and examples", flush=True)
        else:
            subprocess.run([*cmd, "--check"], cwd=root, check=True, timeout=600)
        driver = (
            "import os, sys, time, tempfile\nfrom pathlib import Path\n"
            "sys.path.insert(0,os.getcwd())\n"
            + inspect.getsource(check_runtime)
            + "\ncheck_runtime()\n"
            + inspect.getsource(native_check)
            + f"\nnative_check({count})\n"
        )
        result = subprocess.run(
            [str(root / ".venv/Scripts/pythonw.exe"), "-B", "-I", "-X", "utf8", "-c", driver],
            cwd=root,
            capture_output=True,
            encoding="utf8",
            errors="replace",
            check=False,
            env={
                **os.environ,
                "DATALAB_DISABLE_UPDATE_CHECK": "1",
                "PATH": os.pathsep.join(map(str, [root / "tools", system, system.parent])),
            },
            timeout=600,
        )
        print(result.stdout, end="")
        if result.returncode or "OK WebView2 and Python bridge" not in result.stdout:
            raise RuntimeError(
                f"桌面窗口或计算验证失败 {result.returncode}\n{result.stderr[-2000:]}"
            )

        def expect_rejection():
            bad = subprocess.run(
                [*cmd, "--verify"], cwd=root, capture_output=True, timeout=60, check=False
            )
            if bad.returncode == 0:
                raise RuntimeError("启动器未拦截不符合清单的安装目录")

        extra = root / "examples/unlisted.zip"
        with extra.open("xb") as stream:
            stream.write(b"unlisted")
        expect_rejection()
        extra.unlink()
        print("OK unlisted example rejected")
        subprocess.run([*cmd, "--verify"], cwd=root, check=True, timeout=60)
        (root / "lab/desktop.py").write_bytes(b"# simulated corruption\n")
        expect_rejection()
        print("OK modified file rejected")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("archive", type=Path)
    cli.add_argument("--sha256", required=True, help="digest of your trusted local build")
    opts = cli.parse_args()
    check(opts.archive.resolve(), opts.sha256)
