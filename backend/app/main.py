import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from pydantic import BaseModel

from app import browser
from app.api.brands import router as brands_router
from app.api.corrections import router as corrections_router
from app.api.costs import router as costs_router
from app.api.memory import router as memory_router
from app.api.sessions import router as sessions_router
from app.api.users import router as users_router
from app.config import get_settings
from app.learning.agent import learning_agent
from app.readers.document import UPLOAD_SUFFIXES
from app.storage.stores import get_brands, get_cost_log, get_sessions, get_users
from app.studio.agent import studio_agent

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(name)s %(levelname)s %(message)s')


class Health(BaseModel):
    status: str


class PublicConfig(BaseModel):
    max_files: int
    max_file_bytes: int
    upload_suffixes: list[str]
    max_message_chars: int


router = APIRouter(prefix='/api')


@router.get('/health')
def health() -> Health:
    return Health(status='ok')


@router.get('/config')
def public_config() -> PublicConfig:
    settings = get_settings()
    return PublicConfig(
        max_files=settings.max_files,
        max_file_bytes=settings.max_file_bytes,
        upload_suffixes=sorted(UPLOAD_SUFFIXES),
        max_message_chars=settings.max_message_chars,
    )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    get_brands()  # fail at startup if data/ is not writable
    get_cost_log()
    get_sessions()
    get_users()
    async with browser.shared, learning_agent, studio_agent:
        yield


app = FastAPI(title='obeg', lifespan=lifespan)
app.include_router(router)
app.include_router(brands_router)
app.include_router(corrections_router)
app.include_router(costs_router)
app.include_router(memory_router)
app.include_router(sessions_router)
app.include_router(users_router)
app.frontend('/', directory=get_settings().frontend_dir)
