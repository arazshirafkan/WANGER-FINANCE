"""Everyday financial calculations. Exact decimals, one formula each, and an example that the tests check.

Percentages are written as people say them: 5 means 5 %. Results are rounded half to even at ten decimals, except units
to buy, which are rounded down to the smallest tradable step so that the chosen risk is never exceeded.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from typing import Any

from backend.core.errors import ValidationError
from backend.core.money import CTX, MAX_ABS, ONE, ZERO, floor_to_step

HUNDRED = Decimal(100)
QUANT = Decimal("1e-10")


@dataclass(frozen=True, slots=True)
class Field:
    """``kind`` tells the form what to draw: money, percent, number, rate, date, rows."""

    name: str
    kind: str
    example: Any
    minimum: Decimal | None = ZERO
    above: bool = False  # the minimum itself is not allowed
    maximum: Decimal | None = None
    optional: bool = False
    columns: tuple[Field, ...] = ()


@dataclass(frozen=True, slots=True)
class Calculator:
    name: str
    formula: str
    fields: tuple[Field, ...]
    run: Callable[..., dict[str, tuple[str, Any]]]


REGISTRY: dict[str, Calculator] = {}


def calculator(formula: str, *fields: Field) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    def register(fn: Callable[..., Any]) -> Callable[..., Any]:
        name = fn.__name__
        REGISTRY[name] = Calculator(name, formula, fields, fn)
        return fn

    return register


def bad(code: str, message: str, name: str, **params: Any) -> ValidationError:
    return ValidationError(code, message, field=name, **params)


def positive(name: str, kind: str, example: str, **kw: Any) -> Field:
    return Field(name, kind, example, above=True, **kw)


def _read(f: Field, raw: Any, path: str) -> Any:
    if raw is None or raw == "":
        if f.optional:
            return None
        raise bad("required", f"{path} is required", path)
    if f.kind == "rows":
        if not isinstance(raw, list) or not 1 <= len(raw) <= 200:
            raise bad("invalid_rows", "give between 1 and 200 rows", path)
        return [
            {c.name: _read(c, row.get(c.name) if isinstance(row, dict) else None, f"{path}.{i}.{c.name}") for c in f.columns}
            for i, row in enumerate(raw)
        ]  # fmt: skip
    if f.kind == "text":
        return str(raw)[:60]
    if f.kind == "date":
        try:
            return date.fromisoformat(str(raw))
        except ValueError as exc:
            raise bad("invalid_date", "not a date", path) from exc
    try:
        value = Decimal(str(raw))
    except ArithmeticError as exc:
        raise bad("invalid_number", "not a number", path) from exc
    if not value.is_finite() or abs(value) > MAX_ABS:
        raise bad("invalid_number", "number out of range", path)
    if f.minimum is not None and (value < f.minimum or (f.above and value == f.minimum)):
        code = "must_be_positive" if f.above and not f.minimum else "too_small"
        raise bad(code, f"{path} is too small", path, minimum=f.minimum)
    if f.maximum is not None and value > f.maximum:
        raise bad("too_large", f"{path} is too large", path, maximum=f.maximum)
    return value


def calculate(name: str, values: dict[str, Any]) -> list[dict[str, Any]]:
    c = REGISTRY.get(name)
    if c is None:
        raise ValidationError("unknown_calculator", "unknown calculator")
    unknown = set(values) - {f.name for f in c.fields}
    if unknown:
        raise bad("unknown_field", "unknown field", sorted(unknown)[0])
    read = {f.name: _read(f, values.get(f.name), f.name) for f in c.fields}
    with localcontext(CTX):
        try:
            found = c.run(**read)
        except (ArithmeticError, OverflowError) as exc:
            raise ValidationError("out_of_range", "the result is too large to calculate") from exc
        return [{"key": k, "kind": kind, "value": _round(v)} for k, (kind, v) in found.items()]


def _round(v: Any) -> Any:
    if isinstance(v, Decimal):
        if abs(v) > MAX_ABS:
            raise ValidationError("out_of_range", "the result is too large to calculate")
        return v.quantize(QUANT, rounding=ROUND_HALF_EVEN)
    if isinstance(v, list):
        return [{k: _round(x) for k, x in row.items()} for row in v]
    return v


def share(part: Decimal, whole: Decimal) -> Decimal:
    return part / whole * HUNDRED


@calculator(
    "units = equity × risk% ÷ (|entry − stop| + fees per unit)",
    positive("equity", "money", "10000"), positive("risk", "percent", "1", maximum=HUNDRED),
    positive("entry", "money", "50"), positive("stop", "money", "48"),
    Field("fee", "percent", "0.1", maximum=Decimal(10)), positive("step", "number", "1"),
)  # fmt: skip
def position_size(
    equity: Decimal, risk: Decimal, entry: Decimal, stop: Decimal, fee: Decimal, step: Decimal
) -> Any:
    if entry == stop:
        raise bad("stop_equals_entry", "entry and stop are the same", "stop")
    budget = equity * risk / HUNDRED
    each = abs(entry - stop) + (entry + stop) * fee / HUNDRED
    units = floor_to_step(budget / each, step)
    return {
        "units": ("number", units), "position_value": ("money", units * entry), "loss_at_stop": ("money", units * each),
        "budget": ("money", budget), "share_of_equity": ("percent", share(units * entry, equity)),
    }  # fmt: skip


@calculator(
    "profit = (exit − entry) × units × direction − fees",
    positive("entry", "money", "50"), positive("exit", "money", "56"), positive("units", "number", "100"),
    Field("fees", "money", "4"), Field("short", "flag", "0", maximum=ONE),
)  # fmt: skip
def profit_loss(entry: Decimal, exit: Decimal, units: Decimal, fees: Decimal, short: Decimal) -> Any:
    gross = (exit - entry) * units * (-1 if short else 1)
    return {"gross": ("money", gross), "net": ("money", gross - fees), "return": ("percent", share(gross - fees, entry * units))}  # fmt: skip


@calculator(
    "return = (end + income) ÷ start − 1",
    positive("start", "money", "1000"), Field("end", "money", "1150"), Field("income", "money", "30"),
)  # fmt: skip
def percent_return(start: Decimal, end: Decimal, income: Decimal) -> Any:
    change = end + income - start
    needed = share(start, end) - HUNDRED if ZERO < end < start else None
    out = {"change": ("money", change), "return": ("percent", share(change, start))}
    return out if needed is None else out | {"needed_to_recover": ("percent", needed)}


@calculator(
    "end = P(1 + r/n)^(n·t) + C·((1 + r/n)^(n·t) − 1) ÷ (r/n)",
    Field("principal", "money", "10000"), Field("rate", "percent", "7", minimum=Decimal(-99), maximum=Decimal(1000)),
    positive("years", "number", "10", maximum=HUNDRED), positive("periods", "number", "12", maximum=Decimal(366)),
    Field("contribution", "money", "100"),
)  # fmt: skip
def compound_growth(
    principal: Decimal, rate: Decimal, years: Decimal, periods: Decimal, contribution: Decimal
) -> Any:
    if periods != periods.to_integral_value():
        raise bad("must_be_whole", "periods per year must be a whole number", "periods")
    r, n = rate / HUNDRED / periods, periods * years
    if r <= -1:
        raise bad("too_small", "the rate is too low", "rate")
    growth = (1 + r) ** n
    added = contribution * n
    end = principal * growth + (contribution * (growth - 1) / r if r else added)
    paid = principal + added
    return {
        "end_value": ("money", end), "paid_in": ("money", paid), "growth": ("money", end - paid),
        "effective_rate": ("percent", ((1 + r) ** periods - 1) * HUNDRED),
    }  # fmt: skip


@calculator(
    "CAGR = (end ÷ start)^(1 ÷ years) − 1",
    positive("start", "money", "10000"), Field("end", "money", "16105.1"), positive("years", "number", "5", maximum=HUNDRED),
)  # fmt: skip
def cagr(start: Decimal, end: Decimal, years: Decimal) -> Any:
    rate = (end / start) ** (1 / years) - 1 if end else -ONE
    return {"cagr": ("percent", rate * HUNDRED), "total": ("percent", share(end - start, start))}


@calculator(
    "Σ amountᵢ ÷ (1 + r)^((dateᵢ − date₀) ÷ 365) = 0",
    Field(
        "flows", "rows",
        [{"date": "2025-01-01", "amount": "-1000"}, {"date": "2025-07-01", "amount": "-500"}, {"date": "2026-01-01", "amount": "1620"}],
        columns=(Field("date", "date", "2025-01-01"), Field("amount", "money", "0", minimum=None)),
    ),
)  # fmt: skip
def xirr(flows: list[dict[str, Any]]) -> Any:
    from backend.modules.portfolio.performance import xirr as solve

    result = solve([(f["date"], f["amount"]) for f in flows])
    if result.value is None:
        raise bad(result.reason or "no_solution", "there is no single rate for these payments", "flows")
    net = sum((f["amount"] for f in flows), ZERO)
    return {"xirr": ("percent", Decimal(repr(result.value)) * HUNDRED), "net": ("money", net)}


@calculator(
    "converted = amount × rate × (1 − fee%)",
    Field("amount", "money", "1000"), positive("rate", "rate", "1.08"), Field("fee", "percent", "0.5", maximum=HUNDRED),
)  # fmt: skip
def currency_conversion(amount: Decimal, rate: Decimal, fee: Decimal) -> Any:
    gross = amount * rate
    cost = gross * fee / HUNDRED
    return {"converted": ("money", gross - cost), "cost": ("money", cost), "inverse_rate": ("rate", 1 / rate)}


@calculator(
    "average = Σ(units × price + fees) ÷ Σ units",
    Field(
        "purchases", "rows", [{"units": "10", "price": "100", "fees": "5"}, {"units": "10", "price": "120", "fees": "5"}],
        columns=(positive("units", "number", "1"), Field("price", "money", "1"), Field("fees", "money", "0", optional=True)),
    ),
)  # fmt: skip
def average_cost(purchases: list[dict[str, Any]]) -> Any:
    units = sum((p["units"] for p in purchases), ZERO)
    cost = sum((p["units"] * p["price"] + (p["fees"] or ZERO) for p in purchases), ZERO)
    return {"average": ("money", cost / units), "units": ("number", units), "cost": ("money", cost)}


@calculator(
    "break-even = (cost + buying fee) ÷ (units × (1 − selling fee%))",
    positive("entry", "money", "100"), positive("units", "number", "10"), Field("buy_fee", "percent", "0.5", maximum=HUNDRED),
    Field("sell_fee", "percent", "0.5", maximum=Decimal(99)),
)  # fmt: skip
def break_even(entry: Decimal, units: Decimal, buy_fee: Decimal, sell_fee: Decimal) -> Any:
    paid = entry * units * (1 + buy_fee / HUNDRED)
    price = paid / units / (1 - sell_fee / HUNDRED)
    return {"price": ("money", price), "rise": ("percent", share(price - entry, entry)), "fees": ("money", price * units - entry * units)}  # fmt: skip


@calculator(
    "yield = yearly dividend ÷ price",
    positive("price", "money", "80"), Field("dividend", "money", "3.2"), positive("cost", "money", "50", optional=True),
    Field("units", "number", "100", optional=True), Field("tax", "percent", "15", maximum=HUNDRED),
)  # fmt: skip
def dividend_yield(
    price: Decimal, dividend: Decimal, cost: Decimal | None, units: Decimal | None, tax: Decimal
) -> Any:
    keep = 1 - tax / HUNDRED
    out = {
        "yield": ("percent", share(dividend, price)),
        "yield_after_tax": ("percent", share(dividend * keep, price)),
    }
    if cost:
        out["yield_on_cost"] = ("percent", share(dividend, cost))
    if units:
        out["income_after_tax"] = ("money", dividend * units * keep)
    return out


@calculator(
    "ratio = |target − entry| ÷ |entry − stop|;  needed win rate = 1 ÷ (1 + ratio)",
    positive("entry", "money", "100"), positive("stop", "money", "95"), positive("target", "money", "115"),
)  # fmt: skip
def risk_reward(entry: Decimal, stop: Decimal, target: Decimal) -> Any:
    risk, reward = entry - stop, target - entry
    if risk * reward <= 0:
        raise bad("target_wrong_side", "stop and target must lie on opposite sides of the entry", "target")
    ratio = reward / risk
    return {
        "risk": ("money", abs(risk)), "reward": ("money", abs(reward)), "ratio": ("number", ratio),
        "needed_win_rate": ("percent", HUNDRED / (1 + ratio)),
    }  # fmt: skip


@calculator(
    "drawdown = 1 − trough ÷ peak;  recovery = peak ÷ trough − 1",
    Field("values", "rows", [{"value": v} for v in ("100", "120", "90", "110", "130")], columns=(positive("value", "money", "1"),)),
)  # fmt: skip
def drawdown(values: list[dict[str, Any]]) -> Any:
    peak = top = low = values[0]["value"]
    worst = ZERO
    for row in values:
        v = row["value"]
        peak = max(peak, v)
        if 1 - v / peak > worst:
            worst, top, low = 1 - v / peak, peak, v
    now = 1 - values[-1]["value"] / peak
    return {
        "max_drawdown": ("percent", worst * HUNDRED), "peak": ("money", top), "trough": ("money", low),
        "recovery": ("percent", share(top - low, low)), "current": ("percent", now * HUNDRED),
    }  # fmt: skip


@calculator(
    "shareᵢ = valueᵢ ÷ Σ values;  HHI = Σ shareᵢ²",
    Field(
        "holdings", "rows", [{"name": "A", "value": "6000"}, {"name": "B", "value": "3000"}, {"name": "C", "value": "1000"}],
        columns=(Field("name", "text", "A"), Field("value", "money", "0")),
    ),
)  # fmt: skip
def allocation(holdings: list[dict[str, Any]]) -> Any:
    total = sum((h["value"] for h in holdings), ZERO)
    if not total:
        raise bad("must_be_positive", "the total must be positive", "holdings")
    parts = [h["value"] / total for h in holdings]
    index = sum((p * p for p in parts), ZERO)
    return {
        "total": ("money", total),
        "rows": ("rows", [{"name": h["name"], "value": h["value"], "share": p * HUNDRED} for h, p in zip(holdings, parts, strict=True)]),
        "effective_holdings": ("number", 1 / index),
    }  # fmt: skip


@calculator(
    "tradeᵢ = (Σ values + new money) × targetᵢ% − valueᵢ",
    Field(
        "holdings", "rows", [{"name": "Shares", "value": "7000", "target": "60"}, {"name": "Bonds", "value": "3000", "target": "40"}],
        columns=(Field("name", "text", "A"), Field("value", "money", "0"), Field("target", "percent", "0", maximum=HUNDRED)),
    ),
    Field("new_money", "money", "0", minimum=None),
)  # fmt: skip
def rebalancing(holdings: list[dict[str, Any]], new_money: Decimal) -> Any:
    if abs(sum((h["target"] for h in holdings), ZERO) - HUNDRED) > Decimal("0.01"):
        raise bad("weights_sum", "the targets must add up to 100 %", "holdings")
    total = sum((h["value"] for h in holdings), ZERO) + new_money
    if total <= 0:
        raise bad("must_be_positive", "the total must be positive", "holdings")
    rows = [{"name": h["name"], "goal": total * h["target"] / HUNDRED, "trade": total * h["target"] / HUNDRED - h["value"]} for h in holdings]  # fmt: skip
    return {"total": ("money", total), "rows": ("rows", rows), "turnover": ("money", sum((abs(r["trade"]) for r in rows), ZERO))}  # fmt: skip


@calculator(
    "margin = units × price ÷ leverage;  call price = price × (1 − 1 ÷ leverage) ÷ (1 − maintenance%)",
    positive("units", "number", "100"), positive("price", "money", "50"), positive("leverage", "number", "4", maximum=Decimal(1000)),
    Field("maintenance", "percent", "25", maximum=Decimal(99)),
)  # fmt: skip
def margin(units: Decimal, price: Decimal, leverage: Decimal, maintenance: Decimal) -> Any:
    if leverage < 1:
        raise bad("too_small", "leverage starts at 1", "leverage", minimum=ONE)
    value = units * price
    call = price * (1 - 1 / leverage) / (1 - maintenance / HUNDRED)
    return {
        "position_value": ("money", value), "initial_margin": ("money", value / leverage),
        "borrowed": ("money", value - value / leverage), "maintenance_margin": ("money", value * maintenance / HUNDRED),
        "call_price": ("money", call), "call_at_once": ("flag", ONE if call >= price else ZERO),
    }  # fmt: skip


@calculator(
    "leverage = position ÷ equity;  result on equity = leverage × price change",
    positive("position", "money", "30000"), positive("equity", "money", "10000"),
    Field("change", "percent", "-5", minimum=-HUNDRED, maximum=Decimal(10000)),
)  # fmt: skip
def leverage(position: Decimal, equity: Decimal, change: Decimal) -> Any:
    ratio = position / equity
    return {
        "leverage": ("number", ratio), "result": ("money", position * change / HUNDRED),
        "result_on_equity": ("percent", ratio * change), "fall_that_ends_equity": ("percent", HUNDRED / ratio if ratio >= 1 else HUNDRED),
    }  # fmt: skip
