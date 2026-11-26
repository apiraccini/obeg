"""Shared test builders and markers."""

from datetime import UTC, datetime
from typing import Any

import pytest

from app.domain.brand import Brand
from app.learning.schema import Extraction, RoleColours, VoiceExtraction, WebsiteExtraction
from app.readers.base import ReadError
from app.readers.browser import chrome_path

NOW = datetime(2026, 11, 25, 12, tzinfo=UTC)


def chrome_installed() -> bool:
    try:
        chrome_path()
    except ReadError:
        return False
    return True


real_chrome = pytest.mark.skipif(not chrome_installed(), reason='Chrome is not installed')


def colour(hex_value: str) -> dict[str, str]:
    return {'hex': hex_value, 'usage_note': ''}


def extraction_args(**fields: Any) -> dict[str, Any]:
    """Every field null or empty, except the given ones; JSON-ready."""
    voice = dict.fromkeys(VoiceExtraction.model_fields) | fields.pop('voice', {})
    colours = dict.fromkeys(RoleColours.model_fields) | fields.pop('colours', {})
    args: dict[str, Any] = dict.fromkeys(Extraction.model_fields)
    args |= {'notes': 'Read it.', 'extra_colours': [], 'colours': colours, 'voice': voice}
    return args | fields


def website_args(**fields: Any) -> dict[str, Any]:
    return extraction_args(images=[], logo_index=None) | fields


def extraction(**fields: Any) -> Extraction:
    return Extraction.model_validate(extraction_args(**fields))


def website_extraction(**fields: Any) -> WebsiteExtraction:
    return WebsiteExtraction.model_validate(website_args(**fields))


def new_brand() -> Brand:
    return Brand(id='acme', name='Acme', created_at=NOW)


def full_extraction() -> Extraction:
    """Every field the model can report, set."""
    font = {'family': 'Lora', 'fallback': 'Georgia, serif'}
    return extraction(
        theme='light',
        colours={role: colour('#111111') for role in RoleColours.model_fields},
        extra_colours=[{'name': 'sale yellow', 'hex': '#f8c51b', 'usage_note': ''}],
        heading_font=font,
        body_font=font,
        button_style={'corner': 'pill', 'fill': 'solid', 'text_case': 'uppercase'},
        imagery_note='Bright studio shots.',
        voice={
            'tone_words': ['calm'],
            'description': 'Warm and short.',
            'dos': ['Be brief.'],
            'donts': ['Shout.'],
            'person': 'we, to you',
            'formality': 'casual',
            'sentence_style': 'short',
            'words_used': ['slow'],
            'words_avoided': ['cheap'],
            'punctuation_emoji': {'habits': 'no exclamation marks', 'emoji': 'never'},
            'example_phrases': ['Run slow.'],
            'cta_examples': ['Shop now'],
            'language': 'en',
        },
        company_name='Acme Ltd',
        postal_address='1 Road, Bologna',
    )
