"""野人哥收盘研究。Only consume the selected run's immutable, dated inputs."""

import json
import re
from functools import lru_cache

import numpy as np
import pandas as pd

from .quality import frame, raw, stocks

MENTOR_VERSION = "yeren-close-v1"

MODES = {
    "first": "首分歧",
    "weak": "弱转强",
    "wave": "波段首阳",
    "pull": "均线回踩",
    "pivot": "B 点转折",
    "retest": "涨停缩量回踩",
    "old": "老龙回流",
    "through": "穿越观察",
    "break": "有效突破",
    "520": "520 确认",
    "bounce": "520 再拐头",
    "stairs": "扶楼梯 5V10",
    "arc": "圆弧底 75A",
}


def context_for_date(day, previous):
    industry, stamp = {}, None
    try:
        f = stocks(frame(raw("industry-" + day)))
        f = f[(f.updateDate <= day) & f.industry.ne("") & f.industryClassification.eq("证监会行业分类")]
        if len(f):
            stamp = f.updateDate.max()
            industry = {
                r.code: re.sub(r"^[A-Z]\d{2}", "", r.industry)
                for r in f.itertuples()
                if r.updateDate == stamp
            }
    except (OSError, EOFError, KeyError, ValueError, AttributeError, TypeError):
        pass

    def seals(d):
        try:
            pool = raw("seals-" + d)
            if pool["date"] == d:
                return {
                    str(s["代码"]).zfill(6): [
                        s["最新价"],
                        str(s["首次封板时间"]).zfill(6),
                        str(s["最后封板时间"]).zfill(6),
                        s["炸板次数"],
                        s["所属行业"],
                        s["总市值"],
                    ]
                    for s in pool["rows"]
                }
        except (OSError, EOFError, KeyError, ValueError, TypeError):
            pass
        return {}

    return {"industry": industry, "asof": stamp, "seals": seals(day), "previous": seals(previous)}


def price_bands(previous, codes):
    """Round half up in integer fen. Excludes ST and IPO sessions in the caller."""
    cents = np.rint(previous * 100)
    pct = np.where(codes.str.startswith(("30", "688")), 20, 10)
    upper = np.floor((cents * (100 + pct) + 50) / 100)
    lower = np.floor((cents * (100 - pct) + 50) / 100)
    return upper, lower


def phase(s):
    """Conservative precedence. '分歧待定' is an abstention, not a sixth stage."""
    if (s["broken"] and (s["middle_down"] >= 2 or s["nuclear"] >= 1 or s["loss"] > 0.30)) or (
        s["loss"] > 0.30 and s["down"] >= 10
    ):
        return "退潮"
    if s["height"] <= 3 and s["down"] >= 10 and (s["nuclear"] or s["down"] >= 20 or s["loss"] >= 0.10):
        return "冰点"
    if s["down"] >= 20 or (s["down"] >= 10 and s["loss"] >= 0.15):
        return "分歧待定"
    if s["hot"] >= 5 and (s["one"] >= 3 or s["accelerating"] >= 2):
        return "高潮"
    if s["height"] >= 4 and s["ladder"] and s["capacity"] and s["down"] < 5 and not s["broken"]:
        return "主升"
    if s["new"] and s["down"] < s["previous_down"] and not s["broken"]:
        return "启动"
    return "分歧待定"


def limit_stats(panel):
    code = panel.columns
    high, low = price_bands(panel.pre, code)
    seasoned = panel.raw.notna().rolling(6).sum().eq(6)
    good = seasoned & panel.trading.eq(1) & panel.st.eq(0) & panel.pre.gt(0) & panel.volume.gt(0)
    last = np.rint(panel.raw * 100)
    up = last.eq(high) & good
    down = last.eq(low) & good
    streak = np.zeros(up.shape, dtype=np.int16)
    mask = up.to_numpy()
    for i in range(1, len(up)):
        streak[i] = (streak[i - 1] + 1) * mask[i]
    return good, up, down, pd.DataFrame(streak, index=up.index, columns=code), high


class Tape:
    def __init__(self, bars, asof):
        table = bars[bars.date <= asof].set_index(["date", "code"]).sort_index()
        self.raw = table.close.unstack()
        if len(self.raw) < 61 or self.raw.index[-1] != asof:
            raise ValueError("收盘分析窗口不全")
        self.columns = self.raw.columns
        self.dates = self.raw.index
        self.pre = table.preclose.unstack()
        self.st = table.st.unstack()
        self.trading = table.trading.unstack()
        self.volume = table.volume.unstack()
        self.amount = table.amount.unstack()
        self.pct = table.pct.unstack()
        self.gap = table.open.unstack() / self.pre - 1
        self.high_raw = table.high.unstack()
        # Anchor prices to the close of the requested date, never a later adjustment.
        adj = (self.pre.shift(-1) / self.raw).where(lambda x: x.gt(0))
        adj.iloc[-1] = 1
        scale = adj.iloc[::-1].cumprod(skipna=False).iloc[::-1]
        self.c = self.raw * scale
        self.o = table.open.unstack() * scale
        self.h = self.high_raw * scale
        self.l = table.low.unstack() * scale
        self.ratio = self.volume / self.volume.shift().rolling(5).mean().replace(0, np.nan)
        self.good, self.up, self.down, self.streak, self.upper = limit_stats(self)


def seal_frame(pool, t, offset):
    # Absent/incorrectly dated rows cannot supply opening-time evidence.
    data = {}
    for k in t.columns[t.up.iloc[offset]]:
        r = pool.get(k[:6])
        if (
            r
            and isinstance(r[0], (float, int))
            and abs(t.raw.loc[t.dates[offset], k] - r[0]) < 0.006
            and re.fullmatch(r"\d{6}", r[1])
            and "092500" <= r[1] <= "150000"
        ):
            data[k] = r
    result = pd.DataFrame.from_dict(
        data, orient="index", columns=["last", "first", "final", "opens", "sector", "cap"]
    ).reindex(t.columns)
    result["opens"] = pd.to_numeric(result["opens"], errors="coerce")
    return result


def market(t, ctx, names):
    today = t.good.iloc[-1]
    yday = t.up.iloc[-2] & today
    up, down = t.up.iloc[-1], t.down.iloc[-1]
    n, prev = t.streak.iloc[-1], t.streak.iloc[-2]
    high = int(n.max())
    old = int(prev.max())
    one = up & t.l.iloc[-1].eq(t.h.iloc[-1])
    q = t.ratio.iloc[-1]
    pct = t.pct.iloc[-1]
    gap = t.gap.iloc[-1]
    premium = gap[yday]
    shake = yday & (pct <= -0.05)
    broken = (prev == old) & today & ~up & ((q >= 1.5) | (pct <= -0.05) | down) & (old >= 4)
    seals = seal_frame(ctx["seals"], t, -1)
    yesterday = seal_frame(ctx["previous"], t, -2)
    sectors = pd.Series(ctx["industry"], dtype="str").reindex(t.columns).fillna("")
    prior_peak = t.streak.iloc[:-5].max()
    old_return = (
        (prior_peak >= 5)
        & (n <= 1)
        & (pct > 0)
        & (q >= 1.2)
        & (t.c.iloc[-1] > t.c.tail(5).mean())
        & today
    )
    total = t.amount.iloc[-1]
    current = pd.DataFrame(
        {
            "industry": sectors,
            "up": up,
            "first": n == 1,
            "high": n,
            "mid": (n >= 2) & (n < high),
            "prev": prev,
            "pct": pct,
            "vol": total,
            "old": old_return,
            "one": one,
            "carry": yday & up,
            "opening": gap.where(yday),
            "proxy": (total >= 1e9) & (q >= 1.2) & (pct > 0) & (t.c.iloc[-1] > t.c.tail(20).mean()),
        }
    )
    groups = current[today & sectors.ne("")].groupby("industry", sort=False)

    def mini(k):
        r = seals.loc[k]
        return {
            "name": names.get(k, k),
            "code": k,
            "height": int(n[k]),
            "pct": round(float(pct[k]), 6),
            "time": r["first"] if pd.notna(r["first"]) else None,
            "opened": int(r.opens) if pd.notna(r.opens) else None,
        }

    hot = []
    for title, group in groups:
        if not group.up.any():
            continue
        ids = group.index[group.up]
        count = int(group.up.sum())
        peak = int(group.high.max())
        first = int(group["first"].sum())
        mid = int(((group.high >= 2) & (group.high < peak)).sum())
        capacity = group[group.proxy].vol.nlargest(1)
        first_times = seals.loc[ids, "first"].dropna().sort_values()
        ranks = sorted(ids, key=lambda k: (-int(n[k]), str(seals.at[k, "first"]), k))
        leader = ranks[0]
        followers = [k for k in ranks if peak >= 3 and n[k] <= peak * 0.7]
        leaders_yesterday = group.index[(group.prev == group.prev.max()) & (group.prev >= 2)]
        early_first = [k for k in first_times.index if n[k] == 1 and first_times[k] <= "103000"]
        hot.append(
            {
                "name": title,
                "up": count,
                "height": peak,
                "first": first,
                "mid": mid,
                "one": int(group.one.sum()),
                "prev": int((group.prev >= 1).sum()),
                "carry": int(group.carry.sum()),
                "old": int(group.old.sum()),
                "gap": None if group.opening.dropna().empty else float(group.opening.mean()),
                "avg": float(group.pct.mean()),
                "amount": float(group.vol.sum()),
                "size": len(group),
                "early": int((first_times <= "103000").sum()),
                "early_first": len(early_first),
                "previous_leaders": [
                    dict(mini(k), gap=float(gap[k]), previous=int(prev[k])) for k in leaders_yesterday
                ],
                "followers": [mini(k) for k in followers],
                "old_names": [mini(k) for k in group.index[group.old]],
                "recent": [int(x) for x in t.up.loc[:, group.index].tail(5).sum(axis=1)],
                "timed": len(first_times),
                "pioneer": mini(first_times.index[0]) if len(first_times) else None,
                "core": mini(capacity.index[0]) if len(capacity) else None,
                "leader": mini(leader),
                "ladder": bool(peak >= 4 and first and mid),
                "members": [mini(k) for k in ranks],
            }
        )
    hot.sort(key=lambda g: (-g["up"], -g["height"], -g["first"], -g["avg"], g["name"]))
    top = {g["name"] for g in hot if g["up"] >= 3}
    s = {
        "up": int(up.sum()),
        "down": int(down.sum()),
        "height": high,
        "prev_height": old,
        "previous_down": int(t.down.iloc[-2].sum()),
        "previous_up": int(yday.sum()),
        "all_previous_up": int(t.up.iloc[-2].sum()),
        "first": int((n == 1).sum()),
        "nuclear": int((yday & down).sum()),
        "middle_down": int(((prev >= 2) & (prev < old) & down).sum()),
        "broken": int(broken.sum()),
        "one": int(one.sum()),
        "accelerating": int(((n >= 2) & (q < 0.8)).sum()),
        "loss": float(shake.sum() / max(1, yday.sum())),
        "losses": int(shake.sum()),
        "premium": float(premium.mean()) if len(premium) else None,
        "continued": int((yday & up).sum()),
        "hot": hot[0]["up"] if hot else 0,
        "ladder": any(g["height"] == high and g["ladder"] for g in hot),
        "capacity": any(g["height"] == high and g["ladder"] and g["core"] for g in hot),
        "new": any(g["first"] >= 3 and g["prev"] < 3 for g in hot),
        "seals": int(seals["first"].count()),
        "prior_seals": int(yesterday["first"].count()),
        "classified": int((today & sectors.ne("")).sum()),
        "sample": int(today.sum()),
        "asof": ctx["asof"],
        "broken_names": [mini(k) for k in broken.index[broken]],
        "cover": len(t.dates),
    }
    s["phase"] = phase(s)
    s["tone"] = {"退潮": "差", "冰点": "差", "启动": "回暖", "主升": "好", "高潮": "过热"}.get(
        s["phase"],
        "差"
        if s["down"] >= 20
        else "偏弱"
        if s["loss"] >= 0.15 or s["down"] >= 10
        else "偏强"
        if s["up"] >= 3 * max(1, s["down"]) and s["height"] >= 3 and (s["premium"] or 0) > 0
        else "中性",
    )
    timeline = []
    for i in range(-10, 0):
        timeline.append(
            {
                "day": t.dates[i],
                "upper_codes": t.columns[t.up.iloc[i]].tolist() if i >= -5 else [],
                "up": int(t.up.iloc[i].sum()),
                "down": int(t.down.iloc[i].sum()),
                "height": int(t.streak.iloc[i].max()),
            }
        )
    sectors_fast = []
    for label, g in seals.dropna(subset=["sector"]).groupby("sector"):
        if label and len(g) >= 2:
            sectors_fast.append(
                {
                    "name": label,
                    "count": len(g),
                    "codes": [mini(k) for k in g.sort_values("first").index],
                }
            )
    sectors_fast.sort(key=lambda r: (-r["count"], r["name"]))
    return (
        {
            "stats": s,
            "groups": hot,
            "timeline": timeline,
            "segments": sectors_fast,
            "leaders": [mini(k) for k in n[n >= 2].sort_values(ascending=False).index],
            "negative": [mini(k) for k in pct[shake | down].sort_values().index],
        },
        (sectors, sectors.isin(top), old_return, seals, yesterday),
    )


def arc_75(t):
    """Three 25-day segments and two consecutive closes after a possible breakout."""
    result = pd.Series("", index=t.columns)
    defense = pd.Series(np.nan, index=t.columns)
    for delay in (0, 2):
        end = len(t.dates) - 1 - delay
        if end < 75:
            continue
        price = t.c.iloc[end - 75 : end]
        vol = t.volume.iloc[end - 75 : end]
        left, base, right = [price.iloc[i : i + 25] for i in (0, 25, 50)]
        neckline = right.max()
        floor = base.min()
        shape = (left.head(8).mean() > left.tail(8).mean()) & (
            right.tail(8).mean() > right.head(8).mean()
        )
        shape &= (base.mean() < left.mean()) & (base.mean() < right.mean()) & (base.max() / floor <= 1.2)
        shape &= (vol.iloc[25:50].mean() < vol.iloc[:25].mean()) & (
            vol.tail(25).mean() > vol.iloc[25:50].mean()
        )
        shape &= (t.trading.iloc[end - 75 :] == 1).all() & (t.volume.iloc[end - 75 :] > 0).all()
        ma = t.c.iloc[end - 74 : end + 1].mean()
        valid = (
            shape
            & (ma >= price.mean())
            & (t.c.iloc[end] > ma)
            & (t.c.iloc[end] > neckline)
            & (t.ratio.iloc[end] >= 1.5)
        )
        if delay:
            touch = (
                (t.l.tail(2).min() <= neckline * 1.02)
                & (t.l.tail(2).min() >= neckline)
                & (t.volume.tail(2).max() < t.volume.iloc[end])
            )
            valid &= touch & (t.c.iloc[-1] >= t.c.tail(75).mean())
            result[valid] = "颈线回踩两日守住"
        else:
            early = (
                shape
                & (t.c.iloc[-1] > t.c.iloc[-6])
                & (t.ratio.iloc[-1] > 1)
                & (t.c.iloc[-1] <= neckline)
            )
            result[early] = "右侧爬升待突破"
            defense[early] = floor[early]
            result[valid] = "放量过颈线与 MA75"
        defense[valid] = ma[valid]
    return result, defense


def styles(t, extras, stats):
    sector, group, old_return, seals, prior = extras
    c, o, h, low = [data.iloc[-1] for data in (t.c, t.o, t.h, t.l)]
    prev = t.c.iloc[-2]
    pct = t.pct.iloc[-1]
    v = t.volume.iloc[-1]
    q = t.ratio.iloc[-1]
    gap = t.gap.iloc[-1]
    ok = t.good.iloc[-1]
    valid = (
        ok & t.trading.tail(21).eq(1).all() & t.volume.tail(21).gt(0).all() & t.c.tail(21).notna().all()
    )
    height = t.streak.iloc[-1]
    old = t.streak.iloc[-2]
    up = t.up.iloc[-1]
    ma5, ma10, ma20, ma75 = [t.c.rolling(k).mean() for k in (5, 10, 20, 75)]
    f, b, a = ma5.iloc[-1], ma10.iloc[-1], ma20.iloc[-1]
    long_ok = a >= ma20.iloc[-2]
    cross = (ma5 > ma20) & (ma5.shift() <= ma20.shift())
    dead = (f < a) & (ma5.iloc[-2] >= ma20.iloc[-2])
    body = (c - o).abs()
    wick = h - np.maximum(c, o)
    shadow = np.minimum(c, o) - low
    high20 = t.h.iloc[-21:-1].max()
    high60 = t.h.iloc[-61:-1].max()
    low60 = t.l.iloc[-61:-1].min()
    position = (c - low60) / (high60 - low60).replace(0, np.nan)
    top = position >= 0.8
    recede = low / high60 - 1
    climb = (c > high20) & q.between(1.5, 2.5) & (wick <= body * 0.5) & (c > o)
    rising = (a > ma20.iloc[-2]) & (ma20.iloc[-2] <= ma20.iloc[-5] * 1.01)
    golden = (f >= b) & (ma5.iloc[-2] <= ma10.iloc[-2])
    near = (f / b).between(0.99, 1.01) & (f > ma5.iloc[-2])
    support = (c > o) | ((body / o) <= 0.005)
    touch = ((low / b).between(0.98, 1.01) & (c >= b)) | ((low / a).between(0.98, 1.01) & (c >= a))
    wash = ((h - low) / prev >= 0.08) & ((shadow >= body) | (body / o <= 0.005)) & (q < 1.5) & (c >= f)
    div = up & (height >= 4) & (q >= 1.5) & group & (seals.opens.fillna(-1).astype(float) > 0)
    prior_div = t.up.iloc[-2] & ((prior.opens.fillna(-1).astype(float) > 0) | (t.ratio.iloc[-2] >= 1.5))
    cross_ok = cross.iloc[-2] & (ma20.iloc[-2] >= ma20.iloc[-3]) & long_ok
    confirm = cross_ok & (c > prev) & (c > o) & (c > a) & (t.ratio.iloc[-2] > 1)
    bounce = (
        (ma5.iloc[-2] / ma20.iloc[-2]).between(1, 1.015)
        & (ma5.iloc[-3] > ma5.iloc[-2])
        & (f > ma5.iloc[-2])
        & long_ok
        & (t.ratio.iloc[-2] < 1)
    )
    ground = (
        (v <= t.volume.tail(10).min() * 1.15)
        & (shadow > body * 1.5)
        & (shadow >= prev * 0.01)
        & (c >= o)
    )
    engulf = (
        (t.volume.iloc[-2] <= t.volume.iloc[-11:-1].min() * 1.15)
        & ((prev / t.o.iloc[-2] - 1).abs() <= 0.01)
        & (t.ratio.iloc[-2] < 1)
        & (o <= np.maximum(prev, t.o.iloc[-2]))
        & (low >= t.l.iloc[-2] * 0.995)
        & (c > t.o.iloc[-2])
        & (c > prev)
        & (q > 1)
        & (c > o)
    )
    reversal = (t.l.iloc[-2] / t.h.iloc[-62:-2].max() - 1).between(-0.30, -0.15) & engulf
    pivot = (recede.between(-0.30, -0.15) & ground) | reversal
    retest = pd.Series(False, index=c.index)
    half = pd.Series(np.nan, index=c.index)
    for i in (4, 3, 2):
        ix = -1 - i
        mid = (t.c.iloc[ix] + t.o.iloc[ix]) / 2
        base = t.up.iloc[ix] & (t.c.iloc[ix] > t.o.iloc[ix])
        hold = t.l.iloc[ix + 1 : -1].min() >= mid
        quiet = (t.volume.iloc[ix + 1 : -1].max() < t.volume.iloc[ix]) & (
            (prev >= t.o.iloc[-2]) | ((prev / t.o.iloc[-2] - 1).abs() < 0.005)
        )
        trigger = (
            (c > f)
            & ((prev <= ma5.iloc[-2]) | (c > t.h.iloc[ix + 1 : -1].max()))
            & (v > t.volume.iloc[-2])
        )
        hit = base & hold & quiet & trigger & (low >= mid)
        half[(base & ~retest) | hit] = mid
        retest |= hit
    stair = t.pct.tail(5).lt(0).all() | (c / t.c.iloc[-6] - 1 < -0.10)
    arc, arc_stop = arc_75(t)
    # Count a separate prior run only, not the first days of today's streak.
    past = t.streak.iloc[-20:-2]
    earlier = np.arange(19, 1, -1)[:, None] > height.to_numpy()[None, :]
    had_height = past.where(earlier).max() >= 3
    flags = {
        "first": div,
        "weak": prior_div & gap.between(0.02, 0.05) & (c > o) & (q > 1) & group,
        "wave": rising & (golden | near) & (climb | wash),
        "pull": long_ok & (f >= b) & touch & support & (q < 0.8),
        "pivot": pivot & t.c.tail(61).notna().all(),
        "retest": retest & group,
        "old": old_return & group,
        "through": had_height & up & group & (height == stats["height"]),
        "break": climb & group,
        "520": confirm,
        "bounce": bounce,
        "stairs": stair,
        "arc": arc.ne(""),
    }
    modes = pd.DataFrame({k: val & valid for k, val in flags.items()})
    warning = pd.DataFrame(
        {
            "520 死叉": dead,
            "收盘跌破 MA20": (c < a) & (prev >= ma20.iloc[-2]),
            "跌破涨停阳半分位": (c < half) & (prev >= half),
            "强板次日开盘无溢价": (prior.opens == 0) & (old >= 1) & (gap <= 0),
            "高位放量滞涨": top & (q >= 1.5) & (pct <= 0.01),
            "上影超过实体两倍": (wick > 2 * body) & (wick > c * 0.02) & (q > 1.5),
            "跌破 MA5": (c < f) & (prev >= ma5.iloc[-2]),
            "跌破 MA10": (c < b) & (prev >= ma10.iloc[-2]),
            "高位缩量上涨": top & (q < 0.8) & (pct > 0),
            "失守 MA75": (c < ma75.iloc[-1]) & (prev >= ma75.iloc[-2]),
        }
    ).mul(valid, axis=0)

    def labels(table):
        return [[k for k, v in zip(table.columns, row) if v] for row in table.to_numpy()]

    rows = pd.DataFrame(
        {
            "close": c,
            "pct": pct,
            "q": q,
            "industry": sector,
            "height": height,
            "above": long_ok,
            "ma5": f,
            "ma10": b,
            "ma20": a,
            "ma75": ma75.iloc[-1],
            "gap": gap,
            "high20": high20,
            "low": low,
            "position": position,
            "half": half,
            "arc": arc,
            "arcStop": arc_stop,
            "pivotStop": np.where(reversal, t.l.iloc[-2], low) * 0.995,
            "launchHalf": (c + o) / 2,
            "stopLow": t.l.iloc[-2] * 0.95,
            "divLow": t.l.iloc[-2],
            "prevHeight": old,
            "valid": valid,
            "board": group,
            "amount": t.amount.iloc[-1],
            "ret5": c / t.c.iloc[-6] - 1,
            "firstTime": seals["first"],
            "opened": seals["opens"],
            "cap": seals["cap"],
            "sector": seals["sector"],
            "trading": t.trading.iloc[-1],
            "st": t.st.iloc[-1],
            "todayCross": cross.iloc[-1] & long_ok,
            "top": top,
            "weakTrend": (c < a) & ~long_ok,
            "drawdown": recede,
        }
    )
    rows["volumePrice"] = np.select(
        [
            (q >= 1) & (pct > 0.005),
            (q < 1) & (pct > 0.005),
            (q >= 1) & (pct < -0.005),
            (q < 1) & (pct < -0.005),
            q >= 1,
            q < 1,
        ],
        ["量增价涨", "量缩价涨", "量增价跌", "量缩价跌", "量增价平", "量缩价平"],
        default="待核验",
    )
    rows["stage"] = np.select(
        [
            top & (q > 1.5) & ((pct <= 0.01) | (wick > 2 * body)),
            wash,
            (f > b) & (b > a) & long_ok & (c >= f),
            (position <= 0.35) & (q < 1),
        ],
        ["派发风险", "震仓候选", "上行趋势", "低位整理"],
        default="形态待定",
    )
    rows["modes"] = labels(modes)
    rows["risks"] = labels(warning)
    return rows


def load_tape(store, run_id):
    """Use only the bars, names and optional observations pinned to this publication."""
    meta = store.meta(run_id)
    inputs = store.query("select payload from mentor_inputs where id=?", [meta.get("context_id")])
    ctx = (
        json.loads(inputs[0]["payload"])
        if inputs
        else {"industry": {}, "seals": {}, "previous": {}, "asof": None}
    )
    manifest = json.loads(store.query("select manifest from runs where id=?", [run_id])[0]["manifest"])
    with store.lock:
        bars = store.conn.execute(
            "select * exclude(hash) from bars where hash in (select unnest(?))", [manifest]
        ).df()
        names = (
            store.conn.execute("select code,name from signals where run_id=?", [run_id])
            .df()
            .set_index("code")
            .name
        )
    return Tape(bars, meta["date"]), ctx, names


@lru_cache(maxsize=3)
def analyze(store, run_id):
    t, ctx, names = load_tape(store, run_id)
    summary, extras = market(t, ctx, names)
    df = styles(t, extras, summary["stats"]).reindex(names.index)
    df["name"] = names
    df["code"] = df.index
    df = df.reset_index(drop=True).sort_values(
        ["height", "amount", "code"], ascending=[False, False, True]
    )
    rows = json.loads(df.to_json(orient="records", force_ascii=False, double_precision=8))
    lookup = {r["code"]: r for r in rows}
    buckets = {key: [r["code"] for r in rows if key in r["modes"]] for key in MODES}
    buckets["risk"] = [r["code"] for r in rows if r["risks"]]
    buckets["gainers"] = df[df.valid].nlargest(50, "pct").code.tolist()
    summary.update(
        mentor_version=MENTOR_VERSION,
        run_id=run_id,
        day=t.dates[-1],
        modes=[{"id": k, "title": title, "count": len(buckets[k])} for k, title in MODES.items()],
        risk_count=len(buckets["risk"]),
    )
    return summary, lookup, buckets
