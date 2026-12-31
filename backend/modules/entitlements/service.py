"""The only place where plan limits exist. Everything else asks ``check_count`` or ``consume``."""

from __future__ import annotations

import uuid
from datetime import datetime, time
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from backend.core.clock import utcnow
from backend.core.config import get_settings
from backend.core.errors import LimitError
from backend.modules.entitlements.models import Entitlement, UsageRecord

# None = unlimited. Counted limits cap stored objects; *_per_day limits are metered.
LIMITS: dict[str, tuple[int | None, int | None, int | None, int | None]] = {
    #                      free, investor, pro, advanced
    "portfolios": (5, 10, 25, 100),
    "transactions": (1000, 5000, 25_000, 50_000),  # in one portfolio
    "dashboards": (2, 5, 15, 50),
    "portfolio_alerts": (5, 20, 60, 200),
    "paper_accounts": (5, 10, 25, 50),
    "strategies": (25, 60, 200, 500),
    "custom_instruments": (50, 100, 500, 1000),
    "journal_trades": (None, None, None, None),
    "user_rules": (30, 50, 100, 200),
    "attachments_mb": (200, 500, 2000, 5000),
    "watchlists": (10, 20, 50, 100),
    "alerts": (50, 100, 250, 500),
    "chart_drawings": (500, 1000, 2500, 5000),
    "chart_layouts": (20, 40, 100, 200),
    "backtests_per_day": (40, 100, 250, 500),
    "ai_requests_per_day": (20, 50, 120, 300),
    "imports_per_day": (20, 50, 100, 200),
    "reports_per_day": (10, 40, 100, 300),
}
ORDER = ("free", "investor", "pro", "advanced", "enterprise")
PLANS: dict[str, dict[str, int | None]] = {
    name: {key: row[i] if i < 4 else None for key, row in LIMITS.items()} for i, name in enumerate(ORDER)
}
# Monthly price in US dollars. These are hypotheses to test with customers; nothing can be bought yet (ADR-0018).
PRICES: dict[str, int | None] = {"free": 0, "investor": 5, "pro": 15, "advanced": 39, "enterprise": None}
# A feature belongs to its plan and to every plan after it.
FEATURES = {"risk_metrics": "investor", "pdf_reports": "investor", "scenario_analysis": "pro"}


def plan_of(db: Session, user_id: uuid.UUID) -> tuple[str, dict[str, int | None]]:
    row = db.get(Entitlement, user_id)
    if row is None or (row.valid_until and row.valid_until < utcnow()):
        plan = get_settings().default_plan
        return plan, dict(PLANS[plan])
    limits = dict(PLANS[row.plan])
    limits.update({k: v for k, v in row.overrides.items() if k in limits})
    return row.plan, limits


def check_count(db: Session, user_id: uuid.UUID, key: str, current: int) -> None:
    """Raise when creating one more object would exceed the plan."""
    plan, limits = plan_of(db, user_id)
    limit = limits[key]
    if limit is not None and current >= limit:
        raise LimitError("plan_limit", "plan limit reached", limit_key=key, limit=limit, plan=plan)


def has_feature(plan: str, feature: str) -> bool:
    return ORDER.index(plan) >= ORDER.index(FEATURES[feature])


def allowed(db: Session, user_id: uuid.UUID, feature: str) -> bool:
    return has_feature(plan_of(db, user_id)[0], feature)


def require(db: Session, user_id: uuid.UUID, feature: str) -> None:
    if not allowed(db, user_id, feature):
        raise LimitError(
            "feature_not_in_plan",
            "this feature belongs to another plan",
            feature=feature,
            plan=FEATURES[feature],
        )


def catalogue() -> list[dict[str, Any]]:
    """What the pricing page shows, from the same definitions that are enforced."""
    return [
        {
            "plan": p,
            "monthly_usd": PRICES[p],
            "limits": PLANS[p],
            "features": {f: has_feature(p, f) for f in FEATURES},
        }
        for p in ORDER
    ]


def _today() -> datetime:
    return datetime.combine(utcnow().date(), time(), utcnow().tzinfo)


def consume(db: Session, user_id: uuid.UUID, metric: str, amount: int = 1) -> None:
    """Atomically meter daily usage; raises (and the request rolls back) when over the limit."""
    statement = insert(UsageRecord).values(user_id=user_id, metric=metric, day=_today(), amount=amount)
    used = db.scalar(
        statement.on_conflict_do_update(
            index_elements=["user_id", "metric", "day"], set_={"amount": UsageRecord.amount + amount}
        ).returning(UsageRecord.amount)
    )
    plan, limits = plan_of(db, user_id)
    limit = limits.get(metric)
    if limit is not None and used is not None and used > limit:
        raise LimitError("plan_limit", "daily limit reached", limit_key=metric, limit=limit, plan=plan)


def overview(db: Session, user_id: uuid.UUID) -> dict[str, Any]:
    plan, limits = plan_of(db, user_id)
    rows = db.execute(
        select(UsageRecord.metric, UsageRecord.amount).where(
            UsageRecord.user_id == user_id, UsageRecord.day == _today()
        )
    )
    return {
        "plan": plan,
        "limits": limits,
        "features": {f: has_feature(plan, f) for f in FEATURES},
        "used_today": {metric: amount for metric, amount in rows},
        "payment_active": False,
    }
