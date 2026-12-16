"""Validate raw exchange snapshots before publication."""

from functools import lru_cache

import pandas as pd
from pypinyin import Style, lazy_pinyin

from .providers.bao import RAW, read

FIELDS = [
    "date",
    "code",
    "open",
    "high",
    "low",
    "close",
    "preclose",
    "volume",
    "amount",
    "turn",
    "pct",
    "trading",
    "st",
]


def frame(src):
    return pd.DataFrame(src["rows"], columns=src["columns"])


def raw(key):
    return read(RAW / (key + ".json.gz"))


def stocks(df):
    # Exclude B shares, indices, CDRs (689xxx, 3098xx, 3099xx) and fund codes.
    df = df[
        df.code.str.fullmatch(
            r"sh\.(?:60\d{4}|688\d{3})|sz\.(?:00[0-3]\d{3}|30[0-8]\d{3}|309[0-7]\d{2})"
        )
    ].copy()
    df.code = df.code.str[3:] + "." + df.code.str[:2].str.upper()
    return df


@lru_cache(maxsize=20000)
def initials(name):
    return "".join(lazy_pinyin(name, style=Style.FIRST_LETTER)).upper()


def normalize(src, d):
    df = stocks(frame(src))
    if df.empty or not df.date.eq(d).all() or not df.adjustflag.eq("3").all():
        raise ValueError(f"{d} 行情缺失、日期或复权标记错误")
    if df.code.duplicated().any():
        raise ValueError(f"{d} 出现重复日线")
    df = df.rename(columns={"pctChg": "pct", "tradestatus": "trading", "isST": "st"})[FIELDS]
    for col in FIELDS[2:]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df[["turn", "pct"]] = df[["turn", "pct"]] / 100
    good = (
        (df.low > 0)
        & (df.high >= df.low)
        & df.open.between(df.low, df.high)
        & df.close.between(df.low, df.high)
    )
    good &= df.trading.isin([0, 1]) & df.st.isin([0, 1])
    good &= (df.trading == 0) | (
        (df.volume >= 0) & (df.amount >= 0) & (df.pct.notna() | (df.preclose == 0))
    )
    if not good.all():
        raise ValueError(f"{d} 价格或量额异常 {df[~good].code.tolist()[:8]}")
    return df


def roster(src, daily, basic=None):
    listing = stocks(frame(src))
    if listing.code.duplicated().any():
        raise ValueError("当日证券名单重复")
    if basic is not None:
        d = daily.date.iloc[0]
        meta = basic[basic.code.isin(listing.code)]
        invalid = meta[
            (meta.type != "1") | (meta.ipoDate > d) | ((meta.outDate != "") & (meta.outDate < d))
        ]
        if len(invalid):
            raise ValueError(f"{d} 证券类型或有效期异常 {invalid.code.tolist()[:5]}")
    diff = set(listing.code) ^ set(daily.code)
    if diff:
        raise ValueError(f"{daily.date.iloc[0]} 行情与应有证券不一致 {len(diff)} 条 {sorted(diff)[:8]}")
    compare = listing.merge(daily[["code", "trading"]], on="code")
    if not compare.tradeStatus.astype(int).eq(compare.trading).all():
        raise ValueError(f"{daily.date.iloc[0]} 交易状态不一致")
    return listing.set_index("code").code_name


class MissingAdjustments(ValueError):
    def __init__(self, day, codes):
        self.codes = sorted(codes)
        super().__init__(
            f"{day} 有 {len(codes)} 只股票昨收变动缺少除权记录（{'、'.join(self.codes[:5])}）。"
            "当日暂未通过核验，请稍后点击“更新数据”重试。"
        )


def check_adjustments(previous, daily, events):
    """An unexplained change in the pricing basis invalidates rolling signals."""
    day = daily.date.iloc[0]
    before = previous.set_index("code").close
    current = daily.set_index("code").preclose
    aligned = before.reindex(current.index)
    changed = current[(current > 0) & ((current - aligned).abs() > 0.00001)]
    if not len(changed):
        return 0
    data = stocks(frame(events)) if events["rows"] else None
    verified = set(data[data.dividOperateDate == day].code) if data is not None else set()
    unknown = set(changed.index) - verified
    if unknown:
        raise MissingAdjustments(day, unknown)
    return len(changed)


def check(d):
    daily = normalize(raw("bars-" + d), d)
    names = roster(raw("list-" + d), daily)
    return {
        "date": d,
        "expected": len(names),
        "rows": len(daily),
        "missing": 0,
        "duplicates": 0,
        "halt": int((daily.trading == 0).sum()),
        "st": int(daily.st.sum()),
    }
