"""Limits on a portfolio: its value, its fall from the highest point, the weight of a holding, its cash."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter
from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from backend.api.deps import CurrentUser, Db
from backend.core.clock import utcnow
from backend.core.errors import NotFoundError, ValidationError
from backend.core.logging import error_tracker
from backend.core.money import store
from backend.core.schemas import Dec, In, NonNegDec, Ok, Out, UtcDatetime
from backend.modules.alerts.models import PortfolioAlert
from backend.modules.entitlements.service import check_count
from backend.modules.identity.models import User
from backend.modules.instruments.models import Instrument
from backend.modules.instruments.service import get_instrument
from backend.modules.notifications.service import notify
from backend.modules.portfolio import history as past
from backend.modules.portfolio import performance as perf
from backend.modules.portfolio.models import Portfolio
from backend.modules.portfolio.records import get_portfolio
from backend.modules.portfolio.service import value_portfolio

router = APIRouter(prefix="/portfolio-alerts", tags=["alerts"])
Kind = Literal["value_above", "value_below", "drawdown_above", "weight_above", "cash_below"]


class PortfolioAlertIn(In):
    portfolio_id: uuid.UUID
    kind: Kind
    threshold: NonNegDec  # money for values and cash, a share from 0 to 1 for falls and weights
    instrument_id: uuid.UUID | None = None  # only for weights; None: the largest holding
    cooldown_hours: Annotated[int, Field(ge=1, le=720)] = 24
    expires_at: UtcDatetime | None = None


class PortfolioAlertStatusIn(In):
    status: Literal["active", "paused"]


class PortfolioAlertOut(Out):
    id: uuid.UUID
    created_at: datetime
    portfolio_id: uuid.UUID
    portfolio: str
    currency: str
    instrument_id: uuid.UUID | None
    symbol: str | None
    kind: str
    threshold: Dec
    cooldown_hours: int
    status: str
    was_true: bool
    last_value: Dec | None
    last_checked_at: datetime | None
    last_fired_at: datetime | None
    expires_at: datetime | None


def _out(db: Session, a: PortfolioAlert) -> PortfolioAlertOut:
    p = db.get_one(Portfolio, a.portfolio_id)
    i = db.get(Instrument, a.instrument_id) if a.instrument_id else None
    same = {k: getattr(a, k) for k in PortfolioAlertOut.model_fields if k not in ("portfolio", "currency", "symbol")}  # fmt: skip
    return PortfolioAlertOut(portfolio=p.name, currency=p.currency, symbol=i.symbol if i else None, **same)


def _own(db: Session, user: User, alert_id: uuid.UUID) -> PortfolioAlert:
    row = db.scalar(select(PortfolioAlert).where(PortfolioAlert.id == alert_id, PortfolioAlert.user_id == user.id))  # fmt: skip
    if row is None:
        raise NotFoundError("alert")
    return row


@router.get("")
def list_portfolio_alerts(user: CurrentUser, db: Db) -> list[PortfolioAlertOut]:
    rows = db.scalars(select(PortfolioAlert).where(PortfolioAlert.user_id == user.id).order_by(PortfolioAlert.created_at.desc()))  # fmt: skip
    return [_out(db, a) for a in rows]


@router.post("", status_code=201)
def create_portfolio_alert(body: PortfolioAlertIn, user: CurrentUser, db: Db) -> PortfolioAlertOut:
    get_portfolio(db, user.id, body.portfolio_id)
    if body.kind in ("drawdown_above", "weight_above") and not 0 < body.threshold < 1:
        raise ValidationError("must_be_fraction", "give a share between 0 and 1", field="threshold")
    if body.instrument_id:
        if body.kind != "weight_above":
            raise ValidationError("instrument_not_allowed", "this kind takes no instrument", field="instrument_id")  # fmt: skip
        get_instrument(db, user.id, body.instrument_id)
    if body.expires_at and body.expires_at <= utcnow():
        raise ValidationError("must_be_future", "the end must be in the future", field="expires_at")
    count = db.scalar(select(func.count()).select_from(PortfolioAlert).where(PortfolioAlert.user_id == user.id)) or 0  # fmt: skip
    check_count(db, user.id, "portfolio_alerts", count)
    row = PortfolioAlert(user_id=user.id, status="active", was_true=False, **body.model_dump())
    db.add(row)
    db.flush()
    db.refresh(row)
    return _out(db, row)


@router.patch("/{alert_id}")
def set_portfolio_alert(
    alert_id: uuid.UUID, body: PortfolioAlertStatusIn, user: CurrentUser, db: Db
) -> PortfolioAlertOut:
    row = _own(db, user, alert_id)
    row.status, row.was_true = body.status, False
    return _out(db, row)


@router.delete("/{alert_id}")
def delete_portfolio_alert(alert_id: uuid.UUID, user: CurrentUser, db: Db) -> Ok:
    db.delete(_own(db, user, alert_id))
    return Ok()


def measure(db: Session, a: PortfolioAlert, p: Portfolio) -> tuple[Decimal | None, str | None]:
    """(value now, symbol it belongs to). None when something needed is unknown: then nothing fires."""
    v = value_portfolio(db, p)
    if a.kind == "cash_below":
        return v.cash, None
    if a.kind == "drawdown_above":
        returns = perf.daily_returns(past.history(db, p).days)
        if isinstance(returns, str) or not returns:
            return None, None
        return Decimal(repr(perf.drawdowns(returns)["current"]["depth"])), None
    if not v.complete or v.value is None:
        return None, None
    if a.kind != "weight_above":
        return v.value, None
    if v.value <= 0:
        return None, None
    weights = [
        (h.market_value / v.value, h.row.instrument.symbol)
        for h in v.holdings
        if h.market_value is not None and a.instrument_id in (None, h.row.instrument_id)
    ]
    return max(weights) if weights else (Decimal(0), None)


def evaluate(db: Session, a: PortfolioAlert, now: datetime) -> bool:
    if a.expires_at and a.expires_at <= now:
        a.status = "paused"
        return False
    p = db.get_one(Portfolio, a.portfolio_id)
    if p.status != "active":
        return False
    value, symbol = measure(db, a, p)
    a.last_checked_at = now
    if value is None:
        return False  # unknown is neither true nor false: the last known state stays
    a.last_value = store(value)
    met = value < a.threshold if a.kind.endswith("below") else value > a.threshold
    if not met:
        a.was_true = False
        return False
    if a.was_true or (a.last_fired_at and now - a.last_fired_at < timedelta(hours=a.cooldown_hours)):
        return False
    a.was_true, a.last_fired_at = True, now
    notify(
        db, a.user_id, "portfolio_alert", severity="warning", dedupe=f"portfolio_alert:{a.id}:{now.isoformat()}", rule=a.kind,
        portfolio=p.name, portfolio_id=p.id, currency=p.currency, value=a.last_value, threshold=a.threshold, symbol=symbol,
    )  # fmt: skip
    return True


def run_round(factory: sessionmaker[Session]) -> dict[str, int]:
    with factory() as db:
        ids = list(
            db.scalars(
                select(PortfolioAlert.id)
                .join(User, User.id == PortfolioAlert.user_id)
                .where(PortfolioAlert.status == "active", User.is_active)
                .order_by(PortfolioAlert.portfolio_id)
            )
        )
    fired = failed = 0
    for alert_id in ids:
        try:
            with factory.begin() as db:
                a = db.scalar(select(PortfolioAlert).where(PortfolioAlert.id == alert_id).with_for_update(skip_locked=True))  # fmt: skip
                if a is not None and a.status == "active":
                    fired += evaluate(db, a, utcnow())
        except Exception as exc:
            failed += 1
            error_tracker.capture(exc, task="portfolio_alerts", alert=str(alert_id))
    return {"checked": len(ids), "fired": fired, "failed": failed}
