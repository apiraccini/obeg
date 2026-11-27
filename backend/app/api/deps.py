from typing import Annotated

from fastapi import Depends, Header, HTTPException, status

from app.config import (
    get_brand_files,
    get_brands,
    get_cost_log,
    get_sessions,
    get_settings,
    get_users,
)
from app.domain.user import DEMO_USER_ID, User
from app.storage.brand_files import BrandFiles
from app.storage.brands import JsonBrandRepository
from app.storage.costs import CostLog
from app.storage.memory import MemoryRepository
from app.storage.sessions import JsonSessionRepository
from app.storage.users import JsonUserRepository

BrandsDep = Annotated[JsonBrandRepository, Depends(get_brands)]
SessionsDep = Annotated[JsonSessionRepository, Depends(get_sessions)]
CostLogDep = Annotated[CostLog, Depends(get_cost_log)]
BrandFilesDep = Annotated[BrandFiles, Depends(get_brand_files)]
UsersDep = Annotated[JsonUserRepository, Depends(get_users)]


def get_memory(brands: BrandsDep) -> MemoryRepository:
    return MemoryRepository(brands, get_settings().memory_max_chars)


MemoryDep = Annotated[MemoryRepository, Depends(get_memory)]


def current_user(
    users: UsersDep,
    x_obeg_user: Annotated[str, Header(description='The User picked in the header.')] = (
        DEMO_USER_ID
    ),
) -> User:
    if (user := users.get(x_obeg_user)) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f'No User "{x_obeg_user}".')
    return user


CurrentUserDep = Annotated[User, Depends(current_user)]
