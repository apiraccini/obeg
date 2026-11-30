"""The process-wide stores, each built once from Settings."""

from functools import cache

from app.config import get_settings
from app.storage.brand_files import BrandFiles
from app.storage.brands import JsonBrandRepository
from app.storage.costs import CostLog
from app.storage.sessions import JsonSessionRepository
from app.storage.users import JsonUserRepository


@cache
def get_brands() -> JsonBrandRepository:
    return JsonBrandRepository(get_settings().data_dir / 'brands')


@cache
def get_brand_files() -> BrandFiles:
    return BrandFiles(get_brands())


@cache
def get_cost_log() -> CostLog:
    return CostLog(get_settings().data_dir / 'costs.jsonl')


@cache
def get_sessions() -> JsonSessionRepository:
    return JsonSessionRepository(get_settings().data_dir / 'sessions')


@cache
def get_users() -> JsonUserRepository:
    return JsonUserRepository(get_settings().data_dir / 'users')
