"""Anonymous, dated public disclosures. No credentials or future return columns."""

import argparse
import gzip
import json
import re
import time
from datetime import date

import httpx
from filelock import FileLock

from .bao import RAW, now, read

EM = "https://datacenter-web.eastmoney.com/api/data/v1/get"
ZZ = "https://api.zizizaizai.com/v3/open/review/uplimit/reason"
REPORTS = {
    "list": "RPT_DAILYBILLBOARD_DETAILSNEW",
    "buy": "RPT_BILLBOARD_DAILYDETAILSBUY",
    "sell": "RPT_BILLBOARD_DAILYDETAILSSELL",
}
SOURCES = {"dragon": "东方财富 · 每日龙虎榜", "themes": "自在量化 · 涨停复盘归因"}


def report(client, day, kind):
    fields = "TRADE_DATE,SECUCODE,TRADE_ID,EXPLANATION,"
    fields += (
        "BILLBOARD_BUY_AMT,BILLBOARD_SELL_AMT,BILLBOARD_NET_AMT,DEAL_NET_RATIO"
        if kind == "list"
        else "OPERATEDEPT_NAME,BUY,SELL,NET"
    )
    params = {
        "reportName": REPORTS[kind],
        "columns": fields,
        "filter": f"(TRADE_DATE='{day}')",
        "pageSize": 500,
        "pageNumber": 1,
        "source": "WEB",
        "client": "WEB",
        "sortColumns": "TRADE_ID",
        "sortTypes": "1",
    }
    r = client.get(EM, params=params)
    r.raise_for_status()
    result = r.json().get("result") or {}
    rows = result.get("data") or []
    for page in range(2, min(20, int(result.get("pages", 1))) + 1):
        time.sleep(1.1)
        params["pageNumber"] = page
        response = client.get(EM, params=params)
        response.raise_for_status()
        part = response.json().get("result") or {}
        if part.get("count") != result["count"]:
            raise ValueError("榜单更新中，请稍后重试")
        rows.extend(part.get("data", []))
    if not rows or len(rows) != result.get("count") or any(t["TRADE_DATE"][:10] != day for t in rows):
        raise ValueError("榜单未发布、分页不全或日期异常")
    return rows


def dragon(client, day):
    rows = report(client, day, "list")
    lookup = {}
    for t in rows:
        key = (t["SECUCODE"], str(t["TRADE_ID"]))
        if key in lookup:
            raise ValueError("重复披露编号")
        lookup[key] = {
            "code": key[0],
            "id": key[1],
            "reason": t["EXPLANATION"],
            "buy": t["BILLBOARD_BUY_AMT"],
            "sell": t["BILLBOARD_SELL_AMT"],
            "net": t["BILLBOARD_NET_AMT"],
            "ratio": None if t["DEAL_NET_RATIO"] is None else t["DEAL_NET_RATIO"] / 100,
            "buyers": [],
            "sellers": [],
        }
    for side in ("buy", "sell"):
        time.sleep(1.1)
        for t in report(client, day, side):
            item = lookup.get((t["SECUCODE"], str(t["TRADE_ID"])))
            if item is not None:
                item[side + "ers"].append(
                    {"name": t["OPERATEDEPT_NAME"], "buy": t["BUY"], "sell": t["SELL"], "net": t["NET"]}
                )
    for item in lookup.values():
        for side in ("buy", "sell"):
            item[side + "ers"].sort(key=lambda x: -(x[side] or 0))
    return list(lookup.values())


def themes(client, day):
    r = client.get(ZZ, params={"date1": day}, headers={"sdk-key": "anonymous"})
    r.raise_for_status()
    body = r.json()
    if body.get("code") != 20000 or not body.get("data"):
        raise ValueError("暂无该日归因或访问受限")
    rows = {}
    for t in body["data"]:
        if t["date"] != day:
            raise ValueError("题材日期不一致")
        code = str(t["stock_code"]).zfill(6)
        reason = (t["reason"] or "").strip()
        title, _, detail = reason.partition("；")
        if not title or len(title) > 65 or not re.fullmatch(r"\d{6}", code):
            continue
        tags = list(
            dict.fromkeys(
                x.strip()
                for x in re.split(r"[+＋]", title)
                if 1 < len(x.strip()) <= 24 and "。" not in x
            )
        )
        if tags and code not in rows:
            rows[code] = {"code": code, "tags": tags, "detail": detail[:260]}
    if not rows:
        raise ValueError("归因字段为空")
    return list(rows.values())


def collect(days, kinds, progress=print, refresh=False):
    RAW.mkdir(exist_ok=True, parents=True)
    issues = []
    blocked = set()
    with FileLock(str(RAW / "intel.lock"), timeout=0), httpx.Client(timeout=12) as client:
        for d in sorted(days, reverse=True):
            day = date.fromisoformat(d).isoformat()
            for kind in kinds:
                path = RAW / f"{kind}-{day}.json.gz"
                if kind in blocked or (path.exists() and not refresh):
                    continue
                progress(f"更新 {day} {SOURCES[kind]}")
                try:
                    rows = (dragon if kind == "dragon" else themes)(client, day)
                    payload = {
                        "date": day,
                        "source": SOURCES[kind],
                        "fetched_at": now().isoformat(timespec="seconds"),
                        "rows": rows,
                    }
                    temp = path.with_suffix(".part")
                    with gzip.open(temp, "wt", encoding="utf8") as f:
                        json.dump(payload, f, ensure_ascii=False, allow_nan=False)
                    temp.replace(path)
                    progress(f"{day} {kind} · {len(rows)} 条")
                except (
                    httpx.HTTPError,
                    ValueError,
                    TypeError,
                    KeyError,
                    OSError,
                    AttributeError,
                ) as exc:
                    msg = f"{day} {SOURCES[kind]} 暂不可用 · {str(exc)[:86]}"
                    issues.append(msg)
                    progress(msg)
                    blocked.add(kind)
                time.sleep(2.2)
    return issues


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--days", type=int, default=10)
    p.add_argument("--end", required=True)
    p.add_argument("--window", type=int, default=110)
    args = p.parse_args()
    days = [d for d, t in read(RAW / f"dates-{args.end}-{args.window}.json.gz")["rows"] if t == "1"]
    collect(days[-args.days :], list(SOURCES))
