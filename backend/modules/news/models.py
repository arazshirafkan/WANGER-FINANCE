"""Headlines with a link to the publisher. The article itself is never copied."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from backend.core.db import Base, IdMixin


class NewsItem(IdMixin, Base):
    __tablename__ = "news_items"
    source_id: Mapped[str] = mapped_column(ForeignKey("data_sources.id"))
    publisher: Mapped[str] = mapped_column(String(120))
    url: Mapped[str] = mapped_column(String(700), unique=True)
    title: Mapped[str] = mapped_column(String(500))
    topic: Mapped[str] = mapped_column(String(30), index=True)
    country: Mapped[str] = mapped_column(String(2))
    cik: Mapped[str | None] = mapped_column(String(10), index=True)
    published_at: Mapped[datetime] = mapped_column(index=True)
    retrieved_at: Mapped[datetime]
