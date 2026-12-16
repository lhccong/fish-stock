from datetime import datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from app import live, main, quality
from app.providers import bao, limit_pools
from app.storage import Store
from tests.sample import fixture

AT = datetime(2025, 6, 23, 10, 45, 0, tzinfo=bao.TZ)
ROW = {
    "m": 1,
    "c": "600000",
    "n": "示例科技",
    "p": 11000,
    "zdp": 10.0,
    "amount": 150000,
    "fbt": 92507,
    "zbc": 1,
    "hybk": "软件",
    "zttj": {"days": 6, "ct": 5},
    "lbc": 2,
}


def payload(*items):
    return {"rc": 0, "data": {"qdate": 20250623, "tc": len(items), "pool": list(items)}}


def test_pool_contract():
    rows, n = limit_pools.east_rows(payload(ROW), "up", AT)
    r = rows[0]
    assert n == 1 and r["code"] == "600000.SH" and r["close"] == 11
    assert r["pct"] == 0.10 and r["amount"] == 150000 and r["first"] == "092507"
    assert (r["count"], r["span"], r["streak"], r["opened"]) == (5, 6, 2, 1)
    rows, _ = limit_pools.east_rows(payload({**ROW, "p": 9000, "zdp": -10, "days": 3}), "down", AT)
    assert rows[0]["count"] == 3 and rows[0]["pct"] == -0.1 and rows[0]["first"] is None
    rows, _ = limit_pools.east_rows(payload({**ROW, "p": 10000, "zdp": 0, "ztp": 11000}), "broken", AT)
    assert rows[0]["distance"] == 0.1 and rows[0]["upper"] == 11
    assert limit_pools.east_rows(payload(), "up", AT) == ([], 0)
    with pytest.raises(ValueError):
        limit_pools.east_rows(payload(ROW), "up", AT + timedelta(days=1))
    for change in ({"p": -1}, {"zdp": float("nan")}, {"fbt": 111000}, {"fbt": 93666}, {"lbc": 6}):
        with pytest.raises(ValueError):
            limit_pools.east_rows(payload({**ROW, **change}), "up", AT)
    incomplete = payload(ROW)
    incomplete["data"]["tc"] = 2
    with pytest.raises(ValueError):
        limit_pools.east_rows(incomplete, "up", AT)


def test_sina_timestamp_and_untouched_threshold(monkeypatch):
    row = {
        "code": "600000",
        "symbol": "sh600000",
        "name": "示例科技",
        "trade": "10.00",
        "settlement": "9.27",
        "high": "10.19",
        "volume": 1234,
        "amount": 45678,
        "ticktime": "10:44:59",
    }
    monkeypatch.setattr(limit_pools, "GAINERS", 3)
    response = httpx.Response(
        200,
        headers={"Date": "Mon, 23 Jun 2025 02:45:00 GMT"},
        json=[row, {**row, "high": "10.20"}, {**row, "ticktime": "10:43:29"}],
    )
    rows, total = limit_pools.rush_rows(response, AT, 2)
    assert total == 3 and len(rows) == 2
    assert rows[0]["rush"] and rows[0]["distance"] == 0.02 and not rows[1]["rush"]
    with pytest.raises(ValueError):
        limit_pools.rush_rows(response, AT + timedelta(days=1), 2)
    with pytest.raises(ValueError):
        limit_pools.rush_rows(response, AT + timedelta(minutes=2), 2)


def test_board_jobs_follow_current_run_and_source_cooldowns(tmp_path, monkeypatch):
    days = fixture(tmp_path)
    monkeypatch.setattr(quality, "RAW", tmp_path / "raw")
    db = Store(tmp_path)
    old, key = db.build(days, 70, 2)
    monkeypatch.setattr(main, "Store", lambda: db)
    at = AT
    monkeypatch.setattr(bao, "now", lambda: at)
    monkeypatch.setattr(live, "calendar", lambda _: (True, days[-1]))
    calls = []

    def get(url, params, timeout):
        calls.append(url)
        if len(calls) == 1:
            data = payload(ROW, {**ROW, "c": "600002", "n": "*ST样例"}, {**ROW, "c": "600998"})
        elif len(calls) == 2:
            data = payload({**ROW, "c": "600004"})
        elif len(calls) == 3:
            data = payload(ROW, ROW)
        else:
            return httpx.Response(429)
        assert params["date"] == "20250623"
        return httpx.Response(200, request=httpx.Request("GET", url), json=data)

    monkeypatch.setattr(httpx, "get", get)
    with TestClient(main.app) as client:
        path = "/api/v1/market/limits/live"
        params = {"run_id": key, "kind": "up"}
        assert client.post(path, json=params).status_code == 403
        client.headers.update({"X-Xingpan": "local"})
        assert client.post(path, json={**params, "run_id": old}).status_code == 409
        assert client.post(path, json={**params, "kind": "other"}).status_code == 422

        def read(kind="up"):
            result = client.post(path, json={"run_id": key, "kind": kind})
            assert result.status_code == 202
            return client.get("/api/v1/market/live/" + result.json()["id"]).json()

        with main.app.state.jobs.collection:
            assert read()["status"] == "busy"
        at += timedelta(seconds=4)
        first = read()
        assert first["status"] == "open" and first["source"] == "东方财富"
        assert first["trade_date"] == "2025-06-23" and first["run_id"] == key
        assert first["coverage"] == {"expected": 3, "valid": 1}
        assert first["items"][0]["code"] == "600000.SH"
        assert read() == first and read("down")["status"] == "busy"
        assert len(calls) == 1
        at += timedelta(seconds=11)
        assert read()["items"][0]["code"] == "600004.SH"
        at += timedelta(seconds=11)
        assert read()["status"] == "error"
        at += timedelta(seconds=12)
        assert read()["status"] == "busy" and len(calls) == 3
        at += timedelta(seconds=31)
        assert read()["status"] == "limited"
        at += timedelta(minutes=1)
        assert read("broken")["status"] == "limited" and len(calls) == 4
        assert read("rush")["status"] == "limited" and len(calls) == 5
        at = AT.replace(hour=12)
        assert read()["status"] == "lunch" and len(calls) == 5
        assert db.meta()["run_id"] == key and not db.query("select * from jobs")
