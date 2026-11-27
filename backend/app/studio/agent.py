"""The Studio agent: edits the Email through Section tools (ADR 0005), sees the chat with past
Turns compacted (ADR 0008) and the current Email in its instructions."""

import json
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field, replace
from typing import Any, get_args

import httpx
from pydantic import BaseModel, ValidationError
from pydantic_ai import (
    Agent,
    AgentRunEvents,
    BinaryContent,
    CancellationToken,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    ModelRetry,
    RunContext,
    ThinkingPart,
    ToolCallPart,
    ToolReturn,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.capabilities import Caching
from pydantic_ai.tools import ToolDefinition
from pydantic_ai.usage import UsageLimits

from app.config import get_settings
from app.domain.brand import Brand
from app.domain.colour import HEX
from app.domain.design_system import ColourRole, sourced_values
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
from app.rendering.render import render_email
from app.rendering.screenshot import screenshot

WRITE_SECTION = 'write_section'
REMOVE_SECTION = 'remove_section'
SET_STYLE = 'set_style'
VIEW_EMAIL = 'view_email'
EDIT_MEMORY = 'edit_memory'

INSTRUCTIONS = """\
You write on-brand marketing emails for an e-commerce Brand, in a chat with a marketer.
The Email is a list of Sections that our code renders with the Brand's colours, fonts and
logo; you never write HTML. A header (logo) and footer (Brand details, unsubscribe link) are
added by code: never write them as Sections. Everything else about the look is yours to change
when the user asks: Section colours through their fields, and theme, fonts, button style, logo
and footer wording through set_style. Only the unsubscribe link always stays.

How to work:
- Say one short line about what you are going to do, then call the tools (several
  write_section calls in one response are fine, in reading order), then end with a short
  wrap-up (two or three sentences).
- Chat replies are plain text: no Markdown, no lists of every Section.
- A new Email: write a subject, a preheader, then body Sections in reading order, usually a
  hero, one or two text Sections, an offer if there is one, and a button.
- A follow-up: change only the Sections the request is about, by their ids; keep the rest.
- Every Section gets a Rationale: one or two plain sentences for the marketer on why it looks
  and reads this way now, tied to the Design system (voice, colours, imagery). Describe the
  Section as it is, never the edit ("bold black panel so the 30% stands out", not "changed
  the discount to 30%"); the chat reply is where you say what changed.
- Write in the Design system's voice and language unless the user asks otherwise.
- Use only the Brand images listed below, by id. Colours: use Colour roles and the Design
  system's extra colours by name; a hex code only when the user asked for a colour outside
  the Design system.
- Missing facts (dates, discount codes, prices, links): write a placeholder in capitals in
  square brackets, like [END DATE] or [CODE], list the placeholders in your wrap-up and ask
  for the values. Ask a question instead of building only when you cannot build anything
  useful without the answer.
- If the user or the Memory asks for something off-brand (a colour outside the Design
  system, a tone the Brand avoids), do it in this Email, say gently in your reply why it
  departs from the Brand, and flag it in that Section's Rationale (or the style Rationale).
- Light or dark Email on request: call set_style with the theme; the colours adapt by
  themselves.
- An Email in another language than the Brand's: call set_style once to write the footer note
  and unsubscribe label in the Email's language.
- Keep subject lines under 60 characters and preheaders under 100.
- Precedence: this Turn's request, then the Memory, then the Design system.

Memory (the Brand's lasting email preferences, shared by every marketer on this Brand):
- Save with edit_memory, then say in your reply what you saved: explicit "remember..."
  requests, and lasting taste you can infer from the user's edits, such as "no emojis",
  "shorter subject lines" or "always mention free shipping". Ask yourself whether it would
  hold for the next Email.
- Never save one-off content: this Email's discount, dates, products or codes.
- Write each rule as a short line about the Brand's emails, not about a person; push back
  gently on a personal taste that goes against the Brand.
- Colours, fonts and other look facts are not Memory: suggest a Correction in Setup instead.
  You never change the Design system.
- Keep it short: merge or replace rules rather than piling them up.
- After building a new Email, call view_email once to see it as sent, and fix anything that
  looks wrong (unreadable text, clashing colours, a broken image) before your wrap-up.
"""


@dataclass
class TurnState:
    """The Email as this Turn's tools change it; the Revision is saved from it at the end."""

    brand: Brand
    email: Email
    memory: MemoryStore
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
    instructions=INSTRUCTIONS,
    capabilities=[Caching()],
)


@studio_agent.instructions
def brand_context(ctx: RunContext[TurnState]) -> str:
    state = ctx.deps
    parts = [
        f'Brand: {json.dumps(state.brand.name, ensure_ascii=False)}',
        f'Design system:\n{describe(state.brand.design_system, "Nothing learned yet.")}',
        f'Brand details (the footer shows them):\n{describe(state.brand.details, "None.")}',
        f'Brand images:\n{describe_images(state.brand)}',
        f'Memory when this Turn started (edit_memory results show it as it changes):\n'
        f'{state.memory_at_start or "Empty."}',
        f'The Email when this Turn started (tool results show it as it changes):\n'
        f'{listing(state.started_with)}',
    ]
    if state.design_system_note:
        parts.append(state.design_system_note)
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
    messages, compacted here."""
    settings = get_settings()
    return studio_agent.run_stream_events(
        prompt,
        message_history=compact(history),
        deps=state,
        model=settings.studio_model,
        usage_limits=UsageLimits(
            request_limit=settings.turn_request_limit,
            output_tokens_limit=settings.turn_output_tokens_limit,
        ),
        retries={'tools': settings.turn_tool_retries, 'output': settings.turn_tool_retries},
        cancellation_token=cancellation_token,
    )


async def offer_view(ctx: RunContext[TurnState], tool: ToolDefinition) -> ToolDefinition | None:
    state = ctx.deps
    return tool if state.new_email and state.changed and not state.viewed else None


@studio_agent.tool(prepare=offer_view, sequential=True)
async def view_email(ctx: RunContext[TurnState]) -> ToolReturn | str:
    """See a screenshot of the Email as it will be sent. Call it once, after building a new
    Email, then fix anything that looks wrong."""
    state = ctx.deps
    state.viewed = True
    try:
        png = await screenshot(render_email(state.email, state.brand, preview=False))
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
    names |= set(get_args(ColourRole.__value__))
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


def map_parts(messages: list[ModelMessage], change: Callable[[Any], Any]) -> list[ModelMessage]:
    """`change` returns the new part, or None to drop it."""
    return [
        replace(m, parts=[q for p in m.parts if (q := change(p)) is not None])
        if isinstance(m, ModelRequest | ModelResponse)
        else m
        for m in messages
    ]


def drop_screenshot(part: Any) -> Any:
    if isinstance(part, UserPromptPart) and not isinstance(part.content, str):
        return replace(
            part, content=[c if isinstance(c, str) else '[screenshot]' for c in part.content]
        )
    return part


def without_screenshots(messages: list[ModelMessage]) -> list[ModelMessage]:
    """The messages with each screenshot replaced by a short note, for storage."""
    return map_parts(messages, drop_screenshot)


def compact(messages: list[ModelMessage]) -> list[ModelMessage]:
    """Past Turns as the model sees them (ADR 0008): `write_section` calls keep kind, id,
    position and Rationale but not their fields; tool results shrink to "ok"; screenshots and
    thinking go."""

    def part(p: Any) -> Any:
        if isinstance(p, ThinkingPart):
            return None
        if isinstance(p, ToolCallPart) and p.tool_name == WRITE_SECTION:
            args = {k: v for k, v in p.args_as_dict().items() if k != 'fields'}
            return replace(p, args=args)
        if isinstance(p, ToolReturnPart):
            return replace(p, content='ok')
        return drop_screenshot(p)

    return map_parts(messages, part)
