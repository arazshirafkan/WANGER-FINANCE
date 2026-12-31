"""Collects headlines and the release calendar. Runs in the worker, so no page waits for a publisher."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from backend.adapters.base import ProviderError
from backend.adapters.official import publishers
from backend.core.clock import utcnow
from backend.modules.economic_calendar.models import EconomicEvent
from backend.modules.market_data.service import call_provider
from backend.modules.news.models import NewsItem

KEEP_NEWS = timedelta(days=365)
PAST_EVENTS = timedelta(days=120)


def collect(db: Session) -> dict[str, Any]:
    """Every publisher on its own: one that fails keeps its earlier items and shows its error in the source list."""
    now, result = utcnow(), {}
    for source_id, publisher in publishers().items():
        counts: dict[str, int | str] = {}
        for kind in ("headlines", "events"):
            read = getattr(publisher, kind, None)
            if read is None:
                continue
            try:
                items = call_provider(db, source_id, read)
            except ProviderError as exc:
                counts[kind] = str(exc)
                continue
            if kind == "headlines":
                for h in items:
                    if now - h.published_at > KEEP_NEWS:
                        continue
                    values = {
                        "title": h.title,
                        "topic": h.topic,
                        "published_at": h.published_at,
                        "retrieved_at": now,
                    }
                    db.execute(
                        insert(NewsItem)
                        .values(source_id=source_id, publisher=publisher.publisher, url=h.url, country=publisher.country, **values)
                        .on_conflict_do_update(index_elements=["url"], set_=values)
                    )  # fmt: skip
            else:
                fresh = [e for e in items if e.starts_at > now - PAST_EVENTS]
                for e in fresh:
                    values = {
                        "name": e.name, "category": e.category, "starts_at": e.starts_at, "time_known": e.time_known, "url": e.url,
                        "source_ts": e.source_ts, "retrieved_at": now,
                    }  # fmt: skip
                    db.execute(
                        insert(EconomicEvent)
                        .values(source_id=source_id, uid=e.uid, country=publisher.country, currency=publisher.currency, **values)
                        .on_conflict_do_update(index_elements=["source_id", "uid"], set_=values)
                    )  # fmt: skip
                if fresh:  # an event that was moved or cancelled is no longer in the publisher's list
                    db.execute(
                        delete(EconomicEvent).where(
                            EconomicEvent.source_id == source_id, EconomicEvent.starts_at > now, EconomicEvent.retrieved_at < now
                        )
                    )  # fmt: skip
            counts[kind] = len(items)
        result[source_id] = counts
    db.execute(delete(NewsItem).where(NewsItem.published_at < now - KEEP_NEWS))
    db.execute(delete(EconomicEvent).where(EconomicEvent.starts_at < now - PAST_EVENTS))
    return result
