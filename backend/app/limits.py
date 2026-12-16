"""Read-only price-limit ladders for a published close."""

import json
from functools import lru_cache

import numpy as np
import pandas as pd

from .intel import snapshot, tags_of
from .mentor import load_tape, seal_frame

VERSION = "limits-close-v1"
MAX_MISSES = 2
RUSH_PERCENT = 2


def board_record(hits, valid):
    """Count X hits in Y sessions separately from the unbroken streak ending today."""
    count = span = streak = misses = 0
    for days, (hit, good) in enumerate(zip(hits[::-1], valid[::-1]), start=1):
        if not good:
            break
        if not hit:
            misses += 1
            if misses > MAX_MISSES:
                break
            continue
        count += 1
        span = days
        if not misses:
            streak = days
    return count, span, streak


def classify(t, ctx, names):
    good = t.good.iloc[-1]
    upper = t.upper.iloc[-1]
    high = np.rint(t.high_raw.iloc[-1] * 100)
    last = np.rint(t.raw.iloc[-1] * 100)
    # Compare in fen, including at the exact rush threshold. A reseal belongs in "up".
    broken = good & high.eq(upper) & last.lt(upper)
    rush = good & high.lt(upper) & ((upper - last) * 100 <= last * RUSH_PERCENT)
    seals = seal_frame(ctx["seals"], t, -1)
    boards = {}
    for kind, mask in (
        ("up", t.up.iloc[-1]),
        ("down", t.down.iloc[-1]),
        ("broken", broken),
        ("rush", rush),
    ):
        rows = []
        for code in t.columns[mask]:
            count = span = streak = None
            if kind in ("up", "down"):
                hits = t.up if kind == "up" else t.down
                count, span, streak = board_record(hits[code].to_numpy(), t.good[code].to_numpy())
            first = seals.at[code, "first"] if kind == "up" else None
            opens = seals.at[code, "opens"] if kind == "up" else None
            rows.append(
                {
                    "code": code,
                    "name": names[code],
                    "close": float(t.raw.at[t.dates[-1], code]),
                    "pct": float(t.pct.at[t.dates[-1], code]),
                    "amount": float(t.amount.at[t.dates[-1], code]),
                    "industry": ctx["industry"].get(code),
                    "count": count,
                    "span": span,
                    "streak": streak,
                    "first": first if pd.notna(first) else None,
                    "opened": int(opens) if pd.notna(opens) else None,
                    "upper": float(upper[code]) / 100,
                    "distance": float((upper[code] - last[code]) / last[code]),
                }
            )
        boards[kind] = ranked(rows, kind)
    return boards


def ranked(rows, kind):
    if kind in ("up", "down"):
        return sorted(rows, key=lambda r: (-r["count"], r["first"] or "999999", -r["amount"], r["code"]))
    return sorted(rows, key=lambda r: (r["distance"], r["code"]))


@lru_cache(maxsize=1)
def _roster(store, run_id):
    """The next session is at least day six for stocks present in all five closing partitions."""
    hashes = json.loads(store.query("select manifest from runs where id=?", [run_id])[0]["manifest"])
    rows = store.query(
        """select code from signals where run_id=? and st=0 and code in (
          select code from bars where hash in (select unnest(?)) group by code having count(*)=5)""",
        [run_id, hashes[-5:]],
    )
    return {r["code"] for r in rows}


def live_members(store, run_id, kind, rows, total, previous):
    roster = _roster(store, run_id)
    valid = [r for r in rows if r["code"] in roster and "ST" not in r["name"].upper()]
    items = [r for r in valid if r.get("rush", True)]
    warnings = []
    if store.meta(run_id)["date"] != previous:
        warnings.append("本地名单早于上一交易日，请更新收盘数据")
    if total != len(valid):
        warnings.append(f"{total - len(valid)} 只不在有效名单或报价已过期")
    return {
        "items": ranked(items, kind),
        "coverage": {"expected": total, "valid": len(valid)},
        "warnings": warnings,
        "rush_percent": RUSH_PERCENT,
    }


@lru_cache(maxsize=3)
def _daily(store, run_id):
    tape, ctx, names = load_tape(store, run_id)
    return tape.dates[-1], int(tape.good.iloc[-1].sum()), classify(tape, ctx, names)


def limit_board(store, run_id):
    day, sample, boards = _daily(store, run_id)
    # Theme snapshots can be added or revised independently of the close. Never mutate cached rows.
    items, source = snapshot("themes", day)
    themes = {item["code"]: tags_of(item) for item in items}
    up = [{**row, "tags": themes.get(row["code"][:6], [])} for row in boards["up"]]
    return {
        "version": VERSION,
        "max_misses": MAX_MISSES,
        "rush_percent": RUSH_PERCENT,
        "sample": sample,
        "themes": source,
        "boards": {**boards, "up": up},
    }
