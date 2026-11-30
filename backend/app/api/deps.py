from typing import Annotated

from fastapi import Depends, Header, HTTPException, status

from app.domain.brand import Brand
from app.domain.user import DEMO_USER_ID, User
from app.learning.service import is_learning
from app.storage.brand_files import BrandFiles
from app.storage.brands import JsonBrandRepository
from app.storage.costs import CostLog
from app.storage.memory import MemoryRepository, memories_of
from app.storage.sessions import JsonSessionRepository
from app.storage.stores import get_brand_files, get_brands, get_cost_log, get_sessions, get_users
from app.storage.users import JsonUserRepository

BrandsDep = Annotated[JsonBrandRepository, Depends(get_brands)]
SessionsDep = Annotated[JsonSessionRepository, Depends(get_sessions)]
CostLogDep = Annotated[CostLog, Depends(get_cost_log)]
BrandFilesDep = Annotated[BrandFiles, Depends(get_brand_files)]
UsersDep = Annotated[JsonUserRepository, Depends(get_users)]

BRAND_BUSY = 'This Brand is already learning.'


def get_brand(brand_id: str, brands: BrandsDep) -> Brand:
    brand = brands.get(brand_id)
    if brand is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f'No Brand "{brand_id}".')
    return brand


BrandDep = Annotated[Brand, Depends(get_brand)]


def idle_brand(brand: BrandDep) -> Brand:
    """The Brand, if no Setup Turn is running on it."""
    if is_learning(brand.id):
        raise HTTPException(status.HTTP_409_CONFLICT, BRAND_BUSY)
    return brand


IdleBrandDep = Annotated[Brand, Depends(idle_brand)]


def get_memory(brands: BrandsDep) -> MemoryRepository:
    return memories_of(brands)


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
