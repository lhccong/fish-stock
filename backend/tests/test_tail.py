from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import live, main, quality, tail
from app.providers import bao, tencent
from app.storage import Store
from tests.sample import fixture

AT = datetime(2025, 6, 23, 14, 30, tzinfo=bao.TZ)
CODE = "600000.SH"
HISTORY = {"relative": [0.81 + i / 100 for i in range(20)], "volumes": [1000, 1200]}


def quote(at=AT, **changes):
    return {
        "date": at.date().isoformat(),
        "time": at.isoformat(),
        "delayed": False,
        "name": "示例",
        "close": 10.3,
        "preclose": 10,
        "pct": 0.03,
        "volume_ratio": 1.01,
        "market_cap": 50e8,
        "turn": 0.05,
        "volume": 1300,
        **changes,
    }


def bars(prices, end=AT):
    return [
        {"date": (end - timedelta(minutes=len(prices) - i - 1)).isoformat(), "close": price}
        for i, price in enumerate(prices)
    ]


def test_endpoints_are_inclusive_except_ratio():
    for q in (quote(), quote(close=10.5, turn=0.1, market_cap=200e8)):
        reason, row = tail.screen(HISTORY, q, AT)
        assert not reason
        assert row["ma"] == pytest.approx(
            [
                (39.4 + q["close"]) / 5,
                (86.4 + q["close"]) / 10,
                (172.9 + q["close"]) / 20,
            ]
        )
        assert row["previous_ma"] == pytest.approx([9.8, 9.55, 9.05])
    assert tail.trend(HISTORY, 5, 5.15)["ma"][0] == pytest.approx(4.97)
    assert not tail.trend({"relative": [1.1] * 16 + [1.0] * 4}, 10, 10.5)
    assert not tail.trend({"relative": [1.0] * 20}, 10, 10)


@pytest.mark.parametrize(
    "change",
    [
        {"close": 10.29},
        {"close": 10.51},
        {"volume_ratio": 1},
        {"volume_ratio": None},
        {"turn": 0.0499},
        {"turn": 0.1001},
        {"market_cap": 50e8 - 1},
        {"market_cap": 200e8 + 1},
        {"volume": 1200},
        {"name": "*ST示例"},
        {"delayed": True},
        {"time": (AT - timedelta(seconds=1)).isoformat()},
        {"date": "2025-06-20"},
    ],
)
def test_exclusions(change):
    assert tail.screen(HISTORY, quote(**change), AT)[1] is None


def test_strength_uses_consecutive_matching_minutes_and_never_future():
    benchmark = bars([10.1] * 5)
    stock = bars([10, 10, 10.2, 10.2, 10.3])
    future = bars([9], AT + timedelta(minutes=1))
    result = tail.strength(quote(), stock + future, quote(), benchmark + future, AT)
    assert result["wins"] == 3 and result["passed"] and result["minute"] == "14:30"
    assert not tail.strength(quote(), stock[::-1], quote(), bars([10, 10, 10, 10, 10.3]), AT)["passed"]
    assert not tail.strength(quote(), stock, quote(), bars([10.2] * 5), AT)["passed"]
    assert tail.strength(quote(), stock[:2] + stock[3:], quote(), benchmark, AT) is None
    assert tail.strength(quote(), stock, quote(delayed=True), benchmark, AT) is None
    assert tail.strength(quote(), stock, quote(), benchmark, AT + timedelta(seconds=91)) is None
    assert tail.strength(quote(), stock, quote(), benchmark, AT, AT - timedelta(seconds=1)) is None
    assert tail.holds(HISTORY, 10, [10, 10.3])
    assert not tail.holds(HISTORY, 10, [9.85, 10.3])


def test_local_prefilter_and_exit(tmp_path, monkeypatch):
    dates = fixture(tmp_path)
    monkeypatch.setattr(quality, "RAW", tmp_path / "raw")
    db = Store(tmp_path)
    _, new = db.build(dates, 70, 2)
    db.query("update signals set st=1 where code=? and run_id=?", [CODE, new])
    db.query("update bars set trading=0 where code=? and date=?", ["000001.SZ", dates[-20]])
    sample, pool = tail.universe(db, new)
    assert sample == 78 and CODE not in pool and "000001.SZ" not in pool
    assert pool and all(h["volumes"][1] > h["volumes"][0] for h in pool.values())
    assert tail.next_open(db, dates[-1], CODE)["opening"] is None
    assert tail.next_open(db, dates[-2], CODE)["opening"] == db.candles(CODE, new)[-1]["open"]
    assert "断档" in tail.next_open(db, dates[-4], CODE)["reason"]
    db.query("update bars set open=round(preclose*0.90,2) where code=? and date=?", [CODE, dates[-1]])
    assert "跌停" in tail.next_open(db, dates[-2], CODE)["reason"]
    db.query("update bars set trading=0 where code=? and date=?", [CODE, dates[-1]])
    assert "停牌" in tail.next_open(db, dates[-2], CODE)["reason"]
    db.conn.close()


def test_tail_job(tmp_path, monkeypatch):
    dates = fixture(tmp_path)
    monkeypatch.setattr(quality, "RAW", tmp_path / "raw")
    db = Store(tmp_path)
    old, new = db.build(dates, 70, 2)
    monkeypatch.setattr(main, "Store", lambda: db)
    now = AT - timedelta(seconds=1)
    calendar = (False, dates[-1])
    calls = []

    def fetch(codes, minutes, clock):
        calls.append((codes, minutes))
        if len(calls) > 4:
            raise PermissionError
        if not minutes:
            data = {c: quote(clock(), volume_ratio=1) for c in codes[1:]}
            if CODE in codes:
                data[CODE] = quote(clock())
            return {"quotes": data}
        values = bars([10.1 if codes == [tail.INDEX] else 10.3] * 5)
        return {"quotes": {codes[0]: quote(clock())}, "minutes": values}

    monkeypatch.setattr(bao, "now", lambda: now)
    monkeypatch.setattr(live, "calendar", lambda _: calendar)
    monkeypatch.setattr(tencent, "fetch", fetch)
    pool = {f"60{i:04d}.SH": HISTORY for i in range(21)}
    monkeypatch.setattr(tail, "universe", lambda *_: (80, pool))
    with TestClient(main.app) as client:
        url = "/api/v1/market/tail"
        client.headers.update({"X-Xingpan": "local"})

        def request(cursor=None):
            response = client.post(url, json={"run_id": new, "cursor": cursor})
            assert response.status_code == 202
            return client.get("/api/v1/market/live/" + response.json()["id"]).json()

        assert client.post(url, json={"run_id": old}).status_code == 409
        assert request()["status"] == "before"
        now = AT
        assert request()["status"] == "holiday"
        calendar = (True, dates[-2])
        now += timedelta(seconds=6)
        assert request()["status"] == "error"
        assert not calls
        calendar = (True, dates[-1])
        now += timedelta(seconds=6)
        step = request()
        assert step["processed"] == 20 and step["pending"] == 1 and step["cursor"]
        assert request() == step and len(calls) == 1
        assert request(step["cursor"])["status"] == "busy"
        for _ in range(3):
            now += timedelta(seconds=3)
            step = request(step["cursor"])
        assert step["cursor"] is None and step["items"][0]["code"] == CODE
        assert step["coverage"] == {"expected": 21, "valid": 20}
        assert step["warnings"] and step["missing_count"] == 1
        assert calls[-2:] == [([tail.INDEX], True), ([CODE], True)]
        now += timedelta(seconds=3)
        assert request()["status"] == "limited"
        now += timedelta(minutes=1)
        assert request()["status"] == "limited" and len(calls) == 5
        now = AT.replace(hour=15, minute=0)
        assert request()["status"] == "closed"
        assert db.meta()["run_id"] == new and not db.query("select * from paper_books")
        review = client.get(url + "/exit", params={"entry": dates[-2], "code": CODE}).json()
        assert review["exit_date"] == dates[-1] and review["opening"] > 0
        monkeypatch.setattr(main, "local_calendar", lambda _: (True, dates[-1]))
        today = client.get(url + "/exit", params={"entry": dates[-1], "code": CODE}).json()
        assert today["exit_date"] == AT.date().isoformat() and today["opening"] is None
