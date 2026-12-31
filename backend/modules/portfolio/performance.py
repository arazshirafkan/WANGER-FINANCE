"""Returns and risk of a portfolio's real history. Pure functions; every figure can be absent with a reason.

Money stays Decimal. Returns and statistics are floats, because they are estimates and not balances (ADR-0004).
Formulas, assumptions and minimum samples are in docs/PORTFOLIO_METHODOLOGY.md.
"""

from __future__ import annotations

import calendar
import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import numpy as np

from backend.core.money import ZERO
from backend.modules.risk.analytics import tail_risk

METHOD_VERSION = "performance-1"
MIN_VOLATILITY = 20  # daily returns
MIN_RATIO = 60  # for ratios and comparisons, which are far noisier than volatility
YEAR = 365.25


@dataclass(frozen=True, slots=True)
class Day:
    day: date
    value: Decimal | None  # None: something held had no price that day
    inflow: Decimal = ZERO  # both are positive numbers
    outflow: Decimal = ZERO
    traded: bool = True  # a new price or flow happened; false on days where every price was carried forward


@dataclass(frozen=True, slots=True)
class Figure:
    """A number, or the reason why there is none."""

    value: float | None
    n: int = 0
    reason: str | None = None


def none(reason: str, n: int = 0) -> Figure:
    return Figure(None, n, reason)


def day_return(before: Decimal, d: Day) -> float | None:
    """Money that comes in works from the start of the day; money that goes out worked until its end."""
    assert d.value is not None
    base = before + d.inflow
    return float((d.value + d.outflow) / base) - 1 if base > 0 else None


def daily_returns(days: Sequence[Day], before: Decimal = ZERO) -> list[tuple[date, float]] | str:
    """One return per day with capital at work, or the reason why the chain is broken."""
    out: list[tuple[date, float]] = []
    for d in days:
        if d.value is None:
            return "missing_prices"
        if d.value < 0 or before < 0:
            return "negative_value"
        r = day_return(before, d)
        if r is not None:
            out.append((d.day, r))
        elif d.value > 0:
            return "value_without_capital"  # for example shares bought while no deposit was recorded
        before = d.value
    return out


def chain(returns: Sequence[float]) -> float:
    return math.prod(1 + r for r in returns) - 1


def annualise(total: float, days: int) -> Figure:
    """Only from a full year on: a good month is not a yearly result."""
    if days < 365:
        return none("under_one_year", days)
    if total <= -1:
        return Figure(-1.0, days)
    return Figure((1 + total) ** (YEAR / days) - 1, days)


# --- money-weighted return ---------------------------------------------------------------------


def xirr(flows: Sequence[tuple[date, Decimal]]) -> Figure:
    """Yearly rate that makes the present value of all flows zero; payments in are negative.

    Bisection on (-99.99 %, 1,000,000 %). Several solutions can exist when the sign changes more than once; the
    reason then says so and no number is given unless exactly one was found.
    """
    merged: dict[date, float] = {}
    for day, amount in flows:
        merged[day] = merged.get(day, 0.0) + float(amount)
    rows = sorted((d, a) for d, a in merged.items() if a)
    n = len(rows)
    if n < 2:
        return none("too_few_flows", n)
    if all(a > 0 for _, a in rows) or all(a < 0 for _, a in rows):
        return none("no_sign_change", n)
    first = rows[0][0]
    terms = [((d - first).days / 365.0, a) for d, a in rows]
    scale = sum(abs(a) for _, a in terms)

    def npv(log_rate: float) -> float:
        return sum(a * math.exp(-log_rate * t) for t, a in terms) / scale

    # Search in log(1 + rate), where the interesting range is short and the function is smooth.
    lo, hi = math.log(1e-4), math.log(1e4)
    grid = [lo + (hi - lo) * i / 400 for i in range(401)]
    values = [npv(x) for x in grid]
    brackets = [
        (a, b) for a, b, u, v in zip(grid, grid[1:], values, values[1:], strict=False) if u == 0 or u * v < 0
    ]
    if not brackets:
        return none("no_solution", n)
    if len(brackets) > 1:
        return none("several_solutions", n)
    a, b = brackets[0]
    sign = math.copysign(1.0, npv(a)) if npv(a) else 0.0
    for _ in range(200):
        mid = (a + b) / 2
        value = npv(mid)
        if value == 0 or b - a < 1e-15:
            break
        if sign and math.copysign(1.0, value) == sign:
            a = mid
        else:
            b = mid
    return Figure(math.exp((a + b) / 2) - 1, n)


# --- periods -----------------------------------------------------------------------------------

PERIODS = ("1d", "1w", "1m", "3m", "6m", "ytd", "1y", "3y", "5y", "all")


def back(day: date, months: int) -> date:
    y, m = divmod(day.year * 12 + day.month - 1 - months, 12)
    return date(y, m + 1, min(day.day, calendar.monthrange(y, m + 1)[1]))


def period_start(period: str, end: date, first: date) -> date:
    """The day whose closing value the period starts from."""
    fixed = {"1d": 1, "1w": 7}
    months = {"1m": 1, "3m": 3, "6m": 6, "1y": 12, "3y": 36, "5y": 60}
    if period in fixed:
        return end - timedelta(days=fixed[period])
    if period in months:
        return back(end, months[period])
    if period == "ytd":
        return date(end.year - 1, 12, 31)
    return first - timedelta(days=1)


@dataclass(frozen=True, slots=True)
class PeriodResult:
    start: date  # closing value of this day is the starting point
    end: date
    start_value: Decimal | None
    end_value: Decimal | None
    net_flow: Decimal
    gain: Decimal | None  # change in value that was not paid in or taken out
    twr: Figure
    twr_annual: Figure
    mwr: Figure  # yearly rate
    mwr_period: Figure  # the same rate over the length of the period
    shortened: bool  # the history is younger than the period


def period(days: Sequence[Day], start: date) -> PeriodResult:
    """``days`` is the whole history without gaps in the calendar; ``start`` may lie before it."""
    shortened = start < days[0].day - timedelta(days=1)
    start = max(start, days[0].day - timedelta(days=1))
    inside = [d for d in days if d.day > start]
    before = next((d for d in days if d.day == start), None)
    opening = before.value if before else ZERO
    closing = inside[-1].value if inside else opening
    end = inside[-1].day if inside else start
    net = sum((d.inflow - d.outflow for d in inside), ZERO)
    gain = closing - opening - net if closing is not None and opening is not None else None
    length = (end - start).days
    if opening is None or closing is None:
        missing = none("missing_prices")
        return PeriodResult(
            start, end, opening, closing, net, None, missing, missing, missing, missing, shortened
        )
    returns = daily_returns(inside, opening)
    if isinstance(returns, str):
        twr = annual = none(returns)
    elif not returns:
        twr = annual = none("no_capital")
    else:
        total = chain([r for _, r in returns])
        twr, annual = Figure(total, len(returns)), annualise(total, length)
    # The same convention as for the time-weighted return: money in works from the start of its day, which is the
    # close of the day before. With a single deposit both returns are then equal, as they must be.
    flows = [(start, -opening), (end, closing)]
    flows += [(d.day - timedelta(days=1), -d.inflow) for d in inside if d.inflow]
    flows += [(d.day, d.outflow) for d in inside if d.outflow]
    rate = xirr(flows)
    over = Figure((1 + rate.value) ** (length / 365.0) - 1, rate.n) if rate.value is not None else rate
    # A yearly rate from a few weeks is a wild extrapolation, so only the period's own rate is given.
    yearly = rate if rate.value is None or length >= 365 else none("under_one_year", length)
    return PeriodResult(start, end, opening, closing, net, gain, twr, annual, yearly, over, shortened)


def monthly_returns(returns: Sequence[tuple[date, float]]) -> list[dict[str, Any]]:
    months: dict[tuple[int, int], list[float]] = {}
    for day, r in returns:
        months.setdefault((day.year, day.month), []).append(r)
    return [{"year": y, "month": m, "return": chain(rs)} for (y, m), rs in months.items()]


# --- risk --------------------------------------------------------------------------------------


def drawdowns(returns: Sequence[tuple[date, float]]) -> dict[str, Any]:
    """Falls of the growth index from its highest point so far; flows play no part."""
    index, peak, peak_day = 1.0, 1.0, returns[0][0] - timedelta(days=1)
    worst: dict[str, Any] = {"depth": 0.0, "peak": None, "trough": None, "recovered": None, "days": 0}
    current = dict(worst)
    longest = 0
    curve = []
    for day, r in returns:
        index *= 1 + r
        if index >= peak:
            if current["depth"] > 0:
                current["recovered"], current["days"] = day, (day - peak_day).days
                longest = max(longest, current["days"])
                if current["depth"] >= worst["depth"]:
                    worst = current
            current = {"depth": 0.0, "peak": None, "trough": None, "recovered": None, "days": 0}
            peak, peak_day = index, day
        else:
            fall = 1 - index / peak
            if fall > current["depth"]:
                current |= {"depth": fall, "peak": peak_day, "trough": day}
            current["days"] = (day - peak_day).days
        curve.append((day, index, index / peak - 1))
    longest = max(longest, current["days"])
    if current["depth"] > worst["depth"]:
        worst = current
    return {
        "max": worst["depth"], "worst": worst, "current": 1 - index / peak, "longest_days": longest, "curve": curve,
    }  # fmt: skip


def risk_metrics(
    days: Sequence[Day], returns: Sequence[tuple[date, float]], risk_free: float = 0.0,
    benchmark: dict[date, float] | None = None,
) -> dict[str, Figure]:  # fmt: skip
    """``returns`` from ``daily_returns``; ``benchmark`` maps the days it was priced on to its price.

    Days on which nothing was priced are left out, and the number of periods in a year is counted from the data. That
    serves shares (about 252), coins (365) and mixtures with one rule.
    """
    traded = {d.day for d in days if d.traded}
    # A return on an unpriced day is zero by construction and would understate volatility.
    rows = [(d, r) for d, r in returns if d in traded]
    r = np.array([x for _, x in rows], dtype=float)
    n = len(r)
    names = (
        "volatility", "downside_deviation", "sharpe", "sortino", "calmar", "max_drawdown", "drawdown_days", "best_day",
        "worst_day", "positive_days", "var_95", "cvar_95", "beta", "alpha", "correlation", "tracking_error",
        "information_ratio",
    )  # fmt: skip
    out = {k: none("too_few_days", n) for k in names}
    if n < 2:
        return out
    span = (rows[-1][0] - rows[0][0]).days
    per_year = (n - 1) * YEAR / span if span else YEAR
    total = chain([x for _, x in returns])
    whole = (returns[-1][0] - returns[0][0]).days + 1
    fall = drawdowns(returns)
    out["max_drawdown"] = Figure(fall["max"], n)
    out["drawdown_days"] = Figure(float(fall["longest_days"]), n)
    out["best_day"], out["worst_day"] = Figure(float(r.max()), n), Figure(float(r.min()), n)
    out["positive_days"] = Figure(float((r > 0).mean()), n)
    daily_free = (1 + risk_free) ** (1 / per_year) - 1
    excess = r - daily_free
    if n >= MIN_VOLATILITY:
        out["volatility"] = Figure(float(r.std(ddof=1)) * math.sqrt(per_year), n)
        out["downside_deviation"] = Figure(
            float(np.sqrt(np.mean(np.minimum(excess, 0.0) ** 2))) * math.sqrt(per_year), n
        )
    yearly = annualise(total, whole)
    out["calmar"] = (
        none(yearly.reason or "", n) if yearly.value is None
        else none("no_drawdown", n) if fall["max"] < 1e-12
        else Figure(yearly.value / fall["max"], n)
    )  # fmt: skip
    if n < MIN_RATIO:
        return out
    spread, down = float(r.std(ddof=1)), float(np.sqrt(np.mean(np.minimum(excess, 0.0) ** 2)))
    out["sharpe"] = (
        Figure(float(excess.mean()) / spread * math.sqrt(per_year), n)
        if spread > 1e-12
        else none("no_variation", n)
    )
    out["sortino"] = (
        Figure(float(excess.mean()) / down * math.sqrt(per_year), n)
        if down > 1e-12
        else none("no_losing_days", n)
    )
    tail = tail_risk(r, 0.95)
    for key, value in (("var_95", tail.historical_var), ("cvar_95", tail.historical_cvar)):
        out[key] = Figure(value, n) if value is not None else none("too_few_days", n)

    compared = ("beta", "alpha", "correlation", "tracking_error", "information_ratio")
    if not benchmark:
        return out | {k: none("no_benchmark", n) for k in compared}
    # Both are measured between days on which both had a price, so a coin's weekend is not set against a closed exchange.
    index: dict[date, float] = {}
    level = 1.0
    for d, x in returns:
        level *= 1 + x
        index[d] = level
    shared = [d for d, _ in rows if benchmark.get(d) and index[d] > 0]
    pairs = [
        (index[d] / index[c] - 1, benchmark[d] / benchmark[c] - 1) for c, d in itertools.pairwise(shared)
    ]
    m = len(pairs)
    if m < MIN_RATIO:
        return out | {k: none("too_few_shared_days", m) for k in compared}
    per_year = m * YEAR / (shared[-1] - shared[0]).days
    daily_free = (1 + risk_free) ** (1 / per_year) - 1
    p, b = (np.array(c, dtype=float) for c in zip(*pairs, strict=True))
    if b.std() < 1e-12 or p.std() < 1e-12:
        return out | {k: none("no_variation", m) for k in compared}
    beta = float(np.cov(p, b, ddof=1)[0, 1] / b.var(ddof=1))
    out["beta"] = Figure(beta, m)
    out["correlation"] = Figure(float(np.corrcoef(p, b)[0, 1]), m)
    # Jensen's alpha: the average daily return that beta does not explain, times the periods of a year.
    out["alpha"] = Figure(float((p - daily_free).mean() - beta * (b - daily_free).mean()) * per_year, m)
    active = p - b
    error = float(active.std(ddof=1)) * math.sqrt(per_year)
    out["tracking_error"] = Figure(error, m)
    out["information_ratio"] = (
        Figure(float(active.mean()) * per_year / error, m) if error > 1e-12 else none("no_variation", m)
    )
    return out
