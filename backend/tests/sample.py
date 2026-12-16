"""Deterministic, entirely offline test universe. Never used by the production app."""

import gzip
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd


def fixture(root: Path, n=80, *, with_limits=False):
    folder = root / "raw"
    folder.mkdir(exist_ok=True, parents=True)
    rng = np.random.default_rng(141)
    dates = pd.bdate_range(end="2025-06-20", periods=70).strftime("%Y-%m-%d").tolist()
    codes = [("sh.60" if i % 2 == 0 else "sz.00") + f"{i:04d}" for i in range(n)]
    names = [
        "示例科技",
        "星辰电子",
        "山海集团",
        "明月科技",
        "光速实业",
        "星辰能源",
        "山川数据",
        "晨曦研究",
    ]
    prev = rng.uniform(8, 83, n).round(2)
    base = 100 + rng.uniform(-10, 10, n)

    def save(key, cols, rows):
        with gzip.open(folder / (key + ".json.gz"), "wt", encoding="utf8") as f:
            json.dump(
                {"columns": cols.split(), "rows": rows, "fetched_at": "2025-06-20T17:00:00+08:00"}, f
            )

    save("dates-" + dates[-1] + "-70", "calendar_date is_trading_day", [[d, "1"] for d in dates])
    save("index-" + dates[-1] + "-70", "date close", [[d, str(3900 + rng.normal() * 30)] for d in dates])
    save("basic-" + dates[-1], "code type ipoDate outDate", [[c, "1", "2010-01-01", ""] for c in codes])
    for i, day in enumerate(dates):
        change = rng.normal(0.004, 0.027, n)
        if i == 69:
            change[: n // 5] = 0.09
        close = (prev * (1 + change)).round(2)
        volumes = np.maximum(10, (rng.normal(base, 30) * 1e5)).round(0)
        if i == 69:
            volumes[: n // 5] = 2e7
        rows = []
        if with_limits and i >= 67:
            # Last few symbols exercise both ladders, one missed session and a failed seal.
            upper = (np.rint(prev * 100) * 110 + 50) // 100 / 100
            lower = (np.rint(prev * 100) * 90 + 50) // 100 / 100
            close[-1] = upper[-1]
            close[-2] = lower[-2]
            close[-3] = upper[-3] if i != 68 else prev[-3]
            if i == 69:
                close[-12:-4] = upper[-12:-4]
                close[-4] = prev[-4]
        for j, c in enumerate(codes):
            o = prev[j]
            k = close[j]
            high = max(o, k) + 0.05
            low = min(o, k) - 0.05
            if with_limits and i >= 67:
                high = upper[j] if i == 69 and j == n - 4 else min(high, upper[j])
                low = max(low, lower[j])
            rows.append(
                [
                    day,
                    c,
                    o,
                    high,
                    low,
                    k,
                    o,
                    volumes[j],
                    volumes[j] * k,
                    1.3,
                    100 * (k / o - 1),
                    1,
                    0,
                    "3",
                ]
            )
        save(
            "bars-" + day,
            "date code open high low close preclose volume amount turn pctChg tradestatus isST adjustflag",
            rows,
        )
        save(
            "list-" + day,
            "code tradeStatus code_name",
            [[c, "1", names[j % len(names)]] for j, c in enumerate(codes)],
        )
        save("adjust-" + day, "code dividOperateDate backAdjustFactor", [])
        prev = close
    return dates


if __name__ == "__main__":
    from app.providers.bao import DATA
    from app.storage import Store

    if not os.environ.get("XINGPAN_DATA") or DATA.name != "ui-fixture":
        raise RuntimeError("必须使用独立的 ui-fixture 目录")
    dates = fixture(DATA, 480)
    Store().build(dates, 70)
