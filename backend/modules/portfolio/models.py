"""Portfolios, their accounts, the transaction ledger, import batches and stored daily values."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (  # fmt: skip
    BigInteger,
    CheckConstraint,
    Date,
    ForeignKey,
    Identity,
    Index,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.core.db import Base, IdMixin, Money, UpdatedMixin
from backend.modules.portfolio.ledger import METHODS, TYPES


class Portfolio(IdMixin, UpdatedMixin, Base):
    """Holds settings only. Cash, holdings and results are always derived from ``transactions``."""

    __tablename__ = "portfolios"
    __table_args__ = (
        UniqueConstraint("user_id", "name"),
        CheckConstraint(f"cost_basis IN {METHODS}", name="cost_basis"),
        CheckConstraint("status IN ('active','archived')", name="status"),
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(String(500), default="")
    currency: Mapped[str] = mapped_column(String(10))
    cost_basis: Mapped[str] = mapped_column(String(10), default="fifo")
    track_cash: Mapped[bool] = mapped_column(default=True)
    status: Mapped[str] = mapped_column(String(10), default="active")
    benchmark_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("instruments.id", ondelete="SET NULL"))
    tags: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    # Goes up with every change of the ledger or its settings, so that computed results can be cached safely.
    revision: Mapped[int] = mapped_column(default=0)
    accounts: Mapped[list[PortfolioAccount]] = relationship(
        lazy="selectin", cascade="all, delete-orphan", order_by="PortfolioAccount.created_at"
    )


class PortfolioAccount(IdMixin, Base):
    """Where the assets are kept: a broker, a wallet, a bank. A label only; nothing is connected."""

    __tablename__ = "portfolio_accounts"
    __table_args__ = (
        UniqueConstraint("portfolio_id", "name"),
        CheckConstraint("kind IN ('brokerage','retirement','wallet','bank','other')", name="kind"),
    )
    portfolio_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("portfolios.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(12), default="brokerage")


class Transaction(IdMixin, Base):
    """The authoritative record. A trigger allows one change only: marking a row as void, once.

    A correction voids the old row and adds a new one that names it in ``replaces_id``.
    """

    __tablename__ = "transactions"
    __table_args__ = (
        CheckConstraint(f"type IN {TYPES}", name="type"),
        CheckConstraint("quantity >= 0 AND price >= 0 AND fees >= 0 AND taxes >= 0 AND fx_rate > 0", name="signs"),
        CheckConstraint("(voided_at IS NULL) = (void_reason IS NULL)", name="void"),
        Index("ix_transactions_portfolio_id_traded_at", "portfolio_id", "traded_at"),
        Index("uq_transactions_client_key", "portfolio_id", "client_key", unique=True, postgresql_where=text("client_key IS NOT NULL")),
        # One live row per imported line, also when two imports run at the same time.
        Index("uq_transactions_import_key", "portfolio_id", "import_key", unique=True, postgresql_where=text("import_key IS NOT NULL AND voided_at IS NULL")),
    )  # fmt: skip
    seq: Mapped[int] = mapped_column(BigInteger, Identity(always=True), unique=True)
    portfolio_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("portfolios.id", ondelete="CASCADE"))
    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("portfolio_accounts.id", ondelete="CASCADE"), index=True
    )
    type: Mapped[str] = mapped_column(String(20))
    instrument_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("instruments.id"), index=True)
    related_instrument_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("instruments.id"))
    quantity: Mapped[Money] = mapped_column(default=Decimal(0))
    price: Mapped[Money] = mapped_column(default=Decimal(0))
    amount: Mapped[Money] = mapped_column(default=Decimal(0))
    fees: Mapped[Money] = mapped_column(default=Decimal(0))
    taxes: Mapped[Money] = mapped_column(default=Decimal(0))
    ratio: Mapped[Money | None]
    cost_fraction: Mapped[Money | None]
    currency: Mapped[str] = mapped_column(String(10))
    # Units of the portfolio's currency for one unit of ``currency``.
    fx_rate: Mapped[Money] = mapped_column(default=Decimal(1))
    fx_source: Mapped[str] = mapped_column(String(20), default="identity")
    fx_as_of: Mapped[datetime | None]
    traded_at: Mapped[datetime]
    settles_on: Mapped[date | None] = mapped_column(Date)
    notes: Mapped[str] = mapped_column(String(1000), default="")
    external_ref: Mapped[str | None] = mapped_column(String(80))
    source: Mapped[str] = mapped_column(String(12), default="manual")
    client_key: Mapped[uuid.UUID | None]
    import_batch_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("transaction_import_batches.id", ondelete="CASCADE"), index=True
    )
    import_key: Mapped[str | None] = mapped_column(String(64))
    replaces_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("transactions.id", ondelete="CASCADE"))
    voided_at: Mapped[datetime | None]
    void_reason: Mapped[str | None] = mapped_column(String(200))
    instrument: Mapped[Any] = relationship("Instrument", lazy="joined", foreign_keys=[instrument_id])
    related: Mapped[Any] = relationship("Instrument", lazy="joined", foreign_keys=[related_instrument_id])


class TransactionImportBatch(IdMixin, Base):
    __tablename__ = "transaction_import_batches"
    portfolio_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("portfolios.id", ondelete="CASCADE"), index=True
    )
    filename: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(12), default="uploaded")  # completed | rolled_back | expired
    content: Mapped[str | None] = mapped_column(Text)
    mapping: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    report: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    finished_at: Mapped[datetime | None]


class ManualPrice(Base):
    """A price the user looked up, for instruments without a connected source."""

    __tablename__ = "manual_prices"
    __table_args__ = (CheckConstraint("price > 0", name="price"),)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    instrument_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), primary_key=True
    )
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    price: Mapped[Money]
    entered_at: Mapped[datetime]


class PortfolioValuation(Base):
    """One value per portfolio per UTC day (latest wins). A cache for reconciliation, never a source."""

    __tablename__ = "portfolio_valuations"
    portfolio_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("portfolios.id", ondelete="CASCADE"), primary_key=True
    )
    day: Mapped[datetime] = mapped_column(primary_key=True)
    value: Mapped[Money]
    cost: Mapped[Money]
    complete: Mapped[bool] = mapped_column(default=True)
    method: Mapped[str] = mapped_column(String(20), default="")
    recorded_at: Mapped[datetime | None]
