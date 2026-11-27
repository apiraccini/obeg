"""Partial tool arguments to preview updates: bad input skips an update, never the Turn."""

from typing import Any

import pytest
from pydantic_ai import PartDeltaEvent, PartStartEvent, ToolCallPart, ToolCallPartDelta

from app.config import Settings
from app.domain.email import Email
from app.studio import preview
from app.studio.agent import WRITE_SECTION, TurnState
from app.studio.preview import Stream, preview_updates
from tests.helpers import FakeMemory, learned_brand


def stream_args(args: str) -> list[Any]:
    state, stream = TurnState(brand=learned_brand(), email=Email(), memory=FakeMemory()), Stream()
    preview_updates(PartStartEvent(index=0, part=ToolCallPart(WRITE_SECTION, '')), stream, state)
    return preview_updates(
        PartDeltaEvent(index=0, delta=ToolCallPartDelta(args_delta=args)), stream, state
    )


@pytest.fixture(autouse=True)
def every_delta_renders(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, 'preview_render_interval_seconds', 0)


def test_a_partial_section_renders() -> None:
    [update] = stream_args('{"kind": "text", "section_id": "intro", "fields": {"body": "Hel')
    assert update.type == 'section_streaming' and 'Hel' in update.html


@pytest.mark.parametrize(
    'args',
    [
        '{"kind": ["hero"], "section_id": "hero", "fields": {}}',
        '{"kind": "poster", "section_id": "p", "fields": {}}',
        '[1, 2',
    ],
)
def test_odd_arguments_render_nothing(args: str) -> None:
    assert stream_args(args) == []


def test_a_renderer_error_skips_the_update(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*args: Any) -> str:
        raise TypeError('bad field')

    monkeypatch.setattr(preview, 'preview_section', broken)
    assert stream_args('{"kind": "text", "section_id": "intro", "fields": {"body": "Hi"}}') == []
