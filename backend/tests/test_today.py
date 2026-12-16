from contextlib import nullcontext
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import live, main, quality
from app.providers import bao
from app.storage import Store
from tests.sample import fixture

NOW = datetime(2026, 12, 15, 14, 59, tzinfo=bao.TZ)


def calendar_rows(trading="1"):
    rows = [[(NOW.date() - timedelta(days=i)).isoformat(), "1"] for i in range(20, -1, -1)]
    rows[-1][1] = trading
    return {"columns": ["calendar_date", "is_trading_day"], "rows": rows}


def test_today_calendar_is_local_until_requested(tmp_path, monkeypatch):
    at = NOW
    monkeypatch.setattr(bao, "now", lambda: at)
    monkeypatch.setattr(bao, "RAW", tmp_path)
    monkeypatch.setattr(bao, "session", nullcontext)
    calls = []

    def query(key, api, start, end):
        assert api == bao.bs.query_trade_dates
        calls.append((start, end))
        return calendar_rows()

    monkeypatch.setattr(bao, "request", query)
    monkeypatch.setattr(main, "Store", lambda: Store(tmp_path))
    with TestClient(main.app) as client:
        path = "/api/v1/calendar"
        assert client.get(path).json()["today_status"] == "unknown"
        assert client.post(path + "/today").status_code == 403
        assert not calls
        job = client.post(path + "/today", headers={"X-Xingpan": "local"})
        assert job.status_code == 202
        task = client.get("/api/v1/market/live/" + job.json()["id"]).json()
        assert task["status"] == "trading" and task["run_id"] is None
        assert "quotes" not in task
        cal = client.get(path).json()
        assert cal["today"] == "2026-12-15" and cal["today_status"] == "before_close"
        at += timedelta(minutes=1)
        cal = client.get(path).json()
        assert cal["today_status"] == "pending" and not cal["dates"]
        assert calls == [("2026-11-25", "2026-12-15")]
        assert live.today_status(at, [cal["today"]]) == "published"


def test_holiday_and_malformed_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(bao, "RAW", tmp_path)
    assert live.today_status(NOW + timedelta(days=4), []) == "holiday"
    path = tmp_path / "dates-2026-12-15-90.json.gz"
    bao.save(path, calendar_rows("0"))
    assert live.today_status(NOW, []) == "holiday"
    bao.save(path, calendar_rows("1"))
    assert live.today_status(NOW, []) == "before_close"
    bad = calendar_rows()
    bad["rows"].pop()
    bao.save(path, bad)
    assert live.today_status(NOW, []) == "unknown"


@pytest.mark.parametrize("single", [False, True])
def test_sync_repairs_delayed_adjustments_only_online(tmp_path, monkeypatch, single):
    dates = fixture(tmp_path, 8)
    day = dates[-1]
    folder = tmp_path / "raw"
    monkeypatch.setattr(bao, "RAW", folder)
    monkeypatch.setattr(quality, "RAW", folder)
    monkeypatch.setattr(bao, "session", nullcontext)
    bars = quality.raw("bars-" + day)
    bars["rows"][0][bars["columns"].index("preclose")] -= 0.05
    bao.save(folder / f"bars-{day}.json.gz", bars)
    db = Store(tmp_path)
    calls = []
    row = ["sh.600000", day, "1.05"]

    def request(key, api, *args, **kwargs):
        calls.append(api)
        if api == bao.bs.query_adjust_factor:
            assert args == ("sh.600000",)
            assert kwargs["start_date"] == kwargs["end_date"] == day
        else:
            assert kwargs["date"] == day
        payload = quality.raw(key)
        payload["api"] = api.__name__
        if not single or api == bao.bs.query_adjust_factor:
            payload["rows"] = [row]
        return payload

    monkeypatch.setattr(bao, "request", request)
    with pytest.raises(quality.MissingAdjustments):
        db.build(dates, 70, 1)
    assert not calls
    keys = db.build(dates, 70, 1, repair_adjustments=bao.repair_adjustments)
    assert db.meta()["date"] == day and db.meta()["adjustments"] == 1
    assert db.build(dates, 70, 1) == keys
    assert calls == [bao.bs.query_daily_adjust_factor] + ([bao.bs.query_adjust_factor] if single else [])
    db.conn.close()


@pytest.mark.parametrize("patch", [[], [["sh.600000", "2026-12-14"]], [["sz.000001", "2026-12-15"]]])
def test_unverified_adjustments_never_replace_cache(tmp_path, monkeypatch, patch):
    monkeypatch.setattr(bao, "RAW", tmp_path)
    monkeypatch.setattr(bao, "session", nullcontext)
    path = tmp_path / "adjust-2026-12-15.json.gz"
    original = {"columns": ["code", "dividOperateDate"], "rows": [["sz.000002", "2026-12-15"]]}
    bao.save(path, original)
    previous = quality.frame({"columns": ["code", "close"], "rows": [["600000.SH", 10]]})
    daily = previous.assign(date="2026-12-15", preclose=9.98)
    responses = iter([original, {**original, "rows": patch}])
    monkeypatch.setattr(bao, "request", lambda *a, **kw: next(responses))
    with pytest.raises(ValueError, match="除权"):
        bao.repair_adjustments(previous, daily, lambda msg: None)
    assert bao.read(path) == original
