"""Tail-session rules and as-of inputs. No clock, I/O to providers or order placement."""

import json
from collections import Counter
from datetime import datetime, time, timedelta
from functools import lru_cache
from math import isclose, isfinite

from .trading import blocked

VERSION = "tail-live-v1"
INDEX = "000300.SH"
START, END = time(14, 30), time(15)
WINDOWS = (5, 10, 20)
BATCH = 20


class MissingBenchmark(ValueError):
    """No usable index at the observation time."""


def in_window(at):
    return at.weekday() < 5 and START <= at.time() < END


def above(x, y):
    return x > y and not isclose(x, y, rel_tol=1e-12)


def trend(history, pre, price):
    """Chain the 20 closes to the quote's preclose, including any ex-date step."""
    previous = [v * pre for v in history["relative"]]
    old = [sum(previous[-n:]) / n for n in WINDOWS]
    current = [(sum(previous[1 - n :]) + price) / n for n in WINDOWS]
    if not (above(current[0], current[1]) and above(current[1], current[2])):
        return None
    if not all(above(a, b) for a, b in zip(current, old)) or not above(price, current[0]):
        return None
    return {"ma": current, "previous_ma": old}


@lru_cache(maxsize=1)
def universe(db, run_id):
    hashes = json.loads(db.query("select manifest from runs where id=?", [run_id])[0]["manifest"])
    rows = db.query(
        """select code, list(close order by date) closes, list(preclose order by date) pres,
                  list(volume order by date) volumes
           from bars where hash in (select unnest(?)) and trading=1 and volume>0
             and close>0 and preclose>0 and code in (
               select code from signals where run_id=? and st=0 and trading=1)
           group by code having count(distinct date)=20 and count(*)=20 order by code""",
        [hashes[-20:], run_id],
    )
    pool = {}
    for row in rows:
        volumes = row["volumes"][-2:]
        if volumes[1] <= volumes[0]:
            continue
        relative = [1.0] * 20
        for i in range(19, 0, -1):
            relative[i - 1] = relative[i] * row["pres"][i] / row["closes"][i]
        history = {"relative": relative, "volumes": volumes}
        # The spreads (short-long, price-MA and each MA change) all increase
        # with the current price. Failing at +5% rules out the whole interval.
        if trend(history, 1, 1.05):
            pool[row["code"]] = history
    return len(rows), pool


def valid_quote(q, at):
    if not q or q["delayed"] or q["date"] != at.date().isoformat():
        return False
    stamp = datetime.fromisoformat(q["time"])
    return in_window(stamp) and stamp.date() == at.date() and -10 <= (at - stamp).total_seconds() <= 90


def screen(history, q, at):
    if not valid_quote(q, at) or not q["name"]:
        return "报价缺失、延迟或早于 14:30", None
    if "ST" in q["name"].upper() or "退" in q["name"]:
        return "风险警示或退市整理", None
    price, pre = q["close"], q["preclose"]
    # Quotes are in yuan. Compare integer cents to include both exact endpoints.
    fen, base = round(price * 100), round(pre * 100)
    if not (103 * base <= 100 * fen <= 105 * base):
        return "涨幅", None
    ratio, cap, turn = q["volume_ratio"], q["market_cap"], q["turn"]
    if not all(v is not None and isfinite(v) and v > 0 for v in (ratio, cap, turn)):
        return "量比、市值或换手缺失", None
    if ratio <= 1:
        return "量比", None
    if not 50e8 <= cap <= 200e8:
        return "总市值", None
    if not 0.05 <= turn <= 0.10:
        return "换手率", None
    volumes = [*history["volumes"], q["volume"]]
    if not volumes[0] < volumes[1] < volumes[2]:
        return "台阶放量", None
    averages = trend(history, pre, price)
    if not averages:
        return "均线或站稳", None
    return None, {
        **averages,
        "volumes": volumes,
        **{k: q[k] for k in ("name", "time", "close", "pct", "turn", "market_cap", "volume_ratio")},
    }


def strength(quote, bars, benchmark, index_bars, at, index_time=None):
    """Only use matching, elapsed minute labels. A provisional next minute is excluded."""
    if not valid_quote(benchmark, at):
        return None
    prices, levels = [
        {datetime.fromisoformat(b["date"]): b["close"] for b in series} for series in (bars, index_bars)
    ]
    cutoff = min(index_time or at, at)
    common = [t for t in prices.keys() & levels.keys() if t <= cutoff and t.date() == at.date()]
    if not common or max(common).time() < START or (at - max(common)).total_seconds() > 90:
        return None
    times = [max(common) - timedelta(minutes=i) for i in range(4, -1, -1)]
    if any(t not in prices or t not in levels for t in times):
        return None
    pairs = [(prices[t] / quote["preclose"] - 1, levels[t] / benchmark["preclose"] - 1) for t in times]
    wins = sum(above(a, b) for a, b in pairs)
    stock, index = pairs[-1]
    return {
        "minute": times[-1].strftime("%H:%M"),
        "last_closes": [prices[t] for t in times[-2:]],
        "wins": wins,
        "stock_pct": stock,
        "index_pct": index,
        "passed": wins >= 3 and above(stock, index),
    }


def holds(history, pre, closes):
    # P > (sum(previous N-1) + P) / N iff P > mean(previous N-1).
    floor = max(sum(history["relative"][1 - n :]) * pre / (n - 1) for n in WINDOWS)
    return above(min(closes), floor)


MISSING = {"报价缺失、延迟或早于 14:30", "量比、市值或换手缺失", "分时数据不足"}


class Scan:
    """One user-initiated sweep. Each advance consumes exactly one provider response."""

    def __init__(self, db, run_id, at):
        self.run_id = run_id
        self.start = at
        self.sample, self.pool = universe(db, run_id)
        self.remaining = list(self.pool)
        self.pending = []
        self.excluded = Counter()
        self.items = []
        self.index = None
        self.cursor = None

    def request(self, at):
        if self.remaining:
            return self.remaining[:BATCH], False
        if self.pending:
            if not self.index or (at - self.index[0]).total_seconds() > 30:
                return [INDEX], True
            return self.pending[:1], True
        return [], False

    def accept(self, codes, minutes, data, at):
        quotes = data["quotes"]
        if codes == [INDEX]:
            if not valid_quote(quotes.get(INDEX), at) or not data["minutes"]:
                raise MissingBenchmark
            self.index = at, quotes[INDEX], data["minutes"]
            return
        for code in codes:
            q = quotes.get(code)
            reason, row = screen(self.pool[code], q, at)
            if minutes:
                self.pending.pop(0)
                if row:
                    index_time, benchmark, bars = self.index
                    check = strength(q, data["minutes"], benchmark, bars, at, index_time)
                    if not check:
                        reason = "分时数据不足"
                    elif not holds(self.pool[code], q["preclose"], check["last_closes"]):
                        reason = "分钟收盘未站稳均线"
                    elif not check["passed"]:
                        reason = "分时未跑赢"
                    else:
                        self.items.append({"code": code, **row, **check})
            elif row:
                self.pending.append(code)
            if reason:
                self.excluded[reason] += 1
        if not minutes:
            del self.remaining[: len(codes)]

    def report(self):
        total = len(self.pool)
        missing = sum(self.excluded[k] for k in MISSING)
        checked = total - len(self.remaining) - len(self.pending)
        return {
            "started_at": self.start.isoformat(timespec="seconds"),
            "sample": self.sample,
            "processed": total - len(self.remaining),
            "pending": len(self.pending),
            "coverage": {"expected": total, "valid": checked - missing},
            "excluded": dict(self.excluded),
            "missing_count": missing,
            "items": sorted(self.items, key=lambda r: (r["index_pct"] - r["stock_pct"], r["code"])),
        }


def next_open(db, entry, code):
    """Use only the actual successor partition. Never roll a blocked exit forward."""
    dates = db.query(
        """select id, runs.day, manifest from runs join published using(id)
           where runs.day>? order by runs.day limit 1""",
        [entry],
    )
    if not dates:
        return {"exit_date": None, "opening": None, "reason": "等待下一交易日收盘发布"}
    run = dates[0]
    previous, current = json.loads(run["manifest"])[-2:]
    if not db.query("select 1 from partitions where hash=? and day=?", [previous, entry]):
        return {"exit_date": None, "opening": None, "reason": "交易日断档，无法核实次日"}
    bar = db.query("select * from bars where hash=? and code=?", [current, code])
    reason = blocked(bar[0] if bar else None, "sell")
    return {
        "exit_date": run["day"],
        "exit_run_id": run["id"],
        "opening": None if reason else bar[0]["open"],
        "reason": reason,
    }
