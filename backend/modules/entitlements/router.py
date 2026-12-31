from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from backend.api.deps import CurrentUser, Db
from backend.modules.entitlements.service import catalogue, plan_of

router = APIRouter(prefix="/plans", tags=["plans"])


@router.get("")
def plans(user: CurrentUser, db: Db) -> dict[str, Any]:
    """Plans with the limits that are enforced. Paying is not possible yet, and the answer says so."""
    return {"current": plan_of(db, user.id)[0], "payment_active": False, "plans": catalogue()}
