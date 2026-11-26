import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from pydantic import BaseModel

from app.api.brands import router as brands_router
from app.config import FRONTEND_DIR, get_repository
from app.learning.extraction import extraction_agent

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(name)s %(levelname)s %(message)s')


class Health(BaseModel):
    status: str


router = APIRouter(prefix='/api')


@router.get('/health')
def health() -> Health:
    return Health(status='ok')


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    get_repository()  # fail at startup if data/ is not writable
    async with extraction_agent:
        yield


app = FastAPI(title='obeg', lifespan=lifespan)
app.include_router(router)
app.include_router(brands_router)
app.frontend('/', directory=FRONTEND_DIR)
