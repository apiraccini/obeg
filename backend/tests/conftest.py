import os
import tempfile
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

os.environ.setdefault('FASTAPI_ENV', 'development')  # no built frontend needed, as `fastapi dev`
os.environ['OBEG_DATA_DIR'] = tempfile.mkdtemp(prefix='obeg-tests-')

from playwright.async_api import Error as PlaywrightError

from app import browser
from app.config import Settings, get_settings
from app.domain.brand import Brand
from app.readers import fonts
from app.storage.brands import JsonBrandRepository
from app.storage.costs import CostLog
from app.storage.sessions import JsonSessionRepository
from app.storage.users import JsonUserRepository
from tests.helpers import NOW, learned_brand


@pytest.fixture(autouse=True)
def no_google_fonts(monkeypatch: pytest.MonkeyPatch) -> None:
    """Font lookups stay offline; tests that need a web font patch their own."""

    async def not_found(family: str, http: object) -> None:
        return None

    monkeypatch.setattr(fonts, 'google_font_url', not_found)


class NoPlaywright:
    async def start(self) -> None:
        raise PlaywrightError('No real browser in tests not marked real_browser.')


@pytest.fixture(autouse=True)
def offline_browser(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """The shared browser refuses to launch unless the test is marked `real_browser`."""
    if request.node.get_closest_marker('real_browser') is None:
        monkeypatch.setattr(browser, 'async_playwright', NoPlaywright)
    monkeypatch.setattr(browser, 'shared', browser.SharedBrowser())


@pytest.fixture
async def stop_browser() -> AsyncIterator[None]:
    """Stops the test's own browser, which is bound to the test's event loop."""
    yield
    await browser.shared.stop()


@pytest.fixture
def settings() -> Settings:
    return get_settings()


@pytest.fixture
def stores(tmp_path: Path) -> tuple[JsonBrandRepository, JsonSessionRepository, CostLog]:
    brands = JsonBrandRepository(tmp_path / 'brands')
    brands.save(learned_brand())
    brands.save(Brand(id='new', name='New', created_at=NOW))
    return brands, JsonSessionRepository(tmp_path / 'sessions'), CostLog(tmp_path / 'costs.jsonl')


@pytest.fixture
def users(tmp_path: Path) -> JsonUserRepository:
    users = JsonUserRepository(tmp_path / 'users')
    users.create('Bea')
    return users
