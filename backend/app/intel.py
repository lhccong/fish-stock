"""Join independent dated disclosures to the selected run, never to later prices."""

import re
from collections import Counter

from .mentor import analyze
from .quality import raw
from .storage import digest


def snapshot(kind, day):
    try:
        obj = raw(kind + "-" + day)
        if obj["date"] != day or not isinstance(obj["rows"], list):
            raise ValueError
        return obj["rows"], {
            "time": obj["fetched_at"],
            "source": obj["source"],
            "size": len(obj["rows"]),
            "id": digest(obj),
        }
    except (OSError, KeyError, ValueError, TypeError, EOFError):
        return [], None


def tags_of(item):
    return list(dict.fromkeys(re.split(r"[(（]", k)[0].strip() or k for k in item["tags"]))


def theme_history(timeline):
    history = []
    for point in timeline[-5:]:
        items, source = snapshot("themes", point["day"])
        upper = {x[:6] for x in point["upper_codes"]}
        matched = {}
        for item in items:
            if item["code"] in upper:
                matched.setdefault(item["code"], tags_of(item))
        counts = Counter(label for tags in matched.values() for label in tags)
        history.append(
            {
                "day": point["day"],
                "matched": len(matched),
                "up": len(upper),
                "counts": dict(counts) if source else None,
            }
        )
    return history


def group_themes(items, stocks):
    groups = {}
    matches = {}
    for t in items:
        c = t["code"]
        code = c + (".SH" if c.startswith("6") else ".SZ")
        if code in matches or code not in stocks or not stocks[code]["height"]:
            continue
        row = stocks[code]
        tags = tags_of(t)
        if not tags:
            continue
        matches[code] = tags
        stock = {k: row[k] for k in ("code", "name", "height", "pct", "amount", "firstTime", "opened")}
        stock.update(tags=t["tags"], detail=t["detail"])
        for tag in tags:
            groups.setdefault(tag, []).append(stock)
    result = []
    for label, members in groups.items():
        members.sort(key=lambda t: (-t["height"], t["firstTime"] or "999999", t["code"]))
        result.append(
            {
                "label": label,
                "count": len(members),
                "members": members,
                "height": members[0]["height"],
                "first": sum(t["height"] == 1 for t in members),
                "earliest": min((t["firstTime"] for t in members if t["firstTime"]), default=None),
                "amount": sum(t["amount"] or 0 for t in members),
            }
        )
    result.sort(key=lambda r: (-r["count"], -r["height"], -r["amount"], r["label"]))
    return result, matches


def intelligence(db, key):
    notes, stocks, _ = analyze(db, key)
    day = notes["day"]
    rows, dragon = snapshot("dragon", day)
    items, themes = snapshot("themes", day)
    groups, matches = group_themes(items, stocks)
    trades = []
    for t in rows:
        s = stocks.get(t["code"])
        if not s:
            continue
        trades.append(
            {
                **t,
                "name": s["name"],
                "pct": s["pct"],
                "close": s["close"],
                "tags": matches.get(t["code"], []),
            }
        )
    traded = {t["code"] for t in trades}
    for g in groups:
        for m in g["members"]:
            m["listed"] = m["code"] in traded
    return {
        "dragon": dragon,
        "themes": themes,
        "groups": groups,
        "rows": trades,
        "matched": len(matches),
        "up": notes["stats"]["up"],
        "distinct": len(traded),
        "history": theme_history(notes["timeline"]),
    }
