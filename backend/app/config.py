import os
from functools import cache
from pathlib import Path

from app.storage.brands import JsonBrandRepository

REPO_DIR = Path(__file__).parents[2]

DATA_DIR = Path(os.environ.get('OBEG_DATA_DIR', REPO_DIR / 'data'))
FRONTEND_DIR = Path(os.environ.get('FRONTEND_DIR', REPO_DIR / 'frontend' / 'dist'))
LEARNING_MODEL = os.environ.get('OBEG_LEARNING_MODEL', 'openrouter:openai/gpt-6-luna')
CHROME_PATH = os.environ.get('CHROME_PATH')
CHROME_NO_SANDBOX = bool(os.environ.get('CHROME_NO_SANDBOX'))


@cache
def get_repository() -> JsonBrandRepository:
    return JsonBrandRepository(DATA_DIR / 'brands')
