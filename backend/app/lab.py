"""Point-in-time strategy comparison and persistent paper accounts."""

import json
from uuid import uuid4

from .mentor import MENTOR_VERSION, MODES, analyze
from .research import RULES
from .trading import advance, create, queue, summary, ticket_error

ENTRIES = {k: v for k, v in MODES.items() if k not in ("stairs", "bounce")}
STRATEGIES = {"consensus": "共振池", **{k: r[0] for k, r in RULES.items()}, **ENTRIES}


def periods(db, start, run_id):
    end = db.meta(run_id)["date"]
    rows = db.query(
        """select runs.day, runs.id, manifest, metadata from runs join published using(id)
                  where runs.day between ? and ? order by runs.day""",
        [start, end],
    )
    if len(rows) < 2 or rows[0]["day"] != start or rows[-1]["id"] != run_id:
        raise ValueError("请选择至少两个已发布的连续交易日，日期或版本已变更时请刷新")
    if len(rows) > 250:
        raise ValueError("单次回测最多 250 个交易日")
    for i, r in enumerate(rows):
        r["meta"] = json.loads(r.pop("metadata"))
        r["hashes"] = json.loads(r.pop("manifest"))
        if i and r["hashes"][-2] != rows[i - 1]["hashes"][-1]:
            raise ValueError(r["day"] + " 前有缺失交易日或行情版本冲突，不能跨缺口撮合")
    return rows


def prices(db, day, codes):
    if not codes:
        return {}
    result = db.query(
        """select b.code,b.open,b.close,b.preclose,b.volume,b.st,b.trading,h.code is not null as seasoned
        from bars b left join bars h on b.code=h.code and h.hash=?
        where b.hash=? and b.code in (select unnest(?))""",
        [day["hashes"][-6], day["hashes"][-1], list(codes)],
    )
    return {r["code"]: r for r in result}


def mentor_ranks(db, key):
    cached = db.query("select payload from mentor_rank where id=? and version=?", [key, MENTOR_VERSION])
    if cached:
        return json.loads(cached[0]["payload"])
    notes, lookup, buckets = analyze(db, key)
    out = {"stats": notes["stats"]}
    for mode in ENTRIES:
        codes = buckets[mode]
        out[mode] = [
            len(codes),
            [
                {"code": c, "rank": i + 1, "name": lookup[c]["name"], "close": lookup[c]["close"]}
                for i, c in enumerate(codes[:40])
            ],
        ]
    db.query(
        "insert or replace into mentor_rank values (?,?,?)",
        [key, MENTOR_VERSION, json.dumps(out, ensure_ascii=False)],
    )
    return out


def shortlist(db, day, strategy):
    meta = day["meta"]
    if strategy in ENTRIES:
        rank = mentor_ranks(db, day["id"])
        stats = rank["stats"]
        if strategy == "first" and stats["seals"] < stats["up"]:
            return 0, [], "封板覆盖不全，跳过该日首分歧"
        if strategy == "arc" and stats["cover"] < 76:
            return 0, [], "历史不足 76 日"
        if (
            strategy in ("first", "weak", "retest", "old", "through", "break")
            and not stats["classified"]
        ):
            return 0, [], "无行业数据"
        return *rank[strategy], None
    if strategy in meta["disabled"]:
        return 0, [], "该策略暂停或缺少基准"
    common = strategy == "consensus"
    count = meta["consensus"] if common else meta["counts"][strategy]
    if not count:
        return 0, [], None
    condition = "n>=2" if common else "list_contains(string_split(hits,','),?)"
    order = "n desc,score desc nulls last,code" if common else "score desc nulls last,code"
    picks = db.query(
        "select code,name,close from signals where run_id=? and "
        + condition
        + " order by "
        + order
        + " limit 40",
        [day["id"]] + ([] if common else [strategy]),
    )
    return count, [dict(p, rank=i + 1) for i, p in enumerate(picks)], None


def backtest(db, plan):
    if not set(plan.strategies) <= STRATEGIES.keys() or len(set(plan.strategies)) != len(
        plan.strategies
    ):
        raise ValueError("策略不存在或重复")
    if plan.slots * plan.weight > 100.000001:
        raise ValueError("单股仓位乘以持仓上限不能超过 100%")
    days = periods(db, plan.start, plan.run_id)
    states = {}
    cfg = plan.model_dump()
    for k in plan.strategies:
        st = create(cfg, days[0]["day"], days[0]["meta"]["index_close"])
        st.update(strategy=k, title=STRATEGIES[k], signals=0, skipped=0)
        states[k] = st
    for i, day in enumerate(days):
        wanted = set()
        for st in states.values():
            wanted.update(st["positions"])
            wanted.update(t["code"] for t in st["pending"])
        bars = prices(db, day, wanted)
        for strategy, st in states.items():
            if i:
                advance(st, day["day"], day["meta"]["index_close"], bars)
            count, picks, reason = shortlist(db, day, strategy)
            if reason:
                st["warnings"].append(day["day"] + " " + reason)
                st["skipped"] += 1
            st["signals"] += count
            queue(st, picks)
            st["curve"][-1].update(
                signals=None if reason else count,
                skipped=reason,
                run_id=day["id"],
                orders=len(st["pending"]),
            )
    return [{**st, "stats": summary(st)} for st in states.values()]


def accounts(db):
    return db.query("select id,name,day,revision from paper_books order by created desc")


def load(db, key):
    records = db.query("select payload from paper_books where id=?", [key])
    if not records:
        raise LookupError("没有该模拟账户")
    return json.loads(records[0]["payload"])


def view(db, state):
    later = db.query("select day,id from published where day>? order by day limit 1", [state["day"]])
    return {**state, "stats": summary(state), "next": later[0] if later else None}


def new_account(db, request):
    m = db.meta(request.run_id)
    if not request.name.strip():
        raise ValueError("请填写账户名称")
    if db.meta(day=m["date"])["run_id"] != request.run_id:
        raise ValueError("收盘版本已更新，请刷新")
    st = create(request.model_dump(exclude={"run_id", "name"}), m["date"], m["index_close"])
    st.update(id=uuid4().hex, name=request.name.strip(), run_id=request.run_id, revision=1)
    st["curve"][0]["run_id"] = request.run_id
    db.query(
        "insert into paper_books values(?,?,?,?,?,current_timestamp)",
        [st["id"], st["name"], m["date"], 1, json.dumps(st, ensure_ascii=False)],
    )
    return view(db, st)


def modify(db, key, command):
    with db.lock:
        st = load(db, key)
        if st["revision"] != command.revision or st["run_id"] != command.run_id:
            raise ValueError("账户或行情已更新，请重新加载")
        if command.op == "advance":
            nxt = view(db, st)["next"]
            if not nxt:
                raise ValueError("尚无下一个交易日")
            day = periods(db, st["day"], nxt["id"])[-1]
            if (
                json.loads(
                    db.query("select manifest from runs where id=?", [st["run_id"]])[0]["manifest"]
                )[-1]
                != day["hashes"][-2]
            ):
                raise ValueError("持仓日线版本不连续，请保留原账户另建模拟")
            wanted = set(st["positions"]) | {o["code"] for o in st["pending"]}
            advance(st, day["day"], day["meta"]["index_close"], prices(db, day, wanted))
            st["run_id"] = nxt["id"]
            st["curve"][-1]["run_id"] = st["run_id"]
        elif command.op == "cancel":
            keep = [o for o in st["pending"] if o["code"] != command.code]
            if len(keep) == len(st["pending"]):
                raise ValueError("未找到待撤委托")
            st["pending"] = keep
        else:
            trade = command.trade
            if not trade:
                raise ValueError("请填写委托")
            rows = db.query(
                "select name,close from signals where run_id=? and code=?", [st["run_id"], trade.code]
            )
            if not rows:
                raise ValueError("当日无该证券")
            if any(o["code"] == trade.code for o in st["pending"]):
                raise ValueError("同股同日只保留一笔委托，可先撤单")
            reason = ticket_error(
                trade.code, trade.side, trade.qty, st["positions"].get(trade.code, {}).get("qty", 0)
            )
            if reason:
                raise ValueError(reason)
            st["pending"].append({**trade.model_dump(), "name": rows[0]["name"], "reason": "手动模拟"})
        st["revision"] += 1
        db.query(
            "update paper_books set day=?,revision=?,payload=? where id=?",
            [st["day"], st["revision"], json.dumps(st, ensure_ascii=False), key],
        )
        return view(db, st)
