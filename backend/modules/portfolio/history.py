"""The portfolio day by day, from its transactions and the prices of those days, and the returns that follow."""

from __future__ import annotations

import contextlib
import threading
import uuid
from bisect import bisect_right
from collections import OrderedDict
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from backend.adapters.registry import providers
from backend.core.clock import utcnow
from backend.core.errors import AppError, UnavailableError
from backend.core.money import ONE, ZERO
from backend.modules.instruments.models import Instrument
from backend.modules.market_data.service import FX_CARRY, convert, get_candles, get_quote, rate_series
from backend.modules.portfolio import performance as perf
from backend.modules.portfolio.ledger import Entry, Ledger
from backend.modules.portfolio.models import Portfolio
from backend.modules.portfolio.records import instruments_of, load
from backend.modules.portfolio.service import OwnPrices, allocation, own_prices, own_rates, value_portfolio

CARRY = timedelta(days=10)  # how long a market price may stand in for missing days, such as holidays
MISMATCH = Decimal("0.4")


@dataclass(slots=True)
class Series:
    """Values by day, read as "the latest one up to a day"."""

    days: list[date]
    values: list[Decimal]

    @classmethod
    def of(cls, found: dict[date, Decimal]) -> Series:
        days = sorted(found)
        return cls(days, [found[d] for d in days])

    def at(self, day: date) -> tuple[date, Decimal] | None:
        i = bisect_right(self.days, day)
        return (self.days[i - 1], self.values[i - 1]) if i else None


@dataclass(slots=True)
class History:
    currency: str
    days: list[perf.Day] = field(default_factory=list)
    contributed: list[Decimal] = field(default_factory=list)
    carried: int = 0  # days on which something was valued at an old price of the user's own
    missing: list[str] = field(default_factory=list)
    issues: list[dict[str, Any]] = field(default_factory=list)


class Prices:
    """Market prices, own prices and exchange rates for a period."""

    def __init__(
        self, db: Session, currency: str, instruments: dict[uuid.UUID, Instrument], own: OwnPrices,
        stated: dict[str, list[tuple[date, Decimal]]], start: date, end: date,
    ) -> None:  # fmt: skip
        self.currency, self.instruments, self.own, self.end = currency, instruments, own, end
        self.market = {k: self._market(db, i, start) for k, i in instruments.items()}
        self.fx: dict[str, Series] = {}
        for c in {i.quote_currency for i in instruments.values()} - {currency}:
            self.fx[c] = Series.of(rate_series(db, c, currency, start, end))
        self.stated = {c: Series.of(dict(rows)) for c, rows in stated.items()}

    def _market(self, db: Session, i: Instrument, start: date) -> Series:
        if not i.source_id:
            return Series([], [])
        since = datetime.combine(start - CARRY, time(), UTC)
        try:
            candles = get_candles(db, i, "1d", start=since, limit=20_000, closed_only=True).candles
        except AppError:
            return Series([], [])
        provider = providers().get(i.source_id)
        found = {c.ts.date(): c.close for c in candles}
        if provider is not None and provider.info.split_adjusted:
            # The source divided old prices by later splits; the ledger holds the units of that time.
            found = {d: p * self.own.factor(i.id, d, self.end) for d, p in found.items()}
        return Series.of(found)

    def rate(self, currency: str, day: date) -> Decimal | None:
        if currency == self.currency:
            return ONE
        found = self.fx[currency].at(day)
        if found and day - found[0] <= FX_CARRY:
            return found[1]
        stated = self.stated.get(currency)
        own = stated.at(day) if stated else None
        return own[1] if own else None

    def at(self, instrument: uuid.UUID, day: date) -> tuple[Decimal, date, bool] | None:
        """(price, its day, whether it is the market's)"""
        market = self.market[instrument].at(day)
        if market and day - market[0] <= CARRY:
            # Units change on the day of a split, so an older price is brought to today's units.
            return market[1] / self.own.factor(instrument, market[0], day), market[0], True
        own = self.own.latest(instrument, day)
        return (own.price, own.day, False) if own else None


def build(db: Session, portfolio: Portfolio, entries: Sequence[Entry] | None = None) -> History:
    entries = load(db, portfolio.id) if entries is None else entries
    out = History(portfolio.currency)
    if not entries:
        return out
    today = utcnow().date()
    first = entries[0].at.date()
    involved = {x for e in entries for x in (e.instrument, e.related) if x}
    instruments = instruments_of(db, involved)
    own = own_prices(db, portfolio.user_id, entries)
    prices = Prices(db, portfolio.currency, instruments, own, own_rates(db, portfolio.id), first, today)
    ledger = Ledger(portfolio.cost_basis, portfolio.track_cash)
    multiplier = {i.id: i.spec.multiplier for i in instruments.values()}
    pending = list(entries)[::-1]
    missing: dict[str, None] = {}
    day = first
    while day <= today:
        inflow = outflow = ZERO
        traded = False
        while pending and pending[-1].at.date() <= day:
            e = pending.pop()
            effect = ledger.apply(e)
            flows = [effect.external] if effect.external else []
            if effect.moved:
                i, quantity, fallback = effect.moved
                price, rate = prices.at(i, day), prices.rate(instruments[i].quote_currency, day)
                worth = abs(quantity) * price[0] * multiplier[i] * rate if price and rate else fallback
                flows.append(worth if quantity > 0 else -worth)
            inflow += sum((f for f in flows if f > 0), ZERO)
            outflow -= sum((f for f in flows if f < 0), ZERO)
            traded = True
        value: Decimal | None = ledger.cash_total
        old = False
        for i, quantity in ledger.quantities().items():
            if quantity <= 0:
                continue
            found, rate = prices.at(i, day), prices.rate(instruments[i].quote_currency, day)
            if found is None or rate is None:
                missing[instruments[i].symbol] = None
                value = None
                continue
            traded = traded or found[1] == day
            old = old or (not found[2] and day - found[1] > CARRY)
            if value is not None:
                value += quantity * multiplier[i] * found[0] * rate
        out.carried += old
        out.days.append(perf.Day(day, value, inflow, outflow, traded))
        out.contributed.append(ledger.contributed)
        day += timedelta(days=1)
    # Today ends with the same value as the page shows, not with yesterday's close.
    now = value_portfolio(db, portfolio, entries, ledger)
    out.days[-1] = replace(out.days[-1], value=now.value)
    out.missing = list(missing)
    out.issues = _mismatches(entries, instruments, prices)
    return out


def _mismatches(
    entries: Sequence[Entry], instruments: dict[uuid.UUID, Instrument], prices: Prices
) -> list[dict[str, Any]]:
    """Trades far away from the market price of the day: a typing error, or a split that was not recorded."""
    out = []
    for e in entries:
        if e.type not in ("buy", "sell") or e.instrument is None:
            continue
        market = prices.market[e.instrument].at(e.at.date())
        if market is None or e.at.date() - market[0] > CARRY or not market[1]:
            continue
        ratio = e.price / (market[1] / prices.own.factor(e.instrument, market[0], e.at.date()))
        if not 1 - MISMATCH < ratio < 1 / (1 - MISMATCH):
            out.append(
                {
                    "code": "price_far_from_market", "transaction_id": e.id, "symbol": instruments[e.instrument].symbol,
                    "date": e.at.date(), "price": e.price, "market_price": e.price / ratio,
                }
            )  # fmt: skip
    return out[:50]


# --- cache -------------------------------------------------------------------------------------

_CACHE: OrderedDict[tuple[uuid.UUID, int, int], History] = OrderedDict()
_LOCK = threading.Lock()


def history(db: Session, portfolio: Portfolio) -> History:
    """Built once a minute at most. A change of the portfolio changes its revision and so the key."""
    key = (portfolio.id, portfolio.revision, int(utcnow().timestamp()) // 60)
    with _LOCK:
        if key in _CACHE:
            _CACHE.move_to_end(key)
            return _CACHE[key]
    result = build(db, portfolio)
    with _LOCK:
        _CACHE[key] = result
        while len(_CACHE) > 200:
            _CACHE.popitem(last=False)
    return result


def combine(db: Session, histories: Sequence[History], currency: str) -> History:
    """Several portfolios as one, each day converted at that day's rate."""
    filled = [h for h in histories if h.days]
    out = History(currency)
    if not filled:
        return out
    first, last = min(h.days[0].day for h in filled), max(h.days[-1].day for h in filled)
    fx = {
        c: Series.of(rate_series(db, c, currency, first, last))
        for c in {h.currency for h in filled} - {currency}
    }
    today: dict[str, Decimal | None] = {}
    for c in fx:
        try:
            today[c] = convert(db, c, currency).rate
        except UnavailableError:
            today[c] = None
    paid: dict[int, Decimal] = dict.fromkeys(range(len(filled)), ZERO)
    total = ZERO
    for n in range((last - first).days + 1):
        day = first + timedelta(days=n)
        value: Decimal | None = ZERO
        inflow = outflow = ZERO
        traded = False
        for k, h in enumerate(filled):
            offset = (day - h.days[0].day).days
            if offset < 0:
                continue
            d = h.days[offset]
            if h.currency == currency:
                rate: Decimal | None = ONE
            else:
                found = fx[h.currency].at(day)
                rate = found[1] if found and day - found[0] <= FX_CARRY else None
                if day == last:
                    rate = today[h.currency]
            step = h.contributed[offset] - paid[k]
            if rate is None:
                if d.value or d.inflow or d.outflow or step:
                    value = None
                continue
            paid[k] = h.contributed[offset]
            total += step * rate
            inflow, outflow, traded = inflow + d.inflow * rate, outflow + d.outflow * rate, traded or d.traded
            if value is not None:
                value = None if d.value is None else value + d.value * rate
        out.days.append(perf.Day(day, value, inflow, outflow, traded))
        out.contributed.append(total)
    out.carried = max(h.carried for h in filled)
    out.missing = sorted({m for h in filled for m in h.missing})
    return out


# --- the answer --------------------------------------------------------------------------------


def benchmark_prices(db: Session, benchmark: Instrument, currency: str, start: date) -> dict[date, Decimal]:
    """Closing prices in the portfolio's currency. Dividends are not in them, and the page says so."""
    since = datetime.combine(start - CARRY, time(), UTC)
    candles = get_candles(db, benchmark, "1d", start=since, limit=20_000, closed_only=True).candles
    found = {c.ts.date(): c.close for c in candles}
    with contextlib.suppress(AppError):
        q = get_quote(db, benchmark)
        if q.provider_ts.date() == utcnow().date():  # today's value of the portfolio is live as well
            found[q.provider_ts.date()] = q.last
    if benchmark.quote_currency == currency:
        return found
    fx = Series.of(rate_series(db, benchmark.quote_currency, currency, start - CARRY, utcnow().date()))
    out = {}
    for day, price in found.items():
        rate = fx.at(day)
        if rate and day - rate[0] <= FX_CARRY:
            out[day] = price * rate[1]
    return out


def _result(r: perf.PeriodResult) -> dict[str, Any]:
    return {
        "start": r.start, "end": r.end, "start_value": r.start_value, "end_value": r.end_value, "net_flow": r.net_flow,
        "gain": r.gain, "twr": r.twr, "twr_annual": r.twr_annual, "mwr": r.mwr, "mwr_period": r.mwr_period,
        "shortened": r.shortened,
    }  # fmt: skip


def report(
    db: Session, h: History, period: str = "all", benchmark: Instrument | None = None, risk_free: float = 0.0,
    start: date | None = None,
) -> dict[str, Any]:  # fmt: skip
    """Everything the performance page shows, for one period and in summary for all of them."""
    head = {
        "currency": h.currency, "period": "custom" if start else period, "method": perf.METHOD_VERSION,
        "risk_free": risk_free, "carried_days": h.carried, "missing": h.missing, "issues": h.issues,
    }  # fmt: skip
    if not h.days:
        return head | {"status": "no_transactions"}
    end, first = h.days[-1].day, h.days[0].day
    begin = start or perf.period_start(period, end, first)
    chosen = perf.period(h.days, begin)
    inside = [(d, c) for d, c in zip(h.days, h.contributed, strict=True) if d.day > chosen.start]
    returns = perf.daily_returns([d for d, _ in inside], chosen.start_value or ZERO) if chosen.start_value is not None else "missing_prices"  # fmt: skip
    prices: dict[date, Decimal] = {}
    compared: dict[str, Any] | None = None
    if benchmark is not None:
        try:
            prices = benchmark_prices(db, benchmark, h.currency, chosen.start)
        except AppError as exc:
            compared = {"id": benchmark.id, "symbol": benchmark.symbol, "status": exc.code}
        else:
            opening, closing = Series.of(prices).at(chosen.start), Series.of(prices).at(chosen.end)
            total = float(closing[1] / opening[1]) - 1 if opening and closing and chosen.end > chosen.start else None  # fmt: skip
            compared = {
                "id": benchmark.id, "symbol": benchmark.symbol, "status": "ok" if total is not None else "no_prices", "return": total,
                "excess": chosen.twr.value - total if total is not None and chosen.twr.value is not None else None,
            }  # fmt: skip
    index: dict[date, float] = {}
    level = 1.0
    if not isinstance(returns, str):
        for day, r in returns:
            level *= 1 + r
            index[day] = level
    marks, opening = Series.of(prices), Series.of(prices).at(chosen.start)
    curve = []
    for d, contributed in inside:
        mark = marks.at(d.day)
        curve.append(
            {
                "day": d.day, "value": d.value, "contributed": contributed, "index": index.get(d.day),
                "benchmark": float(mark[1] / opening[1]) if mark and opening else None,
            }
        )  # fmt: skip
    step = len(curve) // 1500 + 1  # a chart cannot show more
    out = head | {
        "status": "ok", "first_day": first, "result": _result(chosen), "benchmark": compared,
        "curve": [p for i, p in enumerate(curve) if (len(curve) - 1 - i) % step == 0],
        "periods": [
            {"period": p, **_result(perf.period(h.days, perf.period_start(p, end, first)))} for p in perf.PERIODS
        ],
    }  # fmt: skip
    if isinstance(returns, str) or not returns:
        reason = returns if isinstance(returns, str) else "no_capital"
        return out | {"risk": None, "risk_reason": reason, "monthly": [], "drawdown": []}
    falls = perf.drawdowns(returns)
    # Months are shown for the whole history, because a calendar with holes is of little use.
    whole = perf.daily_returns(h.days)
    return out | {
        "risk": perf.risk_metrics(
            [d for d, _ in inside], returns, risk_free, {d: float(p) for d, p in prices.items()} or None
        ),
        "risk_reason": None,
        "worst_drawdown": falls["worst"],
        "current_drawdown": falls["current"],
        "monthly": perf.monthly_returns(whole) if not isinstance(whole, str) else [],
        "drawdown": [{"day": d, "depth": x} for i, (d, _, x) in enumerate(falls["curve"]) if i % step == 0],
    }


def income(db: Session, portfolio: Portfolio, entries: Sequence[Entry]) -> dict[str, Any]:
    """Dividends and interest by month and by instrument, before tax, at the rate of the day they were paid."""
    months: dict[str, Decimal] = {}
    by: dict[uuid.UUID | None, Decimal] = {}
    year = utcnow().date() - timedelta(days=365)
    recent = ZERO
    for e in entries:
        if e.type not in ("dividend", "interest"):
            continue
        amount = e.amount * e.fx_rate
        months[f"{e.at:%Y-%m}"] = months.get(f"{e.at:%Y-%m}", ZERO) + amount
        by[e.instrument] = by.get(e.instrument, ZERO) + amount
        if e.at.date() > year:
            recent += amount
    names = instruments_of(db, {i for i in by if i})
    return {
        "currency": portfolio.currency, "total": sum(months.values(), ZERO), "last_12_months": recent,
        "months": [{"month": m, "amount": a} for m, a in sorted(months.items())],
        "by_instrument": [
            {"instrument_id": i, "symbol": names[i].symbol if i else None, "amount": a}
            for i, a in sorted(by.items(), key=lambda kv: -kv[1])
        ],
    }  # fmt: skip


def wealth(db: Session, portfolios: Sequence[Portfolio], currency: str) -> dict[str, Any]:
    """Today over all portfolios. A total is given only when every part of it is known."""
    keys = (
        "value",
        "cost",
        "unrealised_pnl",
        "realised_pnl",
        "income",
        "costs",
        "contributed",
        "cash",
        "total_pnl",
    )
    totals: dict[str, Decimal | None] = dict.fromkeys(keys, ZERO)
    rows, missing = [], []
    merged: dict[uuid.UUID, dict[str, Any]] = {}
    groups: dict[str, dict[str | None, Decimal]] = {}
    for p in portfolios:
        v = value_portfolio(db, p)
        try:
            rate: Decimal | None = convert(db, p.currency, currency).rate
        except UnavailableError:
            rate = None
        missing += v.missing if rate else [f"{p.currency}/{currency}"]
        for k in keys:
            x, now = getattr(v, k), totals[k]
            # Realised amounts were fixed in the portfolio's currency; they are shown at today's rate.
            totals[k] = now + x * rate if now is not None and x is not None and rate else None
        h = history(db, p)
        day = perf.period(h.days, perf.period_start("1d", h.days[-1].day, h.days[0].day)) if h.days else None
        rows.append(
            {
                "id": p.id, "name": p.name, "currency": p.currency, "value": v.value, "total_pnl": v.total_pnl,
                "value_in_currency": v.value * rate if v.value is not None and rate else None,
                "day_gain": day.gain if day else None, "day_return": day.twr if day else None, "complete": v.complete,
                "holdings": len(v.holdings), "missing": v.missing,
            }
        )  # fmt: skip
        if rate is None:
            continue
        for x in v.holdings:
            i = x.row.instrument
            row = merged.setdefault(
                i.id,
                {
                    "instrument_id": i.id, "symbol": i.symbol, "name": i.name, "asset_class": i.asset_class, "value": ZERO,
                    "cost": ZERO, "freshness": x.freshness, "price": x.price, "quote_currency": i.quote_currency,
                },
            )  # fmt: skip
            row["cost"] += x.cost * rate
            row["value"] = (
                None
                if row["value"] is None or x.market_value is None
                else row["value"] + x.market_value * rate
            )
        if v.complete:
            for name, shares in _shares(v, p.currency).items():
                for key, amount in shares.items():
                    group = groups.setdefault(name, {})
                    group[key] = group.get(key, ZERO) + amount * rate
    total = totals["value"]
    holdings = sorted(merged.values(), key=lambda r: -(r["value"] or ZERO))
    for r in holdings:
        r["pnl"] = r["value"] - r["cost"] if r["value"] is not None else None
        r["pnl_share"] = r["pnl"] / r["cost"] if r["pnl"] is not None and r["cost"] > 0 else None
        r["weight"] = r["value"] / total if r["value"] is not None and total and total > 0 else None
    return {
        "currency": currency, "as_of": utcnow(), "complete": not missing, "missing": sorted(set(missing)), **totals,
        "portfolios": rows, "holdings": holdings,
        "allocation": {
            name: [
                {"key": k, "value": x, "share": x / total} for k, x in sorted(g.items(), key=lambda kv: -kv[1])
            ]
            for name, g in groups.items()
        }
        if total and total > 0 and not missing
        else {},
    }  # fmt: skip


def _shares(v: Any, currency: str) -> dict[str, dict[str | None, Decimal]]:
    return {
        name: {r["key"]: r["value"] for r in rows}
        for name, rows in allocation(v, currency).items()
        if name in ("asset_class", "currency", "country", "sector")
    }
