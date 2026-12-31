"""Scheduled economic releases and meetings, as published by the institutions themselves."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from backend.core.db import Base, IdMixin


class EconomicEvent(IdMixin, Base):
    __tablename__ = "economic_events"
    __table_args__ = (UniqueConstraint("source_id", "uid"),)
    source_id: Mapped[str] = mapped_column(ForeignKey("data_sources.id"))
    uid: Mapped[str] = mapped_column(String(200))
    name: Mapped[str] = mapped_column(String(300))
    category: Mapped[str] = mapped_column(String(30))
    country: Mapped[str] = mapped_column(String(2))
    currency: Mapped[str] = mapped_column(String(3))
    starts_at: Mapped[datetime] = mapped_column(index=True)
    time_known: Mapped[bool] = mapped_column(default=True)
    url: Mapped[str | None] = mapped_column(String(500))
    source_ts: Mapped[datetime | None]
    retrieved_at: Mapped[datetime]
