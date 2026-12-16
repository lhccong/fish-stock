import httpx
import pytest
from fastapi.testclient import TestClient

from app import intel, main, quality
from app.intel import group_themes
from app.providers import intel as sources
from app.storage import Store
from app.trading import Costs, advance, blocked, create, queue, summary, ticket_error
from tests.sample import fixture

CODE = "600000.SH"


def candle(opening=10, close=10, **kw):
    return {
        "open": opening,
        "close": close,
        "volume": 10000,
        "trading": 1,
        "st": 0,
        "code": CODE,
        "preclose": 10,
        **kw,
    }


def order(side="buy", qty=100):
    return {"code": CODE, "qty": qty, "side": side, "name": "测试", "reason": "观察"}


def test_costs_and_timing():
    cfg = {**Costs().model_dump(), "weight": 10, "hold": 1, "slots": 1, "stop": 0, "take": 0}
    st = create(cfg, "A", 100)
    queue(st, [{"rank": 1, "name": "样本", "code": CODE, "close": 10}])
    assert not st["positions"] and st["pending"][0]["qty"] == 900
    advance(st, "B", 103, {CODE: candle(10, 10.4)})
    assert st["trades"][0]["fee"] == 9.5
    assert st["positions"][CODE]["age"] == 1 and summary(st)["win_rate"] is None
    queue(st, [])
    assert st["pending"][0]["side"] == "sell"
    advance(st, "C", 101, {CODE: candle(11, 11, preclose=10.4)})
    assert not st["positions"]
    assert st["trades"][1]["fee"] == 14.9
    assert summary(st)["realized"] == 875.6 and st["equity"] == 100875.6
    assert summary(st)["win_rate"] == 1
    assert st["trades"][1]["signal"] == "B"
    assert summary(st)["benchmark"] == pytest.approx(0.01)


def test_adjustments_and_exits():
    st = create(Costs().model_dump(), "A", 100)
    st["pending"] = [order(qty=200)]
    advance(st, "B", 100, {CODE: candle()})
    equity = st["equity"]
    advance(st, "C", 100, {CODE: candle(5, 5, preclose=5)})
    assert st["equity"] == equity and st["warnings"]
    st["pending"] = [order("sell")]
    advance(st, "D", 100, {CODE: candle(5, 5, preclose=5)})
    assert st["positions"][CODE]["qty"] == 100 and st["reserve"] == 500
    assert summary(st)["realized"] == -8.5
    st["pending"] = [order("sell")]
    advance(st, "E", 100, {})
    assert st["trades"][-1]["rejected"] and st["positions"][CODE]["stale"]


def test_not_tradable():
    assert blocked(candle(11), "buy") and blocked(candle(9), "sell")
    assert blocked(candle(st=1), "buy") and blocked(candle(trading=0), "sell")
    assert blocked(candle(seasoned=False), "buy")
    assert not blocked(candle(11, code="688001.SH"), "buy")
    assert blocked(candle(12, code="300001.SZ"), "buy")
    assert ticket_error(CODE, "buy", 50, 0) and ticket_error("688001.SH", "buy", 100, 0)
    assert not ticket_error("688001.SH", "buy", 201, 0)
    assert ticket_error(CODE, "sell", 200, 100)
    st = create(Costs(capital=1000).model_dump(), "A", 100)
    st["pending"] = [order()]
    advance(st, "B", 99, {CODE: candle()})
    assert summary(st)["unfilled"] == 1 and st["cash"] == 1000


def test_themes():
    src = [
        {"code": "600000", "tags": ["光伏", "光伏(组件)", "储能"], "detail": "例"},
        {"code": "600001", "tags": ["储能"], "detail": ""},
    ]
    stocks = {
        CODE: {
            "code": CODE,
            "name": "测试",
            "amount": 1000,
            "height": 1,
            "pct": 0.1,
            "firstTime": None,
            "opened": None,
        },
        "600001.SH": {"height": 0},
    }
    groups, matched = group_themes(src, stocks)
    assert len(groups) == 2 and len(matched) == 1
    assert all(g["count"] == 1 for g in groups)


def test_daily_themes_only_use_each_days_own_snapshot(monkeypatch):
    days = [f"2026-11-{d:02d}" for d in (3, 4, 5, 6, 9, 10)]
    points = [{"day": d, "upper_codes": [CODE]} for d in days]
    seen = []

    def saved(kind, day):
        seen.append(day)
        if day == days[2]:
            return [], None
        tag = "光伏" if day == days[-1] else "储能"
        return [
            {"code": "600000", "tags": [tag, tag + "(组件)"]},
            {"code": "600001", "tags": ["其他"]},
        ], {"time": day}

    monkeypatch.setattr(intel, "snapshot", saved)
    data = intel.theme_history(points)
    assert seen == days[-5:]
    assert data[1]["counts"] is None
    assert data[0]["counts"] == {"储能": 1}
    assert data[-1]["counts"] == {"光伏": 1}
    assert data[-1]["matched"] == data[-1]["up"] == 1


def test_disclosure_pages(monkeypatch):
    monkeypatch.setattr(sources.time, "sleep", lambda _: None)
    day = "2026-11-03"
    pages = [
        {"pages": 2, "count": 2, "data": [{"TRADE_DATE": day, "TRADE_ID": "101"}]},
        {"pages": 2, "count": 2, "data": [{"TRADE_DATE": day, "TRADE_ID": "102"}]},
    ]

    def handler(request):
        params = request.url.params
        assert params["filter"] == f"(TRADE_DATE='{day}')"
        assert "CHANGE_RATE_1D" not in params["columns"]
        return httpx.Response(200, json={"result": pages[int(params["pageNumber"]) - 1]})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        assert [r["TRADE_ID"] for r in sources.report(client, day, "list")] == ["101", "102"]
        pages[1]["count"] = 3
        with pytest.raises(ValueError, match="更新中"):
            sources.report(client, day, "list")
        pages[1]["count"] = 2
        pages[1]["data"][0]["TRADE_DATE"] = "2026-11-04"
        with pytest.raises(ValueError, match="日期异常"):
            sources.report(client, day, "list")


def test_themes_anonymous_and_date_checked():
    day = "2026-11-03"
    row = {"date": day, "stock_code": "1", "reason": "储能＋光伏+储能；测试文本"}

    def handler(request):
        assert request.headers["sdk-key"] == "anonymous"
        assert request.url.params["date1"] == day
        return httpx.Response(200, json={"code": 20000, "data": [row]})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        assert sources.themes(client, day) == [
            {"code": "000001", "tags": ["储能", "光伏"], "detail": "测试文本"}
        ]
        row["date"] = "2026-11-04"
        with pytest.raises(ValueError, match="日期不一致"):
            sources.themes(client, day)


def test_api_lab(tmp_path, monkeypatch):
    days = fixture(tmp_path)
    monkeypatch.setattr(quality, "RAW", tmp_path / "raw")
    db = Store(tmp_path)
    ids = db.build(days, 70, 5)
    monkeypatch.setattr(main, "Store", lambda: db)
    with TestClient(main.app) as c:
        c.headers.update({"x-xingpan": "local"})
        prefix = "/api/v1/lab/"
        plan = {
            "run_id": ids[-1],
            "start": days[-5],
            "strategies": ["consensus", "breakout", "520", "arc"],
            "hold": 1,
        }
        result = c.post(prefix + "backtest", json=plan)
        assert result.status_code == 200, result.text
        assert len(result.json()["results"]) == 4
        arc = result.json()["results"][-1]
        assert arc["skipped"] == 5
        assert all(p["skipped"] and p["signals"] is None for p in arc["curve"])
        for r in result.json()["results"]:
            assert len(r["curve"]) == 5
            assert all(t["day"] > t["signal"] for t in r["trades"])
        assert c.post(prefix + "backtest", json={**plan, "weight": 40}).status_code == 422
        assert c.get("/api/v1/intel?run_id=" + ids[0]).json()["dragon"] is None
        st = c.post(prefix + "books", json={"run_id": ids[0], "name": "研究"}).json()
        url = prefix + "books/" + st["id"]

        def change(s, op, **kw):
            return c.post(url, json={"op": op, "run_id": s["run_id"], "revision": s["revision"], **kw})

        buy = {"code": CODE, "side": "buy", "qty": 200}
        order1 = change(st, "order", trade=buy).json()
        assert change(st, "order", trade=buy).status_code == 422
        cancelled = change(order1, "cancel", code=CODE).json()
        assert not cancelled["pending"]
        order2 = change(cancelled, "order", trade=buy).json()
        bought = change(order2, "advance").json()
        assert bought["day"] == days[-4] and bought["positions"][CODE]["qty"] == 200
        assert change(bought, "order", trade={**buy, "side": "sell", "qty": 300}).status_code == 422
        ordered = change(bought, "order", trade={**buy, "side": "sell"}).json()
        sold = change(ordered, "advance").json()
        assert not sold["positions"] and sold["stats"]["closed"] == 1
        assert c.get(url).json()["cash"] == sold["cash"]
        db.query("delete from published where id=?", [ids[-2]])
        assert change(sold, "advance").status_code == 422
        assert c.post(prefix + "backtest", json=plan).status_code == 422
