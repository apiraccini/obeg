from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import app


@pytest.mark.parametrize(
    ('variable', 'value', 'field', 'expected'),
    [
        ('OBEG_STUDIO_MODEL', 'openrouter:x/y', 'studio_model', 'openrouter:x/y'),
        ('OBEG_CHROME_NO_SANDBOX', '1', 'chrome_no_sandbox', True),
        ('OBEG_CHROME_PATH', '/opt/chrome', 'chrome_path', Path('/opt/chrome')),
        ('OBEG_WEBSITE_WINDOW', '[800, 600]', 'website_window', (800, 600)),
    ],
)
def test_settings_come_from_obeg_variables(
    monkeypatch: pytest.MonkeyPatch, variable: str, value: str, field: str, expected: object
) -> None:
    monkeypatch.setenv(variable, value)
    assert getattr(Settings(_env_file=None), field) == expected


def test_public_config_has_the_upload_limits(
    monkeypatch: pytest.MonkeyPatch, settings: Settings
) -> None:
    monkeypatch.setattr(settings, 'max_files', 3)
    monkeypatch.setattr(settings, 'max_file_bytes', 1_000)
    assert TestClient(app).get('/api/config').json() == {
        'max_files': 3,
        'max_file_bytes': 1_000,
        'max_message_chars': settings.max_message_chars,
        'upload_suffixes': [
            '.docx',
            '.htm',
            '.html',
            '.jpeg',
            '.jpg',
            '.odp',
            '.odt',
            '.pdf',
            '.png',
            '.pptx',
            '.webp',
        ],
    }


def test_default_paths_are_anchored_to_the_backend_package() -> None:
    settings = Settings(_env_file=None)
    assert (settings.chrome_dir.parent / 'app' / 'config.py').exists()
    assert (settings.frontend_dir.parents[1] / 'backend' / 'app').exists()
