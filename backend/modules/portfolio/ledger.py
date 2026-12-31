"""The transaction ledger: replays transactions into lots, cash, realised results and external flows.

Pure and exact. Nothing here reads a price, a clock or a database, so the same transactions always give the same
result. The accounting rules are explained in docs/PORTFOLIO_METHODOLOGY.md; change METHOD_VERSION with them.

Amounts are kept twice: in the instrument's currency ("local") and in the portfolio's currency ("base"), converted at
the rate of the transaction. Cash is held in the portfolio's currency only.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import datetime
from decimal import Decimal

from backend.core.errors import ValidationError
from backend.core.money import ONE, STORAGE_QUANT, ZERO

METHOD_VERSION = "ledger-1"
METHODS = ("fifo", "average")

# Order of transactions that carry the same time, which is usual when only a date is known. A split applies before the
# day's trades because those already have post-split prices, and purchases come before sales.
PRIORITY = {
    "deposit": 0, "transfer_in": 0, "cash_adjustment": 0,
    "split": 1, "stock_dividend": 1, "merger": 1, "spin_off": 1,
    "buy": 2, "dividend": 3, "interest": 3, "fee": 3, "tax": 3,
    "sell": 4, "transfer_out": 4, "withdrawal": 5,
}  # fmt: skip
TYPES = tuple(PRIORITY)
TRADES = frozenset({"buy", "sell", "transfer_in", "transfer_out"})
CORPORATE = frozenset({"split", "stock_dividend", "merger", "spin_off"})
CASH_ONLY = frozenset({"deposit", "withdrawal", "cash_adjustment"})
SIGNED = frozenset(
    {"interest", "cash_adjustment"}
)  # may be negative: interest paid, or a correction downwards


@dataclass(frozen=True, slots=True)
class Entry:
    """One transaction. Which fields matter depends on the type; see ``check``."""

    id: uuid.UUID
    seq: int
    type: str
    at: datetime
    account: uuid.UUID
    instrument: uuid.UUID | None = None
    related: uuid.UUID | None = None
    quantity: Decimal = ZERO
    price: Decimal = ZERO
    amount: Decimal = ZERO
    fees: Decimal = ZERO
    taxes: Decimal = ZERO
    ratio: Decimal | None = None
    cost_fraction: Decimal | None = None
    fx_rate: Decimal = ONE
    multiplier: Decimal = ONE

    @property
    def order(self) -> tuple[datetime, int, int]:
        return self.at, PRIORITY[self.type], self.seq


@dataclass(slots=True)
class Lot:
    opened_at: datetime | None  # None once purchases of different dates were averaged
    quantity: Decimal
    cost_local: Decimal
    cost_base: Decimal


@dataclass(frozen=True, slots=True)
class Realised:
    """One lot, or part of one, that was closed."""

    entry: uuid.UUID
    instrument: uuid.UUID
    account: uuid.UUID
    opened_at: datetime | None
    closed_at: datetime
    quantity: Decimal
    proceeds_base: Decimal
    cost_base: Decimal

    @property
    def pnl(self) -> Decimal:
        return self.proceeds_base - self.cost_base


@dataclass(frozen=True, slots=True)
class Effect:
    """What one transaction did, for the performance calculation."""

    cash: Decimal = ZERO
    external: Decimal = ZERO  # money that entered (+) or left (−) the portfolio
    moved: tuple[uuid.UUID, Decimal, Decimal] | None = (
        None  # instrument, signed quantity, value if no price is known
    )


@dataclass(slots=True)
class Ledger:
    method: str
    track_cash: bool = True
    lots: dict[tuple[uuid.UUID, uuid.UUID], list[Lot]] = field(default_factory=dict)  # (account, instrument)
    cash: dict[uuid.UUID, Decimal] = field(default_factory=dict)  # per account, in base currency
    realised: list[Realised] = field(default_factory=list)
    income: dict[uuid.UUID | None, Decimal] = field(default_factory=dict)  # gross, per instrument
    costs: Decimal = ZERO  # fees and taxes that belong to no purchase or sale
    contributed: Decimal = ZERO  # deposits less withdrawals, with securities moved in or out at their cost
    fees: Decimal = (
        ZERO  # every fee paid, for information; those of trades are already inside cost and proceeds
    )
    taxes: Decimal = ZERO

    # --- reading ---------------------------------------------------------------------------

    @property
    def cash_total(self) -> Decimal:
        return sum(self.cash.values(), ZERO)

    @property
    def realised_total(self) -> Decimal:
        return sum((r.pnl for r in self.realised), ZERO)

    @property
    def income_total(self) -> Decimal:
        return sum(self.income.values(), ZERO)

    def quantities(self) -> dict[uuid.UUID, Decimal]:
        out: dict[uuid.UUID, Decimal] = {}
        for (_, instrument), lots in self.lots.items():
            if lots:
                out[instrument] = out.get(instrument, ZERO) + sum((x.quantity for x in lots), ZERO)
        return out

    def held(self, account: uuid.UUID, instrument: uuid.UUID) -> Decimal:
        return sum((x.quantity for x in self.lots.get((account, instrument), ())), ZERO)

    # --- writing ---------------------------------------------------------------------------

    def _add(self, account: uuid.UUID, instrument: uuid.UUID, lot: Lot) -> None:
        lots = self.lots.setdefault((account, instrument), [])
        if self.method == "average" and lots:
            pool = lots[0]
            if pool.opened_at != lot.opened_at:
                pool.opened_at = None
            pool.quantity += lot.quantity
            pool.cost_local += lot.cost_local
            pool.cost_base += lot.cost_base
        else:
            lots.append(lot)

    def _take(self, e: Entry, quantity: Decimal) -> list[Lot]:
        """Remove a quantity, oldest lots first, and return the pieces with their share of the cost."""
        assert e.instrument is not None
        lots = self.lots.get((e.account, e.instrument), [])
        available = sum((x.quantity for x in lots), ZERO)
        if quantity > available:
            raise ValidationError(
                "insufficient_quantity", "more units would leave than are held at that time", field="quantity",
                available=available, date=e.at.date().isoformat(),
            )  # fmt: skip
        pieces, left = [], quantity
        while left > 0:
            lot = lots[0]
            if lot.quantity <= left:
                pieces.append(lots.pop(0))
                left -= lot.quantity
                continue
            share = left / lot.quantity
            piece = Lot(lot.opened_at, left, lot.cost_local * share, lot.cost_base * share)
            lot.quantity -= piece.quantity
            lot.cost_local -= piece.cost_local
            lot.cost_base -= piece.cost_base
            pieces.append(piece)
            left = ZERO
        return pieces

    def _need(self, e: Entry) -> list[Lot]:
        """The lots a corporate action applies to. An action on nothing is a mistake in the records."""
        assert e.instrument is not None
        lots = self.lots.get((e.account, e.instrument), [])
        if not lots:
            raise ValidationError(
                "nothing_held", "the account holds none of this instrument at that time", field="instrument_id",
                date=e.at.date().isoformat(),
            )  # fmt: skip
        return lots

    def _close(self, e: Entry, pieces: list[Lot], proceeds: Decimal, quantity: Decimal) -> None:
        assert e.instrument is not None
        left = proceeds
        for i, p in enumerate(pieces):
            # The last piece takes the remainder, so the parts always add up to the whole.
            part = left if i == len(pieces) - 1 else proceeds * p.quantity / quantity
            left -= part
            self.realised.append(
                Realised(e.id, e.instrument, e.account, p.opened_at, e.at, p.quantity, part, p.cost_base)
            )

    def apply(self, e: Entry) -> Effect:
        fx, kind = e.fx_rate, e.type
        fees, taxes = e.fees * fx, e.taxes * fx
        self.fees += fees
        self.taxes += taxes
        cash = external = ZERO
        moved = None
        if kind == "buy":
            assert e.instrument is not None
            cost = e.quantity * e.price * e.multiplier + e.fees + e.taxes
            self._add(e.account, e.instrument, Lot(e.at, e.quantity, cost, cost * fx))
            cash = -cost * fx
        elif kind == "sell":
            proceeds = (e.quantity * e.price * e.multiplier - e.fees - e.taxes) * fx
            self._close(e, self._take(e, e.quantity), proceeds, e.quantity)
            cash = proceeds
        elif kind == "transfer_in":
            assert e.instrument is not None
            cost = e.quantity * e.price * e.multiplier
            self._add(e.account, e.instrument, Lot(e.at, e.quantity, cost, cost * fx))
            self.contributed += cost * fx
            self.costs += fees + taxes
            cash = -fees - taxes
            moved = (e.instrument, e.quantity, (e.amount or cost) * fx)
        elif kind == "transfer_out":
            assert e.instrument is not None
            cost_base = sum((p.cost_base for p in self._take(e, e.quantity)), ZERO)
            self.contributed -= cost_base
            self.costs += fees + taxes
            cash = -fees - taxes
            moved = (e.instrument, -e.quantity, e.amount * fx if e.amount else cost_base)
        elif kind in CASH_ONLY:
            external = (-e.amount if kind == "withdrawal" else e.amount) * fx
            self.costs += fees + taxes
            cash = external - fees - taxes
        elif kind in ("dividend", "interest"):
            self.income[e.instrument] = self.income.get(e.instrument, ZERO) + e.amount * fx
            self.costs += fees + taxes
            cash = e.amount * fx - fees - taxes
        elif kind in ("fee", "tax"):
            self.costs += e.amount * fx
            if kind == "fee":
                self.fees += e.amount * fx
            else:
                self.taxes += e.amount * fx
            cash = -e.amount * fx
        elif kind == "split":
            assert e.ratio is not None
            for lot in self._need(e):
                lot.quantity *= e.ratio
        elif kind == "stock_dividend":
            lots = self._need(e)
            total = sum((x.quantity for x in lots), ZERO)
            left = e.quantity
            for i, lot in enumerate(lots):
                part = left if i == len(lots) - 1 else e.quantity * lot.quantity / total
                lot.quantity += part
                left -= part
        elif kind == "spin_off":
            assert e.ratio is not None and e.cost_fraction is not None and e.related is not None
            for lot in list(self._need(e)):
                local, base = lot.cost_local * e.cost_fraction, lot.cost_base * e.cost_fraction
                self._add(e.account, e.related, Lot(lot.opened_at, lot.quantity * e.ratio, local, base))
                lot.cost_local -= local
                lot.cost_base -= base
        elif kind == "merger":
            assert e.ratio is not None and e.related is not None and e.instrument is not None
            self._need(e)
            total = self.held(e.account, e.instrument)
            pieces = self._take(e, total)
            left = e.amount
            for i, p in enumerate(pieces):
                # Cash paid beside the new shares first gives back cost; only what exceeds the cost is a gain.
                paid = left if i == len(pieces) - 1 else e.amount * p.quantity / total
                left -= paid
                back = min(paid * fx, p.cost_base)
                if gain := paid * fx - back:
                    self.realised.append(
                        Realised(e.id, e.instrument, e.account, p.opened_at, e.at, ZERO, gain, ZERO)
                    )
                keep = max(p.cost_local - paid, ZERO)
                self._add(
                    e.account, e.related, Lot(p.opened_at, p.quantity * e.ratio, keep, p.cost_base - back)
                )
            cash = e.amount * fx
        else:  # pragma: no cover - ``check`` refuses unknown types
            raise AssertionError(kind)

        if self.track_cash:
            self.cash[e.account] = self.cash.get(e.account, ZERO) + cash
        else:
            # Without a cash account every payment comes from, and every receipt goes to, the owner directly.
            external, cash = -cash, ZERO
        self.contributed += external
        return Effect(cash, external, moved)


def check(e: Entry, *, track_cash: bool = True) -> None:
    """Refuse a transaction whose fields do not fit its type, before it is stored."""

    def bad(code: str, message: str, name: str) -> ValidationError:
        return ValidationError(code, message, field=name)

    def positive(value: Decimal | None, name: str) -> None:
        if value is None or value <= 0:
            raise bad("must_be_positive", f"{name} must be positive", name)

    if e.type not in PRIORITY:
        raise bad("unknown_type", "unknown transaction type", "type")
    if not track_cash and e.type in CASH_ONLY:
        raise bad("cash_not_tracked", "this portfolio does not track cash", "type")
    if e.type in TRADES or e.type in CORPORATE or e.type == "dividend":
        if e.instrument is None:
            raise bad("instrument_required", "choose an instrument", "instrument_id")
    elif e.type in CASH_ONLY and e.instrument is not None:
        raise bad("instrument_not_allowed", "this type has no instrument", "instrument_id")
    if e.type in TRADES or e.type == "stock_dividend":
        positive(e.quantity, "quantity")
    if e.type in ("buy", "sell"):
        positive(e.price, "price")
    if e.price < 0:
        raise bad("must_be_non_negative", "price cannot be negative", "price")
    if e.type in SIGNED:
        if e.amount == 0:
            raise bad("must_not_be_zero", "amount cannot be zero", "amount")
    elif e.type in ("deposit", "withdrawal", "dividend", "fee", "tax"):
        positive(e.amount, "amount")
    elif e.amount < 0:
        raise bad("must_be_non_negative", "amount cannot be negative", "amount")
    if e.fees < 0 or e.taxes < 0:
        raise bad(
            "must_be_non_negative", "fees and taxes cannot be negative", "fees" if e.fees < 0 else "taxes"
        )
    if e.type in ("split", "merger", "spin_off"):
        positive(e.ratio, "ratio")
    if e.type in CORPORATE and (e.fees or e.taxes):
        raise bad("fees_not_allowed", "record the fee as a transaction of its own", "fees")
    if e.type in ("merger", "spin_off") and (e.related is None or e.related == e.instrument):
        raise bad("related_required", "choose the other instrument", "related_instrument_id")
    if e.type == "spin_off" and (e.cost_fraction is None or not 0 <= e.cost_fraction < 1):
        raise bad("must_be_fraction", "the share of the cost must be from 0 to below 1", "cost_fraction")
    positive(e.fx_rate, "fx_rate")


def replay(entries: Iterable[Entry], method: str, *, track_cash: bool = True) -> Ledger:
    """The state after all transactions, or an error naming the first one that cannot have happened."""
    ledger = Ledger(method, track_cash)
    for e in sorted(entries, key=lambda x: x.order):
        try:
            ledger.apply(e)
        except ValidationError as exc:
            exc.params.setdefault("transaction_id", str(e.id))
            raise
    return ledger


@dataclass(frozen=True, slots=True)
class PositionCost:
    instrument: uuid.UUID
    quantity: Decimal
    cost_local: Decimal
    cost_base: Decimal
    multiplier: Decimal = ONE

    @property
    def average_price(self) -> Decimal:
        return self.cost_local / (self.quantity * self.multiplier)


def positions(ledger: Ledger, multipliers: dict[uuid.UUID, Decimal] | None = None) -> list[PositionCost]:
    """Holdings summed over accounts, in the order they were first opened. Dust below storage precision is dropped."""
    found: dict[uuid.UUID, PositionCost] = {}
    for (_, instrument), lots in ledger.lots.items():
        for lot in lots:
            p = found.get(instrument) or PositionCost(
                instrument, ZERO, ZERO, ZERO, (multipliers or {}).get(instrument, ONE)
            )
            found[instrument] = replace(
                p, quantity=p.quantity + lot.quantity, cost_local=p.cost_local + lot.cost_local,
                cost_base=p.cost_base + lot.cost_base,
            )  # fmt: skip
    return [p for p in found.values() if p.quantity >= STORAGE_QUANT]
