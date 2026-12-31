"""Tools that find where records and reality differ. They report; they never change anything."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.money import ZERO
from backend.modules.portfolio.history import history
from backend.modules.portfolio.ledger import METHOD_VERSION
from backend.modules.portfolio.models import Portfolio, PortfolioValuation, Transaction
from backend.modules.portfolio.records import account_of, instruments_of, ledger_of, load
from backend.modules.portfolio.service import value_portfolio

TOLERANCE = Decimal("1e-9")


def statement(
    db: Session, portfolio: Portfolio, account_id: uuid.UUID, cash: Decimal | None, stated: dict[uuid.UUID, Decimal],
) -> dict[str, Any]:  # fmt: skip
    """What a broker's statement says against what the ledger says, for one account."""
    account = account_of(portfolio, account_id)
    ledger = ledger_of(db, portfolio)
    ours = {i: ledger.held(a, i) for (a, i) in ledger.lots if a == account.id and ledger.held(a, i) > 0}
    names = instruments_of(db, set(ours) | set(stated))
    rows = []
    for i in sorted(set(ours) | set(stated), key=lambda x: names[x].symbol):
        a, b = ours.get(i, ZERO), stated.get(i)
        rows.append(
            {
                "instrument_id": i, "symbol": names[i].symbol, "ledger": a, "statement": b,
                "difference": None if b is None else b - a,
                "status": "not_on_statement" if b is None else "match" if abs(b - a) <= TOLERANCE else "differs",
            }
        )  # fmt: skip
    held = ledger.cash.get(account.id, ZERO)
    money = None
    if cash is not None and portfolio.track_cash:
        gap = cash - held
        money = {
            "ledger": held, "statement": cash, "difference": gap,
            "status": "match" if abs(gap) < Decimal("0.01") else "differs",
        }  # fmt: skip
    clean = all(r["status"] == "match" for r in rows) and (money is None or money["status"] == "match")
    return {"account": account.name, "currency": portfolio.currency, "matches": clean, "holdings": rows, "cash": money}  # fmt: skip


def self_check(db: Session, portfolio: Portfolio) -> dict[str, Any]:
    """Checks that need no outside statement."""
    entries = load(db, portfolio.id)
    ledger = ledger_of(db, portfolio, entries)
    v = value_portfolio(db, portfolio, entries, ledger)
    checks: list[dict[str, Any]] = []
    if v.value is not None and v.unrealised_pnl is not None:
        # Two independent ways to the total result: from money in and out, and from its parts.
        parts = v.realised_pnl + v.unrealised_pnl + v.income - v.costs
        gap = v.value - v.contributed - parts
        checks.append({"code": "result_adds_up", "ok": abs(gap) < Decimal("1e-6"), "difference": gap})
    else:
        checks.append({"code": "prices_complete", "ok": False, "symbols": v.missing})
    names = {a.id: a.name for a in portfolio.accounts}
    for account, amount in ledger.cash.items():
        if amount < 0:
            checks.append({"code": "cash_negative", "ok": False, "account": names[account], "amount": amount})
    twins = db.execute(
        select(Transaction.id, Transaction.type, Transaction.traded_at, Transaction.instrument_id, Transaction.quantity,
               Transaction.price, Transaction.amount, Transaction.account_id)
        .where(Transaction.portfolio_id == portfolio.id, Transaction.voided_at.is_(None))
    )  # fmt: skip
    seen: dict[Any, int] = {}
    for _, *rest in twins:
        seen[tuple(rest)] = seen.get(tuple(rest), 0) + 1
    if double := sum(n - 1 for n in seen.values()):
        checks.append({"code": "possible_duplicates", "ok": False, "count": double})
    h = history(db, portfolio)
    checks += [{**x, "ok": False} for x in h.issues]
    # Stored daily values against the same days computed now. Later corrections explain a difference.
    now = {d.day: d.value for d in h.days}
    drift = []
    for row in db.scalars(
        select(PortfolioValuation)
        .where(PortfolioValuation.portfolio_id == portfolio.id, PortfolioValuation.method == METHOD_VERSION)
        .order_by(PortfolioValuation.day.desc()).limit(400)
    ):  # fmt: skip
        computed = now.get(row.day.date())
        if computed is None or row.day.date() == h.days[-1].day:
            continue
        if abs(computed - row.value) > max(abs(row.value) * Decimal("0.02"), Decimal("0.01")):
            drift.append({"day": row.day.date(), "stored": row.value, "computed": computed})
    if drift:
        checks.append({"code": "history_changed", "ok": False, "days": len(drift), "examples": drift[:5]})
    return {"ok": all(c["ok"] for c in checks), "transactions": len(entries), "checks": checks, "method": METHOD_VERSION}  # fmt: skip
