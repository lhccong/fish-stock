"""Anonymous intraday pools. A request reads one visible tab, never a market-wide quote loop."""

import math
import re
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime

import httpx

from .bao import TZ

EAST = "https://push2ex.eastmoney.com/getTopic{}Pool"
SINA = "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/Market_Center.getHQNodeData"
POOLS = {"up": ("ZT", "fbt:asc"), "down": ("DT", "fund:asc"), "broken": ("ZB", "fbt:asc")}
GAINERS = 80


def get(url, params):
    response = httpx.get(url, params=params, timeout=6)
    if response.status_code in (403, 429):
        raise PermissionError("股池访问受限")
    response.raise_for_status()
    return response


def stock(symbol, name, price, pct, amount):
    if not re.fullmatch(r"(sh|sz|bj)\d{6}", symbol) or not isinstance(name, str) or not name.strip():
        raise ValueError("股票字段异常")
    if not all(map(math.isfinite, (price, pct, amount))) or price <= 0 or amount <= 0 or pct <= -100:
        raise ValueError("报价或成交额异常")
    return {
        "code": symbol[2:] + "." + symbol[:2].upper(),
        "name": name.strip(),
        "close": price,
        "pct": pct / 100,
        "amount": amount,
        "industry": None,
        "count": None,
        "span": None,
        "streak": None,
        "first": None,
        "opened": None,
        "upper": None,
        "distance": None,
    }


def east_rows(body, kind, at):
    data = body["data"]
    if body["rc"] != 0 or not data or str(data["qdate"]) != at.strftime("%Y%m%d"):
        raise ValueError("股池日期不符或未发布")
    pool = data["pool"]
    if not isinstance(pool, list) or data["tc"] != len(pool):
        raise ValueError("股池返回不完整")
    rows = []
    for r in pool:
        code = r["c"]
        symbol = {0: "sz", 1: "sh"}.get(r["m"])
        if not symbol or not code.startswith(("60", "68", "00", "30")):
            continue
        row = stock(symbol + code, r["n"], r["p"] / 1000, r["zdp"], r["amount"])
        row["industry"] = r.get("hybk") or None
        if kind == "down":
            if row["pct"] >= 0 or not isinstance(r["days"], int) or r["days"] < 1:
                raise ValueError("跌停字段异常")
            row.update(count=r["days"], span=r["days"], streak=r["days"])
        else:
            first = str(r["fbt"]).zfill(6)
            stamp = datetime.strptime(first, "%H%M%S").time()
            if len(first) != 6 or first < "092500" or stamp > (at + timedelta(seconds=10)).time():
                raise ValueError("首封时间异常")
            if not isinstance(r["zbc"], int) or r["zbc"] < 0:
                raise ValueError("炸板次数异常")
            row.update(first=first, opened=r["zbc"])
            if kind == "up":
                span, count, streak = r["zttj"]["days"], r["zttj"]["ct"], r["lbc"]
                if row["pct"] <= 0 or not 1 <= streak <= count <= span:
                    raise ValueError("涨停统计异常")
                row.update(span=span, count=count, streak=streak)
            else:
                if r["ztp"] <= r["p"]:
                    raise ValueError("炸板价格异常")
                row.update(upper=r["ztp"] / 1000, distance=(r["ztp"] - r["p"]) / r["p"])
        rows.append(row)
    return rows, len(pool)


def rush_rows(response, at, percent):
    # ticktime has no day. Require a matching HTTP date and a fresh exchange time.
    date = parsedate_to_datetime(response.headers["Date"]).astimezone(TZ)
    pool = response.json()
    if date.date() != at.date() or not isinstance(pool, list) or len(pool) != GAINERS:
        raise ValueError("涨幅榜日期或数量异常")
    rows = []
    for r in pool:
        if not r["symbol"].startswith(("sh60", "sh68", "sz00", "sz30")):
            continue
        stamp = datetime.combine(date.date(), datetime.strptime(r["ticktime"], "%H:%M:%S").time(), TZ)
        if not -10 <= (at - stamp).total_seconds() <= 90:
            continue
        price, high, pre = [round(float(r[k]) * 100) for k in ("trade", "high", "settlement")]
        if not 0 < price <= high or pre <= 0 or r["volume"] <= 0 or r["symbol"][2:] != r["code"]:
            raise ValueError("涨幅榜报价异常")
        band = 120 if r["code"].startswith(("30", "688")) else 110
        upper = (pre * band + 50) // 100
        row = stock(r["symbol"], r["name"], price / 100, (price / pre - 1) * 100, r["amount"])
        row.update(
            time=r["ticktime"],
            upper=upper / 100,
            distance=(upper - price) / price,
            rush=high < upper and (upper - price) * 100 <= percent * price,
        )
        rows.append(row)
    if not rows:
        raise ValueError("没有当日有效报价")
    return rows, len(pool)


def fetch(kind, clock, percent):
    if kind == "rush":
        response = get(
            SINA,
            {
                "node": "hs_a",
                "sort": "changepercent",
                "asc": 0,
                "page": 1,
                "num": GAINERS,
                "symbol": "",
                "_s_r_a": "page",
            },
        )
        rows, total = rush_rows(response, clock(), percent)
    else:
        pool, sort = POOLS[kind]
        response = get(
            EAST.format(pool),
            {
                "ut": "7eea3edcaed734bea9cbfc24409ed989",  # Public web client identifier.
                "dpt": "wz.ztzt",
                "Pageindex": 0,
                "pagesize": 5000,
                "sort": sort,
                "date": clock().strftime("%Y%m%d"),
            },
        )
        rows, total = east_rows(response.json(), kind, clock())
    if len({r["code"] for r in rows}) != len(rows):
        raise ValueError("股池证券重复")
    return rows, total
