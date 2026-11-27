from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from app.api.deps import CostLogDep
from app.domain.cost import Cost, CostEntry

router = APIRouter(prefix='/api/costs', tags=['costs'])


class CostReport(BaseModel):
    total: Cost
    entries: list[CostEntry]


@router.get('')
def read_costs(
    costs: CostLogDep,
    brand_id: str | None = None,
    session_id: str | None = None,
    kind: Literal['source', 'turn', 'setup'] | None = None,
) -> CostReport:
    entries = costs.entries(brand_id=brand_id, session_id=session_id, kind=kind)
    return CostReport(total=sum((e.cost for e in entries), Cost()), entries=entries)
