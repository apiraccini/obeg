from typing import Annotated

from fastapi import Depends

from app.config import get_brands, get_cost_log, get_sessions
from app.storage.brands import JsonBrandRepository
from app.storage.costs import CostLog
from app.storage.sessions import JsonSessionRepository

BrandsDep = Annotated[JsonBrandRepository, Depends(get_brands)]
SessionsDep = Annotated[JsonSessionRepository, Depends(get_sessions)]
CostLogDep = Annotated[CostLog, Depends(get_cost_log)]
