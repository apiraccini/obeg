"""Agent events to preview updates: partial Sections rendered while their arguments stream
(ADR 0005, 0007), applied or removed Sections, and style changes."""

import logging
import time
from dataclasses import dataclass, field
from typing import Any

from pydantic_ai import (
    FunctionToolCallEvent,
    FunctionToolResultEvent,
    ModelMessage,
    PartDeltaEvent,
    PartStartEvent,
    TextPart,
    TextPartDelta,
    ToolCallPart,
    ToolCallPartDelta,
)
from pydantic_core import from_json

from app.config import get_settings
from app.domain.cost import Cost
from app.domain.email import FIELDS, section_id_for
from app.rendering.render import preview_section, render_email
from app.studio.agent import (
    EDIT_MEMORY,
    REMOVE_SECTION,
    SET_STYLE,
    VIEW_EMAIL,
    WRITE_SECTION,
    TurnState,
)
from app.studio.events import (
    Inspecting,
    MemoryUpdated,
    SectionApplied,
    SectionRemoved,
    SectionStreaming,
    StyleChanged,
    TextDelta,
    TurnEvent,
)

log = logging.getLogger('obeg.studio')


@dataclass
class Stream:
    """What the Turn has streamed so far."""

    started: float = field(default_factory=time.perf_counter)
    reply: str = ''
    first_section: float | None = None
    args: dict[int, str] = field(default_factory=dict)
    calls: dict[int, str] = field(default_factory=dict)
    rendered_at: dict[int, float] = field(default_factory=dict)
    call_args: dict[str, dict[str, Any]] = field(default_factory=dict)

    def seconds(self) -> float:
        return time.perf_counter() - self.started

    def cost(self, messages: list[ModelMessage]) -> Cost:
        cost = Cost.of(messages, self.seconds())
        if self.first_section is not None:
            cost.seconds_to_first_section = round(self.first_section, 1)
        return cost


def preview_updates(event: Any, stream: Stream, state: TurnState) -> list[TurnEvent]:
    """Turns one agent event into the preview and chat updates it causes. Best effort: an
    update that cannot be built is skipped, never failing the Turn; the tools decide the Email."""
    try:
        return updates(event, stream, state)
    except Exception:
        log.exception('preview update skipped')
        return []


def updates(event: Any, stream: Stream, state: TurnState) -> list[TurnEvent]:
    match event:
        case PartStartEvent(part=TextPart(content=text)):
            text = f'\n\n{text}' if stream.reply else text
            stream.reply += text
            return [TextDelta(text=text)] if text else []
        case PartDeltaEvent(delta=TextPartDelta(content_delta=text)) if text:
            stream.reply += text
            return [TextDelta(text=text)]
        case PartStartEvent(index=index, part=ToolCallPart(tool_name=name, args=args)):
            stream.calls[index] = name
            stream.args[index] = args if isinstance(args, str) else ''
            return []
        case PartDeltaEvent(index=index, delta=ToolCallPartDelta(args_delta=str(chunk))):
            if stream.calls.get(index) != WRITE_SECTION:
                return []
            stream.args[index] = stream.args.get(index, '') + chunk
            return streaming_section(index, stream, state)
        case FunctionToolCallEvent(part=part) if part.tool_name == VIEW_EMAIL:
            return [Inspecting()]
        case FunctionToolCallEvent(part=part):
            try:
                stream.call_args[part.tool_call_id] = part.args_as_dict()
            except ValueError:
                stream.call_args[part.tool_call_id] = {}
            return []
        case FunctionToolResultEvent(part=result):
            args = stream.call_args.get(result.tool_call_id, {})
            if result.tool_name == VIEW_EMAIL:
                return []
            if result.tool_name == EDIT_MEMORY:
                if result.outcome == 'retried' or not state.memory_edits:
                    return []
                return [MemoryUpdated(edit=state.memory_edits[-1], memory=state.memory_text)]
            return applied(result.tool_name, args, result.outcome == 'retried', state)
    return []


def streaming_section(index: int, stream: Stream, state: TurnState) -> list[TurnEvent]:
    now = time.perf_counter()
    interval = get_settings().preview_render_interval_seconds
    if now - stream.rendered_at.get(index, 0.0) < interval:
        return []
    try:
        complete = from_json(stream.args[index], allow_partial=True)
        partial = from_json(stream.args[index], allow_partial='trailing-strings')
    except ValueError:
        return []
    kind, section_id = complete.get('kind'), complete.get('section_id')
    fields = partial.get('fields')
    known_kind = isinstance(kind, str) and kind in FIELDS
    if not known_kind or not isinstance(section_id, str) or not isinstance(fields, dict):
        return []
    stream.rendered_at[index] = now
    if stream.first_section is None:
        stream.first_section = stream.seconds()
    section_id = section_id_for(kind, section_id)
    position = complete.get('position')
    return [
        SectionStreaming(
            section_id=section_id,
            kind=kind,
            position=position if isinstance(position, int) else None,
            rationale=str(partial.get('rationale') or ''),
            fields=fields,
            html=preview_section(state.brand, state.email, section_id, kind, fields),
        )
    ]


def applied(tool: str, args: dict[str, Any], retried: bool, state: TurnState) -> list[TurnEvent]:
    """The preview after a tool ran; a refused `write_section` restores what was there."""
    email = state.email
    order = [s.id for s in email.body]
    if tool == SET_STYLE and not retried:
        html = render_email(email, state.brand, preview=True)
        return [StyleChanged(rationale=email.style_rationale or '', html=html)]
    if tool not in (WRITE_SECTION, REMOVE_SECTION):
        return []
    section_id = section_id_for(str(args.get('kind')), str(args.get('section_id', '')))
    section = email.section_by_id(section_id)
    if section is None:
        return [SectionRemoved(section_id=section_id, order=order)]
    return [
        SectionApplied(
            section_id=section.id,
            kind=section.kind,
            rationale=section.rationale,
            fields=section.fields,
            html=preview_section(state.brand, email, section.id, section.kind, section.fields),
            order=order,
        )
    ]
