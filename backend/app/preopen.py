"""Today's opening auction. Read the preceding publication, never today's daily bars."""

import json
from datetime import time
from functools import lru_cache

import pandas as pd

from .mentor import load_tape
from .providers import bao
from .providers import preopen as source

VERSION = "preopen-v1"
SCOPE = "沪深 A 股 · 双榜交集成分"


class MorningError(ValueError):
    pass


def phase(at):
    if at.time() < time(9, 20):
        return "before"
    if at.time() < time(9, 25):
        return "indicative"
    if at.time() < time(9, 30):
        return "final"
    return "review"


@lru_cache(maxsize=1)
def universe(db, key):
    t, _, names = load_tape(db, key)
    turn = {
        r["code"]: r["turn"] for r in db.query("select code,turn from signals where run_id=?", [key])
    }
    mask = t.good.iloc[-1] & t.columns.isin(names.index)
    valid = t.good.iloc[-21:].all() & t.c.iloc[-21:].notna().all()
    frame = pd.DataFrame(index=t.columns[mask])
    frame["code"] = frame.index
    frame["name"] = names
    frame["close"] = t.raw.iloc[-1]
    frame["volume"] = t.volume.iloc[-1]
    frame["turn"] = pd.Series(turn)
    frame["height"] = t.streak.iloc[-1]
    frame["history"] = valid
    frame["hits"] = t.up.iloc[-20:].sum()
    for window in (5, 10, 20):
        frame[f"ma{window}"] = t.c.iloc[-window:].mean().where(valid)
    frame["prior20"] = t.c.iloc[-21:-1].mean().where(valid)
    frame["decline"] = (t.pct.iloc[-3:] <= -0.03).all()
    frame["high_close"] = t.c.iloc[-1] >= (t.h.iloc[-1] * 0.8 + t.l.iloc[-1] * 0.2 - 1e-10)
    rows = json.loads(frame.to_json(orient="records", force_ascii=False, double_precision=14))
    return t.dates[-5:].tolist(), {r["code"][:6]: r for r in rows}


def groups(boards, stocks, auction, prior=()):
    output = []
    for board in boards:
        if not board["both"]:
            continue
        members = [stocks[c] for c in board["members"] if c in stocks]
        height = max((r["height"] for r in members), default=0)
        first = sum(r["height"] == 1 for r in members)
        interest = auction.get("orders", {})
        prices = auction.get("quotes", {})
        pending = {r["code"]: interest[r["code"]]["buy"] for r in members if r["code"] in interest}
        items = []
        for stock in members:
            code = stock["code"]
            quote = prices.get(code)
            if quote and not quote.get("ratio") and len(prior) == 5:
                volumes = [p.get(code, {}).get("volume") for p in prior]
                if all(volumes):
                    quote = {**quote, "ratio": quote["volume"] * 5 / sum(volumes), "derived": True}
            order = interest.get(code)
            if order:
                rank = 1 + sum(v > order["buy"] for v in pending.values())
                order = {**order, "rank": rank}
            items.append({**stock, "quote": quote, "order": order})
        output.append(
            {
                "id": board["id"],
                "height": height,
                "first": first,
                "total": len(board["members"]),
                "items": items,
                "priced": sum(bool(r["quote"]) for r in items),
                "observed": len(pending),
                "ladder": height >= 2 and first >= 2,
            }
        )
    return output


def cached(key):
    path = bao.RAW / f"preopen-{key}.json.gz"
    if not path.exists():
        return {}
    try:
        return bao.read(path)
    except (OSError, EOFError, ValueError) as exc:
        raise MorningError("盘前缓存无法读取，请重新采集") from exc


def session(db, key, day, previous):
    meta = db.meta(key)
    if (
        not previous
        or previous >= day
        or meta["date"] != previous
        or db.meta(day=previous)["run_id"] != key
    ):
        raise MorningError("请先更新并选择上一交易日的收盘结果")
    return universe(db, key)


def screen(db, key, at, trading, previous):
    day = at.date().isoformat()
    result = {
        "trade_date": day,
        "as_of": at.isoformat(timespec="seconds"),
        "previous_date": previous,
        "run_id": key,
        "market_scope": SCOPE,
        "version": VERSION,
        "coverage": {"valid": 0, "expected": 0},
        "warnings": [],
        "groups": [],
        "ranks": None,
        "phase": phase(at),
        "status": "ready",
        "auction_at": None,
        "last_observed": None,
    }
    if not trading:
        result["status"] = "holiday" if trading is False else "unknown"
        return result
    if db.meta(key)["date"] != previous:
        result["status"] = "stale"
        return result
    days, stocks = session(db, key, day, previous)
    ranks = cached("sectors-" + previous)
    if not ranks or ranks.get("days") != days:
        result["status"] = "missing"
        return result
    result["ranks"] = {
        **ranks,
        "boards": [{k: v for k, v in b.items() if k != "members"} for b in ranks["boards"]],
    }
    auction = cached("auction-" + day)
    if (
        auction.get("day") != day
        or auction.get("previous") != previous
        or auction.get("as_of", "") > result["as_of"]
        or phase(at) == "before"
    ):
        auction = {}
    if phase(at) == "indicative":
        auction = {**auction, "quotes": {}, "auction_at": None}
    result["auction_at"] = auction.get("auction_at")
    result["last_observed"] = auction.get("last_observed")
    prior = []
    if result["auction_at"]:
        for d in days:
            cache = cached("auction-" + d)
            prior.append(cache.get("quotes", {}) if cache.get("day") == d else {})
    result["groups"] = groups(ranks["boards"], stocks, auction, prior)
    scope = {r["code"]: r for g in result["groups"] for r in g["items"]}
    result["coverage"] = {"valid": sum(bool(r["quote"]) for r in scope.values()), "expected": len(scope)}
    if ranks["valid"] != ranks["total"]:
        result["warnings"].append("部分概念缺少五日数据，排名仅覆盖完整样本")
    if result["auction_at"] and result["coverage"]["valid"] != len(scope):
        result["warnings"].append("部分股票未撮合、停牌或量价校验未通过，缺失不计为零")
    if any(r["quote"] and not r["quote"].get("ratio") for r in scope.values()):
        result["warnings"].append("量比缺失且本地竞价历史不足 5 日，可在个股核对中填写 09:25 量比")
    return result


def collect(db, body, at, previous):
    day = at.date().isoformat()
    days, stocks = session(db, body.run_id, day, previous)
    if body.kind == "sectors":
        data = source.sectors(days)
        path = f"sectors-{previous}"
        coverage = {"valid": data["valid"], "expected": data["total"]}
    else:
        if phase(at) not in ("indicative", "final") or phase(bao.now()) != phase(at):
            raise MorningError("仅在 09:20 至 09:30 采集竞价，开盘后只读取已有快照")
        ranks = cached("sectors-" + previous)
        if ranks.get("days") != days:
            raise MorningError("请先获取主线")
        codes = {
            stocks[c]["code"] for b in ranks["boards"] if b["both"] for c in b["members"] if c in stocks
        }
        if not codes:
            raise MorningError("双榜交集没有有效成分")
        path = "auction-" + day
        old = cached(path)
        if old.get("previous") != previous or old.get("day") != day:
            old = {}
        if phase(at) == "indicative":
            data = source.orders(at, previous, old)
            data["orders"] = {k: v for k, v in data["orders"].items() if k in codes}
            count = len(data["orders"])
        else:
            priority = sorted(codes, key=lambda code: (-stocks[code[:6]]["height"], code))
            quotes = source.auction(priority, day)
            stamp = bao.now().isoformat(timespec="seconds")
            data = {
                **old,
                "day": day,
                "previous": previous,
                "as_of": stamp,
                "auction_at": stamp,
                "quotes": {**old.get("quotes", {}), **quotes},
            }
            count = len(codes.intersection(data["quotes"]))
        if not count:
            raise MorningError("没有匹配的竞价快照，保留原采集结果")
        coverage = {"valid": count, "expected": len(codes)}
    end = bao.now()
    if end.date() != at.date():
        raise MorningError("交易日期已变更，请刷新页面")
    bao.save(bao.RAW / f"preopen-{path}.json.gz", data)
    return {
        "status": "success",
        "as_of": end.isoformat(timespec="seconds"),
        "coverage": coverage,
        "retry_after": 10,
    }
