import json
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import lab, preopen, tail
from .intel import intelligence
from .jobs import Jobs
from .limits import limit_board
from .live import (
    Code,
    LimitRequest,
    LiveFeed,
    LiveRequest,
    PreopenRequest,
    TailRequest,
    local_calendar,
    today_status,
)
from .mentor import analyze
from .providers import bao
from .research import FACTORS, RULES
from .storage import Store
from .trading import Costs, Instruction, TestPlan


@asynccontextmanager
async def lifespan(app):
    app.state.db = Store()
    app.state.jobs = Jobs(app.state.db)
    app.state.live = LiveFeed(app.state.jobs)
    yield
    if not app.state.jobs.active:
        app.state.db.conn.close()


app = FastAPI(title="星盘研选", lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])
api = APIRouter(prefix="/api/v1")


@app.middleware("http")
async def restrict_write(request: Request, call_next):
    if request.method not in {"GET", "HEAD", "OPTIONS"} and request.headers.get("x-xingpan") != "local":
        return JSONResponse({"detail": "只接受本地工作台请求"}, status_code=403)
    return await call_next(request)


@app.exception_handler(LookupError)
async def missing(request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=404)


def db():
    return app.state.db


def envelope(m):
    return {k: m[k] for k in ("trade_date", "run_id", "as_of", "market_scope", "coverage", "warnings")}


def strategies(meta):
    return [
        {
            "id": k,
            "title": v[0],
            "desc": v[1],
            "count": meta["counts"][k],
            "enabled": k not in meta["disabled"],
        }
        for k, v in RULES.items()
    ]


def unpack(row):
    row["hits"] = row["hits"].split(",") if row["hits"] else []
    row["trend"] = json.loads(row["trend"] or "[]")
    if "details" in row:
        row["details"] = json.loads(row["details"] or "{}")
    return row


@api.get("/calendar")
def calendar():
    at = bao.now()
    dates = [r["day"] for r in db().query("select day from published order by day")]
    return {
        "dates": dates,
        "as_of": at.isoformat(),
        "today": at.date().isoformat(),
        "today_status": today_status(at, dates),
        "job": app.state.jobs.active,
        "last_job": next(iter(db().query("select * from jobs order by updated desc limit 1")), None),
    }


@api.post("/calendar/today", status_code=202)
def verify_today(background: BackgroundTasks):
    return app.state.live.start_calendar(background)


@api.post("/market/live", status_code=202)
def live_start(body: LiveRequest, background: BackgroundTasks):
    return app.state.live.start(body, background)


@api.get("/market/live/{key}")
def live_result(key: str):
    return app.state.live.get(key)


@api.get("/market/overview")
def overview(date: str | None = None, run_id: str | None = None):
    meta = db().meta(run_id, date)
    history = db().history(meta["date"])
    if history and history[-1]["date"] == meta["date"]:
        history[-1] = meta
    return {**meta, "history": history, "strategies": strategies(meta), "factors": FACTORS}


@api.get("/market/limits")
def limits(run_id: str = Query(min_length=1)):
    return {**envelope(db().meta(run_id)), **checked(limit_board, run_id)}


@api.get("/market/preopen")
def preopen_screen(run_id: str = Query(min_length=1)):
    at = bao.now()
    return checked(preopen.screen, run_id, at, *local_calendar(at.date()))


@api.post("/market/preopen", status_code=202)
def preopen_start(body: PreopenRequest, background: BackgroundTasks):
    return app.state.live.enqueue(body, background, ("preopen", body.kind))


@api.post("/market/limits/live", status_code=202)
def limit_start(body: LimitRequest, background: BackgroundTasks):
    return app.state.live.start_limits(body, background)


@api.post("/market/tail", status_code=202)
def tail_start(body: TailRequest, background: BackgroundTasks):
    return app.state.live.start_tail(body, background)


@api.get("/market/tail/exit")
def tail_exit(entry: date, code: Code):
    review = tail.next_open(db(), entry.isoformat(), code)
    meta = db().meta(review.get("exit_run_id"))
    if not review["exit_date"] and entry.isoformat() >= meta["trade_date"]:
        day = bao.now().date()
        trading, previous = local_calendar(day)
        if trading and previous == entry.isoformat():
            review.update(exit_date=day.isoformat(), reason="今日为退出观察日，收盘发布后复核开盘价")
    return {**envelope(meta), "entry": entry, "code": code, **review}


@api.get("/mentors/yeren")
def mentor_overview(run_id: str):
    summary, _, _ = analyze(db(), run_id)
    return {**envelope(db().meta(run_id)), **summary}


@api.get("/mentors/yeren/screen")
def mentor_stocks(run_id: str, mode: str = "first", page: int = Query(1, ge=1), code: str | None = None):
    _, stocks, modes = analyze(db(), run_id)
    if code:
        if code not in stocks:
            raise HTTPException(404, "当日没有该股票")
        keys = [code]
    elif mode == "watch":
        keys = [c for c in favorites()["codes"] if c in stocks]
    elif mode in modes:
        keys = modes[mode]
    else:
        raise HTTPException(422, "无此笔记筛选")
    return {
        **envelope(db().meta(run_id)),
        "items": [stocks[k] for k in keys[(page - 1) * 12 : page * 12]],
        "total": len(keys),
    }


@api.get("/strategies")
def list_rules(run_id: str):
    m = db().meta(run_id)
    return {**envelope(m), "items": strategies(m)}


@api.get("/signals")
def signals(
    run_id: str,
    strategy: str = "consensus",
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    sort: str = "default",
    desc: bool = True,
    market: str = "",
    q: str = Query("", max_length=40),
):
    m = db().meta(run_id)
    where = ["run_id=?"]
    args = [run_id]
    if strategy in RULES:
        where.append("list_contains(string_split(hits,','),?)")
        args.append(strategy)
    elif strategy == "consensus":
        where.append("n>=2")
    elif strategy == "watch":
        where.append("code in (select code from watchlist)")
    elif strategy == "all":
        pass
    else:
        raise HTTPException(422, "策略不存在")
    if market in ("SH", "SZ"):
        where.append("ends_with(code,?)")
        args.append("." + market)
    if q.strip():
        where.append("contains(upper(code||name||spell),?)")
        args.append(q.strip().upper())
    order = (
        "n desc, score desc nulls last, code"
        if strategy == "consensus"
        else "score desc nulls last, code"
    )
    if sort in ("code", "close", "pct", "amount", "q", "score", "n", "turn"):
        order = sort + (" desc" if desc else " asc") + " nulls last, code"
    sql = " from signals where " + " and ".join(where)
    count = db().query("select count(*) as total" + sql, args)[0]["total"]
    rows = db().query(
        "select * exclude(details,spell)" + sql + " order by " + order + " limit ? offset ?",
        args + [size, (page - 1) * size],
    )
    return {**envelope(m), "items": [unpack(r) for r in rows], "total": count, "page": page}


@api.get("/stocks/search")
def search(q: str = Query("", max_length=40), run_id: str | None = None):
    m = db().meta(run_id)
    key = q.strip().upper()
    items = db().query(
        """select code,name,spell,close,pct from signals where run_id=?
            and contains(upper(code||name||spell),?) order by starts_with(code,?) desc, n desc, code limit 15""",
        [m["run_id"], key, key],
    )
    return {**envelope(m), "items": items}


@api.get("/stocks/{code}/bars")
def bars(code: str, run_id: str):
    m = db().meta(run_id)
    return {**envelope(m), "items": db().candles(code, run_id)}


@api.get("/signals/{code}")
def detail(code: str, run_id: str, continuous: bool = False):
    m = db().meta(run_id)
    rows = db().query("select * from signals where run_id=? and code=?", [run_id, code])
    if not rows:
        raise HTTPException(404, "所选日期未收录此股")
    return {
        **envelope(m),
        "stock": unpack(rows[0]),
        "continuous": continuous,
        "bars": db().candles(code, run_id, continuous),
    }


@api.get("/watchlist")
def favorites():
    return {"codes": [r["code"] for r in db().query("select code from watchlist order by added desc")]}


@api.put("/watchlist/{code}")
def add(code: str):
    if not db().query("select 1 from signals where code=? limit 1", [code]):
        raise HTTPException(404, "找不到该证券")
    db().query("insert or ignore into watchlist values (?,cast(now() as varchar))", [code])
    return favorites()


@api.delete("/watchlist/{code}")
def remove(code: str):
    db().query("delete from watchlist where code=?", [code])
    return favorites()


Source = Literal["dragon", "themes"]


class Extras(BaseModel):
    run_id: str
    kinds: list[Source] = Field(min_length=1, max_length=2)


class Book(Costs):
    name: str = Field(min_length=1, max_length=40)
    run_id: str


class Change(BaseModel):
    run_id: str
    revision: int
    op: Literal["order", "cancel", "advance"]
    trade: Instruction | None = None
    code: str | None = None


def checked(fn, *args):
    try:
        return fn(db(), *args)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@api.get("/lab/strategies")
def lab_strategies():
    return {"strategies": lab.STRATEGIES, "mentor": list(lab.ENTRIES)}


@api.post("/lab/backtest")
def test_plan(body: TestPlan):
    return {**envelope(db().meta(body.run_id)), "results": checked(lab.backtest, body)}


@api.get("/lab/books")
def books():
    return {"items": lab.accounts(db())}


def book_response(state):
    return {**envelope(db().meta(state["run_id"])), **state}


@api.get("/lab/books/{key}")
def book(key: str):
    return book_response(lab.view(db(), lab.load(db(), key)))


@api.post("/lab/books")
def new_book(body: Book):
    return book_response(checked(lab.new_account, body))


@api.post("/lab/books/{key}")
def edit_book(key: str, body: Change):
    return book_response(checked(lab.modify, key, body))


@api.get("/intel")
def intel(run_id: str):
    return {**envelope(db().meta(run_id)), **intelligence(db(), run_id)}


@api.post("/jobs/intel", status_code=202)
def get_extras(params: Extras):
    db().meta(params.run_id)
    if app.state.jobs.active:
        raise HTTPException(409, "已有任务正在执行，请稍后重试")
    return {"id": app.state.jobs.start("intel", params)}


class Sync(BaseModel):
    intel: list[Source] = Field(default_factory=list, max_length=2)
    publish: int = Field(10, ge=1, le=170)
    seals: bool = False
    end: date | None = None
    days: int = Field(90, ge=61, le=250)
    refresh: bool = False


class Recompute(BaseModel):
    run_id: str
    disabled: list[str] = []

    @field_validator("disabled")
    @classmethod
    def valid_keys(cls, keys):
        if set(keys) - RULES.keys() or not RULES.keys() - set(keys):
            raise ValueError("请选择有效策略")
        return keys


@api.post("/jobs/sync", status_code=202)
def sync(params: Sync):
    return {"id": app.state.jobs.start("sync", params)}


@api.post("/jobs/recompute", status_code=202)
def recompute(params: Recompute):
    db().meta(params.run_id)
    return {"id": app.state.jobs.start("recompute", params)}


@api.get("/jobs/{key}")
def status(key: str):
    rows = db().query("select * from jobs where id=?", [key])
    if not rows:
        raise HTTPException(404, "任务不存在")
    return rows[0]


app.include_router(api)
dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if dist.is_dir():
    app.mount("/", StaticFiles(directory=dist, html=True), name="web")
