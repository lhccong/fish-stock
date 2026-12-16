"""Serial BaoStock collection with atomic per-session snapshots."""

import argparse
import gzip
import json
import os
import socket
import time
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import baostock as bs
from baostock.common import context as bs_context
from filelock import FileLock

DATA = Path(os.environ.get("XINGPAN_DATA", Path(__file__).resolve().parents[3] / "data")).resolve()
RAW = DATA / "raw"
TZ = ZoneInfo("Asia/Shanghai")


def now():
    return datetime.now(TZ)


def read(path):
    with gzip.open(path, "rt", encoding="utf8") as f:
        return json.load(f)


def request(key, api, *args, allow_empty=False, **kwargs):
    for attempt in range(3):
        try:
            result = api(*args, **kwargs)
            rows = []
            while result.error_code == "0" and result.next():
                rows.append(result.get_row_data())
            if result.error_code == "10001011":
                raise PermissionError("BaoStock 限流，已暂停采集")
            if result.error_code != "0":
                raise RuntimeError(f"{key} {result.error_code} {result.error_msg}")
            if not rows and not allow_empty:
                raise ValueError(f"{key} 暂无数据，稍后再试")
            return {
                "source": "BaoStock 0.9.4",
                "api": api.__name__,
                "fetched_at": now().isoformat(timespec="seconds"),
                "columns": result.fields,
                "rows": rows,
            }
        except (RuntimeError, ConnectionError, TimeoutError):
            if attempt == 2:
                raise
            time.sleep(2 ** (attempt + 1))
            bs.logout()
            login()


def save(path, obj):
    temp = path.with_suffix(".part")
    with gzip.open(temp, "wt", encoding="utf8", compresslevel=3) as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
    temp.replace(path)


def fetch(key, api, *args, refresh=False, **kwargs):
    path = RAW / (key + ".json.gz")
    if path.exists() and not refresh:
        return read(path)
    obj = request(key, api, *args, **kwargs)
    save(path, obj)
    return obj


def login():
    status = bs.login()
    if status.error_code != "0":
        raise RuntimeError(f"BaoStock 登录失败 {status.error_code} {status.error_msg}")
    bs_context.default_socket.settimeout(45)


@contextmanager
def session():
    RAW.mkdir(parents=True, exist_ok=True)
    with FileLock(str(DATA / "baostock.lock"), timeout=0):
        login()
        try:
            yield
        finally:
            bs.logout()


def cutoff():
    local = now()
    return local.date() if local.hour >= 15 else local.date() - timedelta(days=1)


def download(end=None, days=90, publish=10, progress=print, refresh=False):
    end = end or cutoff()
    if end > cutoff() or not 1 <= days <= 250:
        raise ValueError("请选择已经收盘的日期和 1 至 250 个交易日")
    with session():
        start = (end - timedelta(days=days * 2 + 25)).isoformat()
        cal = fetch(f"dates-{end}-{days}", bs.query_trade_dates, start, end.isoformat())
        dates = [d for d, t in cal["rows"] if t == "1"][-days:]
        if not dates:
            raise ValueError("未获取到有效交易日")
        last = dates[-1]
        progress(f"交易日历已就绪，截至 {last}")
        fetch(
            f"index-{last}-{days}",
            bs.query_history_k_data_plus,
            "sh.000300",
            "date,code,open,high,low,close,preclose,volume,amount,pctChg",
            start_date=dates[0],
            end_date=last,
            frequency="d",
            adjustflag="3",
            refresh=refresh,
        )
        for i, d in enumerate(reversed(dates)):
            redo = refresh and i == 0
            listing = None
            if i < publish:
                listing = fetch("list-" + d, bs.query_all_stock, day=d, refresh=redo)
            result = fetch("bars-" + d, bs.query_daily_history_k_AStock, date=d, refresh=redo)
            if listing:
                result = repair(d, listing, result, progress)
            fetch("adjust-" + d, bs.query_daily_adjust_factor, date=d, allow_empty=True, refresh=redo)
            progress(f"{i + 1}/{len(dates)} · {d} · {len(result['rows'])} 条")
        fetch("basic-" + last, bs.query_stock_basic, refresh=refresh)
        # Industry classifications are weekly. Never substitute a later observation.
        for d in dates[-publish:]:
            if (RAW / f"industry-{d}.json.gz").exists():
                continue
            try:
                progress(f"获取 {d} 行业分类")
                fetch("industry-" + d, bs.query_stock_industry, date=d)
            except (ValueError, RuntimeError, PermissionError, ConnectionError):
                progress("行业数据暂不可用，保留其他收盘分析")
                break
        return dates


def repair(day, listing, bars, progress):
    """Repair small holes only, preserving the original provider and raw scale."""
    from ..quality import frame, normalize, roster, stocks

    codes = set(stocks(frame(listing)).code)
    missing = codes - set(stocks(frame(bars)).code)
    if not missing or len(missing) > 8:
        return bars
    for code in sorted(missing):
        progress(f"{day} 正在补齐 {code}")
        symbol = code[-2:].lower() + "." + code[:6]
        patch = fetch(
            f"patch-{day}-{code}",
            bs.query_history_k_data_plus,
            symbol,
            ",".join(bars["columns"]),
            start_date=day,
            end_date=day,
            frequency="d",
            adjustflag="3",
        )
        if patch["columns"] != bars["columns"]:
            raise ValueError("补数接口字段变化，请检查数据源")
        bars["rows"].extend(patch["rows"])
    roster(listing, normalize(bars, day))
    bars["repaired"] = sorted(missing)
    save(RAW / f"bars-{day}.json.gz", bars)
    return bars


def repair_adjustments(previous, daily, progress):
    """Daily factors can arrive later than the price file. Only replace a verified snapshot."""
    from ..quality import MissingAdjustments, check_adjustments

    day = daily.date.iloc[0]
    key = "adjust-" + day
    progress(f"{day} 除权记录不全，正在向 BaoStock 复查")
    with session():
        events = request(key, bs.query_daily_adjust_factor, date=day, allow_empty=True)
        columns = events["columns"]
        if not {"code", "dividOperateDate"}.issubset(columns):
            raise ValueError(f"{day} 除权接口字段变化")
        code_col, date_col = columns.index("code"), columns.index("dividOperateDate")
        if any(row[date_col] != day for row in events["rows"]):
            raise ValueError(f"{day} 除权记录日期不一致")
        try:
            count = check_adjustments(previous, daily, events)
        except MissingAdjustments as missing:
            if len(missing.codes) > 8:
                raise
            for code in missing.codes:
                symbol = code[-2:].lower() + "." + code[:6]
                patch = request(
                    key, bs.query_adjust_factor, symbol, start_date=day, end_date=day, allow_empty=True
                )
                if not patch["rows"]:
                    raise
                if (
                    patch["columns"] != columns
                    or len(patch["rows"]) != 1
                    or patch["rows"][0][code_col] != symbol
                    or patch["rows"][0][date_col] != day
                ):
                    raise ValueError(f"{day} {code} 单股除权记录不匹配")
                events["rows"].extend(patch["rows"])
            events["repaired"] = missing.codes
            events["repair_api"] = patch["api"]
            events["repaired_at"] = patch["fetched_at"]
            count = check_adjustments(previous, daily, events)
        save(RAW / (key + ".json.gz"), events)
        return count


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--days", type=int, default=90)
    p.add_argument("--end", type=date.fromisoformat)
    p.add_argument("--publish", type=int, default=10)
    a = p.parse_args()
    socket.setdefaulttimeout(40)
    download(a.end, a.days, a.publish)
