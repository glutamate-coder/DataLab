"""Entry point for the packaged Windows application, launched with Python -I."""

import ctypes
import json
import os
import re
import sys
import sysconfig
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def require_x64_python():
    # The OS may be ARM64. The Python ABI and all native wheels must still be x64.
    if sys.version_info[:2] != (3, 12) or sysconfig.get_platform() != "win-amd64":
        raise RuntimeError("DataLab 需要 x64 CPython 3.12，包括在 Windows 11 ARM64 上。")


def open_desktop(event):
    from lab.desktop import main
    from webview.util import interop_dll_path

    # pywebview appends all three loader directories. Give the process ABI priority.
    os.environ["PATH"] = interop_dll_path("win-x64") + os.pathsep + os.environ["PATH"]
    if event is None:
        main()
        return

    import win32event
    import webview

    handle = win32event.OpenEvent(0x0002, False, event)  # EVENT_MODIFY_STATE

    def loaded():
        if webview.renderer == "edgechromium":
            win32event.SetEvent(handle)

    main(on_ready=loaded)


def check():
    from lab.agent import Settings
    from lab.desktop import Bridge
    from lab.showcase import CASES

    with tempfile.TemporaryDirectory() as tmp:
        config = Settings(Path(tmp))
        config.secret = lambda: ""
        bridge = Bridge(config)
        files = json.loads((ROOT / "manifest.json").read_bytes())["files"]
        cases = [case for case in CASES if f"examples/{case}.zip" in files]
        if not cases:
            raise RuntimeError("示例清单为空")
        for case in cases:
            response = bridge.call("open", {"case": case})
            if not response["ok"]:
                raise RuntimeError(response["error"])
            state = response["data"]
            current = next(n for n in state["nodes"] if n["id"] == state["current"])
            if current["status"] != "done" or not current["result"]["answer"]:
                raise RuntimeError(f"示例结果缺失 {case}")
            print("OK", case, flush=True)


if __name__ == "__main__":
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT))
    if sys.argv[1:] == ["--check-python"]:
        require_x64_python()
        print("OK x64 CPython", sys.version.split()[0])
    elif sys.argv[1:] == ["--check"]:
        require_x64_python()
        check()
    else:
        event = None
        if len(sys.argv) == 3 and sys.argv[1] == "--ready":
            if not re.fullmatch(r"Local\\DataLab-[0-9a-f]{32}", sys.argv[2]):
                sys.exit(2)
            event = sys.argv[2]
        try:
            require_x64_python()
            open_desktop(event)
        except Exception as exc:  # noqa: BLE001 - Report errors across the GUI boundary.
            if event:
                log = Path(os.environ["LOCALAPPDATA"]) / "DataLab/logs/startup.log"
                with log.open("a", encoding="utf8") as stream:
                    print(type(exc).__name__, str(exc)[:500], file=stream)
                sys.exit(1)
            ctypes.windll.user32.MessageBoxW(
                None,
                "启动失败。请核对应用文件完整性，以及 Microsoft Edge WebView2 运行时是否已安装。"
                f"\n\n{type(exc).__name__}  {str(exc)[:500]}",
                "DataLab",
                0x10,
            )
            sys.exit(1)
