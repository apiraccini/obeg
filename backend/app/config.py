from functools import cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

from app.storage.brand_files import BrandFiles
from app.storage.brands import JsonBrandRepository
from app.storage.costs import CostLog
from app.storage.sessions import JsonSessionRepository
from app.storage.users import JsonUserRepository

BACKEND_DIR = Path(__file__).parents[1]
REPO_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    """Every tunable; each one can be set as `OBEG_<NAME>` in the environment or `.env`."""

    model_config = SettingsConfigDict(
        env_prefix='OBEG_', env_file=REPO_DIR / '.env', extra='ignore'
    )

    data_dir: Path = REPO_DIR / 'data'
    frontend_dir: Path = REPO_DIR / 'frontend' / 'dist'

    learning_model: str = 'openrouter:openai/gpt-6-luna'
    studio_model: str = 'openrouter:openai/gpt-6-luna'

    browser_timeout_seconds: float = 30
    website_window: tuple[int, int] = (1280, 2000)
    email_source_window: tuple[int, int] = (800, 3000)
    email_screenshot_window: tuple[int, int] = (700, 2400)

    fetch_timeout_seconds: float = 15
    image_check_timeout_seconds: float = 10
    document_timeout_seconds: float = 120
    document_max_pages: int = 20
    document_dpi: float = 100
    document_max_screenshot_side: int = 2000

    max_files: int = 5
    max_file_bytes: int = 20_000_000
    max_image_bytes: int = 10_000_000
    max_html_bytes: int = 500_000

    learning_request_limit: int = 25
    learning_output_tokens_limit: int = 60_000
    learning_tool_retries: int = 2
    learning_max_pages: int = 4
    """Pages the Learning agent may view per Turn beyond each website's homepage."""
    learning_document_pages_per_call: int = 4
    learning_page_text_chars: int = 8_000
    max_brand_images: int = 12

    turn_request_limit: int = 15
    turn_output_tokens_limit: int = 100_000
    turn_tool_retries: int = 2
    preview_render_interval_seconds: float = 0.25
    max_message_chars: int = 4000
    memory_max_chars: int = 1500


@cache
def get_settings() -> Settings:
    return Settings()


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
