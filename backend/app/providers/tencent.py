"""Anonymous intraday observations. Never feed these into published close signals."""

import math
import re
from datetime import datetime, time, timedelta

import httpx

from .bao import TZ

SNAPSHOT = "https://qt.gtimg.cn/q="
MINUTE = "https://ifzq.gtimg.cn/appstock/app/kline/mkline"
TIMELINE = "https://ifzq.gtimg.cn/appstock/app/minute/query"


class InvalidQuote(ValueError):
    """A validation message safe for display alongside a missing stock."""


def symbol(code):
    return code[-2:].lower() + code[:6]


def candle(stamp, opening, close, high, low, lots):
    values = tuple(map(float, (opening, close, high, low, lots)))
    o, c, h, low, v = values
    if not all(map(math.isfinite, values)) or not 0 < low <= min(o, c) <= max(o, c) <= h or v < 0:
        raise InvalidQuote("无效的价格或成交量")
    return {
        "date": stamp,
        "open": o,
        "close": c,
        "high": h,
        "low": low,
        "volume": round(v * 100),
        "trading": 1,
    }


def quote(code, fields, at):
    if fields[2] != code[:6] or fields[0] != ("1" if code.endswith(".SH") else "51"):
        raise InvalidQuote("证券代码不符")
    stamp = datetime.strptime(fields[30], "%Y%m%d%H%M%S").replace(tzinfo=TZ)
    if stamp.date() != at.date() or stamp > at + timedelta(seconds=10):
        raise InvalidQuote("行情时间不符")
    if stamp.time() < time(9, 25) or float(fields[6]) == 0 or float(fields[5]) == 0:
        raise InvalidQuote("等待成交或停牌")
    bar = candle(at.date().isoformat(), fields[5], fields[3], fields[33], fields[34], fields[6])
    pre = float(fields[4])
    if not math.isfinite(pre) or pre <= 0 or not math.isfinite(bar["close"] / pre):
        raise InvalidQuote("昨收缺失")

    def optional(index, scale=1):
        try:
            value = float(fields[index]) * scale
        except (IndexError, TypeError, ValueError):
            return None
        return value if math.isfinite(value) else None

    return {
        **bar,
        "name": fields[1].strip() if isinstance(fields[1], str) else "",
        "preclose": pre,
        "pct": bar["close"] / pre - 1,
        "amount": optional(37, 10000),
        "turn": optional(38, 0.01),
        "pe_ttm": optional(39),
        "market_cap": optional(45, 100000000),
        "pb": optional(46),
        "volume_ratio": optional(49),
        "time": stamp.isoformat(),
        "delayed": (at - stamp).total_seconds() > 90,
    }


def minute_bars(rows, at):
    """Preserve Tencent's minute labels, including the provisional opening bar at 09:30."""
    result = []
    for row in rows:
        stamp = datetime.strptime(row[0], "%Y%m%d%H%M").replace(tzinfo=TZ)
        if stamp.date() < at.date():
            continue
        t = stamp.time()
        if stamp > at + timedelta(minutes=1) or not (
            time(9, 30) <= t <= time(11, 30) or time(13) <= t <= time(15)
        ):
            raise ValueError("分钟时间越界")
        if result and result[-1]["date"] >= stamp.isoformat():
            raise ValueError("分钟时间重复或倒序")
        result.append(candle(stamp.isoformat(), *row[1:6]))
    return result


def timeline_points(series, at):
    """Tencent returns cumulative lots and yuan. Never average minute closing prices."""
    if series["date"] != at.strftime("%Y%m%d"):
        raise ValueError("分时日期不符")
    points = []
    previous = None
    shares = amount = 0
    for row in series["data"]:
        label, price, lots, yuan = row.split()
        stamp = datetime.strptime(series["date"] + label, "%Y%m%d%H%M").replace(tzinfo=TZ)
        t = stamp.time()
        if (
            len(label) != 4
            or (previous is not None and stamp <= previous)
            or stamp > at + timedelta(minutes=1)
            or not (time(9, 30) <= t <= time(11, 30) or time(13) <= t <= time(15))
        ):
            raise ValueError("分时时间异常")
        price, total, turnover = float(price), float(lots) * 100, float(yuan)
        if (
            not all(map(math.isfinite, (price, total, turnover)))
            or price <= 0
            or total < shares
            or turnover < amount
        ):
            raise ValueError("分时价格或累计量额异常")
        points.append(
            {
                "date": stamp.isoformat(),
                "price": price,
                "average": turnover / total if total >= 1 and turnover > 0 else None,
                "volume": round(total - shares),
            }
        )
        previous, shares, amount = stamp, total, turnover
    return points


def fetch(codes, minutes, clock, *, timeline=False):
    if timeline:
        key = symbol(codes[0])
        response = httpx.get(TIMELINE, params={"code": key}, timeout=5)
    elif minutes:
        key = symbol(codes[0])
        response = httpx.get(MINUTE, params={"param": f"{key},m1,,240"}, timeout=5)
    else:
        response = httpx.get(SNAPSHOT + ",".join(map(symbol, codes)), timeout=5)
    if response.status_code in (403, 429):
        raise PermissionError("腾讯证券访问受限")
    response.raise_for_status()
    at = clock()
    rows = []
    if minutes or timeline:
        body = response.json()
        if body["code"] != 0:
            raise ValueError("分钟接口不可用")
        data = body["data"][key]
        raw = data["qt"]
        rows = data.get("m1", [])
    else:
        text = response.content.decode("gb18030")
        raw = {}
        for k, v in re.findall(r'v_((?:sh|sz)[0-9]{6})="([^"]+)"', text):
            if k in raw:
                raise ValueError("重复的快照代码")
            raw[k] = v.split("~")
    quotes, missing, warnings, bars = {}, {}, [], []
    for code in codes:
        try:
            quotes[code] = quote(code, raw[symbol(code)], at)
        except InvalidQuote as exc:
            missing[code] = str(exc)
        except (KeyError, IndexError, TypeError, OverflowError, ValueError):
            missing[code] = "缺少报价或字段变化"
    if not raw:
        raise ValueError("快照返回异常")
    if minutes and quotes:
        try:
            bars = minute_bars(rows, at)
        except (ValueError, TypeError, IndexError, KeyError, OverflowError):
            warnings.append("分钟行情校验失败")
        else:
            if not bars:
                warnings.append("等待今日分钟行情")
            else:
                latest = datetime.fromisoformat(bars[-1]["date"])
                if (at - latest).total_seconds() > 90:
                    warnings.append("分钟行情延迟")
    points = []
    if timeline and quotes:
        try:
            points = timeline_points(data["data"], at)
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
            warnings.append("分时行情校验失败")
        else:
            if not points:
                warnings.append("等待今日分时行情")
            elif (at - datetime.fromisoformat(points[-1]["date"])).total_seconds() > 90:
                warnings.append("分时行情延迟")
    return {
        "quotes": quotes,
        "missing": missing,
        "minutes": bars,
        "timeline": points,
        "warnings": warnings,
    }
