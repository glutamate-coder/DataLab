"""Generate synthetic inputs only. The demo has no precomputed questions, scripts or answers."""

from datetime import datetime, timedelta

import numpy as np
import pandas as pd

DEMO_NAME = "AI 研究示例"


def make(root):
    data = root / "data"
    data.mkdir(exist_ok=True)
    rng = np.random.default_rng(42)
    trials = []
    for i in range(1, 49):
        base = rng.normal(570, 52)
        cue = rng.normal(-32, 24)
        for cond in ["无提示", "有提示"]:
            for j in range(1, 101):
                rt = rng.normal(base + (cue if cond == "有提示" else 0), 85)
                if rng.random() < 0.025:
                    rt += rng.exponential(850)
                trials.append([f"S{i:02}", cond, j, int(rng.random() > 0.065), round(rt, 1)])
    pd.DataFrame(trials, columns=["subject", "condition", "trial", "correct", "rt_ms"]).to_csv(
        data / "01_注意力实验.csv", index=False
    )
    x = rng.normal(0, 1, 150)
    q = np.rint(3 + x[:, None] + rng.normal(0, 0.8, (150, 5))).clip(1, 5).astype(int)
    q[:, 2] = 6 - q[:, 2]
    frame = pd.DataFrame(q, columns=["q1", "q2", "q3", "q4", "q5"])
    frame["wellbeing"] = np.round(65 + 9 * x + rng.normal(0, 6, 150), 1)
    frame.to_csv(data / "02_问卷量表.csv", index=False)
    pd.DataFrame(
        {
            "date": pd.bdate_range("2025-01-02", periods=240),
            "close": (100 * np.exp(rng.normal(0.0004, 0.015, 240).cumsum())).round(2),
        }
    ).to_csv(data / "03_交易行情.csv", index=False)
    rows = []
    for i in range(500):
        start = datetime(2025, 6, 1) + timedelta(days=int(rng.integers(0, 8)))
        rows.append([i, "访问", start])
        if rng.random() < 0.56:
            rows.append([i, "注册", start + timedelta(minutes=5)])
            if rng.random() < 0.4:
                rows.append([i, "付费", start + timedelta(hours=1)])
        if rng.random() < 0.34:
            rows.append([i, "访问", start + timedelta(days=1)])
    pd.DataFrame(rows, columns=["user_id", "event", "time"]).to_csv(
        data / "04_用户事件.csv", index=False
    )
    (root / "materials").mkdir(exist_ok=True)
    (root / "materials" / "数据说明.md").write_text(
        "演示项目中的四组数据均为随机生成，互相独立。实验每行代表一个试次，正确为 1，反应时间单位为毫秒。"
        "问卷各题 1 到 5 分，第 3 题反向计分。交易数据为模拟收盘价。事件时间采用同一时区，覆盖所有用户次日。",
        encoding="utf8",
    )
