from __future__ import annotations

import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Response

from backend.api.deps import CurrentUser, Db
from backend.core.clock import utcnow
from backend.core.platform_models import audit
from backend.core.schemas import In
from backend.modules.entitlements.service import consume, require
from backend.modules.exports.document import RENDER
from backend.modules.exports.service import build
from backend.modules.portfolio.records import get_portfolio

router = APIRouter(prefix="/exports", tags=["exports"])


class ExportIn(In):
    portfolio_id: uuid.UUID
    kind: Literal["statement", "performance", "transactions", "realised", "income"]
    format: Literal["pdf", "xlsx", "csv"]
    locale: Literal["en", "fa"] | None = None
    start: date | None = None
    end: date | None = None


@router.post("")
def export(body: ExportIn, user: CurrentUser, db: Db) -> Response:
    """The report as a file. It is made on request and not kept on the server."""
    p = get_portfolio(db, user.id, body.portfolio_id)
    if body.format == "pdf":
        require(db, user.id, "pdf_reports")
    consume(db, user.id, "reports_per_day")
    doc = build(db, user, p, body.kind, body.format, body.locale or user.locale, body.start, body.end)
    render, media = RENDER[body.format]
    audit(db, user.id, "report.export", "portfolio", p.id, kind=body.kind, format=body.format)
    name = f"wanger-{body.kind}-{utcnow():%Y%m%d}.{body.format}"
    return Response(render(doc), media_type=media, headers={"content-disposition": f'attachment; filename="{name}"'})  # fmt: skip
