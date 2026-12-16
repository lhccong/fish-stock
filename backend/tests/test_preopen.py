from datetime import datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from app import live, main, preopen
from app.providers import bao
from app.providers import preopen as provider
from app.storage import Store
from tests.sample import fixture

NOW = datetime(2025, 6, 23, 9, 25, 32, tzinfo=bao.TZ)
DAY = "2025-06-23"
BASE = "2025-06-20"
CODE = "600000.SH"


def test_sector_window_intersection_and_bounds():
    days = [
        {str(i): {"name": str(i), "rate": i / 1000, "flow": i} for i in range(1, 17)} for _ in range(5)
    ]
    del days[0]["16"]
    boards, n = provider.rank(days)
    assert n == 15 and len(boards) == 10
    assert sum(b["both"] for b in boards) == 8
    assert boards[0]["change"] == pytest.approx(1.015**3 - 1)
    assert boards[0]["flow"] == 75
    days[4]["8"]["flow"] = -99
    boards, _ = provider.rank(days)
    assert not next(b for b in boards if b["id"] == "8")["both"]
    with pytest.raises(ValueError):
        provider.rank(days[1:])


def test_dated_members_and_ranks():
    row = {
        "plate_type": 15,
        "plate_code": "886011",
        "date1": BASE,
        "plate_name": "概念",
        "rate": 1,
        "money_leader": 100,
    }
    assert provider.board_day([row], BASE)["886011"]["rate"] == 0.01
    for bad in ([row, row], [{**row, "date1": DAY}], [{**row, "money_leader": None}]):
        with pytest.raises(ValueError):
            provider.board_day(bad, BASE)
    board = {"id": row["plate_code"]}
    m = {**row, "stock_code": "000008", "time_in": BASE, "time_out": DAY}
    assert provider.members([m], board, BASE) == ["000008"]
    for bad in ([m, m], [{**m, "time_in": DAY}], [{**m, "time_out": BASE}]):
        with pytest.raises(ValueError):
            provider.members(bad, board, BASE)


def test_indicative_orders_are_not_final_quotes():
    def payload(shares):
        row = {
            "ts_code": CODE,
            "name": "样本",
            "open": 0,
            "vol": 0,
            "pre_close": 10,
            "auction_px": 0,
            "auction_val": 0,
            "auction_vol": 0,
            "bid_grp": f"10,500,0,0,{shares},0," + "0,0,0," * 3,
            "offer_grp": "10,500,0," + "0,0,0," * 4,
        }
        return {"columns": list(row), "rows": [list(row.values())], "count": 1}

    a, b, c = [NOW.replace(minute=m) for m in [20, 22, 24]]
    first = provider.parse_orders(payload(100), a, BASE, {})
    assert first["orders"][CODE]["stable"] is None and "quotes" not in first
    for mid, expected in [(150, True), (50, False)]:
        data = provider.parse_orders(payload(mid), b, BASE, first)
        result = provider.parse_orders(payload(200), c, BASE, data)
        assert result["orders"][CODE]["stable"] is expected
        assert result["orders"][CODE]["buy"] == 2000
    with pytest.raises(ValueError):
        provider.parse_orders(payload(100), NOW, BASE, first)
    with pytest.raises(ValueError):
        provider.parse_orders(payload(100), a, BASE, first)
    with pytest.raises(ValueError):
        provider.parse_orders({**payload(100), "count": 2}, c, BASE, first)


def quote(code=CODE):
    f = ["0"] * 51
    size = "10000" if code.startswith("688") else "100"
    f[:7] = ["1", "样本", code[:6], "10.20", "10", "10.20", size]
    f[30] = "20250623092500"
    f[33:36] = ["10.20", "10.20", f"10.20/{size}/102000"]
    f[37] = "10"
    f[10], f[20] = "80", "20"
    return f


def test_confirmed_quote_units_and_dates():
    for code in (CODE, "688123.SH"):
        q = provider.confirmed(code, quote(code), NOW)
        assert q["amount"] == 102000 and q["volume"] == 10000
        assert q["ratio"] is None and q["imbalance"] == 0.60
    for k, v in (
        (30, "20250623092459"),
        (30, "20250620092500"),
        (30, "20250623093000"),
        (2, "600123"),
        (3, "10.18"),
        (1, "ST样本"),
        (35, "10.20/100/102"),
        (6, "0"),
        (35, "10.20/100/nan"),
    ):
        f = quote()
        f[k] = v
        with pytest.raises(ValueError):
            provider.confirmed(CODE, f, NOW)
    text = 'v_sh600000="' + "~".join(quote()) + '";'
    assert CODE in provider.batch(text, [CODE], NOW)
    with pytest.raises(ValueError):
        provider.batch(text + text, [CODE], NOW)
    with pytest.raises(ValueError):
        provider.batch(text, [CODE], NOW.replace(minute=30))


def test_ladder_and_volume_ratio_require_evidence():
    codes = ["600000", "600001", "600002"]
    stocks = {c: {"code": c + ".SH", "height": n} for c, n in zip(codes, [2, 1, 1])}
    board = {"both": True, "members": codes, "id": "test"}
    data = {"orders": {CODE: {"buy": 2000}}, "quotes": {CODE: {"volume": 12500}}}
    prior = [{CODE: {"volume": 5000}}] * 5
    group = preopen.groups([board], stocks, data, prior)[0]
    assert group["ladder"] and group["observed"] == 1
    assert group["items"][0]["quote"]["ratio"] == 2.5
    stocks["600002"]["height"] = 0
    partial = preopen.groups([board], stocks, data, prior[:4])[0]
    assert not partial["ladder"] and "ratio" not in partial["items"][0]["quote"]


def test_preopen_jobs_and_read_only_replay(tmp_path, monkeypatch):
    db = Store(tmp_path)
    days = fixture(tmp_path, with_limits=True)
    monkeypatch.setattr(bao, "RAW", tmp_path / "raw")
    monkeypatch.setattr("app.quality.RAW", tmp_path / "raw")
    key = db.build(days, 70)[-1]
    monkeypatch.setattr(main, "Store", lambda: db)
    at = NOW.replace(minute=10)
    monkeypatch.setattr(bao, "now", lambda: at)
    monkeypatch.setattr(live, "calendar", lambda d: (True, BASE))
    monkeypatch.setattr(httpx, "get", lambda *_a, **_k: pytest.fail("unexpected external request"))
    base = "/api/v1/market/preopen"
    calls = []

    def sectors(dates):
        calls.append(dates)
        return {
            "days": dates,
            "valid": 1,
            "total": 1,
            "boards": [{"id": "test", "both": True, "members": ["600000"]}],
        }

    monkeypatch.setattr(provider, "sectors", sectors)
    with TestClient(main.app) as client:

        def read():
            return client.get(base, params={"run_id": key}).json()

        def submit(kind):
            req = client.post(base, json={"kind": kind, "run_id": key}, headers={"X-Xingpan": "local"})
            assert req.status_code == 202
            return client.get("/api/v1/market/live/" + req.json()["id"]).json()

        assert read()["status"] == "unknown"
        assert client.post(base).status_code == 403
        monkeypatch.setattr(main, "local_calendar", lambda d: (True, BASE))
        assert read()["status"] == "missing"
        assert submit("sectors")["status"] == "success"
        assert submit("sectors")["status"] == "success" and calls == [days[-5:]]
        assert read()["groups"][0]["priced"] == 0
        at = NOW.replace(minute=21)

        def limited(*args):
            raise PermissionError()

        monkeypatch.setattr(provider, "orders", limited)
        assert submit("auction")["status"] == "limited"
        at = NOW
        monkeypatch.setattr(
            provider, "auction", lambda codes, day: {CODE: provider.confirmed(CODE, quote(), at)}
        )
        assert submit("auction")["status"] == "success"
        at = NOW.replace(hour=12)
        assert submit("auction")["status"] == "error"
        assert read()["coverage"] == {"valid": 1, "expected": 1}
        assert read()["groups"][0]["items"][0]["quote"]["price"] == 10.2
        assert db.meta()["run_id"] == key
        at += timedelta(days=1)
        monkeypatch.setattr(main, "local_calendar", lambda d: (True, DAY))
        assert read()["status"] == "stale" and not read()["groups"]
        monkeypatch.setattr(main, "local_calendar", lambda d: (False, None))
        assert read()["status"] == "holiday"
