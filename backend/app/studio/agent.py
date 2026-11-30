"""The Studio agent: edits the Email through Section tools (ADR 0005), sees the chat with past
Turns compacted and the current Email after the user's message (ADR 0008)."""

import json
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from typing import Any

import httpx
from pydantic import BaseModel, ValidationError
from pydantic_ai import (
    Agent,
    AgentRunEvents,
    BinaryContent,
    CancellationToken,
    ModelMessage,
    ModelRetry,
    RunContext,
    ToolReturn,
)
from pydantic_ai.capabilities import Caching
from pydantic_ai.usage import UsageLimits

from app.config import get_settings
from app.domain.brand import Brand
from app.domain.colour import HEX
from app.domain.design_system import COLOUR_ROLES, sourced_values
from app.domain.email import (
    FIELDS,
    SINGLE_KINDS,
    ButtonFields,
    Email,
    EmailStyle,
    HeroFields,
    ImageFields,
    LineFields,
    OfferFields,
    Section,
    SectionKind,
    TextFields,
    section_id_for,
)
from app.domain.memory import MemoryEdit, MemoryEditError, MemoryStore
from app.readers.base import ReadError
from app.readers.fonts import with_web_font
from app.rendering.look import CropLoader
from app.rendering.render import render_email
from app.rendering.screenshot import screenshot
from app.runs.messages import TURN_CONTEXT, compact
from app.runs.prompts import PROMPTS

WRITE_SECTION = 'write_section'
REMOVE_SECTION = 'remove_section'
SET_STYLE = 'set_style'
VIEW_EMAIL = 'view_email'
EDIT_MEMORY = 'edit_memory'


@dataclass
class TurnState:
    """The Email as this Turn's tools change it; the Revision is saved from it at the end."""

    brand: Brand
    email: Email
    memory: MemoryStore
    crops: CropLoader | None = None
    """Stored crops, so the screenshot shows the Email as sent."""
    changed: bool = False
    design_system_note: str | None = None
    new_email: bool = False
    viewed: bool = False
    memory_edits: list[MemoryEdit] = field(default_factory=list)
    memory_text: str = ''
    started_with: Email = field(init=False)
    memory_at_start: str = field(init=False)
    """The Email at the start of the Turn, for instructions that stay the same all Turn long."""

    def __post_init__(self) -> None:
        self.started_with = self.email
        self.memory_at_start = self.memory.get()


studio_agent = Agent(
    name='studio_agent',
    deps_type=TurnState,
    instructions=PROMPTS.studio_instructions,
    capabilities=[Caching()],
)


@studio_agent.instructions
def brand_context(ctx: RunContext[TurnState]) -> str:
    """What changes with the Brand, not with the Turn; the Turn's own state follows the message."""
    state = ctx.deps
    return '\n\n'.join(
        [
            f'Brand: {json.dumps(state.brand.name, ensure_ascii=False)}',
            f'Design system:\n{describe(state.brand.design_system, "Nothing learned yet.")}',
            f'Brand details (the footer shows them):\n{describe(state.brand.details, "None.")}',
            f'Brand images:\n{describe_images(state.brand)}',
            f'Memory when this Turn started (edit_memory results show it as it changes):\n'
            f'{state.memory_at_start or "Empty."}',
        ]
    )


def turn_context(state: TurnState) -> str:
    """The last part of the user prompt: what is variable, after everything the cache can hold."""
    parts = [TURN_CONTEXT]
    if state.design_system_note:
        parts.append(state.design_system_note)
    parts.append(
        f'The Email when this Turn started (tool results show it as it changes):\n'
        f'{listing(state.started_with)}'
    )
    return '\n\n'.join(parts)


@studio_agent.tool(sequential=True)
def write_section(
    ctx: RunContext[TurnState],
    kind: SectionKind,
    rationale: str,
    section_id: str,
    position: int | None,
    fields: LineFields | HeroFields | TextFields | ButtonFields | OfferFields | ImageFields,
) -> str:
    """Add a Section, or replace the one with this id. Write the rationale before the fields.

    Args:
        kind: The Section kind; subject and preheader exist once each.
        rationale: One or two sentences for the marketer on why this Section looks and reads
            this way, as it is now; not what changed.
        section_id: Short id, e.g. "hero" or "intro". An existing id replaces that Section.
        position: Zero-based place among the body Sections (not subject or preheader); null
            keeps a replaced Section where it is, or adds a new one at the end.
        fields: The Section's content, matching its kind.
    """
    state = ctx.deps
    if kind not in SINGLE_KINDS and section_id in SINGLE_KINDS:
        raise ModelRetry(f'"{section_id}" is reserved; give this {kind} another id.')
    if not isinstance(fields, FIELDS[kind]):
        raise ModelRetry(f'These fields are not {kind} fields; give {FIELDS[kind].__name__}.')
    problems = [
        *unknown_colours(fields, state.brand),
        *unknown_images(fields, state.brand),
    ]
    if problems:
        raise ModelRetry(' '.join(problems))
    section_id = section_id_for(kind, section_id)
    existing = state.email.section_by_id(section_id)
    if existing is not None and existing.kind != kind:
        raise ModelRetry(
            f'Section "{section_id}" is a {existing.kind}; use a new id, or remove it first.'
        )
    try:
        section = Section(id=section_id, kind=kind, rationale=rationale, fields=fields.model_dump())
    except ValidationError as e:
        raise ModelRetry(str(e)) from e
    state.email = placed(state.email, section, position)
    state.changed = True
    return listing(state.email)


@studio_agent.tool(sequential=True)
def remove_section(ctx: RunContext[TurnState], section_id: str) -> str:
    """Remove the Section with this id."""
    state = ctx.deps
    if state.email.section_by_id(section_id) is None:
        raise ModelRetry(f'There is no Section "{section_id}".')
    sections = [s for s in state.email.sections if s.id != section_id]
    state.email = state.email.model_copy(update={'sections': sections})
    state.changed = True
    return listing(state.email)


@studio_agent.tool(sequential=True)
async def set_style(ctx: RunContext[TurnState], style: EmailStyle, rationale: str) -> str:
    """Set how this whole Email departs from the Design system: theme, fonts, button style,
    logo and footer wording. It replaces the current style, so copy that from the Email listing
    and change only what was asked; null follows the Design system.

    Args:
        style: The Email style.
        rationale: One or two sentences for the marketer on why the Email looks this way now.
    """
    state = ctx.deps
    async with httpx.AsyncClient() as http:
        fonts = {
            name: await with_web_font(getattr(style, name), http)
            for name in ('heading_font', 'body_font')
        }
    style = style.model_copy(update=fonts)
    state.email = state.email.model_copy(update={'style': style, 'style_rationale': rationale})
    state.changed = True
    return listing(state.email)


@studio_agent.tool(sequential=True)
def edit_memory(ctx: RunContext[TurnState], old: str, new: str) -> str:
    """Edit the Brand's Memory: replace `old` (quoted exactly, occurring once) with `new`.
    Empty `old` adds `new` as a new line; empty `new` deletes `old`."""
    try:
        text = ctx.deps.memory.edit(old, new)
    except MemoryEditError as e:
        raise ModelRetry(str(e)) from None
    ctx.deps.memory_edits.append(MemoryEdit(old=old.strip(), new=new.strip()))
    ctx.deps.memory_text = text
    return f'Saved. The Memory is now:\n{text}'


def run_turn(
    state: TurnState,
    prompt: str,
    history: list[ModelMessage],
    cancellation_token: CancellationToken | None = None,
) -> AbstractAsyncContextManager[AgentRunEvents[Any]]:
    """The Turn's event stream, an async context manager; `history` is every earlier Turn's
    messages, compacted here (ADR 0008): `write_section` calls keep kind, id, position and
    Rationale but not their fields."""
    settings = get_settings()
    return studio_agent.run_stream_events(
        [prompt, turn_context(state)],
        message_history=compact(history, {WRITE_SECTION: 'fields'}),
        deps=state,
        model=settings.studio_model,
        usage_limits=UsageLimits(
            request_limit=settings.turn_request_limit,
            output_tokens_limit=settings.turn_output_tokens_limit,
        ),
        retries={'tools': settings.turn_tool_retries, 'output': settings.turn_tool_retries},
        cancellation_token=cancellation_token,
    )


@studio_agent.tool(sequential=True)
async def view_email(ctx: RunContext[TurnState]) -> ToolReturn | str:
    """See a screenshot of the Email as it will be sent. Call it once, after building a new
    Email, then fix anything that looks wrong."""
    state = ctx.deps
    if state.viewed or not (state.new_email and state.changed):
        return 'Nothing to check now; finish.'
    state.viewed = True
    try:
        png = await screenshot(
            render_email(state.email, state.brand, preview=False, crops=state.crops)
        )
    except ReadError:
        return 'The screenshot could not be taken; finish without it.'
    return ToolReturn(
        return_value='Here is the Email as sent. Fix what looks wrong, or finish.',
        content=[BinaryContent(data=png, media_type='image/png')],
    )


def placed(email: Email, section: Section, position: int | None) -> Email:
    """The Email with `section` written: replaced in place, or moved or added at `position`
    among the body Sections; subject and preheader stay first."""
    singles = [s for s in email.sections if s.kind in SINGLE_KINDS and s.id != section.id]
    old_body = [s.id for s in email.body]
    body = [s for s in email.body if s.id != section.id]
    if section.kind in SINGLE_KINDS:
        singles = sorted([*singles, section], key=lambda s: s.kind != 'subject')
    else:
        if position is None:
            position = old_body.index(section.id) if section.id in old_body else len(body)
        body.insert(max(0, min(position, len(body))), section)
    return email.model_copy(update={'sections': [*singles, *body]})


def unknown_colours(fields: Any, brand: Brand) -> list[str]:
    names = {name.lower() for name in brand.design_system.extra_colours}
    names |= set(COLOUR_ROLES)
    refs = [getattr(fields, name, None) for name in ('background', 'colour')]
    return [
        f'"{ref}" is not a Colour role, an extra colour name or a #rrggbb hex code.'
        for ref in refs
        if isinstance(ref, str) and ref.strip().lower() not in names and not HEX.fullmatch(ref)
    ]


def unknown_images(fields: Any, brand: Brand) -> list[str]:
    ids = {image.id for image in brand.images}
    image_id = getattr(fields, 'image_id', None)
    if image_id and image_id not in ids:
        return [f'"{image_id}" is not a Brand image id; use one from the list or null.']
    return []


def listing(email: Email) -> str:
    """The compact Email listing that tools return and the instructions show."""
    lines = [f'Style: {email.style.model_dump_json()}']
    for section in email.sections:
        content = json.dumps(section.fields, ensure_ascii=False)
        lines.append(f'- {section.kind} (id "{section.id}"): {content}')
    if not email.sections:
        lines.append('No Sections yet.')
    return '\n'.join(lines)


def describe(model: BaseModel, empty: str) -> str:
    rows = sourced_values(model)
    lines = [f'{path}: {json.dumps(n["value"], ensure_ascii=False)}' for path, n in rows.items()]
    return '\n'.join(lines) or empty


def describe_images(brand: Brand) -> str:
    lines = [
        f'- {image.id}: '
        + json.dumps({'label': image.label, 'alt': image.alt_text}, ensure_ascii=False)
        for image in brand.images
    ]
    return '\n'.join(lines) or 'None: write Sections without images.'
