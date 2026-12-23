"""Entry point for the packaged Windows application, launched with Python -I."""

import ctypes
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))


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
    if sys.argv[1:] == ["--check"]:
        check()
    else:
        try:
            from lab.desktop import main

            main()
        except Exception as exc:  # noqa: BLE001 - Report errors across the GUI boundary.
            ctypes.windll.user32.MessageBoxW(
                None,
                "启动失败。请核对应用文件完整性，以及 Microsoft Edge WebView2 运行时是否已安装。"
                f"\n\n{type(exc).__name__}  {str(exc)[:500]}",
                "DataLab",
                0x10,
            )
            sys.exit(1)
