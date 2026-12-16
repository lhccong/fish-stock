import gzip
import json

import pandas as pd
from fastapi.testclient import TestClient

from app import main, quality
from app.limits import board_record, classify
from app.mentor import Tape
from app.storage import Store
from tests.sample import fixture


def test_ladder_counts_only_since_last_gap_or_third_miss():
    assert board_record([1, 0, 1, 0, 1], [1] * 5) == (3, 5, 1)
    assert board_record([1, 0, 0, 0, 1, 1], [1] * 6) == (2, 2, 2)
    assert board_record([1, 0, 1], [1, 0, 1]) == (1, 1, 1)


def test_bands_exclusions_and_rush_boundary():
    dates = pd.bdate_range(end="2025-01-31", periods=62).strftime("%Y-%m-%d").tolist()
    # Yesterday's 9.27 gives a 10.20 upper band. At 10.00 the gap is exactly 2%.
    samples = {
        "600000.SH": (9.27, 10, 10.19),
        "600001.SH": (9.27, 9.99, 10.19),
        "600002.SH": (9.27, 10, 10.20),
        "600003.SH": (10.05, 11.06, 11.06),
        "300001.SZ": (10, 12, 12),
        "688001.SH": (10, 8, 10),
        "000001.SZ": (10, 11, 11),  # ST
        "000002.SZ": (10, 11, 11),  # suspended
        "000003.SZ": (10, 11, 11),  # IPO
    }
    bars = []
    for code, (pre, close, high) in samples.items():
        for day in dates[-6:] if code == "000003.SZ" else dates:
            price = close if day == dates[-2] else pre
            bars.append(
                {
                    "code": code,
                    "date": day,
                    "close": price,
                    "open": pre,
                    "preclose": pre,
                    "high": high if day == dates[-2] else pre,
                    "low": min(pre, price),
                    "pct": price / pre - 1,
                    "volume": 100,
                    "amount": 1000,
                    "st": int(code == "000001.SZ"),
                    "trading": int(code != "000002.SZ"),
                }
            )
    tape = Tape(pd.DataFrame(bars), dates[-2])
    ctx = {
        "industry": {},
        "seals": {
            "600003": [11.06, "092501", "140000", 2, "", 0],
            "300001": [11.99, "092500", "100000", 0, "", 0],
        },
    }
    boards = classify(tape, ctx, {code: code for code in samples})
    assert {k: [r["code"] for r in rows] for k, rows in boards.items()} == {
        "up": ["600003.SH", "300001.SZ"],
        "down": ["688001.SH"],
        "broken": ["600002.SH"],
        "rush": ["600000.SH"],
    }
    assert boards["rush"][0]["distance"] == 0.02
    assert boards["up"][0]["first"] == "092501"
    assert boards["up"][0]["opened"] == 2
    assert boards["up"][1]["first"] is None


def test_limits_api_reuses_close_but_rechecks_dated_tags(tmp_path, monkeypatch):
    days = fixture(tmp_path, with_limits=True)
    monkeypatch.setattr(quality, "RAW", tmp_path / "raw")
    db = Store(tmp_path)
    old, key = db.build(days, 70, 2)
    monkeypatch.setattr(main, "Store", lambda: db)
    with TestClient(main.app) as client:
        path = "/api/v1/market/limits?run_id="
        assert client.get(path + "unknown").status_code == 404
        assert client.get(path).status_code == 422
        current = client.get(path + key).json()
        assert current["run_id"] == key and current["trade_date"] == days[-1]
        assert current["themes"] is None
        boards = current["boards"]
        assert boards["up"][0]["streak"] == boards["down"][0]["streak"] == 3
        assert boards["up"][1]["span"] == 3 and boards["up"][1]["count"] == 2
        assert boards["up"][1]["streak"] == 1
        assert boards["up"][0]["first"] is None
        notes = client.get("/api/v1/mentors/yeren?run_id=" + key).json()
        assert current["sample"] == notes["stats"]["sample"]
        for kind in ["up", "down"]:
            assert len(boards[kind]) == notes["stats"][kind]
        tags = {
            "date": days[-1],
            "source": "test",
            "fetched_at": "2025-06-20T17:00:00+08:00",
            "rows": [{"code": "000079", "tags": ["制造（设备）", "制造", "芯片"]}],
        }
        for day in days[-2:]:
            with gzip.open(tmp_path / "raw" / f"themes-{day}.json.gz", "wt") as f:
                json.dump(tags, f)
        assert client.get(path + key).json()["boards"]["up"][0]["tags"] == ["制造", "芯片"]
        prior = client.get(path + old).json()
        assert prior["themes"] is None
        assert prior["boards"]["up"][0]["tags"] == []
        assert prior["boards"]["up"][0]["streak"] == 2
