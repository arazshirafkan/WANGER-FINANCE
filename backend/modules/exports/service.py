"""Puts a report together from the same services that feed the pages."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.clock import utcnow
from backend.core.errors import ValidationError
from backend.modules.entitlements.service import allowed
from backend.modules.exports.document import Document, Money, Share, Table
from backend.modules.exports.words import words
from backend.modules.identity.models import User
from backend.modules.portfolio import history as past
from backend.modules.portfolio import records, service
from backend.modules.portfolio.ledger import METHOD_VERSION as LEDGER
from backend.modules.portfolio.models import Portfolio, Transaction
from backend.modules.portfolio.performance import METHOD_VERSION as PERFORMANCE

MAX_ROWS = {"pdf": 5_000, "csv": 100_000, "xlsx": 100_000}
RATIOS = ("sharpe", "sortino", "calmar", "beta", "correlation", "information_ratio")
Words = dict[str, str]


def _bounds(start: date | None, end: date | None) -> tuple[datetime, datetime]:
    first = datetime.combine(start or date(1900, 1, 1), time(), UTC)
    return first, datetime.combine((end or date(2999, 1, 1)) + timedelta(days=1), time(), UTC)


def _statement(db: Session, p: Portfolio, w: Words, start: date | None, end: date | None) -> list[Table]:
    v = service.value_portfolio(db, p)
    keys = (
        "value",
        "cash",
        "cost",
        "unrealised_pnl",
        "realised_pnl",
        "income",
        "costs",
        "contributed",
        "total_pnl",
    )
    names = {"income": "income_total"}
    out = [
        Table(
            w["summary"], [w["item"], f"{w['amount']} ({p.currency})"], [[w[names.get(k, k)], Money(getattr(v, k))] for k in keys],
            "" if v.complete else w["incomplete"].format(missing=", ".join(v.missing)),
        ),
        Table(
            w["holdings"],
            [
                w["symbol"], w["name"], w["quantity"], w["price"], w["price_currency"], w["price_source"], w["freshness"],
                w["price_at"], w["value"], w["cost"], w["unrealised_pnl"], w["weight"],
            ],
            [
                [
                    h.row.instrument.symbol, h.row.instrument.name, h.row.quantity, h.price, h.row.instrument.quote_currency,
                    h.price_source, h.freshness, h.price_at, Money(h.market_value), Money(h.cost), Money(h.unrealised_pnl),
                    Share(h.market_value / v.value if h.market_value is not None and v.value and v.value > 0 else None),
                ]
                for h in v.holdings
            ],
            w["sources_note"],
        ),
    ]  # fmt: skip
    if shares := service.allocation(v, p.currency):
        rows = [
            [w.get(f"a_{r['key']}", str(r["key"])), Money(r["value"]), Share(r["share"])]
            for r in shares["asset_class"]
        ]
        out.append(Table(w["allocation"], [w["type"], w["value"], w["weight"]], rows))
    return out


def _transactions(db: Session, p: Portfolio, w: Words, start: date | None, end: date | None) -> list[Table]:
    first, last = _bounds(start, end)
    rows = db.scalars(
        select(Transaction)
        .where(
            Transaction.portfolio_id == p.id, Transaction.voided_at.is_(None), Transaction.traded_at >= first,
            Transaction.traded_at < last,
        )
        .order_by(Transaction.traded_at, Transaction.seq)
    )  # fmt: skip
    accounts = {a.id: a.name for a in p.accounts}
    columns = ("date", "type", "symbol", "account", "quantity", "price", "amount", "fees", "taxes", "currency", "fx_rate", "note")  # fmt: skip
    return [
        Table(
            w["transactions"], [w[c] for c in columns],
            [
                [
                    t.traded_at, w[f"t_{t.type}"], t.instrument.symbol if t.instrument else "", accounts[t.account_id], t.quantity,
                    t.price, t.amount, t.fees, t.taxes, t.currency, t.fx_rate, t.notes,
                ]
                for t in rows
            ],
        )
    ]  # fmt: skip


def _realised(db: Session, p: Portfolio, w: Words, start: date | None, end: date | None) -> list[Table]:
    first, last = _bounds(start, end)
    closed = [r for r in records.ledger_of(db, p).realised if first <= r.closed_at < last]
    names = records.instruments_of(db, {r.instrument for r in closed})
    total = sum((r.pnl for r in closed), service.ZERO)
    columns = ("symbol", "bought", "sold", "quantity", "proceeds", "cost", "result")
    return [
        Table(w["summary"], [w["item"], f"{w['amount']} ({p.currency})"], [[w["realised_pnl"], Money(total)]]),
        Table(
            w["realised"], [w[c] for c in columns],
            [
                [
                    names[r.instrument].symbol, r.opened_at.date() if r.opened_at else None, r.closed_at.date(), r.quantity,
                    Money(r.proceeds_base), Money(r.cost_base), Money(r.pnl),
                ]
                for r in closed
            ],
        ),
    ]  # fmt: skip


def _income(db: Session, p: Portfolio, w: Words, start: date | None, end: date | None) -> list[Table]:
    first, last = _bounds(start, end)
    found = past.income(db, p, [e for e in records.load(db, p.id) if first <= e.at < last])
    amount = f"{w['amount']} ({p.currency})"
    return [
        Table(w["summary"], [w["item"], amount], [[w["income_total"], Money(found["total"])]]),
        Table(w["by_month"], [w["month"], amount], [[m["month"], Money(m["amount"])] for m in found["months"]]),
        Table(
            w["by_instrument"], [w["symbol"], amount],
            [[r["symbol"] or w["interest_cash"], Money(r["amount"])] for r in found["by_instrument"]],
        ),
    ]  # fmt: skip


def _performance(db: Session, p: Portfolio, w: Words, start: date | None, end: date | None) -> list[Table]:
    from backend.modules.instruments.service import get_instrument

    benchmark = get_instrument(db, p.user_id, p.benchmark_id) if p.benchmark_id else None
    r = past.report(db, past.history(db, p), "all", benchmark, 0.0, start)
    if r["status"] != "ok":
        return [Table(w["performance"], [w["item"]], [])]

    def line(x: dict[str, Any]) -> list[Any]:
        return [x["start"], x["end"], Money(x["net_flow"]), Money(x["gain"]), Share(x["twr"].value), Share(x["mwr"].value)]  # fmt: skip

    columns = [w[c] for c in ("start", "end", "flow", "gain", "twr", "mwr")]
    missing = w["incomplete"].format(missing=", ".join(r["missing"])) if r["missing"] else ""
    out = [Table(w["summary"], columns, [line(r["result"])], missing)]
    if r["benchmark"] and r["benchmark"]["status"] == "ok":
        out.append(Table(w["benchmark"], [w["symbol"], w["return"]], [[r["benchmark"]["symbol"], Share(r["benchmark"]["return"])]]))  # fmt: skip
    out.append(Table(w["by_period"], columns, [line(x) for x in r["periods"]]))
    if r["risk"] and allowed(db, p.user_id, "risk_metrics"):
        rows = [
            [w[f"m_{k}"], None if f.value is None else f"{f.value:.2f}" if k in RATIOS else f"{f.value * 100:.2f}%"]
            for k, f in r["risk"].items() if f"m_{k}" in w
        ]  # fmt: skip
        out.append(Table(w["risk"], [w["metric"], w["value"]], rows))
    out.append(
        Table(
            w["monthly"], [w["month"], w["return"]],
            [[f"{m['year']}-{m['month']:02d}", Share(m["return"])] for m in r["monthly"]],
        )
    )  # fmt: skip
    return out


KINDS: dict[str, Callable[[Session, Portfolio, Words, date | None, date | None], list[Table]]] = {
    "statement": _statement, "performance": _performance, "transactions": _transactions, "realised": _realised, "income": _income,
}  # fmt: skip


def build(
    db: Session,
    user: User,
    p: Portfolio,
    kind: str,
    form: str,
    locale: str,
    start: date | None,
    end: date | None,
) -> Document:
    if start and end and end < start:
        raise ValidationError("range_invalid", "the end lies before the start", field="end")
    w = words(locale)
    tables: Sequence[Table] = KINDS[kind](db, p, w, start, end)
    rows = sum(len(t.rows) for t in tables)
    if rows > MAX_ROWS[form]:
        raise ValidationError("report_too_long", "too many rows for this format", field="format", rows=rows, limit=MAX_ROWS[form])  # fmt: skip
    lines = [
        f"{w['portfolio']}: {p.name}", f"{w['currency']}: {p.currency}", f"{w['cost_method']}: {w[p.cost_basis]}",
        f"{w['created']}: {utcnow():%Y-%m-%d %H:%M} UTC",
    ]  # fmt: skip
    if kind != "statement" and (start or end):
        lines.append(f"{w['period']}: {start or '…'} – {end or '…'}")
    method = PERFORMANCE if kind == "performance" else LEDGER
    return Document(
        f"Wanger Finance – {w[kind]}", lines, list(tables), [w["disclaimer"], w["method_note"].format(method=method)],
        unknown=w["unknown"], empty=w["empty"], page=w["page"], rtl=locale == "fa",
    )  # fmt: skip
