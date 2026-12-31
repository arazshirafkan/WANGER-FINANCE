from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter

from backend.api.deps import CurrentUser, Db
from backend.core.money import jsonable
from backend.modules.fundamentals.service import overview
from backend.modules.instruments.service import get_instrument

router = APIRouter(prefix="/fundamentals", tags=["fundamentals"])


@router.get("/{instrument_id}")
def fundamentals(instrument_id: uuid.UUID, user: CurrentUser, db: Db) -> dict[str, Any]:
    """Figures from filings with the SEC. ``status`` says why there are none for other instruments."""
    return dict(jsonable(overview(db, get_instrument(db, user.id, instrument_id))))
