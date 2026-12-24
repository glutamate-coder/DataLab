"""Opt-in real model integration test. Only deterministic synthetic data is sent."""

import tempfile
import threading
from pathlib import Path

from lab.agent import Agent, Settings
from lab.project import Project

from .scenarios import make_trials


def main():
    cfg = Settings()
    cfg.v.update(enabled=True, scope="summary", documents=False)
    assert cfg.v["url"].startswith("https://") and cfg.secret() and cfg.v["model"]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as path:
        root = Path(path)
        make_trials(root)
        p = Project(root, Agent(cfg))
        print("suggestions", len(p.suggest()), flush=True)
        q = "两种提示条件下的平均反应时间有何差异？用配对 t 检验，只取 correct=1，以 subject 为被试编号，condition 两水平为 有提示 和 无提示，指标是 rt_ms。按有提示减无提示，给出置信区间。仅用 pandas scipy numpy。"
        n = p.draft(q)
        print("choices", len(n["options"]), n["plan"]["name"], flush=True)
        assert len(n["options"]) == 1
        assert len(n["plan"]["name"]) <= 12 and len(n["plan"]["question_title"]) <= 16
        assert not n["plan"]["packages"]
        r = p.run(n["id"], threading.Event(), lambda m: print(m[-380:], flush=True), [])
        print("run", r["status"], r.get("result", {}).get("metrics"), flush=True)
        assert r["status"] == "done", r.get("error", "")
        print(
            "chat",
            p.chat(n["id"], "我希望回答相同的问题，能不能再试试别的方法？")["messages"][-1]["intent"],
            flush=True,
        )


if __name__ == "__main__":
    main()
