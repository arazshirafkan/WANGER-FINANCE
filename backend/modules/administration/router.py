"""Operations for administrators. Accounts, plans and service health; never anybody's financial data."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from backend.api.deps import CurrentUser, Db
from backend.core.clock import utcnow
from backend.core.errors import ConflictError, ForbiddenError, NotFoundError
from backend.core.platform_models import AuditLog, Job, WorkerHeartbeat, audit
from backend.core.schemas import In, Ok, Out, Page, UtcDatetime
from backend.modules.economic_calendar.models import EconomicEvent
from backend.modules.entitlements.models import Entitlement
from backend.modules.entitlements.service import plan_of
from backend.modules.identity.models import User, UserSession
from backend.modules.instruments.seed import OFFICIAL
from backend.modules.market_data.models import DataSource
from backend.modules.market_data.service import source_status
from backend.modules.news.models import NewsItem


def administrator(user: CurrentUser) -> User:
    """The role is given on the server's command line only, and it does nothing without two-step sign-in."""
    if user.role != "admin":
        raise ForbiddenError("admin_only", "administrators only")
    if user.totp_enabled_at is None:
        raise ForbiddenError("admin_needs_2fa", "turn on two-step sign-in first")
    return user


Admin = Annotated[User, Depends(administrator)]
router = APIRouter(prefix="/admin", tags=["administration"])


class AdminUserOut(Out):
    id: uuid.UUID
    email: str
    display_name: str
    role: str
    is_active: bool
    email_verified: bool
    two_factor: bool
    created_at: datetime
    last_seen_at: datetime | None
    plan: str
    plan_until: datetime | None


class PlanIn(In):
    plan: Literal["free", "investor", "pro", "advanced", "enterprise"]
    valid_until: UtcDatetime | None = None


class ActiveIn(In):
    is_active: bool


class AdminAuditOut(Out):
    id: uuid.UUID
    created_at: datetime
    user_id: uuid.UUID | None
    action: str
    entity: str | None
    entity_id: str | None
    detail: dict[str, Any]


class JobOut(Out):
    id: uuid.UUID
    created_at: datetime
    kind: str
    status: str
    attempts: int
    error: str | None
    finished_at: datetime | None


def _user_out(db: Session, u: User) -> AdminUserOut:
    row = db.get(Entitlement, u.id)
    seen = db.scalar(select(func.max(UserSession.last_seen_at)).where(UserSession.user_id == u.id))
    return AdminUserOut(
        id=u.id, email=u.email, display_name=u.display_name, role=u.role, is_active=u.is_active,
        email_verified=u.email_verified_at is not None, two_factor=u.totp_enabled_at is not None, created_at=u.created_at,
        last_seen_at=seen, plan=plan_of(db, u.id)[0], plan_until=row.valid_until if row else None,
    )  # fmt: skip


def _find(db: Session, user_id: uuid.UUID) -> User:
    row = db.get(User, user_id)
    if row is None:
        raise NotFoundError("user")
    return row


@router.get("/users")
def admin_users(
    admin: Admin, db: Db, q: Annotated[str | None, Query(max_length=100)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25, offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[AdminUserOut]:  # fmt: skip
    query = select(User)
    if q:
        query = query.where(User.email.icontains(q, autoescape=True) | User.display_name.icontains(q, autoescape=True))  # fmt: skip
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    audit(db, admin.id, "admin.users_listed", searched=bool(q))
    rows = db.scalars(query.order_by(User.created_at.desc()).limit(limit).offset(offset))
    return Page(items=[_user_out(db, u) for u in rows], total=total)


@router.put("/users/{user_id}/plan")
def admin_set_plan(user_id: uuid.UUID, body: PlanIn, admin: Admin, db: Db) -> AdminUserOut:
    user = _find(db, user_id)
    row = db.get(Entitlement, user.id)
    before = plan_of(db, user.id)[0]
    if row is None:
        db.add(Entitlement(user_id=user.id, plan=body.plan, overrides={}, valid_until=body.valid_until))
    else:
        row.plan, row.valid_until = body.plan, body.valid_until
    audit(db, admin.id, "admin.plan_changed", "user", user.id, before=before, after=body.plan)
    db.flush()
    return _user_out(db, user)


@router.put("/users/{user_id}/active")
def admin_set_active(user_id: uuid.UUID, body: ActiveIn, admin: Admin, db: Db) -> AdminUserOut:
    """Locks or unlocks an account. Locking ends all its sessions. Its data stays."""
    user = _find(db, user_id)
    if user.id == admin.id:
        raise ConflictError("not_yourself", "you cannot lock your own account")
    user.is_active = body.is_active
    if not body.is_active:
        db.execute(delete(UserSession).where(UserSession.user_id == user.id))
    audit(db, admin.id, "admin.user_unlocked" if body.is_active else "admin.user_locked", "user", user.id)
    db.flush()
    return _user_out(db, user)


@router.get("/health")
def admin_health(admin: Admin, db: Db) -> dict[str, Any]:
    """Sources, publishers, workers, the queue and how much is stored."""
    beats = db.execute(select(WorkerHeartbeat.name, WorkerHeartbeat.beat_at).order_by(WorkerHeartbeat.beat_at.desc()))  # fmt: skip
    queue = {s: n for s, n in db.execute(select(Job.status, func.count()).group_by(Job.status))}
    official = {r.id: r for r in db.scalars(select(DataSource).where(DataSource.id.in_(OFFICIAL)))}
    return {
        "sources": source_status(db),
        "publishers": [
            {
                "id": k, "name": r.name, "last_success_at": r.last_success_at, "last_error_at": r.last_error_at,
                "last_error": r.last_error if r.consecutive_failures else None, "failures": r.consecutive_failures,
            }
            for k, r in sorted(official.items())
        ],
        "workers": [{"name": n, "beat_at": at} for n, at in beats],
        "queue": queue,
        "users": db.scalar(select(func.count()).select_from(User)),
        "active_30_days": db.scalar(
            select(func.count(func.distinct(UserSession.user_id))).where(UserSession.last_seen_at > utcnow() - timedelta(days=30))
        ),
        "news": db.scalar(select(func.count()).select_from(NewsItem)),
        "events": db.scalar(select(func.count()).select_from(EconomicEvent)),
        "at": utcnow(),
    }  # fmt: skip


@router.get("/jobs")
def admin_jobs(
    admin: Admin, db: Db, status: Literal["queued", "running", "succeeded", "failed"] = "failed"
) -> list[JobOut]:
    rows = db.scalars(select(Job).where(Job.status == status).order_by(Job.created_at.desc()).limit(100))
    return [JobOut.model_validate(r) for r in rows]


@router.post("/jobs/{job_id}/retry")
def admin_retry_job(job_id: uuid.UUID, admin: Admin, db: Db) -> Ok:
    job = db.scalar(select(Job).where(Job.id == job_id).with_for_update())
    if job is None:
        raise NotFoundError("job")
    if job.status != "failed":
        raise ConflictError("job_not_failed", "only a failed job can be tried again")
    job.status, job.run_at, job.attempts = "queued", utcnow(), 0
    audit(db, admin.id, "admin.job_retried", "job", job.id, kind=job.kind)
    return Ok()


@router.get("/audit")
def admin_audit(
    admin: Admin, db: Db, action: Annotated[str | None, Query(max_length=60)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50, offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[AdminAuditOut]:  # fmt: skip
    query = select(AuditLog)
    if action:
        query = query.where(AuditLog.action.startswith(action, autoescape=True))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.order_by(AuditLog.created_at.desc()).limit(limit).offset(offset))
    return Page(items=[AdminAuditOut.model_validate(r) for r in rows], total=total)
