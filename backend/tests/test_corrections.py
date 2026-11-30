from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.api import corrections as corrections_api
from app.domain.brand import Brand, BrandImage
from app.learning.corrections import CorrectionError, corrected
from app.main import app
from app.storage.brands import JsonBrandRepository
from app.storage.stores import get_brands
from tests.helpers import NOW, learned_brand

IMAGE = BrandImage(id='img-1', url='https://acme.test/a.png', label='logo', alt_text='Acme')
RED = {'hex': '#c8102e', 'usage_note': 'Buttons.'}


def brand() -> Brand:
    return learned_brand().model_copy(update={'images': [IMAGE]})


@pytest.mark.parametrize(
    ('path', 'value', 'read'),
    [
        ('colours.primary', RED, lambda b: b.design_system.colours['primary']),
        ('extra_colours.Sale red', RED, lambda b: b.design_system.extra_colours['Sale red']),
        ('theme', 'dark', lambda b: b.design_system.theme),
        (
            'heading_font',
            {'family': 'Inter', 'fallback': 'Arial', 'web_font_url': None},
            lambda b: b.design_system.heading_font,
        ),
        ('logo', 'img-1', lambda b: b.design_system.logo),
        ('voice.tone_words', ['bold', 'warm'], lambda b: b.design_system.voice.tone_words),
        ('details.postal_address', '1 Main St', lambda b: b.details.postal_address),
    ],
)
def test_a_correction_sets_the_field_and_stamps_it(path: str, value: Any, read: Any) -> None:
    field = read(corrected(brand(), {path: value}, NOW, {}))
    assert (field.source, field.updated_at) == ('correction', NOW)
    assert field.model_dump(mode='json')['value'] == value


@pytest.mark.parametrize(
    ('changes', 'complaint'),
    [
        ({}, 'No changes'),
        ({'colours.pink': RED}, 'not a field'),
        ({'voice': ['x']}, 'not a field'),
        ({'colours': RED}, 'not a field'),
        ({'name': 'Other'}, 'not a field'),
        ({'theme': None}, 'needs a value'),
        ({'theme': 'sepia'}, 'theme.value'),
        ({'colours.primary': {'hex': 'red', 'usage_note': ''}}, 'colours.primary.value.hex'),
        ({'logo': 'img-404'}, 'not a Brand image id'),
        ({'heading_font': {'family': ['x'], 'fallback': 'Arial'}}, 'heading_font.value.family'),
    ],
)
def test_bad_corrections_say_why(changes: dict[str, Any], complaint: str) -> None:
    with pytest.raises(CorrectionError, match=complaint):
        corrected(brand(), changes, NOW, {})


@pytest.mark.parametrize(
    ('family', 'url'), [('Inter', 'https://fonts.googleapis.com/css2?family=Inter'), ('Own', None)]
)
def test_a_corrected_font_gets_its_url_from_google_not_the_request(
    family: str, url: str | None
) -> None:
    sent = {'family': family, 'fallback': 'Arial', 'web_font_url': 'https://evil.test/x.css'}
    web_fonts = {'Inter': 'https://fonts.googleapis.com/css2?family=Inter', 'Own': None}
    fixed = corrected(brand(), {'body_font': sent}, NOW, web_fonts)
    assert fixed.design_system.body_font is not None
    assert fixed.design_system.body_font.value.web_font_url == url


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    repo = JsonBrandRepository(tmp_path)
    repo.save(brand())
    app.dependency_overrides[get_brands] = lambda: repo
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def patch(client: TestClient, changes: dict[str, Any], brand_id: str = 'acme') -> Any:
    return client.patch(f'/api/brands/{brand_id}/design-system', json={'changes': changes})


def test_a_font_correction_asks_google_for_its_web_font(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fake_google(family: str, http: Any) -> str:
        return f'https://fonts.googleapis.com/css2?family={family}'

    monkeypatch.setattr(corrections_api, 'google_font_url', fake_google)
    patch(client, {'heading_font': {'family': 'Inter', 'fallback': 'Arial'}})
    font = client.get('/api/brands/acme').json()['design_system']['heading_font']['value']
    assert font['web_font_url'] == 'https://fonts.googleapis.com/css2?family=Inter'


def test_a_correction_is_saved_and_low_contrast_only_warns(client: TestClient) -> None:
    grey = {'hex': '#eeeeee', 'usage_note': ''}
    response = patch(
        client, {'colours.text': grey, 'colours.background': {**grey, 'hex': '#ffffff'}}
    )
    assert response.status_code == 200
    assert response.json()['warnings'] == [
        'text #eeeeee on background #ffffff has contrast 1.2:1, below 4.5:1.'
    ]
    saved = client.get('/api/brands/acme').json()['design_system']['colours']['text']
    assert (saved['value']['hex'], saved['source']) == ('#eeeeee', 'correction')


@pytest.mark.parametrize(
    ('brand_id', 'changes', 'learning', 'status'),
    [
        ('acme', {'theme': 'dark'}, True, 409),
        ('acme', {'theme': 'sepia'}, False, 422),
        ('nope', {'theme': 'dark'}, False, 404),
    ],
)
def test_corrections_are_refused(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    brand_id: str,
    changes: dict[str, Any],
    learning: bool,
    status: int,
) -> None:
    monkeypatch.setattr(corrections_api, 'is_learning', lambda _: learning)
    assert patch(client, changes, brand_id).status_code == status
    assert client.get('/api/brands/acme').json()['design_system']['theme'] is None
