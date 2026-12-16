"""Ephemeral display jobs. Quotes never enter a research run or a closing partition."""

from datetime import datetime, time, timedelta
from threading import Lock
from typing import Annotated, Literal
from uuid import uuid4

import httpx
from fastapi import BackgroundTasks, HTTPException
from filelock import Timeout
from pydantic import BaseModel, Field

from . import preopen, tail
from .limits import RUSH_PERCENT, live_members
from .providers import bao, limit_pools, tencent

VERSION = "tencent-live-v2"
POOL_VERSION = "limits-live-v1"
POOL_INTERVAL = 10
Code = Annotated[str, Field(pattern=r"^(?:(?:60|68)[0-9]{4}\.SH|(?:00|30)[0-9]{4}\.SZ)$")]


class LiveRequest(BaseModel):
    run_id: str
    codes: list[Code] = Field(min_length=1, max_length=20)
    minutes: bool = False
    timeline: bool = False


class LimitRequest(BaseModel):
    run_id: str
    kind: Literal["up", "down", "broken", "rush"]


class PreopenRequest(BaseModel):
    run_id: str
    kind: Literal["sectors", "auction"]


class TailRequest(BaseModel):
    run_id: str
    cursor: str | None = Field(default=None, pattern="^[a-f0-9]{32}$")


def calendar_days(day, obj):
    expected = [(day - timedelta(days=i)).isoformat() for i in range(20, -1, -1)]
    if (
        obj["columns"] != ["calendar_date", "is_trading_day"]
        or [d for d, _ in obj["rows"]] != expected
        or any(v not in ("0", "1") for _, v in obj["rows"])
    ):
        raise ValueError("日历不完整")
    dates = [d for d, flag in obj["rows"] if flag == "1"]
    return day.isoformat() in dates, max((d for d in dates if d < day.isoformat()), default=None)


def calendar(day):
    key = f"live-calendar-{day}"
    path = bao.RAW / (key + ".json.gz")
    if path.exists():
        return calendar_days(day, bao.read(path))
    with bao.session():
        obj = bao.request(
            key, bao.bs.query_trade_dates, (day - timedelta(days=20)).isoformat(), day.isoformat()
        )
        result = calendar_days(day, obj)
        bao.save(path, obj)
        return result


def local_calendar(day):
    if day.weekday() >= 5:
        return False, None
    for path in [bao.RAW / f"live-calendar-{day}.json.gz", *bao.RAW.glob(f"dates-{day}-*.json.gz")]:
        if not path.exists():
            continue
        try:
            obj = bao.read(path)
            return calendar_days(day, {**obj, "rows": obj["rows"][-21:]})
        except (OSError, EOFError, KeyError, TypeError, ValueError):
            continue
    return None, None


def today_status(at, published):
    """Local only. A weekday alone does not establish that the exchange is open."""
    if at.date().isoformat() in published:
        return "published"
    trading, _ = local_calendar(at.date())
    if trading is None:
        return "unknown"
    if not trading:
        return "holiday"
    return "before_close" if at.hour < 15 else "pending"


def period(at):
    if at.weekday() >= 5:
        return "holiday", time(9, 30)
    t = at.time()
    if t < time(9, 30):
        return "before", time(9, 30)
    if t < time(11, 30):
        return "open", time(11, 30)
    if t < time(13):
        return "lunch", time(13)
    if t < time(15):
        return "open", time(15)
    return "closed", time(9, 30)


def seconds_until(at, boundary):
    target = datetime.combine(at.date(), boundary, bao.TZ)
    if at >= target:
        target += timedelta(days=1)
    return max(1, int((target - at).total_seconds() + 0.999))


class LiveFeed:
    def __init__(self, jobs):
        self.jobs = jobs
        self.lock = Lock()
        self.tasks = {}
        self.blocked = {}
        self.next_fetch = {}
        self.scan = None

    def start(self, body: LiveRequest, background: BackgroundTasks):
        codes = sorted(set(body.codes))
        if body.minutes and body.timeline:
            raise HTTPException(422, "请单独选择分时走势或分钟 K 线")
        if len(codes) != len(body.codes) or ((body.minutes or body.timeline) and len(codes) != 1):
            raise HTTPException(422, "请去除重复股票，分时和分钟图仅限单只股票")
        db = self.jobs.db
        count = db.query(
            "select count(*) n from signals where run_id=? and code in (select unnest(?))",
            [body.run_id, codes],
        )[0]["n"]
        if count != len(codes):
            raise HTTPException(422, "仅支持本地最新名单中的沪深 A 股")
        return self.enqueue(body, background, (codes, body.minutes, body.timeline))

    def start_limits(self, body: LimitRequest, background: BackgroundTasks):
        return self.enqueue(body, background, ("limits", body.kind))

    def start_tail(self, body: TailRequest, background: BackgroundTasks):
        return self.enqueue(body, background, ("tail", body.cursor))

    def start_calendar(self, background: BackgroundTasks):
        # A calendar-only task has no associated close, codes or quote provider.
        return self.enqueue(None, background, ("calendar",))

    def enqueue(self, body, background, params):
        if isinstance(body, PreopenRequest):
            self.jobs.db.meta(body.run_id)
        elif body is not None and self.jobs.db.meta()["run_id"] != body.run_id:
            raise HTTPException(409, "请切换到最新收盘结果查看盘中行情")
        at = bao.now()
        session = tail.in_window(at) if isinstance(body, TailRequest) else period(at)
        if isinstance(body, PreopenRequest):
            session = preopen.phase(at)
        signature = (at.date(), session, body.run_id if body else None, params)
        interval = POOL_INTERVAL if isinstance(body, LimitRequest) else 5
        with self.lock:
            for key, (query, created, result) in reversed(self.tasks.items()):
                if query == signature and (
                    result is None
                    or (at - created).total_seconds() < min(interval, result["retry_after"])
                ):
                    return {"id": key}
            if len(self.tasks) >= 16:
                done = next((k for k, (_, _, r) in self.tasks.items() if r is not None), None)
                if not done:
                    raise HTTPException(429, "盘中请求过多，请稍候")
                del self.tasks[done]
            key = uuid4().hex
            self.tasks[key] = (signature, at, None)
        background.add_task(self.collect, key, body)
        return {"id": key}

    def get(self, key):
        with self.lock:
            if key not in self.tasks:
                raise LookupError("盘中快照已过期")
            return self.tasks[key][2] or {"status": "running"}

    def collect(self, key, body):
        at = bao.now()
        state, boundary = period(at)
        pool = isinstance(body, LimitRequest)
        result = {
            "status": state,
            "trade_date": at.date().isoformat(),
            "previous_date": None,
            "as_of": at.isoformat(timespec="seconds"),
            "source": "腾讯证券",
            "version": VERSION,
            "run_id": body.run_id if body else None,
            "market_scope": "沪深 A 股 · 当前请求",
            "retry_after": seconds_until(at, boundary),
            "coverage": {
                "valid": 0,
                "expected": len(body.codes) if isinstance(body, LiveRequest) else 0,
            },
            "warnings": [],
        }
        if body is None:
            result.update(source="BaoStock", version="calendar-v1", market_scope="沪深交易日历")
        elif isinstance(body, PreopenRequest):
            final = body.kind == "auction" and preopen.phase(at) == "final"
            result.update(
                version=preopen.VERSION,
                source="腾讯证券" if final else "自在量化",
                market_scope=preopen.SCOPE,
            )
        elif isinstance(body, TailRequest):
            result.update(version=tail.VERSION, market_scope="沪深 A 股 · 尾盘初筛池", items=[])
            if state != "holiday" and at.time() < tail.START:
                state = "before"
                result.update(status=state, retry_after=seconds_until(at, tail.START))
        elif pool:
            rush = body.kind == "rush"
            result.update(
                source="新浪财经" if rush else "东方财富",
                market_scope="沪深 A 股 · 涨幅榜前 80 名内" if rush else "沪深 A 股 · 当日股池",
                version=POOL_VERSION,
                kind=body.kind,
                items=[],
            )
        else:
            result.update(quotes={}, missing={}, minutes=[], timeline=[])
        try:
            if state == "open" or (
                state != "holiday" and (body is None or isinstance(body, PreopenRequest))
            ):
                if self.jobs.active or not self.jobs.collection.acquire(blocking=False):
                    result.update(status="busy", retry_after=3)
                else:
                    try:
                        self.refresh(body, at, result)
                    finally:
                        self.jobs.collection.release()
        except Exception:  # noqa: BLE001 - always resolve the polling job, even on an SDK failure
            result.update(status="error", warnings=["盘中服务异常，稍后重试"], retry_after=30)
        finally:
            with self.lock:
                signature, created, _ = self.tasks[key]
                self.tasks[key] = (signature, created, result)

    def tail_batch(self, body, at, previous, result):
        # Continuations are explicit so a hidden or closed page cannot run a sweep.
        meta = self.jobs.db.meta()
        if previous != meta["trade_date"] or body.run_id != meta["run_id"]:
            result.update(status="error", warnings=["请先更新至上一交易日的完整收盘结果"])
            return
        if not body.cursor:
            self.scan = tail.Scan(self.jobs.db, body.run_id, at)
        scan = self.scan
        if (
            not scan
            or scan.cursor != body.cursor
            or scan.run_id != body.run_id
            or scan.start.date() != at.date()
        ):
            result.update(status="error", warnings=["本轮筛选已过期，请重新开始"])
            return
        if not scan.sample:
            result.update(status="error", warnings=["缺少连续 20 日有效成交样本"])
            return
        now = bao.now()
        if not tail.in_window(now) or now.date() != at.date():
            result.update(status="closed")
            return
        codes, minutes = scan.request(now)
        if codes:
            self.next_fetch[result["source"]] = now + timedelta(seconds=2)
            data = tencent.fetch(codes, minutes, bao.now)
            now = bao.now()
            if not tail.in_window(now) or now.date() != at.date():
                result.update(status="closed", as_of=now.isoformat(timespec="seconds"))
                return
            scan.accept(codes, minutes, data, now)
        scan.cursor = uuid4().hex if scan.remaining or scan.pending else None
        result.update(
            scan.report(),
            cursor=scan.cursor,
            retry_after=2,
            as_of=now.isoformat(timespec="seconds"),
        )
        if not scan.cursor:
            if scan.pool and not result["coverage"]["valid"]:
                result.update(status="error", warnings=["尾盘报价或分时均未通过校验"])
            elif result["missing_count"]:
                result["warnings"].append("部分行情缺失，仅统计已核实的股票")
            self.scan = None

    def refresh(self, body, at, result):
        source = result["source"]
        if (
            isinstance(body, PreopenRequest)
            and body.kind == "auction"
            and preopen.phase(at) not in ("indicative", "final")
        ):
            result.update(
                status="error", warnings=["仅在 09:20 至 09:30 采集竞价，开盘后只读取已有快照"]
            )
            return
        if at.date() in (self.blocked.get(source), self.blocked.get("calendar")):
            result.update(status="limited", retry_after=seconds_until(at, time(9, 30)))
            return
        next_fetch = max(self.next_fetch.get(source, at), self.next_fetch.get("calendar", at))
        if at < next_fetch:
            wait = int((next_fetch - at).total_seconds()) + 1
            result.update(status="busy", retry_after=min(wait, result["retry_after"]))
            return
        try:
            trading, previous = calendar(at.date())
        except PermissionError:
            self.blocked["calendar"] = at.date()
            result.update(
                status="limited",
                warnings=["交易日历访问受限"],
                retry_after=seconds_until(at, time(9, 30)),
            )
            return
        except Timeout:
            result.update(status="busy", retry_after=5)
            return
        except (OSError, RuntimeError, ValueError, IndexError, TypeError, KeyError):
            self.next_fetch["calendar"] = at + timedelta(seconds=60)
            result.update(status="error", warnings=["交易日历不可用，已暂停报价"], retry_after=60)
            return
        if body is None:
            result.update(status="trading" if trading else "holiday", previous_date=previous)
            return
        if not trading:
            result.update(status="holiday", retry_after=seconds_until(at, time(9, 30)))
            return
        if period(bao.now()) != period(at):
            result.update(status="busy", retry_after=1)
            return
        result["previous_date"] = previous
        pool = isinstance(body, LimitRequest)
        try:
            if isinstance(body, PreopenRequest):
                interval = 65 if body.kind == "auction" and source == "自在量化" else 10
                self.next_fetch[source] = bao.now() + timedelta(seconds=interval)
                result.update(preopen.collect(self.jobs.db, body, at, previous))
                self.next_fetch[source] = bao.now() + timedelta(
                    seconds=2 if source == "腾讯证券" else interval
                )
                return
            if isinstance(body, TailRequest):
                self.tail_batch(body, at, previous, result)
                return
            self.next_fetch[source] = bao.now() + timedelta(seconds=2)
            if pool:
                rows, total = limit_pools.fetch(body.kind, bao.now, RUSH_PERCENT)
                snapshot = live_members(self.jobs.db, body.run_id, body.kind, rows, total, previous)
            else:
                snapshot = tencent.fetch(body.codes, body.minutes, bao.now, timeline=body.timeline)
        except PermissionError:
            self.blocked[source] = at.date()
            result.update(status="limited", retry_after=seconds_until(at, time(9, 30)))
        except (
            httpx.HTTPError,
            ValueError,
            KeyError,
            TypeError,
            IndexError,
            AttributeError,
            OverflowError,
        ) as exc:
            delay = (
                65
                if isinstance(body, PreopenRequest) and body.kind == "auction" and source == "自在量化"
                else 30
            )
            self.next_fetch[source] = bao.now() + timedelta(seconds=delay)
            message = f"{source}行情不可用，稍后重试"
            if isinstance(body, PreopenRequest) and isinstance(exc, preopen.MorningError):
                message = str(exc)
            if isinstance(exc, tail.MissingBenchmark):
                message = "沪深 300 分时不可用，无法确认入选"
            result.update(status="error", warnings=[message], retry_after=delay)
        else:
            end = bao.now()
            state, boundary = period(end)
            if state != "open" or end.date() != at.date():
                result.update(status=state, retry_after=seconds_until(end, boundary))
                return
            result.update(snapshot, as_of=end.isoformat(timespec="seconds"))
            if not pool:
                result["coverage"]["valid"] = len(snapshot["quotes"])
            result["retry_after"] = min(POOL_INTERVAL if pool else 5, seconds_until(end, boundary))
