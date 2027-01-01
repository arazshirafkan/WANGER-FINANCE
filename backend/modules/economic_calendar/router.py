from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal

from fastapi import APIRouter
from sqlalchemy import select

from backend.api.deps import CurrentUser, Db
from backend.core.clock import utcnow
from backend.core.errors import ValidationError
from backend.core.schemas import Out
from backend.modules.economic_calendar.models import EconomicEvent

router = APIRouter(prefix="/calendar", tags=["calendar"])


class EventOut(Out):
    id: uuid.UUID
    name: str
    category: str
    country: str
    currency: str
    starts_at: datetime
    time_known: bool
    url: str | None
    source_id: str
    source_ts: datetime | None
    retrieved_at: datetime


@router.get("")
def list_events(
    user: CurrentUser, db: Db, start: date | None = None, end: date | None = None,
    category: Literal["monetary_policy", "statistics", "speech"] | None = None,
) -> list[EventOut]:  # fmt: skip
    """Scheduled releases and meetings as the publishers announce them. No forecasts: none is licensed."""
    start = start or utcnow().date()
    end = end or start + timedelta(days=14)
    if not timedelta(0) <= end - start <= timedelta(days=100):
        raise ValidationError("range_days", "choose at most 100 days", field="end", max_days=100)
    query = select(EconomicEvent).where(
        EconomicEvent.starts_at >= datetime.combine(start, time(), UTC),
        EconomicEvent.starts_at < datetime.combine(end + timedelta(days=1), time(), UTC),
    )
    if category:
        query = query.where(EconomicEvent.category == category)
    return [EventOut.model_validate(r) for r in db.scalars(query.order_by(EconomicEvent.starts_at, EconomicEvent.name))]  # fmt: skip
