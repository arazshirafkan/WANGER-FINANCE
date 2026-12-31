"""Reading and writing the transactions of a portfolio.

Every write locks the portfolio, stores the row, replays the whole ledger and keeps the row only when the result is
possible. An impossible history, for example a sale before the purchase, is refused with the date it breaks on.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.core.clock import utcnow
from backend.core.errors import ConflictError, NotFoundError, UnavailableError, ValidationError
from backend.core.money import ONE, ZERO, store
from backend.core.platform_models import audit
from backend.modules.entitlements.service import check_count
from backend.modules.instruments.models import Instrument, InstrumentSpecRow
from backend.modules.instruments.service import get_instrument
from backend.modules.market_data.service import Conversion, convert
from backend.modules.portfolio.ledger import TRADES, Entry, Ledger, check, replay
from backend.modules.portfolio.models import Portfolio, PortfolioAccount, Transaction

FIELDS = (
    "type", "quantity", "price", "amount", "fees", "taxes", "ratio", "cost_fraction", "currency", "fx_rate", "traded_at",
    "settles_on", "notes", "external_ref",
)  # fmt: skip


def get_portfolio(db: Session, user_id: uuid.UUID, portfolio_id: uuid.UUID, *, lock: bool = False) -> Portfolio:  # fmt: skip
    query = select(Portfolio).where(Portfolio.id == portfolio_id, Portfolio.user_id == user_id)
    row = db.scalar(query.with_for_update().execution_options(populate_existing=True) if lock else query)
    if row is None:
        raise NotFoundError("portfolio")
    return row


def for_writing(db: Session, user_id: uuid.UUID, portfolio_id: uuid.UUID) -> Portfolio:
    row = get_portfolio(db, user_id, portfolio_id, lock=True)
    if row.status != "active":
        raise ConflictError("portfolio_archived", "restore the portfolio before you change it")
    return row


def load(db: Session, portfolio_id: uuid.UUID) -> list[Entry]:
    """Live transactions as plain values. Columns only, because a long history is read often."""
    t = Transaction
    rows = db.execute(
        select(
            t.id, t.seq, t.type, t.traded_at, t.account_id, t.instrument_id, t.related_instrument_id, t.quantity, t.price,
            t.amount, t.fees, t.taxes, t.ratio, t.cost_fraction, t.fx_rate, func.coalesce(InstrumentSpecRow.multiplier, 1),
        )
        .outerjoin(InstrumentSpecRow, InstrumentSpecRow.instrument_id == t.instrument_id)
        .where(t.portfolio_id == portfolio_id, t.voided_at.is_(None))
    )  # fmt: skip
    return sorted((Entry(*row) for row in rows), key=lambda e: e.order)


def instruments_of(db: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, Instrument]:
    return {i.id: i for i in db.scalars(select(Instrument).where(Instrument.id.in_(ids)))} if ids else {}


def ledger_of(db: Session, portfolio: Portfolio, entries: Sequence[Entry] | None = None) -> Ledger:
    return replay(
        load(db, portfolio.id) if entries is None else entries,
        portfolio.cost_basis,
        track_cash=portfolio.track_cash,
    )


def verify(db: Session, portfolio: Portfolio) -> Ledger:
    """Replay after a change. An error rolls the request back, so nothing impossible is ever stored."""
    db.flush()
    portfolio.revision += 1
    return ledger_of(db, portfolio)


def account_of(portfolio: Portfolio, account_id: uuid.UUID | None) -> PortfolioAccount:
    if account_id is None:
        return portfolio.accounts[0]
    found = next((a for a in portfolio.accounts if a.id == account_id), None)
    if found is None:
        raise NotFoundError("account")
    return found


def build(
    db: Session, user_id: uuid.UUID, portfolio: Portfolio, values: dict[str, Any],
    instrument: Instrument | None = None, related: Instrument | None = None, rate: Conversion | None = None,
) -> Transaction:  # fmt: skip
    """A complete row from what the user entered: currency, exchange rate and account are filled in and checked."""
    values = {k: v for k, v in values.items() if v is not None}
    instrument_id, related_id = values.pop("instrument_id", None), values.pop("related_instrument_id", None)
    if instrument is None and instrument_id:
        instrument = get_instrument(db, user_id, instrument_id)
    if related is None and related_id:
        related = get_instrument(db, user_id, related_id)
    account = account_of(portfolio, values.pop("account_id", None))
    if values["traded_at"] > utcnow() + timedelta(minutes=5):
        raise ValidationError("in_future", "the date is in the future", field="traded_at")
    if values["type"] in TRADES and instrument is not None:
        # The price of an instrument has one currency. Another one would silently corrupt the cost.
        if values.get("currency", instrument.quote_currency) != instrument.quote_currency:
            raise ValidationError(
                "currency_mismatch", "prices are in the instrument's own currency", field="currency",
                currency=instrument.quote_currency,
            )  # fmt: skip
        values["currency"] = instrument.quote_currency
    currency = values.setdefault("currency", portfolio.currency)
    if currency == portfolio.currency:
        values |= {"fx_rate": ONE, "fx_source": "identity", "fx_as_of": None}
    elif "fx_rate" in values:
        values |= {"fx_source": "manual", "fx_as_of": None}
    else:
        try:
            c = rate or convert(db, currency, portfolio.currency, on=values["traded_at"])
        except UnavailableError as exc:
            raise ValidationError(
                "fx_rate_required", "no exchange rate is known for that day: enter the one you paid", field="fx_rate",
                base=currency, quote=portfolio.currency,
            ) from exc  # fmt: skip
        values |= {"fx_rate": c.rate, "fx_source": c.source, "fx_as_of": c.as_of}
    for key, value in values.items():
        if isinstance(value, Decimal):
            values[key] = store(value)
    row = Transaction(
        id=uuid.uuid4(), portfolio_id=portfolio.id, account_id=account.id,
        instrument_id=instrument.id if instrument else None, related_instrument_id=related.id if related else None, **values,
    )  # fmt: skip
    check(entry_of(row, instrument.spec.multiplier if instrument else ONE), track_cash=portfolio.track_cash)
    return row


def entry_of(row: Transaction, multiplier: Decimal, seq: int = 0) -> Entry:
    return Entry(
        row.id, seq, row.type, row.traded_at, row.account_id, row.instrument_id, row.related_instrument_id,
        row.quantity or ZERO, row.price or ZERO, row.amount or ZERO, row.fees or ZERO, row.taxes or ZERO,
        row.ratio, row.cost_fraction, row.fx_rate, multiplier,
    )  # fmt: skip


def count(db: Session, portfolio_id: uuid.UUID) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(Transaction)
            .where(Transaction.portfolio_id == portfolio_id, Transaction.voided_at.is_(None))
        )
        or 0
    )


def add(db: Session, user_id: uuid.UUID, portfolio: Portfolio, values: dict[str, Any]) -> Transaction:
    if key := values.get("client_key"):
        # The same form sent twice, for example after a lost answer, must not buy twice.
        done = db.scalar(
            select(Transaction).where(Transaction.portfolio_id == portfolio.id, Transaction.client_key == key)
        )
        if done is not None:
            return done
    check_count(db, user_id, "transactions", count(db, portfolio.id))
    row = build(db, user_id, portfolio, values)
    db.add(row)
    verify(db, portfolio)
    db.refresh(row)
    audit(db, user_id, "transaction.added", "transaction", row.id, type=row.type)
    return row


def get(db: Session, portfolio: Portfolio, transaction_id: uuid.UUID) -> Transaction:
    row = db.scalar(
        select(Transaction).where(Transaction.id == transaction_id, Transaction.portfolio_id == portfolio.id)
    )
    if row is None:
        raise NotFoundError("transaction")
    return row


def _void(row: Transaction, reason: str) -> None:
    if row.voided_at is not None:
        raise ConflictError("already_voided", "this transaction was already removed or corrected")
    row.voided_at, row.void_reason = utcnow(), reason


def void(db: Session, user_id: uuid.UUID, portfolio: Portfolio, transaction_id: uuid.UUID) -> None:
    row = get(db, portfolio, transaction_id)
    _void(row, "removed")
    verify(db, portfolio)
    audit(db, user_id, "transaction.voided", "transaction", row.id, type=row.type)


def correct(
    db: Session, user_id: uuid.UUID, portfolio: Portfolio, transaction_id: uuid.UUID, values: dict[str, Any]
) -> Transaction:
    old = get(db, portfolio, transaction_id)
    _void(old, "corrected")
    db.flush()
    values.pop("client_key", None)
    new = build(db, user_id, portfolio, values)
    new.replaces_id, new.source, new.import_batch_id = old.id, old.source, old.import_batch_id
    # The line stays known to later imports, so that importing the same file again does not bring the mistake back.
    new.import_key = old.import_key
    db.add(new)
    verify(db, portfolio)
    db.refresh(new)
    audit(db, user_id, "transaction.corrected", "transaction", new.id, type=new.type, replaces=old.id)
    return new


def first_day(entries: Sequence[Entry]) -> datetime | None:
    return entries[0].at if entries else None
