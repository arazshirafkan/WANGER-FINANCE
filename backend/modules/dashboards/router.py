from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter
from pydantic import Field, model_validator
from sqlalchemy import func, select

from backend.api.deps import CurrentUser, Db
from backend.core.errors import ConflictError, NotFoundError
from backend.core.schemas import Currency, In, Ok, Out
from backend.modules.dashboards.models import Dashboard
from backend.modules.entitlements.service import check_count
from backend.modules.instruments.service import get_instrument
from backend.modules.portfolio.records import get_portfolio

router = APIRouter(prefix="/dashboards", tags=["dashboards"])

WidgetKind = Literal[
    "summary", "value_chart", "performance", "allocation", "holdings", "movers", "portfolios", "watchlist", "markets",
    "calendar", "news", "alerts", "paper", "journal", "income", "ai", "risk",
]  # fmt: skip


class Widget(In):
    id: Annotated[str, Field(pattern=r"^[a-z0-9_-]{1,40}$")]
    kind: WidgetKind
    width: Annotated[int, Field(ge=1, le=3)] = 1
    hidden: bool = False


class DashboardConfig(In):
    widgets: Annotated[list[Widget], Field(min_length=1, max_length=30)]
    portfolio_id: uuid.UUID | None = None  # None: everything together
    currency: Currency | None = None
    benchmark_id: uuid.UUID | None = None
    period: Literal["1w", "1m", "3m", "6m", "ytd", "1y", "3y", "5y", "all"] = "1y"

    @model_validator(mode="after")
    def _distinct(self) -> DashboardConfig:
        if len({w.id for w in self.widgets}) != len(self.widgets):
            raise ValueError("widget ids must be unique")
        return self


class DashboardIn(In):
    name: str = Field(min_length=1, max_length=80)
    config: DashboardConfig


class DashboardOut(Out):
    id: uuid.UUID
    name: str
    config: DashboardConfig
    updated_at: datetime


def _check(db: Db, user_id: uuid.UUID, body: DashboardIn, but: uuid.UUID | None = None) -> None:
    query = select(Dashboard.id).where(Dashboard.user_id == user_id, Dashboard.name == body.name)
    if db.scalar(query.where(Dashboard.id != but) if but else query):
        raise ConflictError("name_taken", "this name is already used", field="name")
    if body.config.portfolio_id:
        get_portfolio(db, user_id, body.config.portfolio_id)
    if body.config.benchmark_id:
        get_instrument(db, user_id, body.config.benchmark_id)


def _get(db: Db, user_id: uuid.UUID, dashboard_id: uuid.UUID) -> Dashboard:
    row = db.scalar(select(Dashboard).where(Dashboard.id == dashboard_id, Dashboard.user_id == user_id))
    if row is None:
        raise NotFoundError("dashboard")
    return row


@router.get("")
def list_dashboards(user: CurrentUser, db: Db) -> list[DashboardOut]:
    rows = db.scalars(select(Dashboard).where(Dashboard.user_id == user.id).order_by(Dashboard.created_at))
    return [DashboardOut.model_validate(r) for r in rows]


@router.post("", status_code=201)
def create_dashboard(body: DashboardIn, user: CurrentUser, db: Db) -> DashboardOut:
    count = db.scalar(select(func.count()).select_from(Dashboard).where(Dashboard.user_id == user.id)) or 0
    check_count(db, user.id, "dashboards", count)
    _check(db, user.id, body)
    row = Dashboard(user_id=user.id, name=body.name, config=body.config.model_dump(mode="json"))
    db.add(row)
    db.flush()
    db.refresh(row)
    return DashboardOut.model_validate(row)


@router.put("/{dashboard_id}")
def save_dashboard(dashboard_id: uuid.UUID, body: DashboardIn, user: CurrentUser, db: Db) -> DashboardOut:
    row = _get(db, user.id, dashboard_id)
    _check(db, user.id, body, row.id)
    row.name, row.config = body.name, body.config.model_dump(mode="json")
    db.flush()
    db.refresh(row)
    return DashboardOut.model_validate(row)


@router.delete("/{dashboard_id}")
def delete_dashboard(dashboard_id: uuid.UUID, user: CurrentUser, db: Db) -> Ok:
    db.delete(_get(db, user.id, dashboard_id))
    return Ok()
