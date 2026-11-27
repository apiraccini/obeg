"""Shared test builders, fakes and markers."""

import asyncio
import json
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic_ai import ModelMessage, TextPart, ToolCallPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel

from app.domain.brand import Brand, BrandSource
from app.domain.design_system import DesignSystem
from app.domain.email import EmailStyle, Section, design_system_style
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
        footer_note='Ricevi questa email da Acme.',
        unsubscribe_label='Annulla iscrizione',
    )


VALID: dict[str, dict[str, Any]] = {
    'subject': {'text': 'Spring is here'},
    'preheader': {'text': 'New colours inside'},
    'hero': {
        'headline': 'Run slow',
        'subheading': None,
        'image_id': 'img-1',
        'button_label': 'Shop',
        'button_url': None,
        'background': 'primary',
    },
    'text': {'heading': None, 'body': 'Hi **there**.', 'align': 'left'},
    'button': {'label': 'Shop now', 'url': 'https://acme.test/', 'colour': '#ff0000'},
    'offer': {
        'headline': 'Sale',
        'discount_text': '30% off',
        'code': '[CODE]',
        'expiry': None,
        'background': 'accent',
    },
    'image': {'image_id': 'img-2', 'link_url': None, 'caption': None},
}


class Script:
    """A streaming model that answers each request with the next scripted parts, sending tool
    arguments a few characters at a time as real models do; keeps what it was sent."""

    def __init__(
        self, *responses: list[TextPart | ToolCallPart], chunk: int = 8, delay: float = 0
    ) -> None:
        self.responses: Iterator[list[TextPart | ToolCallPart]] = iter(responses)
        self.chunk = chunk
        self.delay = delay
        self.requests: list[list[ModelMessage]] = []
        self.instructions: list[str | None] = []
        self.tools: list[set[str]] = []

    def model(self) -> FunctionModel:
        return FunctionModel(stream_function=self.stream)

    async def stream(
        self, messages: list[ModelMessage], info: AgentInfo
    ) -> AsyncIterator[str | DeltaToolCalls]:
        self.requests.append(messages)
        self.instructions.append(info.instructions)
        self.tools.append({t.name for t in info.function_tools})
        parts = next(self.responses, None)
        assert parts is not None, 'The script has no answer for this request.'
        for index, part in enumerate(parts):
            if isinstance(part, TextPart):
                yield part.content
                continue
            args = json.dumps(part.args_as_dict())
            yield {index: DeltaToolCall(part.tool_name, tool_call_id=part.tool_call_id)}
            for start in range(0, len(args), self.chunk):
                await asyncio.sleep(self.delay)
                yield {index: DeltaToolCall(json_args=args[start : start + self.chunk])}


def write(kind: str, section_id: str, position: int | None = None, **fields: Any) -> ToolCallPart:
    """A `write_section` call with valid fields for `kind`, overridden by `fields`."""
    args = {
        'kind': kind,
        'rationale': f'Why {section_id}.',
        'section_id': section_id,
        'position': position,
        'fields': VALID[kind] | fields,
    }
    return ToolCallPart('write_section', args)


def section(kind: str, section_id: str = 's1', **fields: Any) -> Section:
    return Section.model_validate(
        {'id': section_id, 'kind': kind, 'rationale': 'r', 'fields': VALID[kind] | fields}
    )


def learned_brand(primary: str = '#c8102e') -> Brand:
    sourced = {'source': 'website', 'updated_at': NOW}
    return Brand(
        id='acme',
        name='Acme',
        created_at=NOW,
        sources=[
            BrandSource(kind='website', ref='https://acme.test/', learned_at=NOW, status='learned')
        ],
        design_system=DesignSystem.model_validate(
            {'colours': {'primary': {'value': colour(primary), **sourced}}}
        ),
    )


def style(**overrides: Any) -> EmailStyle:
    """The Design system style with `overrides`."""
    return design_system_style().model_copy(update=overrides)
