from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter
from pydantic import Field

from backend.api.deps import CurrentUser
from backend.core.money import jsonable
from backend.core.schemas import In
from backend.modules.calculators.domain import REGISTRY, calculate
from backend.modules.calculators.domain import Field as Column

router = APIRouter(prefix="/calculators", tags=["calculators"])


class CalculateIn(In):
    values: Annotated[dict[str, Any], Field(max_length=20)]


def _field(f: Column) -> dict[str, Any]:
    return {
        "name": f.name, "kind": f.kind, "example": f.example, "optional": f.optional, "minimum": f.minimum, "above": f.above,
        "maximum": f.maximum, "columns": [_field(c) for c in f.columns],
    }  # fmt: skip


@router.get("")
def list_calculators(user: CurrentUser) -> list[dict[str, Any]]:
    """Fields, formula and a worked example of each calculator."""
    return [
        jsonable(
            {
                "name": c.name, "formula": c.formula, "fields": [_field(f) for f in c.fields],
                "example": calculate(c.name, {f.name: f.example for f in c.fields}),
            }
        )
        for c in REGISTRY.values()
    ]  # fmt: skip


@router.post("/{name}")
def run_calculator(name: str, body: CalculateIn, user: CurrentUser) -> dict[str, Any]:
    return {"name": name, "results": jsonable(calculate(name, body.values))}
