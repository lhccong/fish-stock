"""Cross-sectional close signals. Caller supplies an ordered, as-of trading calendar."""

from dataclasses import dataclass

import numpy as np
import pandas as pd

RULES = {
    "breakout": ("放量突破", "收盘突破此前 10 日最高价，量比 ≥ 1.2，站上 20 日均线"),
    "pullback": ("趋势回踩", "20 日均线上行且高于 60 日线，最低价距 20 日线 -2% 至 +1%，收盘守住均线"),
    "rebound": ("超跌修复", "昨日近 10 日跌幅 ≥ 10% 且不高于 5 日线，今日上涨并收复 5 日线"),
    "momentum": ("相对动量", "20 日收益位于前 20%，跑赢沪深 300 且收盘高于 20 日线"),
    "platform": ("平台突破", "此前 20 日振幅 ≤ 12%，收盘突破前高且量比 ≥ 1.1"),
    "steady": ("低波稳进", "20 日波动率位于最低 30%，收盘 > 20 日线 > 60 日线，近 20 日收益为正"),
    "accumulate": ("量价积累", "近 5 日至少 3 日上涨，上涨日总量大于下跌日的 1.5 倍，站上 20 日线"),
}
FACTORS = [
    "5 日收益",
    "20 日收益",
    "60 日收益",
    "20 日线斜率",
    "相对成交量",
    "20 日均成交额",
    "低波动",
    "距 20 日高点",
]
VERSION = "close-v1"


def percentile(values):
    n = values.count()
    if n <= 1:
        return values.where(values.isna(), 0.5)
    return (values.rank(method="average") - 1) / (n - 1)


def adjusted_ratio(close, preclose):
    # Chain returns backwards to express all prices on the selected day's scale.
    step = preclose.iloc[1:].to_numpy() / close.iloc[:-1].to_numpy()
    return np.vstack([np.cumprod(step[::-1], axis=0)[::-1], np.ones(close.shape[1])])


@dataclass
class Report:
    stocks: pd.DataFrame
    summary: dict
    details: pd.DataFrame
    trends: pd.DataFrame


def evaluate(bars, dates, benchmark, disabled=()):
    dates = dates[-61:]
    if len(dates) != 61 or sorted(set(dates)) != dates:
        raise ValueError("需要连续 61 个不同的交易日")
    bars = bars[bars.date.isin(dates)]
    today = bars[bars.date == dates[-1]].set_index("code")

    def matrix(field):
        return bars.pivot(index="date", columns="code", values=field).reindex(
            index=dates, columns=today.index
        )

    tradable = (
        (today.trading == 1)
        & (today.st == 0)
        & (today.volume > 0)
        & (today.preclose > 0)
        & (today.close > 0)
    )
    active = today[tradable]
    volume = matrix("volume")
    pre = matrix("preclose")
    raw = matrix("close")
    valid = tradable & ((volume > 0) & (pre > 0) & (raw > 0) & (matrix("trading") == 1)).all()
    if not valid.any():
        raise ValueError("无满足 61 日价格窗口的股票")
    vol = volume.loc[:, valid]
    ratio = adjusted_ratio(raw.loc[:, valid], pre.loc[:, valid])
    close = raw.loc[:, valid] * ratio
    high = matrix("high").loc[:, valid] * ratio
    low = matrix("low").loc[:, valid] * ratio
    c = close.iloc[-1]
    ma5, ma20, ma60 = (close.tail(n).mean() for n in [5, 20, 60])
    prev_ma = close.iloc[-25:-5].mean()
    r5, r20, r60 = (c / close.iloc[-n - 1] - 1 for n in [5, 20, 60])
    ret = close.pct_change(fill_method=None)
    sigma = ret.tail(20).std(ddof=0)
    q = vol.iloc[-1] / vol.iloc[-6:-1].mean()
    hh10 = high.iloc[-11:-1].max()
    hh20 = high.iloc[-21:-1].max()
    width = hh20 / low.iloc[-21:-1].min() - 1
    up = ret.tail(5) > 0
    upvol = vol.tail(5).where(up, 0).sum()
    downvol = vol.tail(5).where(ret.tail(5) < 0, 0).sum()
    previous = close.iloc[-2]
    prior_ret = previous / close.iloc[-12] - 1
    prev5 = close.iloc[-6:-1].mean()
    rank = percentile(r20)
    risk = percentile(sigma)
    bm = (
        benchmark[dates[-1]] / benchmark[dates[-21]] - 1
        if benchmark.get(dates[-1]) and benchmark.get(dates[-21])
        else None
    )
    tests = {
        "breakout": (c > hh10) & (q >= 1.2) & (c > ma20),
        "pullback": (ma20 > ma60)
        & (ma20 > prev_ma)
        & (low.iloc[-1] >= 0.98 * ma20)
        & (low.iloc[-1] <= 1.01 * ma20)
        & (c >= ma20),
        "rebound": (prior_ret <= -0.10) & (previous <= prev5) & (c > ma5) & (ret.iloc[-1] > 0),
        "momentum": (rank >= 0.8) & (r20 > (bm if bm is not None else np.inf)) & (c > ma20),
        "platform": (width <= 0.12) & (c > hh20) & (q >= 1.1),
        "steady": (risk <= 0.3) & (c > ma20) & (ma20 > ma60) & (r20 > 0),
        "accumulate": (up.sum() >= 3) & (upvol > 1.5 * downvol) & (c > ma20),
    }
    inactive = set(disabled)
    if bm is None:
        inactive.add("momentum")
    flags = pd.DataFrame(tests)
    for key in inactive:
        flags[key] = False
    factors = pd.concat(
        [
            r5,
            r20,
            r60,
            ma20 / prev_ma - 1,
            q,
            matrix("amount").loc[:, valid].tail(20).mean(),
            -sigma,
            c / close.tail(20).max() - 1,
        ],
        axis=1,
    )
    factors.columns = FACTORS
    ranks = factors.apply(percentile)
    stocks = today[["close", "pct", "amount", "turn", "volume", "trading", "st"]].copy()
    stocks["eligible"] = valid
    stocks["q"] = q
    stocks["score"] = ranks.sum(axis=1, min_count=8) * 12.5
    stocks["n"] = flags.sum(axis=1).reindex(stocks.index, fill_value=0)
    stocks["hits"] = pd.Series(
        [",".join(k for k, v in zip(flags.columns, row) if v) for row in flags.to_numpy()], index=c.index
    ).reindex(stocks.index, fill_value="")
    metrics = pd.DataFrame(
        {
            "ma5": ma5,
            "ma20": ma20,
            "ma60": ma60,
            "prev_ma": prev_ma,
            "hh10": hh10,
            "hh20": hh20,
            "width": width,
            "low": low.iloc[-1],
            "prior_ret": prior_ret,
            "previous": previous,
            "prev5": prev5,
            "rank": rank,
            "risk": risk,
            "updays": up.sum(),
            "upvol": upvol,
            "downvol": downvol,
        }
    )
    details = pd.concat([metrics, factors, ranks.add_prefix("rank_")], axis=1)
    breadth = float((active.pct > 0).mean())
    above = float((c > ma20).mean())
    state = "强势" if min(breadth, above) >= 0.6 else "偏弱" if max(breadth, above) < 0.4 else "中性"
    summary = {
        "date": dates[-1],
        "active": len(active),
        "eligible": len(c),
        "expected": len(today),
        "above": int((c > ma20).sum()),
        "st": int((today.st == 1).sum()),
        "halt": int((today.trading == 0).sum()),
        "state": state,
        "rising": int((active.pct > 0).sum()),
        "falling": int((active.pct < 0).sum()),
        "flat": int((active.pct == 0).sum()),
        "median": float(active.pct.median()),
        "mean5": float(r5.mean()),
        "amount": float(today.amount.sum()),
        "benchmark20": bm,
        "disabled": sorted(inactive),
        "consensus": int((stocks.n >= 2).sum()),
        "counts": {k: int(flags[k].sum()) for k in RULES},
        "version": VERSION,
    }
    return Report(stocks, summary, details, close.tail(20).T)
