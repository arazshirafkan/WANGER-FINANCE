"""Figures from company filings, stored as filed."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Date, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from backend.core.db import Base, IdMixin, Money


class CompanyFact(IdMixin, Base):
    """One reported value. A later filing that restates a period replaces the earlier value."""

    __tablename__ = "company_facts"
    __table_args__ = (
        UniqueConstraint("cik", "item", "unit", "starts_on", "ends_on", postgresql_nulls_not_distinct=True),
        Index("ix_company_facts_cik_item", "cik", "item"),
    )
    cik: Mapped[str] = mapped_column(String(10))
    item: Mapped[str] = mapped_column(String(40))
    concept: Mapped[str] = mapped_column(String(120))
    unit: Mapped[str] = mapped_column(String(20))
    starts_on: Mapped[date | None] = mapped_column(Date)  # None for a balance on one day
    ends_on: Mapped[date] = mapped_column(Date)
    value: Mapped[Money]
    form: Mapped[str] = mapped_column(String(12))
    fiscal_year: Mapped[int | None]
    fiscal_period: Mapped[str | None] = mapped_column(String(4))
    filed_on: Mapped[date] = mapped_column(Date)
    accession: Mapped[str] = mapped_column(String(25))
    retrieved_at: Mapped[datetime]
