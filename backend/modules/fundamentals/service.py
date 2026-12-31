"""Company figures as filed with the SEC, and ratios with their formula."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from backend.adapters.base import ProviderError
from backend.adapters.official import publishers
from backend.core.clock import utcnow
from backend.core.errors import AppError
from backend.core.money import ZERO
from backend.modules.fundamentals.models import CompanyFact
from backend.modules.instruments.models import Instrument
from backend.modules.market_data.service import call_provider, get_quote

REFRESH = timedelta(hours=24)
YEAR = (350, 380)  # days of a yearly period; fiscal years have 52 or 53 weeks
FLOWS = (
    "revenue", "gross_profit", "operating_income", "net_income", "eps_diluted", "dividends_per_share", "operating_cash_flow",
    "capital_expenditure",
)  # fmt: skip


def _refresh(db: Session, cik: str) -> str | None:
    last = db.scalar(select(func.max(CompanyFact.retrieved_at)).where(CompanyFact.cik == cik))
    now = utcnow()
    if last is not None and now - last < REFRESH:
        return None
    try:
        facts = call_provider(db, "sec", lambda: publishers()["sec"].company_facts(cik))
    except ProviderError as exc:
        return str(exc)
    oldest = now.date() - timedelta(days=366 * 7)
    rows = [
        {
            "cik": cik, "item": f.item, "concept": f.concept, "unit": f.unit, "starts_on": f.starts_on, "ends_on": f.ends_on,
            "value": f.value, "form": f.form, "fiscal_year": f.fiscal_year, "fiscal_period": f.fiscal_period,
            "filed_on": f.filed_on, "accession": f.accession, "retrieved_at": now,
        }
        for f in facts if f.ends_on > oldest and abs(f.value) < Decimal("1e20")
    ]  # fmt: skip
    for i in range(0, len(rows), 500):
        statement = insert(CompanyFact).values(rows[i : i + 500])
        db.execute(
            statement.on_conflict_do_update(
                index_elements=["cik", "item", "unit", "starts_on", "ends_on"],
                set_={k: getattr(statement.excluded, k) for k in rows[0] if k not in ("cik", "item", "unit", "starts_on", "ends_on")},
            )
        )  # fmt: skip
    return None


def _length(f: CompanyFact) -> int:
    return (f.ends_on - f.starts_on).days if f.starts_on else 0


def trailing_year(facts: Sequence[CompanyFact]) -> tuple[Decimal, Any, str] | None:
    """(value, end, basis). Last year + the current year so far − the same months of last year.

    Companies do not file a fourth quarter on its own, so adding up four quarters would need a guess.
    """
    years = sorted((f for f in facts if YEAR[0] <= _length(f) <= YEAR[1]), key=lambda f: f.ends_on)
    if not years:
        return None
    last = years[-1]
    after = [
        f
        for f in facts
        if f.starts_on and 0 <= (f.starts_on - last.ends_on).days <= 7 and _length(f) < YEAR[0]
    ]
    if not after:
        return last.value, last.ends_on, "year"
    now = max(after, key=lambda f: f.ends_on)
    twin = [
        f for f in facts
        if f.starts_on and last.starts_on and abs((f.starts_on - last.starts_on).days) <= 7 and abs(_length(f) - _length(now)) <= 7
    ]  # fmt: skip
    if not twin:
        return last.value, last.ends_on, "year"
    return last.value + now.value - twin[0].value, now.ends_on, "trailing"


def ratio(
    name: str, formula: str, top: Decimal | None, bottom: Decimal | None, percent: bool = False
) -> dict[str, Any]:
    """None when a part is missing, or when dividing would mean nothing, such as a price over a loss."""
    ok = top is not None and bottom is not None and bottom > 0
    return {"key": name, "formula": formula, "value": top / bottom if ok and top is not None and bottom else None, "percent": percent}  # fmt: skip


def overview(db: Session, instrument: Instrument) -> dict[str, Any]:
    cik = next((x.value for x in instrument.identifiers if x.scheme == "cik"), None)
    if cik is None:
        return {"status": "not_applicable"}
    error = _refresh(db, cik)
    rows = list(db.scalars(select(CompanyFact).where(CompanyFact.cik == cik).order_by(CompanyFact.ends_on)))
    if not rows:
        reason = "not_configured" if getattr(publishers()["sec"], "contact", None) is None else "unavailable"
        return {"status": reason, "error": error}
    by: dict[str, list[CompanyFact]] = {}
    for r in rows:
        by.setdefault(r.item, []).append(r)
    currency = next((r.unit for r in rows if r.item in ("assets", "revenue")), "USD")
    ttm = {k: trailing_year(by[k]) for k in FLOWS if k in by}
    latest = {k: v[-1] for k, v in by.items() if k not in FLOWS}

    def flow(k: str) -> Decimal | None:
        found = ttm.get(k)
        return found[0] if found else None

    def stock(k: str) -> Decimal | None:
        return latest[k].value if k in latest else None

    try:
        quote = get_quote(db, instrument)
        price: Decimal | None = quote.last if instrument.quote_currency == currency else None
        priced: dict[str, Any] = {"price": quote.last, "price_at": quote.provider_ts, "freshness": quote.freshness, "source": quote.source}  # fmt: skip
    except AppError as exc:
        price, priced = None, {"price": None, "freshness": "unavailable", "reason": exc.code}
    shares = stock("shares")
    cap = price * shares if price is not None and shares else None
    spent, made = flow("capital_expenditure"), flow("operating_cash_flow")
    free = made - spent if made is not None and spent is not None else None
    years: dict[int, dict[str, Any]] = {}
    for k in FLOWS:
        for f in by.get(k, []):
            if YEAR[0] <= _length(f) <= YEAR[1]:
                years.setdefault(f.ends_on.year, {"ends_on": f.ends_on})[k] = f.value
    for k in ("assets", "liabilities", "equity", "cash", "long_term_debt"):
        for f in by.get(k, []):
            row = years.get(f.ends_on.year)
            if row and row["ends_on"] == f.ends_on:
                row[k] = f.value
    newest = max(rows, key=lambda r: r.filed_on)
    return {
        "status": "ok", "source": "sec", "cik": cik, "currency": currency, "error": error, "retrieved_at": newest.retrieved_at,
        "last_filing": {"form": newest.form, "filed_on": newest.filed_on, "accession": newest.accession},
        "filings_url": f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}&type=10-",
        **priced, "market_cap": cap,
        "trailing": {k: {"value": v[0], "ends_on": v[1], "basis": v[2]} for k, v in ttm.items() if v},
        "balance": {k: {"value": f.value, "on": f.ends_on} for k, f in latest.items()},
        "years": [v for _, v in sorted(years.items())][-6:],
        "ratios": [
            ratio("price_earnings", "price ÷ diluted earnings per share", price, flow("eps_diluted")),
            ratio("price_sales", "market value ÷ revenue", cap, flow("revenue")),
            ratio("price_book", "market value ÷ equity", cap, stock("equity")),
            ratio("dividend_yield", "dividends per share ÷ price", flow("dividends_per_share"), price, True),
            ratio("free_cash_yield", "(operating cash flow − capital expenditure) ÷ market value", free, cap, True),
            ratio("gross_margin", "gross profit ÷ revenue", flow("gross_profit"), flow("revenue"), True),
            ratio("operating_margin", "operating income ÷ revenue", flow("operating_income"), flow("revenue"), True),
            ratio("net_margin", "net income ÷ revenue", flow("net_income"), flow("revenue"), True),
            ratio("return_on_equity", "net income ÷ equity at the end", flow("net_income"), stock("equity"), True),
            ratio("debt_equity", "long-term debt ÷ equity", stock("long_term_debt") or (ZERO if "long_term_debt" in latest else None), stock("equity")),
        ],
    }  # fmt: skip
