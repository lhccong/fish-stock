from datetime import datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from app import live, main, quality
from app.providers import bao, tencent
from app.storage import Store
from tests.sample import fixture

DAY = datetime(2026, 12, 15, 9, 32, 15, tzinfo=bao.TZ)
CODE = "600000.SH"


def fields():
    values = [""] * 38
    values[:7] = ["1", "样例", "600000", "10.15", "10.00", "10.03", "125"]
    values[30] = "20261215093210"
    values[33:35] = ["10.20", "10.01"]
    return values


def respond(status=200, **kwargs):
    return httpx.Response(status, request=httpx.Request("GET", tencent.MINUTE), **kwargs)


@pytest.mark.parametrize(
    "clock, status",
    [
        ("09:25", "before"),
        ("09:30", "open"),
        ("11:29", "open"),
        ("11:30", "lunch"),
        ("12:59", "lunch"),
        ("13:00", "open"),
        ("14:59", "open"),
        ("15:00", "closed"),
    ],
)
def test_session(clock, status):
    at = datetime.fromisoformat(f"2026-12-15T{clock}:00+08:00")
    assert live.period(at)[0] == status
    assert live.period(at + timedelta(days=4))[0] == "holiday"


def test_calendar_uses_validated_session_cache(tmp_path, monkeypatch):
    day = DAY.date()
    monkeypatch.setattr(bao, "RAW", tmp_path)
    (tmp_path / f"live-calendar-{day}.json.gz").touch()
    rows = [[(day - timedelta(days=i)).isoformat(), "1"] for i in range(20, -1, -1)]
    rows[-2][1] = "0"
    monkeypatch.setattr(
        bao, "read", lambda _: {"columns": ["calendar_date", "is_trading_day"], "rows": rows}
    )
    assert live.calendar(day) == (True, rows[-3][0])
    rows[-1][1] = "0"
    assert live.calendar(day)[0] is False
    rows.pop()
    with pytest.raises(ValueError):
        live.calendar(day)


def test_quote_contract(monkeypatch):
    text = 'v_sh600000="' + "~".join(fields()) + '";'
    monkeypatch.setattr(httpx, "get", lambda *_a, **_k: respond(content=text.encode("gb18030")))
    result = tencent.fetch([CODE, "000001.SZ"], False, lambda: DAY)
    quote = result["quotes"][CODE]
    assert quote["pct"] == pytest.approx(0.015)
    assert quote["volume"] == 12500 and not quote["delayed"]
    assert "000001.SZ" in result["missing"]
    monkeypatch.setattr(httpx, "get", lambda *_a, **_k: respond(content=(text * 2).encode("gb18030")))
    with pytest.raises(ValueError, match="重复"):
        tencent.fetch([CODE], False, lambda: DAY)
    assert tencent.quote(CODE, fields(), DAY + timedelta(minutes=2))["delayed"]
    for index, bad in [
        (2, "000001"),
        (30, "20261214150000"),
        (30, "20261215110000"),
        (3, "nan"),
        (33, "9"),
        (6, "0"),
        (4, "0"),
        (6, "-3"),
    ]:
        f = fields()
        f[index] = bad
        with pytest.raises(ValueError):
            tencent.quote(CODE, f, DAY)


def test_opening_minute():
    opening = ["202612150930", "10.00", "10.02", "10.04", "9.99", "15.00"]
    bars = tencent.minute_bars([opening], DAY.replace(minute=30))
    assert bars[0]["date"] == "2026-12-15T09:30:00+08:00"
    assert bars[0]["volume"] == 1500


def test_timeline_and_quote_units(monkeypatch):
    values = fields() + ["1.22", "20.50", "", "", "", "2.0", "18", "20", "2.8", "", "", "1.25"]
    values[37] = "12.55"
    series = {"date": "20261215", "data": ["0930 10.00 25 25000.00", "0931 10.10 100 100750.00"]}
    data = {"qt": {"sh600000": values}, "data": series}

    def get(url, **kwargs):
        assert url == tencent.TIMELINE and kwargs["params"] == {"code": "sh600000"}
        return respond(json={"code": 0, "data": {"sh600000": data}})

    monkeypatch.setattr(httpx, "get", get)
    result = tencent.fetch([CODE], False, lambda: DAY, timeline=True)
    assert not result["minutes"] and not result["warnings"]
    first, second = result["timeline"]
    assert first["date"] == "2026-12-15T09:30:00+08:00"
    assert second["price"] == 10.1 and second["average"] == pytest.approx(10.075)
    assert first["volume"] == 2500 and second["volume"] == 7500
    q = result["quotes"][CODE]
    assert q["amount"] == 125500 and q["turn"] == pytest.approx(0.0122)
    assert q["pe_ttm"] == 20.5 and q["pb"] == 2.8 and q["market_cap"] == 2e9
    assert q["volume_ratio"] == 1.25
    series["date"] = "20261214"
    partial = tencent.fetch([CODE], False, lambda: DAY, timeline=True)
    assert not partial["timeline"] and partial["warnings"] and CODE in partial["quotes"]


@pytest.mark.parametrize(
    "bad",
    [
        "0930 10 10 10000",
        "0931 nan 11 11000",
        "0931 10 2 11500",
        "0931 10 11 9999",
        "0931 10 12",
        "1200 10 11 11000",
        "1500 10 12 12000",
    ],
)
def test_bad_timeline(bad):
    with pytest.raises(ValueError):
        tencent.timeline_points(
            {"date": "20261215", "data": ["0930 10 10 10000", bad]}, DAY.replace(hour=14)
        )


def test_minutes(monkeypatch):
    rows = [
        [stamp, "10", "10.10", "10.15", "9.99", "12.56", {}]
        for stamp in ["202612141500", "202612150931", "202612150932", "202612150933"]
    ]
    data = {"qt": {"sh600000": fields()}, "m1": rows}

    def mock_get(url, **kwargs):
        assert kwargs["params"]["param"] == "sh600000,m1,,240"
        return respond(json={"code": 0, "data": {"sh600000": data}})

    monkeypatch.setattr(httpx, "get", mock_get)
    result = tencent.fetch([CODE], True, lambda: DAY)
    assert len(result["minutes"]) == 3
    assert result["minutes"][0]["volume"] == 1256
    assert result["minutes"][-1]["date"] == "2026-12-15T09:33:00+08:00"
    assert not result["warnings"]
    rows.append(rows[-1])
    partial = tencent.fetch([CODE], True, lambda: DAY)
    assert not partial["minutes"] and partial["warnings"] and CODE in partial["quotes"]
    rows[-1] = ["202612151230", *rows[-1][1:]]
    with pytest.raises(ValueError):
        tencent.minute_bars(rows, DAY.replace(hour=14))


def test_api_isolation(tmp_path, monkeypatch):
    dates = fixture(tmp_path)
    monkeypatch.setattr(quality, "RAW", tmp_path / "raw")
    db = Store(tmp_path)
    old, latest = db.build(dates, 70, 2)
    monkeypatch.setattr(main, "Store", lambda: db)
    at = DAY.replace(hour=8)
    trading = False
    monkeypatch.setattr(bao, "now", lambda: at)
    monkeypatch.setattr(live, "calendar", lambda _: (trading, "2026-12-14"))
    calls = []

    def mock_get(url, **kwargs):
        calls.append(url)
        if len(calls) == 1:
            return respond(content=('v_sh600000="' + "~".join(fields()) + '";').encode("gb18030"))
        return respond(429)

    monkeypatch.setattr(httpx, "get", mock_get)
    with TestClient(main.app) as client:
        url = "/api/v1/market/live"
        params = {"run_id": latest, "codes": [CODE]}
        assert client.post(url, json=params).status_code == 403
        client.headers.update({"X-Xingpan": "local"})
        assert client.post(url, json={**params, "timeline": True, "minutes": True}).status_code == 422
        pair = {**params, "timeline": True, "codes": [CODE, "000001.SZ"]}
        assert client.post(url, json=pair).status_code == 422
        assert client.post(url, json={**params, "run_id": old}).status_code == 409
        for codes in [["600000.SZ"], [CODE, CODE], ["920001.BJ"], ["600999.SH"], []]:
            assert client.post(url, json={**params, "codes": codes}).status_code == 422

        def request():
            resp = client.post(url, json=params)
            assert resp.status_code == 202
            return client.get(url + "/" + resp.json()["id"]).json()

        before = db.candles(CODE, latest)
        assert request()["status"] == "before"
        at = DAY
        assert request()["status"] == "holiday"
        at += timedelta(seconds=10)
        trading = True
        with main.app.state.jobs.collection:
            assert request()["status"] == "busy"
        assert not calls
        at += timedelta(seconds=6)
        result = request()
        assert result["status"] == "open" and result["coverage"] == {"valid": 1, "expected": 1}
        assert result["run_id"] == latest and result["trade_date"] == "2026-12-15"
        assert request() == result and len(calls) == 1
        at += timedelta(seconds=6)
        assert request()["status"] == "limited"
        at += timedelta(minutes=10)
        assert request()["status"] == "limited" and len(calls) == 2
        at = DAY.replace(hour=12)
        assert request()["status"] == "lunch"
        assert db.candles(CODE, latest) == before
        assert db.meta()["run_id"] == latest
        assert not db.query("select * from jobs")
