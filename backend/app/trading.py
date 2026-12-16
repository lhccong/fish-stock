"""Deterministic close-to-next-open paper ledger, with prices in yuan."""

from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

MODEL = "open-v1"


class Costs(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    capital: float = Field(100000, ge=1000, le=1e9)
    commission: float = Field(2.5, ge=0, le=100)
    minimum: float = Field(5, ge=0, le=100)
    tax: float = Field(5, ge=0, le=100)
    slip: float = Field(5, ge=0, le=100)


class TestPlan(Costs):
    start: str
    run_id: str
    strategies: list[str] = Field(min_length=1, max_length=8)
    hold: int = Field(3, ge=1, le=120)
    slots: int = Field(5, ge=1, le=20)
    weight: float = Field(20, gt=0, le=100)
    stop: float = Field(0, ge=0, le=50)
    take: float = Field(0, ge=0, le=300)


class Instruction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(pattern=r"^[0-9]{6}\.(SH|SZ)$")
    side: Literal["buy", "sell"]
    qty: int = Field(gt=0, le=1000000)


def yuan(value):
    return float(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def lot(code):
    return 200 if code.startswith("688") else 100


def ticket_error(code, side, qty, owned):
    if side == "sell" and qty > owned:
        return "超过可卖数量"
    if qty <= 0:
        return "不足最低申报数量"
    if code.startswith("688"):
        if qty > 100000 or (qty < 200 and not (side == "sell" and qty == owned)):
            return "科创板按 200～10 万股模拟，零股须一次卖完"
    elif qty % 100 and not (side == "sell" and qty == owned):
        return "按 100 股整数倍申报"
    return ""


def blocked(bar, side):
    if not bar:
        return "当日无行情或已退市"
    if not bar["trading"] or not bar["volume"] or not bar["open"]:
        return "停牌或无成交"
    if bar["st"]:
        return "ST 不纳入模拟成交"
    if not bar["preclose"] or bar["preclose"] <= 0 or not bar.get("seasoned", True):
        return "上市初期或缺有效昨收"
    pre = round(bar["preclose"] * 100)
    band = 20 if bar["code"].startswith(("30", "688")) else 10
    opening = round(bar["open"] * 100)
    if side == "buy" and opening >= (pre * (100 + band) + 50) // 100:
        return "开盘涨停，买入排队未知"
    if side == "sell" and opening <= (pre * (100 - band) + 50) // 100:
        return "开盘跌停，卖出排队未知"
    return ""


def charges(amount, side, config):
    fee = yuan(max(config["minimum"], amount * config["commission"] / 10000))
    return yuan(
        fee
        + (yuan(amount * config["tax"] / 10000) if side == "sell" else 0)
        + yuan(amount * config["slip"] / 10000)
    )


def create(config, day, index):
    return {
        "model": MODEL,
        "day": day,
        "config": config,
        "cash": config["capital"],
        "reserve": 0.0,
        "equity": config["capital"],
        "positions": {},
        "trades": [],
        "pending": [],
        "warnings": [],
        "curve": [
            {
                "day": day,
                "value": config["capital"],
                "index": index,
                "cash": config["capital"],
                "weights": {},
            }
        ],
    }


def warn(state, message):
    if message not in state["warnings"]:
        state["warnings"].append(message)


def mark(state, day, index, bars):
    positions = state["positions"]
    for code, p in positions.items():
        b = bars.get(code)
        p["stale"] = not b or not b.get("trading")
        if b and b["close"] > 0:
            p["last"] = b["close"]
        elif not b:
            warn(state, day + " " + code + " 缺失或退市，沿用末价，净值仅供核查。")
        p["age"] += 1
        p["value"] = yuan(p["last"] * p["qty"] + p["adjustment"])
        p["profit"] = yuan(p["value"] - p["basis"])
        p["rate"] = p["profit"] / p["basis"]
    state["day"] = day
    equity = yuan(state["cash"] + state["reserve"] + sum(p["value"] for p in positions.values()))
    state["equity"] = equity
    weights = {code: p["value"] / equity if equity else 0 for code, p in positions.items()}
    state["curve"].append(
        {"day": day, "value": equity, "index": index, "cash": state["cash"], "weights": weights}
    )


def advance(state, day, index, bars):
    """Only orders committed before this date can execute. No high/low fill inference."""
    if day <= state["day"]:
        raise ValueError("模拟日期必须递增")
    positions = state["positions"]
    cfg = state["config"]
    for code, p in positions.items():
        b = bars.get(code)
        if b and b["preclose"] and abs(p["last"] - b["preclose"]) >= 0.005:
            p["adjustment"] = yuan(p["adjustment"] + (p["last"] - b["preclose"]) * p["qty"])
            warn(state, day + " " + code + " 昨收变化，差额按原股数计入不可用权益，未还原送股或税款。")
    for order in sorted(state["pending"], key=lambda x: x["side"] == "buy"):
        side, code, qty = order["side"], order["code"], order["qty"]
        b = bars.get(code)
        rec = {
            **order,
            "day": day,
            "signal": state["day"],
            "price": None,
            "fee": 0,
            "profit": None,
            "amount": 0,
        }
        state["trades"].append(rec)
        p = positions.get(code)
        reason = blocked(b, side) or ticket_error(code, side, qty, p["qty"] if p else 0)
        if not reason and side == "buy" and not p and len(positions) >= cfg.get("slots", 100000):
            reason = "仓位已满"
        if reason:
            rec["rejected"] = reason
            continue
        price = b["open"]
        amount = yuan(qty * price)
        fee = charges(amount, side, cfg)
        if side == "buy":
            cost = yuan(amount + fee)
            if cost > state["cash"]:
                rec["rejected"] = "开盘资金不足"
                continue
            state["cash"] = yuan(state["cash"] - cost)
            if not p:
                p = positions[code] = {
                    "code": code,
                    "name": order["name"],
                    "date": day,
                    "qty": 0,
                    "basis": 0,
                    "adjustment": 0,
                    "last": price,
                    "age": 0,
                }
            p["qty"] += qty
            p["basis"] = yuan(p["basis"] + cost)
        else:
            fraction = qty / p["qty"]
            basis = yuan(p["basis"] * fraction)
            adjustment = yuan(p["adjustment"] * fraction)
            rec["profit"] = yuan(amount - fee + adjustment - basis)
            p["qty"] -= qty
            p["basis"] = yuan(p["basis"] - basis)
            p["adjustment"] = yuan(p["adjustment"] - adjustment)
            state["cash"] = yuan(state["cash"] + amount - fee)
            state["reserve"] = yuan(state["reserve"] + adjustment)
            if not p["qty"]:
                del positions[code]
        rec.update(price=price, amount=amount, fee=fee)
    state["pending"] = []
    mark(state, day, index, bars)


def summary(state):
    capital = state["config"]["capital"]
    peak = capital
    draw = 0
    for point in state["curve"]:
        peak = max(peak, point["value"])
        draw = min(draw, point["value"] / peak - 1)
    done = [t for t in state["trades"] if not t.get("rejected")]
    pnl = [t["profit"] for t in done if t["profit"] is not None]
    start = state["curve"][0]["index"]
    end = state["curve"][-1]["index"]
    return {
        "return_rate": state["equity"] / capital - 1,
        "drawdown": draw,
        "benchmark": end / start - 1 if start and end else None,
        "win_rate": sum(t > 0 for t in pnl) / len(pnl) if pnl else None,
        "closed": len(pnl),
        "buys": len(done) - len(pnl),
        "unfilled": len(state["trades"]) - len(done),
        "fees": yuan(sum(t["fee"] for t in done)),
        "realized": yuan(sum(pnl)),
        "turnover": sum(t["amount"] for t in done) / capital,
        "unique": len({t["code"] for t in done}),
    }


def queue(state, candidates):
    cfg = state["config"]
    free = cfg["slots"] - len(state["positions"])
    pending = []
    for code, p in state["positions"].items():
        why = ""
        if p["age"] >= cfg["hold"]:
            why = "持有期满"
        if cfg["take"] and p["rate"] * 100 >= cfg["take"]:
            why = "收盘触发止盈"
        if cfg["stop"] and p["rate"] * 100 <= -cfg["stop"]:
            why = "收盘触发止损"
        if why:
            free += 1
            pending.append(
                {"code": code, "name": p["name"], "side": "sell", "qty": p["qty"], "reason": why}
            )
    for c in candidates:
        if not free:
            break
        code = c["code"]
        if code in state["positions"]:
            continue
        budget = state["equity"] * cfg["weight"] / 100
        qty = min(int(budget / c["close"] / 100) * 100, 100000 if code.startswith("688") else 1000000)
        while qty and qty * c["close"] + charges(qty * c["close"], "buy", cfg) > budget:
            qty -= 100
        if qty < lot(code):
            qty = 0
        pending.append(
            {
                "code": code,
                "name": c["name"],
                "side": "buy",
                "qty": qty,
                "reason": "信号排名 " + str(c["rank"]),
            }
        )
        free -= 1
    state["pending"] = pending
