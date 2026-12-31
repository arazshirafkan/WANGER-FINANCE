"""Transactions from a CSV or Excel file: read, map, check, show the effect, then store all or nothing."""

from __future__ import annotations

import hashlib
import io
import uuid
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.clock import utcnow
from backend.core.errors import AppError, ConflictError, NotFoundError, ValidationError
from backend.core.money import ZERO, jsonable, plain
from backend.core.platform_models import audit
from backend.modules.entitlements.service import check_count
from backend.modules.instruments.models import Instrument
from backend.modules.instruments.service import create_custom, visible
from backend.modules.journal.importer import MAX_ROWS, Options, _moment, _normal, _number, read_table
from backend.modules.market_data.service import FX_CARRY, Conversion, rate_series
from backend.modules.portfolio import records
from backend.modules.portfolio.ledger import CASH_ONLY, CORPORATE, SIGNED, TRADES, TYPES, Ledger, positions
from backend.modules.portfolio.models import Portfolio, Transaction, TransactionImportBatch

FIELDS: dict[str, tuple[str, ...]] = {
    "type": ("type", "transaction type", "action", "activity", "side", "نوع"),
    "traded_at": ("date", "traded at", "trade date", "time", "datetime", "executed at", "تاریخ"),
    "symbol": ("symbol", "ticker", "instrument", "asset", "نماد"),
    "isin": ("isin",),
    "quantity": ("quantity", "qty", "shares", "units", "تعداد"),
    "price": ("price", "unit price", "price per share", "قیمت"),
    "amount": ("amount", "total", "value", "net amount", "مبلغ"),
    "fees": ("fees", "fee", "commission", "کارمزد"),
    "taxes": ("taxes", "tax", "withholding tax", "مالیات"),
    "currency": ("currency", "ارز"),
    "fx_rate": ("fx rate", "exchange rate", "نرخ ارز"),
    "ratio": ("ratio", "split ratio", "نسبت"),
    "account": ("account", "حساب"),
    "external_ref": ("reference", "external ref", "id", "order id", "transaction id", "شناسه"),
    "notes": ("notes", "note", "description", "comment", "memo", "توضیح"),
}
REQUIRED = ("type", "traded_at")
ALIASES = {
    "buy": "buy", "bought": "buy", "purchase": "buy", "b": "buy", "خرید": "buy",
    "sell": "sell", "sold": "sell", "sale": "sell", "s": "sell", "فروش": "sell",
    "deposit": "deposit", "cash in": "deposit", "واریز": "deposit",
    "withdrawal": "withdrawal", "withdraw": "withdrawal", "cash out": "withdrawal", "برداشت": "withdrawal",
    "dividend": "dividend", "cash dividend": "dividend", "distribution": "dividend", "سود نقدی": "dividend",
    "interest": "interest", "بهره": "interest",
    "fee": "fee", "commission": "fee", "کارمزد": "fee",
    "tax": "tax", "withholding tax": "tax", "مالیات": "tax",
    "split": "split", "stock split": "split", "تجزیه سهم": "split",
    "stock dividend": "stock_dividend", "bonus shares": "stock_dividend", "سهام جایزه": "stock_dividend",
    "transfer in": "transfer_in", "انتقال به داخل": "transfer_in",
    "transfer out": "transfer_out", "انتقال به خارج": "transfer_out",
    "cash adjustment": "cash_adjustment", "adjustment": "cash_adjustment", "اصلاح نقد": "cash_adjustment",
}  # fmt: skip
# These need a second instrument, which a flat file has no agreed column for.
UNSUPPORTED = ("merger", "spin_off")
NUMBERS = ("quantity", "price", "amount", "fees", "taxes", "fx_rate", "ratio")
MAX_UNPACKED = 60 * 1024 * 1024


@dataclass(slots=True)
class Row:
    line: int
    values: dict[str, Any] = field(default_factory=dict)
    symbol: str = ""
    instrument: Instrument | None = None
    errors: list[dict[str, Any]] = field(default_factory=list)
    duplicate: bool = False
    key: str = ""


def xlsx_to_csv(raw: bytes) -> str:
    """The first sheet as text. Only values are read: formulas give their last stored result and nothing is run."""
    import csv

    from openpyxl import load_workbook

    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            # A small archive can unpack to gigabytes.
            if len(z.infolist()) > 2000 or sum(i.file_size for i in z.infolist()) > MAX_UNPACKED:
                raise ValidationError(
                    "file_too_large", "the workbook is too large when unpacked", field="file"
                )
        book = load_workbook(io.BytesIO(raw), read_only=True, data_only=True, keep_links=False)
        sheet = book.worksheets[0]
        out = io.StringIO()
        writer = csv.writer(out)
        width = 0
        for n, cells in enumerate(sheet.iter_rows(values_only=True, max_col=60)):
            if n > MAX_ROWS + 1:
                raise ValidationError(
                    "csv_too_long", "the file has too many rows", field="file", max=MAX_ROWS
                )
            texts = [_text(c) for c in cells]
            while texts and not texts[-1]:
                texts.pop()
            if n == 0:
                width = len(texts)
            writer.writerow(texts + [""] * (width - len(texts)))
        book.close()
    except AppError:
        raise
    except Exception as exc:  # the parser raises many types for a damaged file
        raise ValidationError("xlsx_malformed", "the file cannot be read as an Excel workbook", field="file") from exc  # fmt: skip
    return out.getvalue()


def _text(cell: Any) -> str:
    if cell is None:
        return ""
    if isinstance(cell, datetime | date):
        return cell.isoformat()
    if isinstance(cell, float):
        # Excel keeps 15 digits. repr gives the shortest text of the same number, without an exponent here.
        return plain(Decimal(repr(cell)))
    return str(cell).strip()


def suggest(header: list[str]) -> dict[str, str]:
    lowered = {h.lower().replace("_", " ").replace("-", " ").strip(): h for h in header}
    out: dict[str, str] = {}
    for name, aliases in FIELDS.items():
        if column := next(
            (lowered[a] for a in aliases if a in lowered and lowered[a] not in out.values()), None
        ):
            out[name] = column
    return out


def _type(raw: str) -> str | None:
    text = " ".join(raw.lower().replace("_", " ").replace("-", " ").split())
    if text.replace(" ", "_") in TYPES:
        return text.replace(" ", "_")
    return ALIASES.get(text)


def parse(
    db: Session, portfolio: Portfolio, text: str, mapping: dict[str, str], options: Options
) -> list[Row]:
    header, rows, _ = read_table(text)
    unknown = [c for c in mapping.values() if c not in header] + [f for f in mapping if f not in FIELDS]
    if unknown:
        raise ValidationError(
            "mapping_unknown", "the mapping refers to unknown columns", field="mapping", columns=unknown
        )
    missing = [f for f in REQUIRED if f not in mapping]
    if missing:
        raise ValidationError(
            "mapping_incomplete", "required fields are not mapped", field="mapping", missing=missing
        )
    position = {name: header.index(column) for name, column in mapping.items()}
    known: dict[str, Instrument] = {}
    by_isin: dict[str, Instrument] = {}
    for i in db.scalars(
        select(Instrument).where(visible(portfolio.user_id)).order_by(Instrument.owner_id.nulls_last())
    ):
        known.setdefault(_normal(i.symbol), i)
        by_isin |= {x.value: i for x in i.identifiers if x.scheme == "isin"}
    accounts = {a.name.lower(): a for a in portfolio.accounts}
    existing = set(
        db.scalars(
            select(Transaction.import_key).where(
                Transaction.portfolio_id == portfolio.id, Transaction.import_key.is_not(None), Transaction.voided_at.is_(None)
            )
        )
    )  # fmt: skip
    counts: dict[str, int] = {}
    out = []
    for number, cells in enumerate(rows, start=2):
        row = Row(number)
        out.append(row)
        raw = {name: (cells[i].strip() if i < len(cells) else "") for name, i in position.items()}

        def fail(name: str, code: str, value: str = "", row: Row = row) -> None:
            row.errors.append({"field": name, "code": code, "value": value[:60]})

        kind = _type(raw["type"]) if raw["type"] else None
        if kind is None:
            fail("type", "required" if not raw["type"] else "unknown_type", raw["type"])
        elif kind in UNSUPPORTED:
            fail("type", "enter_by_hand", raw["type"])
        v: dict[str, Any] = {"type": kind}
        row.values = v
        if not raw["traded_at"]:
            fail("traded_at", "required")
        else:
            try:
                v["traded_at"] = _moment(raw["traded_at"], options)
                if v["traded_at"] > utcnow():
                    fail("traded_at", "in_future", raw["traded_at"])
            except ValueError:
                fail("traded_at", "invalid_date", raw["traded_at"])
        for name in NUMBERS:
            if not raw.get(name):
                continue
            try:
                value = _number(raw[name], options)
            except InvalidOperation:
                fail(name, "invalid_number", raw[name])
                continue
            # Many exports write what leaves the account as a negative number; the type already says the direction.
            v[name] = value if name == "amount" and kind in SIGNED else abs(value)
        if (
            kind in TRADES
            and "price" not in v
            and v.get("quantity")
            and v.get("amount")
            and kind in ("buy", "sell")
        ):
            fail("price", "required")  # deriving it from an amount that may include fees would be a guess
        if kind in ("buy", "sell"):
            v.pop("amount", None)
        symbol = raw.get("symbol", "").upper()
        row.symbol = symbol
        needs = kind in TRADES or kind in CORPORATE or kind == "dividend"
        if kind and kind not in CASH_ONLY and (symbol or raw.get("isin")):
            row.instrument = by_isin.get(raw.get("isin", "").upper()) or known.get(_normal(symbol))
            if row.instrument is None and not (
                options.create_missing_class and options.create_missing_currency and symbol
            ):
                fail("symbol", "unknown_symbol", symbol or raw.get("isin", ""))
        elif needs:
            fail("symbol", "required")
        if raw.get("currency"):
            v["currency"] = raw["currency"].upper()
            if row.instrument and kind in TRADES and v["currency"] != row.instrument.quote_currency:
                fail("currency", "currency_mismatch", raw["currency"])
        if raw.get("account"):
            account = accounts.get(raw["account"].lower())
            if account is None:
                fail("account", "unknown_account", raw["account"])
            else:
                v["account_id"] = account.id
        v["notes"] = raw.get("notes", "")[:1000]
        v["external_ref"] = raw.get("external_ref", "")[:80] or None
        if row.errors:
            continue
        identity = "|".join(
            [kind or "", v["traded_at"].isoformat(), _normal(symbol), v["external_ref"] or "", str(v.get("account_id", ""))]
            + [plain(v.get(n, ZERO)) for n in NUMBERS if n != "fx_rate"]
        )  # fmt: skip
        # Two equal lines in one file are two transactions (for example two fills). In a second import of the file,
        # each of them finds its own earlier copy.
        nth = counts[identity] = counts.get(identity, 0) + 1
        row.key = hashlib.sha256(f"{identity}|{nth}".encode()).hexdigest()
        row.duplicate = row.key in existing
    return out


def summary(rows: list[Row]) -> dict[str, Any]:
    bad = [r for r in rows if r.errors]
    twice = [r.line for r in rows if r.duplicate]
    types: dict[str, int] = {}
    for r in rows:
        if not r.errors and not r.duplicate:
            types[r.values["type"]] = types.get(r.values["type"], 0) + 1
    return {
        "total": len(rows), "valid": len(rows) - len(bad) - len(twice), "invalid": len(bad), "duplicates": len(twice),
        "duplicate_lines": twice[:200], "types": types,
        "errors": [{"line": r.line, "errors": r.errors} for r in bad[:200]],
    }  # fmt: skip


def _state(ledger: Ledger, names: dict[uuid.UUID, str]) -> dict[str, Decimal]:
    return {names[p.instrument]: p.quantity for p in positions(ledger)}


def _rates(
    db: Session, portfolio: Portfolio, rows: list[Row], options: Options
) -> Callable[[Row, Instrument | None], Conversion | None]:
    """Exchange rates of all days in one request instead of one request per line."""

    def currency(r: Row, i: Instrument | None) -> str:
        if r.values["type"] in TRADES:
            return i.quote_currency if i else options.create_missing_currency or portfolio.currency
        return str(r.values.get("currency", portfolio.currency))

    days: dict[str, list[date]] = {}
    for r in rows:
        if (c := currency(r, r.instrument)) != portfolio.currency and "fx_rate" not in r.values:
            days.setdefault(c, []).append(r.values["traded_at"].date())
    found = {
        c: sorted(rate_series(db, c, portfolio.currency, min(d), max(d)).items()) for c, d in days.items()
    }

    def look(r: Row, i: Instrument | None) -> Conversion | None:
        day = r.values["traded_at"].date()
        for at, value in reversed(found.get(currency(r, i), [])):
            if at <= day:
                if day - at > FX_CARRY:
                    return None
                return Conversion(value, datetime.combine(at, time(), UTC), "ecb")
        return None

    return look


def store(
    db: Session, portfolio: Portfolio, batch: TransactionImportBatch, rows: list[Row], options: Options
) -> dict[str, Any]:
    """Add every valid row and replay. Also used for the preview, inside a savepoint that is rolled back."""
    good = [r for r in rows if not r.errors and not r.duplicate]
    before = records.ledger_of(db, portfolio)
    if good:
        check_count(db, portfolio.user_id, "transactions", records.count(db, portfolio.id) + len(good) - 1)
    rate = _rates(db, portfolio, good, options)
    created: dict[str, Instrument] = {}
    lines: dict[str, int] = {}
    for r in good:
        instrument = r.instrument
        if instrument is None and r.symbol and r.values["type"] not in CASH_ONLY:
            key = _normal(r.symbol)
            if key not in created:
                assert options.create_missing_class and options.create_missing_currency
                created[key] = create_custom(
                    db, portfolio.user_id, symbol=r.symbol[:40], name=r.symbol[:40], asset_class=options.create_missing_class,
                    quote_currency=options.create_missing_currency, multiplier=Decimal(1), tick_size=Decimal("0.00000001"),
                    quantity_step=Decimal("0.00000001"), min_quantity=ZERO, min_notional=ZERO,
                )  # fmt: skip
            instrument = created[key]
        try:
            row = records.build(
                db, portfolio.user_id, portfolio, dict(r.values), instrument, rate=rate(r, instrument)
            )
        except AppError as exc:
            raise ValidationError(
                "import_row_failed", f"line {r.line}: {exc.message}", line=r.line, reason=exc.code
            ) from exc
        row.source, row.import_batch_id, row.import_key = "import", batch.id, r.key
        db.add(row)
        # One by one, so that the order of the file is the order of transactions with the same time.
        db.flush([row])
        lines[str(row.id)] = r.line
    try:
        after = records.verify(db, portfolio)
    except ValidationError as exc:
        line = lines.get(str(exc.params.get("transaction_id")))
        raise ValidationError(
            "import_row_failed", f"line {line}: {exc.message}", line=line, reason=exc.code, **{k: v for k, v in exc.params.items() if k != "transaction_id"}
        ) from exc  # fmt: skip
    ids = {i for (_, i) in [*before.lots, *after.lots]}
    names = {k: i.symbol for k, i in records.instruments_of(db, ids).items()}
    a, b = _state(before, names), _state(after, names)
    return {
        "imported": len(good), "created_instruments": sorted(i.symbol for i in created.values()),
        "impact": {
            "currency": portfolio.currency, "cash_before": before.cash_total, "cash_after": after.cash_total,
            "realised_before": before.realised_total, "realised_after": after.realised_total,
            "holdings": [
                {"symbol": s, "before": a.get(s, ZERO), "after": b.get(s, ZERO)}
                for s in sorted(set(a) | set(b)) if a.get(s) != b.get(s)
            ],
        },
    }  # fmt: skip


def get_batch(db: Session, portfolio: Portfolio, batch_id: uuid.UUID) -> TransactionImportBatch:
    row = db.scalar(
        select(TransactionImportBatch).where(
            TransactionImportBatch.id == batch_id, TransactionImportBatch.portfolio_id == portfolio.id
        )
    )
    if row is None:
        raise NotFoundError("import")
    return row


def _content(batch: TransactionImportBatch) -> str:
    if batch.status != "uploaded" or batch.content is None:
        raise ConflictError("import_finished", "this import was already completed")
    return batch.content


def preview(
    db: Session,
    portfolio: Portfolio,
    batch: TransactionImportBatch,
    mapping: dict[str, str],
    options: Options,
) -> dict[str, Any]:
    """Run the real import and undo it, so the shown effect is exactly what would happen."""
    rows = parse(db, portfolio, _content(batch), mapping, options)
    out = summary(rows)
    revision = portfolio.revision
    savepoint = db.begin_nested()
    try:
        out |= {"possible": True, **store(db, portfolio, batch, rows, options)}
    except AppError as exc:
        out |= {"possible": False, "problem": exc.to_dict()}
    finally:
        savepoint.rollback()
    portfolio.revision = revision
    return out


def commit(
    db: Session, portfolio: Portfolio, batch: TransactionImportBatch, mapping: dict[str, str], options: Options,
    skip_invalid: bool,
) -> dict[str, Any]:  # fmt: skip
    rows = parse(db, portfolio, _content(batch), mapping, options)
    out = summary(rows)
    if out["invalid"] and not skip_invalid:
        raise ValidationError(
            "import_has_errors", "fix the invalid rows or choose to skip them", invalid=out["invalid"]
        )
    out |= store(db, portfolio, batch, rows, options)
    batch.status, batch.content, batch.finished_at = "completed", None, utcnow()
    batch.mapping, batch.report = mapping, jsonable(out)
    audit(db, portfolio.user_id, "transactions.imported", "import", batch.id, imported=out["imported"])
    db.flush()
    return out


def rollback(db: Session, portfolio: Portfolio, batch: TransactionImportBatch) -> int:
    """Void everything the import added, also rows corrected since. Refused when later sales need the shares."""
    if batch.status != "completed":
        raise ConflictError("import_not_completed", "only a completed import can be undone")
    rows = list(
        db.scalars(
            select(Transaction).where(
                Transaction.import_batch_id == batch.id, Transaction.voided_at.is_(None)
            )
        )
    )
    for row in rows:
        row.voided_at, row.void_reason = utcnow(), "import undone"
    records.verify(db, portfolio)
    batch.status, batch.finished_at = "rolled_back", utcnow()
    audit(db, portfolio.user_id, "transactions.import_undone", "import", batch.id, removed=len(rows))
    return len(rows)
