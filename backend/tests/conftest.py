import os
import tempfile
from pathlib import Path

import pytest

os.environ.setdefault('FASTAPI_ENV', 'development')  # no built frontend needed, as `fastapi dev`
os.environ['OBEG_DATA_DIR'] = tempfile.mkdtemp(prefix='obeg-tests-')

from app.config import Settings, get_settings
from app.domain.brand import Brand
from app.readers import fonts
from app.storage.brands import JsonBrandRepository
from app.storage.costs import CostLog
from app.storage.sessions import JsonSessionRepository
from tests.helpers import NOW, learned_brand


@pytest.fixture(autouse=True)
def no_google_fonts(monkeypatch: pytest.MonkeyPatch) -> None:
    """Font lookups stay offline; tests that need a web font patch their own."""

    async def not_found(family: str, http: object) -> None:
        return None

    monkeypatch.setattr(fonts, 'google_font_url', not_found)


@pytest.fixture
def settings() -> Settings:
    return get_settings()


@pytest.fixture
def stores(tmp_path: Path) -> tuple[JsonBrandRepository, JsonSessionRepository, CostLog]:
    brands = JsonBrandRepository(tmp_path / 'brands')
    brands.save(learned_brand())
    brands.save(Brand(id='new', name='New', created_at=NOW))
    return brands, JsonSessionRepository(tmp_path / 'sessions'), CostLog(tmp_path / 'costs.jsonl')
