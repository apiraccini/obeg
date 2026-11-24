import os
from pathlib import Path

from fastapi import APIRouter, FastAPI
from pydantic import BaseModel

FRONTEND_DIR = Path(os.environ.get('FRONTEND_DIR', Path(__file__).parents[2] / 'frontend' / 'dist'))


class Health(BaseModel):
    status: str


router = APIRouter(prefix='/api')


@router.get('/health')
def health() -> Health:
    return Health(status='ok')


app = FastAPI(title='obeg')
app.include_router(router)
app.frontend('/', directory=FRONTEND_DIR)
