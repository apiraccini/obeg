"""Shared test builders, fakes and markers."""

import asyncio
import json
from collections.abc import AsyncIterator, Callable, Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic_ai import ModelMessage, TextPart, ToolCallPart, UserPromptPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel

from app.domain.brand import Brand, BrandSource
from app.domain.design_system import DesignSystem, SourceTag
from app.domain.email import EmailStyle, Section, design_system_style
from app.domain.memory import edited
from app.learning import agent as learning_agent
from app.learning import service as learning_service
from app.learning import writes as learning_writes
from app.learning.changes import Write, apply_writes
from app.readers import document
from app.readers.base import ReadError
from app.readers.document import DocumentReading
from app.readers.page import parse_page
from app.readers.styles import StyleHints
from app.readers.website import WebsiteReading
from app.runs.messages import TURN_CONTEXT

NOW = datetime(2026, 11, 25, 12, tzinfo=UTC)


def real_browser[F: Callable[..., Any]](test: F) -> F:
    """Runs Playwright's Chromium; deselected by default, run with `pytest -m real_browser`."""
    return pytest.mark.real_browser(pytest.mark.usefixtures('stop_browser')(test))


def colour(hex_value: str) -> dict[str, str]:
    return {'hex': hex_value, 'usage_note': ''}


def written(
    brand: Brand,
    values: dict[str, Any],
    source: SourceTag = 'website',
    ref: str = 'https://acme.test/',
) -> Brand:
    """`brand` with `values` (dotted path: JSON value) written by `source`."""
    writes = [Write(path, value, source, ref) for path, value in values.items()]
    return apply_writes(brand, writes, NOW)


def new_brand() -> Brand:
    return Brand(id='acme', name='Acme', created_at=NOW)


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

    def turn_context(self) -> str:
        """The Turn context sent after the user's message in the first request."""
        parts = [p for p in self.requests[0][-1].parts if isinstance(p, UserPromptPart)]
        return '\n'.join(
            c
            for p in parts
            for c in ([p.content] if isinstance(p.content, str) else p.content)
            if isinstance(c, str) and c.startswith(TURN_CONTEXT)
        )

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


HOME = 'https://acme.test/'
ABOUT = 'https://acme.test/about'
LOGO = 'https://acme.test/logo.png'
PAGE_HTML = (
    '<html lang="en"><body><header><a href="/"><img src="/logo.png" alt="Acme logo"></a>'
    '<nav><a href="/about">About us</a></nav></header><h1>Run slow</h1></body></html>'
)


def fake_learning_io(monkeypatch: pytest.MonkeyPatch) -> None:
    """Websites read as PAGE_HTML ("down" ones fail), documents as two pages ("bad" ones fail),
    images load unless "broken", crops work unless the selector is "#missing"."""

    async def read_website(url: str, http: object, **view: Any) -> WebsiteReading:
        if 'down' in url:
            raise ReadError('The website did not load within 30 s.')
        page = parse_page(PAGE_HTML, url)
        return WebsiteReading(
            url=url, page=page, styles=StyleHints(theme_color='#c8102e'), screenshot=b'png'
        )

    async def read_document(name: str, data: bytes) -> DocumentReading:
        if 'bad' in name:
            raise ReadError(f'Could not read "{name}"; the file may be damaged.')
        return DocumentReading(
            name=name,
            text='Logo\nRed #c8102e',
            screenshots=[b'p1', b'p2'],
            styles=StyleHints(colours=[('#c8102e', 3)]),
            page_texts=['Logo', 'Red #c8102e'],
        )

    async def loads(url: str, http: object) -> bool:
        return 'broken' not in url

    async def crop(url: str, selector: str) -> bytes:
        if selector == '#missing':
            raise ReadError(f'No visible element matches {selector!r} on {url}.')
        return b'crop-png'

    monkeypatch.setattr(learning_agent, 'read_website', read_website)
    monkeypatch.setattr(document, 'read_document', read_document)
    monkeypatch.setattr(learning_service, 'read_document', read_document)
    monkeypatch.setattr(learning_writes, 'loads_as_image', loads)
    monkeypatch.setattr(learning_writes, 'crop', crop)


class FakeMemory:
    """A Brand's Memory in memory, with the real edit rules."""

    def __init__(self, text: str = '', max_chars: int = 1500) -> None:
        self.text = text
        self.max_chars = max_chars

    def get(self) -> str:
        return self.text

    def edit(self, old: str, new: str) -> str:
        self.text = edited(self.text, old, new, self.max_chars)
        return self.text
