"""What a portfolio is worth now, and what follows from that. All of it is derived from the ledger."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from backend.core.clock import utcnow
from backend.core.errors import AppError, UnavailableError, ValidationError
from backend.core.money import ONE, ZERO, floor_to_step, store
from backend.modules.instruments.models import Instrument
from backend.modules.market_data.service import convert, get_candles, get_quote
from backend.modules.portfolio.ledger import METHOD_VERSION, Entry, Ledger, positions
from backend.modules.portfolio.models import ManualPrice, Portfolio, PortfolioValuation, Transaction
from backend.modules.portfolio.records import get_portfolio, instruments_of, ledger_of, load
from backend.modules.risk import analytics
from backend.modules.risk import holdings as book
from backend.modules.risk.domain import Correlation, Holding, correlation_matrix

__all__ = ["get_portfolio", "value_portfolio"]


@dataclass(frozen=True, slots=True)
class Position:
    instrument: Instrument
    instrument_id: uuid.UUID
    quantity: Decimal
    average_price: Decimal  # in the instrument's currency, with purchase fees inside
    cost_local: Decimal


@dataclass(slots=True)
class ValuedHolding:
    row: Position
    price: Decimal | None
    price_source: str | None  # provider id, "manual", "last_trade", or None
    price_at: datetime | None
    freshness: str
    fx_rate: Decimal | None
    fx_source: str | None
    market_value: Decimal | None
    cost: Decimal
    unrealised_pnl: Decimal | None
    price_effect: Decimal | None  # the part that comes from the price
    fx_effect: Decimal | None  # and the part that comes from the exchange rate
    income: Decimal


@dataclass(slots=True)
class PortfolioValue:
    value: Decimal | None
    cost: Decimal
    unrealised_pnl: Decimal | None
    complete: bool
    holdings: list[ValuedHolding]
    cash: Decimal = ZERO
    realised_pnl: Decimal = ZERO
    income: Decimal = ZERO
    costs: Decimal = ZERO
    contributed: Decimal = ZERO
    total_pnl: Decimal | None = None
    missing: list[str] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class PricePoint:
    day: date
    price: Decimal
    source: str


@dataclass(slots=True)
class OwnPrices:
    """Prices the user stated: in trades, or looked up by hand. Always shown under their own name."""

    points: dict[uuid.UUID, list[PricePoint]]
    splits: dict[uuid.UUID, list[tuple[date, Decimal]]]

    def factor(self, instrument: uuid.UUID, after: date, until: date) -> Decimal:
        """How many units one unit became between two days. An old price is divided by it."""
        out = ONE
        for day, ratio in self.splits.get(instrument, []):
            if after < day <= until:
                out *= ratio
        return out

    def latest(self, instrument: uuid.UUID, until: date) -> PricePoint | None:
        found = None
        for p in self.points.get(instrument, []):
            if p.day > until:
                break
            found = p
        if found is None:
            return None
        return PricePoint(found.day, found.price / self.factor(instrument, found.day, until), found.source)


def own_prices(db: Session, user_id: uuid.UUID, entries: Sequence[Entry]) -> OwnPrices:
    points: dict[uuid.UUID, dict[date, PricePoint]] = {}
    splits: dict[uuid.UUID, dict[date, Decimal]] = {}
    for e in entries:
        if e.instrument is None:
            continue
        day = e.at.date()
        if e.type in ("buy", "sell", "transfer_in") and e.price > 0:
            points.setdefault(e.instrument, {})[day] = PricePoint(day, e.price, "last_trade")
        elif e.type == "split" and e.ratio:
            # The same split is recorded once per account that held the instrument.
            splits.setdefault(e.instrument, {})[day] = e.ratio
    involved = {x for e in entries for x in (e.instrument, e.related) if x}
    if involved:
        for m in db.scalars(
            select(ManualPrice).where(ManualPrice.user_id == user_id, ManualPrice.instrument_id.in_(involved))
        ):
            points.setdefault(m.instrument_id, {})[m.day] = PricePoint(m.day, m.price, "manual")
    return OwnPrices(
        {k: sorted(v.values(), key=lambda p: p.day) for k, v in points.items()},
        {k: sorted(v.items()) for k, v in splits.items()},
    )


def own_rates(db: Session, portfolio_id: uuid.UUID) -> dict[str, list[tuple[date, Decimal]]]:
    """Exchange rates the user stated, oldest first. They serve currencies that no source covers."""
    rows = db.execute(
        select(Transaction.currency, Transaction.traded_at, Transaction.fx_rate)
        .where(
            Transaction.portfolio_id == portfolio_id, Transaction.voided_at.is_(None), Transaction.fx_source == "manual"
        )
        .order_by(Transaction.traded_at, Transaction.seq)
    )  # fmt: skip
    out: dict[str, list[tuple[date, Decimal]]] = {}
    for currency, at, rate in rows:
        out.setdefault(currency, []).append((at.date(), rate))
    return out


def _price(
    db: Session, i: Instrument, own: OwnPrices
) -> tuple[Decimal | None, str | None, datetime | None, str]:
    if i.source_id and i.status != "delisted":
        try:
            q = get_quote(db, i, max_age=timedelta(seconds=30))
            return q.last, q.source, q.provider_ts, q.freshness
        except UnavailableError:
            pass
    if point := own.latest(i.id, utcnow().date()):
        return point.price, point.source, datetime.combine(point.day, time(), UTC), point.source
    return None, None, None, "unavailable"


def value_portfolio(
    db: Session, portfolio: Portfolio, entries: Sequence[Entry] | None = None, ledger: Ledger | None = None
) -> PortfolioValue:
    """Totals that need a price are None when any holding lacks one; ``missing`` names those holdings."""
    if entries is None:
        entries = load(db, portfolio.id)
    if ledger is None:
        ledger = ledger_of(db, portfolio, entries)
    multipliers = {e.instrument: e.multiplier for e in entries if e.instrument}
    held = positions(ledger)
    instruments = instruments_of(db, {p.instrument for p in held})
    own, rates = own_prices(db, portfolio.user_id, entries), own_rates(db, portfolio.id)
    items: list[ValuedHolding] = []
    for p in held:
        i = instruments[p.instrument]
        multiplier = multipliers.get(p.instrument) or i.spec.multiplier
        row = Position(i, i.id, p.quantity, p.cost_local / (p.quantity * multiplier), p.cost_local)
        price, source, at, freshness = _price(db, i, own)
        rate: Decimal | None
        fx_source: str | None
        try:
            c = convert(db, i.quote_currency, portfolio.currency)
            rate, fx_source = c.rate, c.source
        except UnavailableError:
            stated = rates.get(i.quote_currency)
            rate, fx_source = (stated[-1][1], "last_trade") if stated else (None, None)
        income = ledger.income.get(i.id, ZERO)
        if price is None or rate is None:
            why = "unavailable" if price is None else "fx_unavailable"
            items.append(
                ValuedHolding(row, price, source, at, why, rate, fx_source, None, p.cost_base, None, None, None, income)
            )  # fmt: skip
            continue
        local = p.quantity * multiplier * price
        value = local * rate
        items.append(
            ValuedHolding(
                row, price, source, at, freshness, rate, fx_source, value, p.cost_base, value - p.cost_base,
                (local - p.cost_local) * rate, p.cost_local * rate - p.cost_base, income,
            )
        )  # fmt: skip
    missing = [h.row.instrument.symbol for h in items if h.market_value is None]
    cost, cash = sum((h.cost for h in items), ZERO), ledger.cash_total
    out = PortfolioValue(
        None, cost, None, not missing, items, cash, ledger.realised_total, ledger.income_total, ledger.costs,
        ledger.contributed, None, missing,
    )  # fmt: skip
    if not missing:
        market = sum((h.market_value or ZERO for h in items), ZERO)
        out.value, out.unrealised_pnl = market + cash, market - cost
        out.total_pnl = out.value - out.contributed
    return out


def risk_holdings(v: PortfolioValue) -> list[Holding]:
    return [
        Holding(
            i.row.instrument.symbol,
            i.row.instrument.asset_class,
            i.row.instrument.quote_currency,
            i.market_value,
        )
        for i in v.holdings
        if i.market_value is not None
    ]


GROUPS = ("asset_class", "instrument", "currency", "exchange", "country", "sector")


def allocation(v: PortfolioValue, currency: str) -> dict[str, list[dict[str, Any]]]:
    """Shares of the market value. An unknown property is its own group and is never guessed.

    A fund is counted under its own country and sector. What it holds inside is not known here and is not claimed.
    """
    if not v.complete or v.value is None or v.value <= 0:
        return {}
    keys = {
        "asset_class": lambda i: i.asset_class,
        "instrument": lambda i: i.symbol,
        "currency": lambda i: i.quote_currency,
        "exchange": lambda i: i.exchange.name,
        "country": lambda i: i.country,
        "sector": lambda i: i.sector,
    }
    out = {}
    for name, key in keys.items():
        groups: dict[str | None, Decimal] = {}
        for h in v.holdings:
            k = key(h.row.instrument)
            groups[k] = groups.get(k, ZERO) + (h.market_value or ZERO)
        if v.cash:
            k = currency if name == "currency" else "cash"
            groups[k] = groups.get(k, ZERO) + v.cash
        out[name] = [
            {"key": k, "value": x, "share": x / v.value}
            for k, x in sorted(groups.items(), key=lambda kv: -kv[1])
        ]
    return out


def record_valuation(db: Session, portfolio: Portfolio, v: PortfolioValue) -> None:
    """Store today's value. Incomplete valuations are never stored, so history has gaps, not guesses."""
    if not v.complete or v.value is None:
        return
    now = utcnow()
    values = {
        "value": store(v.value), "cost": store(v.cost), "complete": True, "method": METHOD_VERSION, "recorded_at": now,
    }  # fmt: skip
    db.execute(
        insert(PortfolioValuation)
        .values(portfolio_id=portfolio.id, day=datetime.combine(now.date(), time(), now.tzinfo), **values)
        .on_conflict_do_update(index_elements=["portfolio_id", "day"], set_=values)
    )


def correlations(db: Session, instruments: list[Instrument], days: int = 180) -> dict[str, Any]:
    prices: dict[str, dict[int, float]] = {}
    unavailable: list[str] = []
    for i in instruments:
        try:
            series = get_candles(db, i, "1d", limit=days, closed_only=True)
        except AppError:
            unavailable.append(i.symbol)
            continue
        prices[i.symbol] = {int(c.ts.timestamp()): float(c.close) for c in series.candles}
    result = correlation_matrix(prices) if prices else Correlation([], [], [])
    return {
        "keys": result.keys,
        "matrix": result.matrix,
        "samples": result.samples,
        "unavailable": unavailable,
        "window_days": days,
    }


def rebalance(
    db: Session,
    portfolio: Portfolio,
    method: str,
    targets: dict[uuid.UUID, Decimal],
    cash_weight: Decimal,
    fee_rate: Decimal,
    days: int = 180,
) -> dict[str, Any]:
    """The trades that would reach the wanted weights. A calculation only: nothing is ordered or changed."""
    v = value_portfolio(db, portfolio)
    if not v.complete or v.value is None:
        raise UnavailableError("market_data_unavailable", "positions cannot be valued right now")
    if v.value <= 0 or not v.holdings:
        raise ValidationError("nothing_to_rebalance", "there is nothing to rebalance")
    instruments = [h.row.instrument for h in v.holdings]
    closes, missing, _ = book.daily_closes(db, instruments, days)
    returns = closes[1:] / closes[:-1] - 1 if len(closes) > analytics.MIN_RETURNS else None
    if method == "custom":
        if set(targets) != {i.id for i in instruments}:
            raise ValidationError("weights_incomplete", "give a weight for every holding", field="targets")
        if abs(sum(targets.values()) + cash_weight - 1) > Decimal("0.0001"):
            raise ValidationError("weights_sum", "the weights and cash must add up to 100%", field="targets")
        wanted = [targets[i.id] for i in instruments]
    else:
        if method == "inverse_volatility" and returns is None:
            raise UnavailableError(
                "not_enough_data", "there is too little shared price history", missing=missing
            )
        spread = (
            [float(x) for x in returns.std(axis=0, ddof=1)]
            if returns is not None
            else [1.0] * len(instruments)
        )
        wanted = [Decimal(repr(w)) for w in analytics.target_weights(method, spread, float(1 - cash_weight))]
    whole = v.value

    def trades(invested: Decimal) -> tuple[list[dict[str, Any]], Decimal, Decimal]:
        rows: list[dict[str, Any]] = []
        turnover = ZERO
        for h, weight in zip(v.holdings, wanted, strict=True):
            assert h.market_value is not None and h.price is not None
            unit = h.market_value / h.row.quantity  # value of one unit in portfolio currency
            goal = invested * weight
            change = floor_to_step(abs(goal - h.market_value) / unit, h.row.instrument.spec.quantity_step)
            change = change if goal >= h.market_value else -change
            turnover += abs(change) * unit
            rows.append({
                "instrument_id": h.row.instrument_id, "symbol": h.row.instrument.symbol, "current_weight": h.market_value / whole,
                "target_weight": weight, "quantity_change": change, "value_change": change * unit, "price": h.price,
                "price_source": h.price_source, "freshness": h.freshness, "weight_after": (h.market_value + change * unit) / whole,
            })  # fmt: skip
        left = v.cash - sum((Decimal(r["value_change"]) for r in rows), ZERO) - turnover * fee_rate
        return rows, turnover, left

    rows, turnover, cash_after = trades(whole)
    reserve = ZERO
    for attempt in range(20):
        if cash_after >= 0 or v.cash < 0:
            break
        # The fees must be paid from somewhere, so slightly less is invested. Growing steps get past rounded quantities.
        reserve -= cash_after * 2**attempt
        rows, turnover, cash_after = trades(whole - reserve)

    def statistics(key: str) -> dict[str, Any] | None:
        found = (
            analytics.portfolio_statistics([float(r[key]) for r in rows], closes)
            if returns is not None
            else None
        )
        return found and {"annual_volatility": found["annual_volatility"], "var_95": found["tail"][0].historical_var, "max_drawdown": found["max_drawdown"]}  # fmt: skip

    return {
        "method": method, "currency": portfolio.currency, "value": v.value, "rows": rows, "turnover": turnover,
        "turnover_fraction": turnover / v.value, "estimated_fees": turnover * fee_rate, "fee_rate": fee_rate,
        "cash_before": v.cash, "cash_after": cash_after,
        "before": statistics("current_weight"), "after": statistics("weight_after"), "missing": missing,
    }  # fmt: skip
