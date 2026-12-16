import hashlib
import json
import threading
from pathlib import Path

import duckdb
import pandas as pd

from .mentor import MENTOR_VERSION, context_for_date
from .providers.bao import DATA, now
from .quality import (
    MissingAdjustments,
    check_adjustments,
    frame,
    initials,
    normalize,
    raw,
    roster,
    stocks,
)
from .research import VERSION, evaluate


def digest(value):
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()[:24]


def records(cur):
    cols = [c[0] for c in cur.description]
    return [dict(zip(cols, v)) for v in cur.fetchall()]


def continuous_candles(rows):
    """Use the same observation-date scale as the mentor's signal prices."""
    output = []
    scale = 1.0
    next_pre = None
    for row in reversed(rows):
        if next_pre is not None:
            if not next_pre or not row["close"]:
                break
            scale *= next_pre / row["close"]
        next_pre = row["preclose"]
        output.append(
            {
                **row,
                **{
                    field: round(row[field] * scale, 6)
                    for field in ("open", "high", "low", "close", "preclose")
                    if row[field] is not None
                },
            }
        )
    return output[::-1]


class Store:
    def __init__(self, root=DATA):
        Path(root).mkdir(parents=True, exist_ok=True)
        self.conn = duckdb.connect(str(root / "xingpan.duckdb"))
        self.lock = threading.RLock()
        self.conn.execute("""
            SET threads=4;
            CREATE TABLE IF NOT EXISTS runs(
              id VARCHAR PRIMARY KEY, day VARCHAR, created VARCHAR, metadata VARCHAR, manifest VARCHAR);
            CREATE TABLE IF NOT EXISTS published(day VARCHAR PRIMARY KEY, id VARCHAR);
            CREATE TABLE IF NOT EXISTS mentor_inputs(id VARCHAR PRIMARY KEY, payload VARCHAR);
            CREATE TABLE IF NOT EXISTS mentor_rank(id VARCHAR PRIMARY KEY, version VARCHAR, payload VARCHAR);
            CREATE TABLE IF NOT EXISTS paper_books(id VARCHAR PRIMARY KEY, name VARCHAR, day VARCHAR,
                    revision INTEGER, payload VARCHAR, created TIMESTAMP);
            CREATE TABLE IF NOT EXISTS watchlist(code VARCHAR PRIMARY KEY, added VARCHAR);
            CREATE TABLE IF NOT EXISTS jobs(id VARCHAR PRIMARY KEY, status VARCHAR, message VARCHAR, updated VARCHAR);
            CREATE TABLE IF NOT EXISTS partitions(hash VARCHAR PRIMARY KEY, day VARCHAR, fetched_at VARCHAR);
            CREATE TABLE IF NOT EXISTS bars(
              hash VARCHAR, date VARCHAR, code VARCHAR, open DOUBLE, high DOUBLE, low DOUBLE,
              close DOUBLE, preclose DOUBLE, volume DOUBLE, amount DOUBLE, turn DOUBLE, pct DOUBLE,
              trading INTEGER, st INTEGER);
            CREATE TABLE IF NOT EXISTS signals(
              run_id VARCHAR, code VARCHAR, name VARCHAR, spell VARCHAR, close DOUBLE, pct DOUBLE,
              amount DOUBLE, turn DOUBLE, volume DOUBLE, trading INTEGER, st INTEGER, eligible BOOLEAN,
              q DOUBLE, score DOUBLE, n INTEGER, hits VARCHAR, details VARCHAR, trend VARCHAR);
        """)

    def query(self, sql, args=()):
        with self.lock:
            return records(self.conn.execute(sql, args))

    def meta(self, run_id=None, day=None):
        if run_id:
            rows = self.query("select metadata from runs where id=?", [run_id])
        else:
            rows = self.query(
                """select metadata from runs join published using(id)
                where (? is null or runs.day=?) order by runs.day desc limit 1""",
                [day, day],
            )
        if not rows:
            raise LookupError("暂无该日期的完整结果")
        return json.loads(rows[0]["metadata"])

    def history(self, day):
        rows = self.query(
            """select metadata from runs join published using(id)
           where runs.day<=? order by runs.day desc limit 60""",
            [day],
        )
        return [json.loads(r["metadata"]) for r in rows[::-1]]

    def candles(self, code, run_id, continuous=False):
        manifests = self.query("select manifest from runs where id=?", [run_id])
        if not manifests:
            raise LookupError("找不到该计算版本")
        hashes = json.loads(manifests[0]["manifest"])
        if not continuous:
            hashes = hashes[-61:]
        rows = self.query(
            """select date,open,high,low,close,preclose,volume,trading from bars
                   where code=? and hash in (select unnest(?)) order by date""",
            [code, hashes],
        )
        return continuous_candles(rows) if continuous else rows

    def recompute(self, meta, disabled, progress=print):
        run_id = meta["run_id"]
        manifest = json.loads(
            self.query("select manifest from runs where id=?", [run_id])[0]["manifest"]
        )
        with self.lock:
            panel = self.conn.execute(
                "select * exclude(hash) from bars where hash in (select unnest(?))", [manifest]
            ).df()
            names = (
                self.conn.execute("select code,name from signals where run_id=?", [run_id])
                .df()
                .set_index("code")
                .name
            )
        dates = sorted(panel.date.unique())
        bm = (
            {dates[-21]: 1, dates[-1]: 1 + meta["benchmark20"]}
            if meta["benchmark20"] is not None
            else {}
        )
        progress("按本地日线重新生成策略信号")
        report = evaluate(panel, dates, bm, disabled)
        return self.publish(report, names, manifest, meta.copy(), progress)

    def publish(self, report, names, manifest, meta, progress):
        s = report.summary
        day = s["date"]
        run_id = digest(
            [
                manifest,
                meta["roster_id"],
                meta.get("context_id"),
                MENTOR_VERSION,
                meta["index_trend"],
                s["benchmark20"],
                s["disabled"],
                VERSION,
            ]
        )
        meta.update(
            s,
            run_id=run_id,
            mentor_version=MENTOR_VERSION,
            trade_date=day,
            market_scope="沪深 A 股",
            coverage={"valid": len(report.stocks), "expected": len(names), "eligible": s["eligible"]},
        )
        with self.lock:
            exists = self.conn.execute("select id from runs where id=?", [run_id]).fetchone()
            if exists:
                self.conn.execute("insert or replace into published values (?,?)", [day, run_id])
                return run_id
        values = report.stocks.copy()
        values["run_id"] = run_id
        values["name"] = names
        values["spell"] = values.name.map(initials)
        values["details"] = pd.Series(
            json.loads(report.details.to_json(orient="index", double_precision=14))
        ).map(lambda v: json.dumps(v, ensure_ascii=False, separators=(",", ":")))
        values["trend"] = pd.Series(
            [json.dumps(v) for v in report.trends.round(3).to_numpy().tolist()],
            index=report.trends.index,
        )
        values = values.reset_index()
        progress(f"发布 {day} · {s['eligible']} 只进入研究池")
        with self.lock:
            db = self.conn
            db.begin()
            try:
                db.execute(
                    "insert into runs values (?,?,?,?,?)",
                    [
                        run_id,
                        day,
                        now().isoformat(),
                        json.dumps(meta, ensure_ascii=False),
                        json.dumps(manifest),
                    ],
                )
                db.register("input_rows", values)
                db.execute("insert into signals by name select * from input_rows")
                db.execute("insert or replace into published values (?,?)", [day, run_id])
                db.commit()
            except Exception:
                db.rollback()
                raise
            finally:
                db.unregister("input_rows")
        return run_id

    def partition(self, d, src, df):
        key = digest([src["columns"], src["rows"]])
        with self.lock:
            if not self.conn.execute("select 1 from partitions where hash=?", [key]).fetchone():
                db = self.conn
                db.begin()
                try:
                    db.execute("insert into partitions values (?,?,?)", [key, d, src["fetched_at"]])
                    db.execute("insert into bars select ?, * from df", [key])
                    db.commit()
                except Exception:
                    db.rollback()
                    raise
        return key

    def build(self, dates, days, publish=10, progress=print, *, repair_adjustments=None):
        if len(dates) < 61:
            raise ValueError("历史数据不足 61 个交易日")
        index = frame(raw(f"index-{dates[-1]}-{days}"))
        benchmark = dict(zip(index.date, index.close.astype(float)))
        basic = stocks(frame(raw("basic-" + dates[-1])))
        parts, hashes, names, times, events = {}, {}, {}, {}, {}
        count = min(publish, len(dates) - 60)
        for i, d in enumerate(dates):
            src = raw("bars-" + d)
            daily = normalize(src, d)
            events[d] = 0
            if i:
                previous = parts[dates[i - 1]]
                if abs(len(daily) - len(previous)) > max(10, len(previous) * 0.02):
                    raise ValueError(f"{d} 日线覆盖数量突变，拒绝发布")
                try:
                    events[d] = check_adjustments(previous, daily, raw("adjust-" + d))
                except MissingAdjustments:
                    if repair_adjustments is None:
                        raise
                    events[d] = repair_adjustments(previous, daily, progress)
            parts[d] = daily
            times[d] = src["fetched_at"]
            hashes[d] = self.partition(d, src, daily)
            if i >= len(dates) - count:
                names[d] = roster(raw("list-" + d), daily, basic)
            if i % 10 == 0:
                progress(f"核验历史行情 {i + 1}/{len(dates)}")
        result = []
        for i in range(len(dates) - count, len(dates)):
            d = dates[i]
            window = dates[max(0, i - 80) : i + 1]
            context = context_for_date(d, dates[i - 1])
            context_id = digest(context)
            self.query(
                "insert or ignore into mentor_inputs values (?,?)",
                [context_id, json.dumps(context, ensure_ascii=False)],
            )
            manifest = [hashes[x] for x in window]
            roster_id = digest(names[d].to_dict())
            index_trend = [benchmark.get(x) for x in window[-20:]]
            disabled = []
            try:
                existing = self.meta(day=d)
            except LookupError:
                existing = None
            if existing:
                disabled = (
                    existing["disabled"]
                    if existing["benchmark20"] is not None
                    else [k for k in existing["disabled"] if k != "momentum"]
                )
                stored = self.query("select manifest from runs where id=?", [existing["run_id"]])[0]
                if (
                    existing["version"] == VERSION
                    and existing.get("mentor_version") == MENTOR_VERSION
                    and existing.get("context_id") == context_id
                    and existing["roster_id"] == roster_id
                    and existing["index_trend"] == index_trend
                    and existing.get("index_base") == benchmark.get(window[-21])
                    and json.loads(stored["manifest"]) == manifest
                ):
                    progress(f"{d} 已核验，无变化")
                    result.append(existing["run_id"])
                    continue
            panel = pd.concat([parts[x] for x in window], ignore_index=True)
            report = evaluate(panel, window, benchmark, disabled)
            meta = {
                "as_of": times[d],
                "roster_id": roster_id,
                "adjustments": sum(events[x] for x in window[-60:]),
                "context_id": context_id,
                "source": "BaoStock 0.9.4",
                "warnings": []
                if report.summary["benchmark20"] is not None
                else ["沪深 300 基准缺失，相对动量已停用"],
                "reconstruction": True,
                "window_start": window[-61],
                "index_close": benchmark.get(d),
                "index_base": benchmark.get(window[-21]),
                "index_trend": index_trend,
            }
            result.append(self.publish(report, names[d], manifest, meta, progress))
        return result
