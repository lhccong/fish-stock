"""Anonymous ZZShare data for the local morning screen, separate from daily research."""

import math
import re
import time
from datetime import date, datetime
from datetime import time as clock
from email.utils import parsedate_to_datetime

import httpx

from . import bao, tencent

ROOT = "https://api.zizizaizai.com/v3/market/"
LIMIT = 2000
SOURCE = "自在量化 · 开盘啦概念"


def number(v):
    if isinstance(v, bool) or not isinstance(v, (float, int)) or not math.isfinite(v):
        raise ValueError("上游数字字段异常")
    return v


def request(path, **params):
    r = httpx.get(ROOT + path, params=params, headers={"sdk-key": "anonymous"}, timeout=10)
    if r.status_code in (403, 429):
        raise PermissionError("自在量化访问受限")
    r.raise_for_status()
    reply = r.json()
    if reply.get("code") not in (200, 20000):
        if "频" in str(reply.get("message")) or reply.get("code") in (403, 429):
            raise PermissionError("自在量化访问受限")
        raise ValueError("自在量化暂未发布数据")
    stamp = parsedate_to_datetime(r.headers["date"]).astimezone(bao.TZ)
    if abs((bao.now() - stamp).total_seconds()) > 90:
        raise ValueError("上游响应日期或时间不符")
    return reply["data"], stamp


def board_day(rows, day):
    if not rows or len(rows) >= LIMIT:
        raise ValueError("概念榜为空或可能被截断")
    result = {}
    for r in rows:
        code = r["plate_code"]
        if (
            r["date1"] != day
            or r["plate_type"] != 15
            or not r["plate_name"]
            or not re.fullmatch(r"[0-9]{6}", code)
            or code in result
        ):
            raise ValueError("概念榜日期、分类或代码异常")
        rate = number(r["rate"])
        if not -100 < rate < 100:
            raise ValueError("概念涨跌幅单位异常")
        result[code] = {"name": r["plate_name"], "rate": rate / 100, "flow": number(r["money_leader"])}
    return result


def rank(history):
    """Rank within the five-date intersection. Use daily returns, not the provider's sum."""
    common = set.intersection(*(set(d) for d in history))
    if len(history) != 5 or not common:
        raise ValueError("缺少连续五日概念行情")
    boards = []
    for code in sorted(common):
        change = math.prod(1 + d[code]["rate"] for d in history[-3:]) - 1
        flow = sum(d[code]["flow"] for d in history)
        boards.append({"id": code, "name": history[-1][code]["name"], "change": change, "flow": flow})
    for field in ("change", "flow"):
        for i, board in enumerate(sorted(boards, key=lambda b: -b[field]), 1):
            board[field + "_rank"] = i
    leaders = [b for b in boards if b["change_rank"] <= 10 or b["flow_rank"] <= 8]
    for b in leaders:
        b["both"] = b["change_rank"] <= 10 and b["flow_rank"] <= 8 and b["flow"] > 0
    leaders.sort(key=lambda b: (not b["both"], b["change_rank"]))
    return leaders, len(boards)


def members(rows, board, day):
    result = set()
    for r in rows:
        code = r["stock_code"]
        begin = date.fromisoformat(r["time_in"]).isoformat()
        end = date.fromisoformat(r["time_out"]).isoformat() if r["time_out"] else None
        if (
            r["plate_code"] != board["id"]
            or r["plate_type"] != 15
            or not re.fullmatch(r"[0-9]{6}", code)
            or code in result
            or begin > day
            or (end and end <= day)
        ):
            raise ValueError("概念成员日期或代码异常")
        result.add(code)
    if not result:
        raise ValueError("概念成员尚不可用")
    return sorted(result)


def sectors(days):
    history = []
    for day in days:
        rows, _ = request("plates/15/rank", date1=day, limit=LIMIT)
        history.append(board_day(rows, day))
        time.sleep(2.2)
    boards, valid = rank(history)
    for b in boards:
        if b["both"]:
            rows, _ = request(f"plates/15/{b['id']}/stocks", date=days[-1])
            b["members"] = members(rows, b, days[-1])
            time.sleep(2.2)
    return {
        "days": days,
        "valid": valid,
        "total": len(history[-1]),
        "boards": boards,
        "source": SOURCE,
        "as_of": bao.now().isoformat(timespec="seconds"),
    }


def depth(value):
    fields = value.rstrip(",").split(",")
    if len(fields) != 15:
        raise ValueError("五档盘口字段变化")
    levels = []
    for i in range(0, 15, 3):
        price, shares = float(fields[i]), int(fields[i + 1])
        if not math.isfinite(price) or price < 0 or shares < 0:
            raise ValueError("盘口量价异常")
        levels.append((price, shares))
    return levels


def observation(row, previous, stamp):
    bid, ask = depth(row["bid_grp"]), depth(row["offer_grp"])
    if (
        row["open"] != 0
        or row["vol"] != 0
        or bid[0] != ask[0]
        or min(bid[0]) <= 0
        or bid[1][0]
        or ask[1][0]
        or (bid[1][1] and ask[1][1])
    ):
        return None
    shares = bid[1][1]
    size = previous["samples"] + 1 if previous else 1
    first = previous["first"] if previous else stamp
    rising = not previous or (previous["rising"] and shares >= previous["shares"])
    start = previous["start"] if previous else shares
    stable = None
    if size >= 3 and first < "09:21:00" and stamp >= "09:24:00":
        stable = rising and shares > start
    return {
        "first": first,
        "start": start,
        "shares": shares,
        "buy": round(bid[0][0] * shares, 2),
        "samples": size,
        "rising": rising,
        "stable": stable,
    }


def parse_orders(payload, stamp, previous, old):
    day = stamp.date().isoformat()
    if not (old.get("day") == day and old.get("previous") == previous):
        old = {}
    at = stamp.isoformat(timespec="seconds")
    if old.get("as_of", "") >= at or not clock(9, 20) <= stamp.time() < clock(9, 25):
        raise ValueError("竞价时间不符")
    columns = payload["columns"]
    rows = payload["rows"]
    required = {
        "ts_code",
        "name",
        "pre_close",
        "open",
        "vol",
        "auction_px",
        "auction_val",
        "auction_vol",
        "bid_grp",
        "offer_grp",
    }
    if (
        not rows
        or len(rows) != payload["count"]
        or len(set(columns)) != len(columns)
        or required - set(columns)
    ):
        raise ValueError("竞价字段或数量不符")
    result = {**old, "day": day, "previous": previous, "as_of": at, "count": len(rows)}
    seen, records = set(), {}

    for fields in rows:
        row = dict(zip(columns, fields, strict=True))
        code = row["ts_code"]
        if code in seen:
            raise ValueError("竞价代码重复")
        seen.add(code)
        if (
            not re.fullmatch(r"(?:(?:60|68)[0-9]{4}\.SH|(?:00|30)[0-9]{4}\.SZ)", code)
            or not row["name"]
            or "ST" in row["name"].upper()
            or "退" in row["name"]
        ):
            continue
        try:
            item = observation(row, old.get("orders", {}).get(code), at[11:19])
        except (ValueError, TypeError, AttributeError, OverflowError):
            continue
        if item:
            records[code] = item
    if not records:
        raise ValueError("暂无有效竞价快照")
    result.update(orders=records, last_observed=at)
    return result


def orders(at, previous, old):
    payload, stamp = request("kline/realtime", format="compact")
    if stamp.date() != at.date() or abs((bao.now() - stamp).total_seconds()) > 15:
        raise ValueError("竞价时刻异常")
    return parse_orders(payload, stamp, previous, old)


def confirmed(code, fields, at):
    q = tencent.quote(code, fields, at)
    stamp = datetime.fromisoformat(q["time"])
    if (
        not clock(9, 25) <= stamp.time() < clock(9, 30)
        or stamp > at
        or not q["name"]
        or "ST" in q["name"].upper()
        or "退" in q["name"]
        or not q["open"] == q["high"] == q["low"] == q["close"]
    ):
        raise ValueError("非竞价快照")
    # Field 35 retains yuan precision, whereas field 37 is rounded to ten thousand yuan.
    price, size, amount = map(float, fields[35].split("/"))
    if not all(math.isfinite(v) and v > 0 for v in (price, size, amount)):
        raise ValueError("竞价成交量额无效")
    unit = 1 if code.startswith("688") else 100
    shares = round(size * unit)
    if (
        price != q["open"]
        or size != float(fields[6])
        or shares <= 0
        or abs(amount - shares * price) > max(1, unit * price)
        or q["amount"] is None
        or abs(q["amount"] - amount) > 10000
    ):
        raise ValueError("竞价量额与价格不符")
    imbalance = None
    try:
        bids = [int(fields[i]) for i in range(10, 20, 2)]
        asks = [int(fields[i]) for i in range(20, 30, 2)]
        total = sum(bids) + sum(asks)
        if min(bids + asks) >= 0 and total > 0:
            imbalance = (sum(bids) - sum(asks)) / total
    except (ValueError, TypeError):
        pass
    ratio = q["volume_ratio"]
    return {
        "price": price,
        "volume": shares,
        "amount": amount,
        "preclose": q["preclose"],
        "imbalance": imbalance,
        "time": q["time"],
        "ratio": ratio if ratio and ratio > 0 else None,
    }


def batch(text, codes, at):
    if not clock(9, 25) <= at.time() < clock(9, 30):
        raise ValueError("已结束竞价采集")
    wanted = {tencent.symbol(c): c for c in codes}
    seen, quotes = set(), {}
    for symbol, raw in re.findall(r'v_((?:sh|sz)[0-9]{6})="([^"]+)"', text):
        if symbol in seen or symbol not in wanted:
            raise ValueError("竞价快照代码异常")
        seen.add(symbol)
        code = wanted[symbol]
        try:
            quotes[code] = confirmed(code, raw.split("~"), at)
        except (ValueError, TypeError, IndexError, OverflowError):
            continue
    if not seen:
        raise ValueError("缺少快照")
    return quotes


def auction(codes, day):
    quotes = {}
    for offset in range(0, len(codes), 20):
        if offset:
            time.sleep(2.2)
        at = bao.now()
        if at.date().isoformat() != day or not clock(9, 25) <= at.time() < clock(9, 30):
            break
        chunk = codes[offset : offset + 20]
        r = httpx.get(tencent.SNAPSHOT + ",".join(map(tencent.symbol, chunk)), timeout=5)
        if r.status_code in (403, 429):
            raise PermissionError("腾讯证券访问受限")
        r.raise_for_status()
        at = bao.now()
        if at.date().isoformat() != day or at.time() >= clock(9, 30):
            break
        quotes.update(batch(r.content.decode("gb18030"), chunk, at))
    if not quotes:
        raise ValueError("未取得 09:25 竞价数据")
    return quotes
