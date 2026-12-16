import numpy as np
import pandas as pd
import pytest

from app import mentor
from app.mentor import Tape, context_for_date, market, phase, price_bands, styles
from app.storage import continuous_candles


@pytest.mark.parametrize(
    "extra,want",
    [
        ({}, "分歧待定"),
        ({"down": 10, "nuclear": 1}, "冰点"),
        ({"new": True, "down": 4}, "启动"),
        ({"ladder": True, "capacity": True, "height": 4, "down": 4}, "主升"),
        ({"hot": 5, "accelerating": 2}, "高潮"),
        ({"height": 4, "hot": 6, "one": 3, "down": 45, "nuclear": 4}, "分歧待定"),
        ({"hot": 6, "one": 5, "broken": 1, "middle_down": 2}, "退潮"),
        ({"loss": 0.31, "down": 10}, "退潮"),
    ],
)
def test_phases(extra, want):
    base = {
        "height": 3,
        "down": 5,
        "previous_down": 6,
        "nuclear": 0,
        "loss": 0,
        "hot": 1,
        "accelerating": 0,
        "one": 0,
        "broken": 0,
        "middle_down": 0,
        "new": False,
    }
    assert phase({**base, **extra}) == want


def test_bands_half_up_and_board():
    high, low = price_bands(
        np.array([10.05, 10.05, 10.05, 10.05]),
        pd.Index(["600000.SH", "000001.SZ", "300001.SZ", "688001.SH"]),
    )
    assert high.tolist() == [1106, 1106, 1206, 1206]
    assert low.tolist() == [905, 905, 804, 804]


def test_context_asof(monkeypatch):
    def raw(name):
        if name.startswith("seals"):
            return {"date": "2025-03-08", "rows": [{}]}
        return {
            "columns": ["code", "updateDate", "industry", "industryClassification"],
            "rows": [
                ["sh.600000", "2025-03-03", "C99制造", "证监会行业分类"],
                ["sh.600001", "2025-03-10", "C98未来", "证监会行业分类"],
            ],
        }

    monkeypatch.setattr(mentor, "raw", raw)
    ctx = context_for_date("2025-03-07", "2025-03-06")
    assert ctx == {"industry": {"600000.SH": "制造"}, "asof": "2025-03-03", "seals": {}, "previous": {}}


def test_market_asof_and_suspension():
    days = pd.bdate_range(end="2025-03-07", periods=82).strftime("%Y-%m-%d").tolist()
    rows = []
    for j in range(6):
        code = f"60000{j}.SH"
        last = 10
        for i, day in enumerate(days):
            if j == 3 and i < 77:
                continue
            price = 11 if i == 80 else 10
            rows.append(
                {
                    "code": code,
                    "date": day,
                    "open": last,
                    "close": price,
                    "high": price,
                    "low": last,
                    "preclose": last,
                    "amount": 2e9,
                    "volume": 0 if j == 4 else 100,
                    "trading": int(j != 4),
                    "st": int(j == 5),
                    "pct": price / last - 1,
                }
            )
            last = price
    df = pd.DataFrame(rows)
    ctx = {
        "industry": {c: "制造" for c in df.code.unique()},
        "asof": days[-2],
        "seals": {
            "600000": [11, "100000", "100000", 2, "设备", 1e10],
            "600001": [11, "093000", "093000", 0, "设备", 1e10],
            "600002": [12, "092501", "092501", 1, "设备", 1e10],
        },
        "previous": {},
    }

    def compute():
        t = Tape(df, days[-2])
        result, extras = market(t, ctx, {})
        return result, styles(t, extras, result["stats"])

    res, records = compute()
    assert res["stats"]["up"] == 3 and res["stats"]["seals"] == 2
    assert res["groups"][0]["pioneer"]["code"] == "600001.SH"
    assert res["segments"][0]["count"] == 2
    df.loc[df.date == days[-1], "preclose"] = 1e6
    other, next_records = compute()
    assert other == res
    pd.testing.assert_frame_equal(records, next_records)


def test_continuous_chart_preserves_observation_close():
    def bar(close, pre):
        return {"high": close, "low": close, "close": close, "open": close, "preclose": pre}

    source = [bar(20, 20), bar(11, 10), bar(12, 11)]
    assert [b["close"] for b in continuous_candles(source)] == [10, 11, 12]
    assert source[0]["close"] == 20
