from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from backend.api.deps import CurrentUser, Db
from backend.core.schemas import Out, Page
from backend.modules.news.models import NewsItem

router = APIRouter(prefix="/news", tags=["news"])


class NewsOut(Out):
    id: uuid.UUID
    title: str
    url: str
    publisher: str
    source_id: str
    topic: str
    country: str
    published_at: datetime
    retrieved_at: datetime


@router.get("")
def list_news(
    user: CurrentUser, db: Db, q: Annotated[str | None, Query(max_length=60)] = None,
    topic: Literal["monetary_policy", "regulation", "enforcement"] | None = None,
    source_id: Annotated[str | None, Query(max_length=30)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 30, offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[NewsOut]:  # fmt: skip
    """Headlines of official publishers. The text itself is read at the publisher."""
    query = select(NewsItem)
    if q:
        term = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        query = query.where(NewsItem.title.ilike(f"%{term}%"))
    if topic:
        query = query.where(NewsItem.topic == topic)
    if source_id:
        query = query.where(NewsItem.source_id == source_id)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.order_by(NewsItem.published_at.desc(), NewsItem.id).limit(limit).offset(offset))
    return Page(items=[NewsOut.model_validate(r) for r in rows], total=total)
