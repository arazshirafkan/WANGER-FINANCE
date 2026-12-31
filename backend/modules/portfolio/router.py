from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, UploadFile
from pydantic import Field
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert

from backend.api.deps import CurrentUser, Db
from backend.core.clock import utcnow
from backend.core.config import get_settings
from backend.core.errors import ConflictError, ValidationError
from backend.core.money import ZERO, jsonable, store
from backend.core.platform_models import allow_purge, audit
from backend.core.schemas import Currency, Dec, DecIn, In, NonNegDec, Ok, Out, Page, PosDec, UtcDatetime
from backend.modules.entitlements.service import allowed, check_count, consume
from backend.modules.instruments.models import Instrument
from backend.modules.instruments.service import get_instrument
from backend.modules.journal.importer import decode, read_table
from backend.modules.journal.router import ImportOptions as FileOptions
from backend.modules.portfolio import history as past
from backend.modules.portfolio import imports, reconcile, records, service
from backend.modules.portfolio.ledger import CASH_ONLY, METHOD_VERSION
from backend.modules.portfolio.models import (
    ManualPrice,
    Portfolio,
    PortfolioAccount,
    Transaction,
    TransactionImportBatch,
)
from backend.modules.risk.domain import exposure

router = APIRouter(prefix="/portfolios", tags=["portfolio"])
wealth_router = APIRouter(prefix="/wealth", tags=["portfolio"])

Kind = Literal[
    "buy", "sell", "deposit", "withdrawal", "dividend", "interest", "fee", "tax", "split", "stock_dividend", "merger",
    "spin_off", "transfer_in", "transfer_out", "cash_adjustment",
]  # fmt: skip
AccountKind = Literal["brokerage", "retirement", "wallet", "bank", "other"]
Period = Literal["1d", "1w", "1m", "3m", "6m", "ytd", "1y", "3y", "5y", "all"]
Tag = Annotated[str, Field(min_length=1, max_length=40)]


class PortfolioAccountIn(In):
    name: str = Field(min_length=1, max_length=80)
    kind: AccountKind = "brokerage"


class PortfolioAccountOut(Out):
    id: uuid.UUID
    name: str
    kind: str


class PortfolioIn(In):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=500)
    currency: Currency = "USD"
    cost_basis: Literal["fifo", "average"] = "fifo"
    track_cash: bool = True
    benchmark_id: uuid.UUID | None = None
    tags: list[Tag] = Field(default=[], max_length=20)
    account: PortfolioAccountIn = PortfolioAccountIn(name="Main")


class PortfolioPatch(In):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=500)
    currency: Currency | None = None
    cost_basis: Literal["fifo", "average"] | None = None
    track_cash: bool | None = None
    benchmark_id: uuid.UUID | None = None
    tags: list[Tag] | None = Field(default=None, max_length=20)
    status: Literal["active", "archived"] | None = None


class HoldingOut(Out):
    instrument_id: uuid.UUID
    symbol: str
    name: str
    asset_class: str
    quote_currency: str
    quantity: Dec
    average_price: Dec
    price: Dec | None
    price_source: str | None
    price_at: datetime | None
    freshness: str
    fx_rate: Dec | None
    fx_source: str | None
    market_value: Dec | None
    weight: Dec | None
    cost: Dec
    unrealised_pnl: Dec | None
    price_effect: Dec | None
    fx_effect: Dec | None
    income: Dec


class PortfolioOut(Out):
    id: uuid.UUID
    name: str
    description: str
    currency: str
    cost_basis: str
    track_cash: bool
    status: str
    benchmark_id: uuid.UUID | None
    tags: list[str]
    accounts: list[PortfolioAccountOut]
    created_at: datetime
    cash: Dec
    value: Dec | None
    cost: Dec
    unrealised_pnl: Dec | None
    realised_pnl: Dec
    income: Dec
    costs: Dec
    contributed: Dec
    total_pnl: Dec | None
    complete: bool
    missing: list[str]
    method: str
    holdings: list[HoldingOut]


def _out(db: Db, p: Portfolio) -> PortfolioOut:
    v = service.value_portfolio(db, p)
    if p.status == "active":
        service.record_valuation(db, p, v)
    return PortfolioOut(
        id=p.id, name=p.name, description=p.description, currency=p.currency, cost_basis=p.cost_basis,
        track_cash=p.track_cash, status=p.status, benchmark_id=p.benchmark_id, tags=p.tags,
        accounts=[PortfolioAccountOut.model_validate(a) for a in p.accounts], created_at=p.created_at, cash=v.cash, value=v.value,
        cost=v.cost, unrealised_pnl=v.unrealised_pnl, realised_pnl=v.realised_pnl, income=v.income, costs=v.costs,
        contributed=v.contributed, total_pnl=v.total_pnl, complete=v.complete, missing=v.missing, method=METHOD_VERSION,
        holdings=[
            HoldingOut(
                instrument_id=h.row.instrument_id, symbol=h.row.instrument.symbol, name=h.row.instrument.name,
                asset_class=h.row.instrument.asset_class, quote_currency=h.row.instrument.quote_currency, quantity=h.row.quantity,
                average_price=h.row.average_price, price=h.price, price_source=h.price_source, price_at=h.price_at,
                freshness=h.freshness, fx_rate=h.fx_rate, fx_source=h.fx_source, market_value=h.market_value,
                weight=h.market_value / v.value if h.market_value is not None and v.value and v.value > 0 else None,
                cost=h.cost, unrealised_pnl=h.unrealised_pnl, price_effect=h.price_effect, fx_effect=h.fx_effect, income=h.income,
            )
            for h in v.holdings
        ],
    )  # fmt: skip


def _name_is_free(db: Db, user_id: uuid.UUID, name: str, but: uuid.UUID | None = None) -> None:
    query = select(Portfolio.id).where(Portfolio.user_id == user_id, Portfolio.name == name)
    if db.scalar(query.where(Portfolio.id != but) if but else query):
        raise ConflictError("name_taken", "this name is already used", field="name")


# --- portfolios ----------------------------------------------------------------------------------


@router.get("")
def list_portfolios(user: CurrentUser, db: Db, archived: bool = False) -> list[PortfolioOut]:
    rows = select(Portfolio).where(Portfolio.user_id == user.id).order_by(Portfolio.created_at)
    return [_out(db, p) for p in db.scalars(rows if archived else rows.where(Portfolio.status == "active"))]


@router.post("", status_code=201)
def create_portfolio(body: PortfolioIn, user: CurrentUser, db: Db) -> PortfolioOut:
    count = db.scalar(select(func.count()).select_from(Portfolio).where(Portfolio.user_id == user.id)) or 0
    check_count(db, user.id, "portfolios", count)
    _name_is_free(db, user.id, body.name)
    if body.benchmark_id:
        get_instrument(db, user.id, body.benchmark_id)
    row = Portfolio(
        user_id=user.id, accounts=[PortfolioAccount(**body.account.model_dump())], **body.model_dump(exclude={"account"})
    )  # fmt: skip
    db.add(row)
    db.flush()
    db.refresh(row)
    audit(db, user.id, "portfolio.created", "portfolio", row.id)
    return _out(db, row)


@router.get("/{portfolio_id}")
def get_portfolio(portfolio_id: uuid.UUID, user: CurrentUser, db: Db) -> PortfolioOut:
    return _out(db, records.get_portfolio(db, user.id, portfolio_id))


@router.patch("/{portfolio_id}")
def update_portfolio(
    portfolio_id: uuid.UUID, body: PortfolioPatch, user: CurrentUser, db: Db
) -> PortfolioOut:
    row = records.get_portfolio(db, user.id, portfolio_id, lock=True)
    changes = body.model_dump(exclude_unset=True)
    changes = {k: v for k, v in changes.items() if v is not None or k == "benchmark_id"}
    if "name" in changes:
        _name_is_free(db, user.id, changes["name"], row.id)
    if changes.get("benchmark_id"):
        get_instrument(db, user.id, changes["benchmark_id"])
    if changes.get("currency", row.currency) != row.currency and records.count(db, row.id):
        raise ConflictError(
            "currency_fixed", "the currency cannot change once there are transactions", field="currency"
        )
    if changes.get("track_cash") is False and row.track_cash and db.scalar(
        select(Transaction.id)
        .where(Transaction.portfolio_id == row.id, Transaction.voided_at.is_(None), Transaction.type.in_(CASH_ONLY)).limit(1)
    ):  # fmt: skip
        raise ConflictError("cash_in_use", "remove deposits and withdrawals first", field="track_cash")
    for key, value in changes.items():
        setattr(row, key, value)
    records.verify(db, row)
    if set(changes) & {"cost_basis", "track_cash", "status"}:
        audit(db, user.id, "portfolio.changed", "portfolio", row.id, **changes)
    return _out(db, row)


@router.delete("/{portfolio_id}")
def delete_portfolio(portfolio_id: uuid.UUID, user: CurrentUser, db: Db) -> Ok:
    """Removes the portfolio with all its transactions. Archiving keeps them."""
    row = records.get_portfolio(db, user.id, portfolio_id, lock=True)
    audit(db, user.id, "portfolio.deleted", "portfolio", row.id, name=row.name)
    allow_purge(db)
    db.delete(row)
    return Ok()


@router.post("/{portfolio_id}/accounts", status_code=201)
def create_account(
    portfolio_id: uuid.UUID, body: PortfolioAccountIn, user: CurrentUser, db: Db
) -> PortfolioAccountOut:
    row = records.for_writing(db, user.id, portfolio_id)
    if any(a.name == body.name for a in row.accounts):
        raise ConflictError("name_taken", "this name is already used", field="name")
    if len(row.accounts) >= 50:
        raise ValidationError("too_many_accounts", "a portfolio can have at most 50 accounts")
    account = PortfolioAccount(portfolio_id=row.id, **body.model_dump())
    db.add(account)
    db.flush()
    return PortfolioAccountOut.model_validate(account)


@router.put("/{portfolio_id}/accounts/{account_id}")
def update_account(
    portfolio_id: uuid.UUID, account_id: uuid.UUID, body: PortfolioAccountIn, user: CurrentUser, db: Db
) -> PortfolioAccountOut:
    row = records.for_writing(db, user.id, portfolio_id)
    account = records.account_of(row, account_id)
    if any(a.name == body.name and a.id != account.id for a in row.accounts):
        raise ConflictError("name_taken", "this name is already used", field="name")
    account.name, account.kind = body.name, body.kind
    return PortfolioAccountOut.model_validate(account)


@router.delete("/{portfolio_id}/accounts/{account_id}")
def delete_account(portfolio_id: uuid.UUID, account_id: uuid.UUID, user: CurrentUser, db: Db) -> Ok:
    row = records.for_writing(db, user.id, portfolio_id)
    account = records.account_of(row, account_id)
    if len(row.accounts) == 1 or db.scalar(
        select(Transaction.id).where(Transaction.account_id == account.id).limit(1)
    ):
        raise ConflictError("in_use", "this account has transactions or is the last one")
    row.accounts.remove(account)
    return Ok()


# --- transactions --------------------------------------------------------------------------------


class TransactionIn(In):
    type: Kind
    traded_at: UtcDatetime
    account_id: uuid.UUID | None = None
    instrument_id: uuid.UUID | None = None
    related_instrument_id: uuid.UUID | None = None
    quantity: NonNegDec | None = None
    price: NonNegDec | None = None
    amount: DecIn | None = None
    fees: NonNegDec | None = None
    taxes: NonNegDec | None = None
    ratio: PosDec | None = None
    cost_fraction: NonNegDec | None = None
    currency: Currency | None = None
    fx_rate: PosDec | None = None
    settles_on: date | None = None
    notes: str = Field(default="", max_length=1000)
    external_ref: str | None = Field(default=None, max_length=80)
    client_key: uuid.UUID | None = None


class TransactionOut(Out):
    id: uuid.UUID
    created_at: datetime
    type: str
    traded_at: datetime
    account_id: uuid.UUID
    instrument_id: uuid.UUID | None
    symbol: str | None
    related_instrument_id: uuid.UUID | None
    related_symbol: str | None
    quantity: Dec
    price: Dec
    amount: Dec
    fees: Dec
    taxes: Dec
    ratio: Dec | None
    cost_fraction: Dec | None
    currency: str
    fx_rate: Dec
    fx_source: str
    fx_as_of: datetime | None
    settles_on: date | None
    notes: str
    external_ref: str | None
    source: str
    import_batch_id: uuid.UUID | None
    replaces_id: uuid.UUID | None
    voided_at: datetime | None
    void_reason: str | None

    @classmethod
    def of(cls, t: Transaction) -> TransactionOut:
        values = {k: getattr(t, k) for k in cls.model_fields if k not in ("symbol", "related_symbol")}
        return cls(
            symbol=t.instrument.symbol if t.instrument else None,
            related_symbol=t.related.symbol if t.related else None,
            **values,
        )


@router.get("/{portfolio_id}/transactions")
def list_transactions(
    portfolio_id: uuid.UUID, user: CurrentUser, db: Db,
    type: Kind | None = None, instrument_id: uuid.UUID | None = None, account_id: uuid.UUID | None = None,
    start: date | None = None, end: date | None = None, q: Annotated[str | None, Query(max_length=60)] = None,
    voided: bool = False, limit: Annotated[int, Query(ge=1, le=200)] = 50, offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[TransactionOut]:  # fmt: skip
    p = records.get_portfolio(db, user.id, portfolio_id)
    query = select(Transaction).where(Transaction.portfolio_id == p.id)
    if not voided:
        query = query.where(Transaction.voided_at.is_(None))
    if type:
        query = query.where(Transaction.type == type)
    if instrument_id:
        query = query.where(
            or_(
                Transaction.instrument_id == instrument_id, Transaction.related_instrument_id == instrument_id
            )
        )
    if account_id:
        query = query.where(Transaction.account_id == account_id)
    if start:
        query = query.where(func.date(func.timezone("UTC", Transaction.traded_at)) >= start)
    if end:
        query = query.where(func.date(func.timezone("UTC", Transaction.traded_at)) <= end)
    if q:
        term = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        query = query.where(
            or_(
                Transaction.notes.ilike(term), Transaction.external_ref.ilike(term),
                Transaction.instrument_id.in_(select(Instrument.id).where(Instrument.symbol.ilike(term))),
            )
        )  # fmt: skip
    total = db.scalar(select(func.count()).select_from(query.with_only_columns(Transaction.id).subquery()))
    rows = db.scalars(
        query.order_by(Transaction.traded_at.desc(), Transaction.seq.desc()).limit(limit).offset(offset)
    )
    return Page(items=[TransactionOut.of(t) for t in rows], total=total or 0)


@router.post("/{portfolio_id}/transactions", status_code=201)
def add_transaction(portfolio_id: uuid.UUID, body: TransactionIn, user: CurrentUser, db: Db) -> TransactionOut:  # fmt: skip
    p = records.for_writing(db, user.id, portfolio_id)
    return TransactionOut.of(records.add(db, user.id, p, body.model_dump()))


@router.put("/{portfolio_id}/transactions/{transaction_id}")
def correct_transaction(
    portfolio_id: uuid.UUID, transaction_id: uuid.UUID, body: TransactionIn, user: CurrentUser, db: Db
) -> TransactionOut:
    """The old row stays in the history as void; the corrected one takes its place."""
    p = records.for_writing(db, user.id, portfolio_id)
    return TransactionOut.of(records.correct(db, user.id, p, transaction_id, body.model_dump()))


@router.delete("/{portfolio_id}/transactions/{transaction_id}")
def void_transaction(portfolio_id: uuid.UUID, transaction_id: uuid.UUID, user: CurrentUser, db: Db) -> Ok:
    records.void(db, user.id, records.for_writing(db, user.id, portfolio_id), transaction_id)
    return Ok()


@router.get("/{portfolio_id}/lots")
def lots(portfolio_id: uuid.UUID, user: CurrentUser, db: Db) -> dict[str, Any]:
    """Open lots, and every closed one with its result. The basis of each figure on the holdings page."""
    p = records.get_portfolio(db, user.id, portfolio_id)
    ledger = records.ledger_of(db, p)
    ids = {i for (_, i) in ledger.lots} | {r.instrument for r in ledger.realised}
    names = {k: i.symbol for k, i in records.instruments_of(db, ids).items()}
    accounts = {a.id: a.name for a in p.accounts}
    return dict(
        jsonable(
            {
                "currency": p.currency, "method": p.cost_basis,
                "open": [
                    {
                        "instrument_id": i, "symbol": names[i], "account": accounts[a], "opened_at": lot.opened_at,
                        "quantity": lot.quantity, "cost": lot.cost_base,
                    }
                    for (a, i), rows in ledger.lots.items() for lot in rows
                ],
                "closed": [
                    {
                        "instrument_id": r.instrument, "symbol": names[r.instrument], "account": accounts[r.account],
                        "opened_at": r.opened_at, "closed_at": r.closed_at, "quantity": r.quantity,
                        "proceeds": r.proceeds_base, "cost": r.cost_base, "pnl": r.pnl, "transaction_id": r.entry,
                    }
                    for r in ledger.realised[::-1]
                ],
            }
        )
    )  # fmt: skip


class ManualPriceIn(In):
    instrument_id: uuid.UUID
    day: date
    price: PosDec


class ManualPriceOut(Out):
    instrument_id: uuid.UUID
    day: date
    price: Dec
    entered_at: datetime


@router.get("/{portfolio_id}/prices")
def list_prices(portfolio_id: uuid.UUID, user: CurrentUser, db: Db) -> list[ManualPriceOut]:
    """Prices the user entered for instruments of this portfolio."""
    p = records.get_portfolio(db, user.id, portfolio_id)
    ids = select(Transaction.instrument_id).where(Transaction.portfolio_id == p.id)
    rows = db.scalars(
        select(ManualPrice)
        .where(ManualPrice.user_id == user.id, ManualPrice.instrument_id.in_(ids))
        .order_by(ManualPrice.day.desc())
        .limit(500)
    )
    return [ManualPriceOut.model_validate(r) for r in rows]


def _reprice(db: Db, user_id: uuid.UUID) -> None:
    """A manual price serves all portfolios of its owner, so all their cached results are out of date."""
    for p in db.scalars(select(Portfolio).where(Portfolio.user_id == user_id).with_for_update()):
        p.revision += 1


@router.put("/{portfolio_id}/prices")
def put_price(portfolio_id: uuid.UUID, body: ManualPriceIn, user: CurrentUser, db: Db) -> ManualPriceOut:
    records.get_portfolio(db, user.id, portfolio_id)
    get_instrument(db, user.id, body.instrument_id)
    if body.day > utcnow().date():
        raise ValidationError("in_future", "the date is in the future", field="day")
    values = {"price": store(body.price), "entered_at": utcnow()}
    db.execute(
        insert(ManualPrice)
        .values(user_id=user.id, instrument_id=body.instrument_id, day=body.day, **values)
        .on_conflict_do_update(index_elements=["user_id", "instrument_id", "day"], set_=values)
    )
    _reprice(db, user.id)
    return ManualPriceOut(instrument_id=body.instrument_id, day=body.day, **values)


@router.delete("/{portfolio_id}/prices/{instrument_id}/{day}")
def delete_price(portfolio_id: uuid.UUID, instrument_id: uuid.UUID, day: date, user: CurrentUser, db: Db) -> Ok:  # fmt: skip
    records.get_portfolio(db, user.id, portfolio_id)
    if row := db.get(ManualPrice, (user.id, instrument_id, day)):
        db.delete(row)
        _reprice(db, user.id)
    return Ok()


# --- results -------------------------------------------------------------------------------------

RiskFree = Annotated[float, Query(ge=0, le=0.5)]


def _performance(
    db: Db, user_id: uuid.UUID, h: past.History, period: str, start: date | None, benchmark_id: uuid.UUID | None, risk_free: float
) -> dict[str, Any]:  # fmt: skip
    benchmark = get_instrument(db, user_id, benchmark_id) if benchmark_id else None
    result = past.report(db, h, period, benchmark, risk_free, start)
    if not allowed(db, user_id, "risk_metrics") and result.get("risk"):
        result |= {"risk": None, "risk_reason": "feature_not_in_plan"}
    return dict(jsonable(result))


@router.get("/{portfolio_id}/performance")
def performance(
    portfolio_id: uuid.UUID, user: CurrentUser, db: Db, period: Period = "all", start: date | None = None,
    benchmark_id: uuid.UUID | None = None, risk_free: RiskFree = 0.0,
) -> dict[str, Any]:  # fmt: skip
    """Time-weighted and money-weighted return, risk, and a comparison. Method: docs/PORTFOLIO_METHODOLOGY.md."""
    p = records.get_portfolio(db, user.id, portfolio_id)
    return _performance(db, user.id, past.history(db, p), period, start, benchmark_id or p.benchmark_id, risk_free)  # fmt: skip


@router.get("/{portfolio_id}/analysis")
def analysis(
    portfolio_id: uuid.UUID, user: CurrentUser, db: Db, days: Annotated[int, Query(ge=30, le=720)] = 180
) -> dict[str, Any]:
    """Where the money is now: allocation, concentration, correlation and income."""
    p = records.get_portfolio(db, user.id, portfolio_id)
    entries = records.load(db, p.id)
    ledger = records.ledger_of(db, p, entries)
    v = service.value_portfolio(db, p, entries, ledger)
    accounts = {a.id: a.name for a in p.accounts}
    unit = {
        h.row.instrument_id: h.market_value / h.row.quantity for h in v.holdings if h.market_value is not None
    }
    by_account: dict[uuid.UUID, Decimal] = dict(ledger.cash)
    for a, i in ledger.lots:
        by_account[a] = by_account.get(a, ZERO) + ledger.held(a, i) * unit.get(i, ZERO)
    shares = service.allocation(v, p.currency)
    if shares and v.value:
        shares["account"] = [
            {"key": accounts[a], "value": x, "share": x / v.value} for a, x in by_account.items() if x
        ]
    result = {
        "currency": p.currency, "complete": v.complete, "missing": v.missing, "allocation": shares,
        "funds": [h.row.instrument.symbol for h in v.holdings if h.row.instrument.asset_class in ("etf", "fund")],
        "exposure": exposure(service.risk_holdings(v), v.value),
        "correlation": service.correlations(db, [h.row.instrument for h in v.holdings], days),
        "income": past.income(db, p, entries),
    }  # fmt: skip
    return dict(jsonable(result))


class StatementIn(In):
    account_id: uuid.UUID
    cash: DecIn | None = None
    holdings: dict[uuid.UUID, NonNegDec] = Field(default={}, max_length=500)


@router.get("/{portfolio_id}/checks")
def checks(portfolio_id: uuid.UUID, user: CurrentUser, db: Db) -> dict[str, Any]:
    p = records.get_portfolio(db, user.id, portfolio_id)
    return dict(jsonable(reconcile.self_check(db, p)))


@router.post("/{portfolio_id}/reconcile")
def reconcile_statement(
    portfolio_id: uuid.UUID, body: StatementIn, user: CurrentUser, db: Db
) -> dict[str, Any]:
    """Compares with a broker's statement. Nothing is changed."""
    p = records.get_portfolio(db, user.id, portfolio_id)
    for i in body.holdings:
        get_instrument(db, user.id, i)
    return dict(jsonable(reconcile.statement(db, p, body.account_id, body.cash, dict(body.holdings))))


class RebalanceIn(In):
    method: Literal["custom", "equal", "inverse_volatility"]
    targets: dict[uuid.UUID, Annotated[DecIn, Field(ge=0, le=1)]] = Field(default={}, max_length=200)
    cash_weight: Annotated[DecIn, Field(ge=0, lt=1)] = Decimal(0)
    fee_rate: Annotated[DecIn, Field(ge=0, le=Decimal("0.05"))] = Decimal("0.001")


@router.post("/{portfolio_id}/rebalance")
def rebalance(portfolio_id: uuid.UUID, body: RebalanceIn, user: CurrentUser, db: Db) -> dict[str, Any]:
    """What it would take to reach the wanted weights. Nothing is ordered or changed."""
    portfolio = records.get_portfolio(db, user.id, portfolio_id)
    result = service.rebalance(
        db, portfolio, body.method, dict(body.targets), body.cash_weight, body.fee_rate
    )
    return dict(jsonable(result))


# --- import --------------------------------------------------------------------------------------


class TransactionUploadOut(Out):
    id: uuid.UUID
    filename: str
    header: list[str]
    sample: list[list[str]]
    rows: int
    mapping: dict[str, str]
    fields: list[str]
    required: list[str]


class BatchOut(Out):
    id: uuid.UUID
    created_at: datetime
    filename: str
    status: str
    report: dict[str, Any]
    finished_at: datetime | None


@router.post("/{portfolio_id}/imports", status_code=201)
def upload(portfolio_id: uuid.UUID, file: UploadFile, user: CurrentUser, db: Db) -> TransactionUploadOut:
    p = records.for_writing(db, user.id, portfolio_id)
    consume(db, user.id, "imports_per_day")
    limit = get_settings().max_upload_bytes
    raw = file.file.read(limit + 1)
    if len(raw) > limit:
        raise ValidationError("file_too_large", "the file is too large", field="file")
    text = imports.xlsx_to_csv(raw) if raw[:4] == b"PK\x03\x04" else decode(raw)
    header, rows, _ = read_table(text)
    batch = TransactionImportBatch(
        portfolio_id=p.id, filename=(file.filename or "import.csv")[:200], content=text
    )
    db.add(batch)
    db.flush()
    return TransactionUploadOut(
        id=batch.id, filename=batch.filename, header=header, sample=[r[: len(header)] for r in rows[:5]], rows=len(rows),
        mapping=imports.suggest(header), fields=list(imports.FIELDS), required=list(imports.REQUIRED),
    )  # fmt: skip


@router.get("/{portfolio_id}/imports")
def list_batches(portfolio_id: uuid.UUID, user: CurrentUser, db: Db) -> list[BatchOut]:
    p = records.get_portfolio(db, user.id, portfolio_id)
    rows = db.scalars(
        select(TransactionImportBatch)
        .where(TransactionImportBatch.portfolio_id == p.id, TransactionImportBatch.status != "uploaded")
        .order_by(TransactionImportBatch.created_at.desc())
        .limit(50)
    )
    return [BatchOut.model_validate(r) for r in rows]


@router.post("/{portfolio_id}/imports/{batch_id}/preview")
def preview_import(
    portfolio_id: uuid.UUID, batch_id: uuid.UUID, body: FileOptions, user: CurrentUser, db: Db
) -> dict[str, Any]:
    """Errors, duplicates, and the exact effect on cash and holdings. Nothing is stored."""
    p = records.for_writing(db, user.id, portfolio_id)
    batch = imports.get_batch(db, p, batch_id)
    return dict(jsonable(imports.preview(db, p, batch, body.mapping, body.options())))


@router.post("/{portfolio_id}/imports/{batch_id}/commit")
def commit_import(
    portfolio_id: uuid.UUID, batch_id: uuid.UUID, body: FileOptions, user: CurrentUser, db: Db
) -> dict[str, Any]:
    p = records.for_writing(db, user.id, portfolio_id)
    batch = imports.get_batch(db, p, batch_id)
    return dict(jsonable(imports.commit(db, p, batch, body.mapping, body.options(), body.skip_invalid)))


@router.post("/{portfolio_id}/imports/{batch_id}/rollback")
def rollback_import(
    portfolio_id: uuid.UUID, batch_id: uuid.UUID, user: CurrentUser, db: Db
) -> dict[str, int]:
    p = records.for_writing(db, user.id, portfolio_id)
    return {"removed": imports.rollback(db, p, imports.get_batch(db, p, batch_id))}


# --- everything together -------------------------------------------------------------------------


def _active(db: Db, user_id: uuid.UUID) -> list[Portfolio]:
    return list(
        db.scalars(
            select(Portfolio)
            .where(Portfolio.user_id == user_id, Portfolio.status == "active")
            .order_by(Portfolio.created_at)
        )
    )


@wealth_router.get("/performance")
def wealth_performance(
    user: CurrentUser, db: Db, period: Period = "all", start: date | None = None, currency: Currency | None = None,
    benchmark_id: uuid.UUID | None = None, risk_free: RiskFree = 0.0,
) -> dict[str, Any]:  # fmt: skip
    """All active portfolios as one, in one currency."""
    h = past.combine(db, [past.history(db, p) for p in _active(db, user.id)], currency or user.base_currency)
    return _performance(db, user.id, h, period, start, benchmark_id, risk_free)


@wealth_router.get("")
def wealth(user: CurrentUser, db: Db, currency: Currency | None = None) -> dict[str, Any]:
    """Today's value of all active portfolios in one currency, with what moved."""
    target = currency or user.base_currency
    return dict(jsonable(past.wealth(db, _active(db, user.id), target)))
