"""The Learning agent (ADR 0009): one run per Setup Turn over the Brand's sources and its
Design system, with four broad tools; checks run inside the writer as `ModelRetry`."""

import json
import re
from contextlib import AbstractAsyncContextManager
from typing import Any

from pydantic import ValidationError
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
from app.learning.changes import (
    DesignSystemChanges,
    Write,
    apply_writes,
    current,
    entries,
    outranks,
)
from app.learning.checks import contrast_problems
from app.learning.context import describe_brand, describe_sources, page_summary, style_hints
from app.learning.state import LearnState, Source
from app.learning.writes import image_writes, ref_source, resolve_font_writes
from app.readers import document as documents
from app.readers.base import ReadError
from app.readers.document import DocumentReading, image_media_type
from app.readers.fetch import normalise_url
from app.readers.page import site_host
from app.readers.website import read_website
from app.runs.prompts import PROMPTS

UPDATE_DESIGN_SYSTEM = 'update_design_system'
REJECT_SOURCE = 'reject_source'


learning_agent = Agent(
    name='learning_agent',
    deps_type=LearnState,
    capabilities=[Caching()],
)


@learning_agent.instructions
def guide(ctx: RunContext[LearnState]) -> str:
    return PROMPTS.learning_instructions.format(max_brand_images=get_settings().max_brand_images)


@learning_agent.instructions
def brand_context(ctx: RunContext[LearnState]) -> str:
    state = ctx.deps
    return '\n\n'.join(
        [
            f'Brand: {json.dumps(state.brand.name, ensure_ascii=False)}',
            f'## Brand sources\n{describe_sources(state)}',
            f'## Design system when this Turn started (path [source, ref]: value)\n'
            f'{describe_brand(state.before)}',
        ]
    )


@learning_agent.tool(sequential=True)
async def view_page(
    ctx: RunContext[LearnState],
    url: str,
    scroll_to: int | None = None,
    selector: str | None = None,
) -> ToolReturn | str:
    """Open a page of the Brand's website, with pop-ups dismissed. The first view of a page
    returns its text, links, style hints and image candidates; every view returns a
    screenshot: of the top, scrolled down by `scroll_to` pixels, or of the element matching the
    CSS `selector` (with its box).

    Args:
        url: A page of a Brand website listed in the sources.
        scroll_to: Pixels to scroll down before the screenshot.
        selector: A CSS selector, to see one element up close.
    """
    state = ctx.deps
    settings = get_settings()
    try:
        url = normalise_url(url).split('#')[0]
    except ReadError as e:
        raise ModelRetry(str(e)) from e
    websites = [s for s in state.sources if s.is_website]
    source = next((s for s in websites if site_host(s.ref) == site_host(url)), None)
    if source is None:
        listed = ', '.join(s.ref for s in websites) or 'none'
        raise ModelRetry(f'Only pages of the Brand websites can be viewed: {listed}.')
    if source.rejected:
        return f'{source.ref} was rejected this Turn; do not use it.'
    is_home = same_page(url, source.ref)
    if not is_home and url not in state.viewed and len(state.viewed) >= settings.learning_max_pages:
        return 'The page budget for this Turn is used; work with what you have viewed.'
    first_view = url not in state.read_refs
    try:
        reading = await read_website(url, state.http, scroll_to=scroll_to, selector=selector)
    except ReadError as e:
        if is_home and not source.read:
            source.error = str(e)
        return f'Could not read {url}: {e}'
    if not is_home:
        state.viewed.add(url)
    source.read = True
    source.error = None
    for ref in (url, reading.url):
        state.read_refs[ref] = source
    for candidate in reading.page.images:
        state.candidates.setdefault(candidate.url, (url, candidate))
    if is_home and source.new:
        await record_website_url(state, source)

    lines = [f'Cite ref "{reading.url}" for what this page shows.', *reading.warnings]
    if reading.box:
        box = reading.box
        lines.append(f'Element box: x {box.x}, y {box.y}, {box.width} by {box.height} px.')
    if first_view:
        lines.append(page_summary(reading, settings.learning_page_text_chars))
    text = '\n\n'.join(lines)
    if not reading.screenshot:
        return text
    return ToolReturn(
        return_value=text, content=[BinaryContent(reading.screenshot, media_type='image/png')]
    )


def same_page(a: str, b: str) -> bool:
    return a.rstrip('/') == normalise_url(b).split('#')[0].rstrip('/')


async def record_website_url(state: LearnState, source: Source) -> None:
    """The homepage is the footer's website link, as any other value: by rank."""
    held = current(state.brand, 'details.website_url')
    if held is None or outranks('website', held['source']):
        write = Write('details.website_url', source.ref, 'website', source.ref)
        state.writes.append(write)
        state.brand = apply_writes(state.brand, [write], state.now)


@learning_agent.tool(sequential=True)
async def read_document(
    ctx: RunContext[LearnState], name: str, pages: list[int]
) -> ToolReturn | str:
    """Read pages of an uploaded document: their text and screenshots. An image is a document
    of one page.

    Args:
        name: The document's name, as listed in the sources.
        pages: Page numbers, from 1; the sources list gives the most per call.
    """
    state = ctx.deps
    limit = get_settings().learning_document_pages_per_call
    source = state.source_of(name)
    if source is None or source.is_website:
        names = ', '.join(f'"{s.ref}"' for s in state.sources if not s.is_website) or 'none'
        raise ModelRetry(f'No document is named "{name}"; the documents are: {names}.')
    if source.rejected:
        return f'"{name}" was rejected this Turn; do not use it.'
    if not pages or len(pages) > limit:
        raise ModelRetry(f'Ask for 1 to {limit} pages per call.')
    first_read = source.ref not in state.documents
    try:
        reading = await document_reading(state, source)
    except ReadError as e:
        source.error = str(e)
        return f'Could not read "{name}": {e}'
    count = reading.page_count
    if bad := [p for p in pages if not 1 <= p <= count]:
        raise ModelRetry(f'"{name}" has pages 1 to {count}; {bad} are not among them.')
    source.read = True
    source.error = None
    sections = [*reading.warnings]
    if first_read:
        if hints := style_hints(reading.styles):
            sections.append(f'## Style hints (exact values from the file)\n{hints}')
        if reading.page and reading.page.social_links:
            sections.append('Social links: ' + ', '.join(reading.page.social_links))
    content: list[Any] = []
    for number in sorted(set(pages)):
        ref = f'{name} p.{number}'
        state.read_refs[ref] = source
        text = reading.page_texts[number - 1] if number <= len(reading.page_texts) else ''
        sections.append(f'## {ref} (cite ref "{ref}")\n{text or "(no text: read the screenshot)"}')
        if number <= len(reading.screenshots):
            shot = reading.screenshots[number - 1]
            content.append(f'Screenshot of {ref}:')
            content.append(BinaryContent(shot, media_type=image_media_type(shot) or 'image/png'))
    text = '\n\n'.join(sections)
    return ToolReturn(return_value=text, content=content) if content else text


async def document_reading(state: LearnState, source: Source) -> DocumentReading:
    if (cached := state.documents.get(source.ref)) is not None:
        return cached
    data = source.data or state.files.source(state.brand.id, source.ref)
    if data is None:
        raise ReadError('The file is no longer stored; upload it again.')
    reading = await documents.read_document(source.ref, data)
    state.documents[source.ref] = reading
    return reading


@learning_agent.tool(sequential=True)
async def update_design_system(ctx: RunContext[LearnState], changes: DesignSystemChanges) -> str:
    """Save what you learned or what the user asked: only the fields that change. Every entry
    cites its ref. Nothing is saved if a check fails; fix what it says and call again."""
    state = ctx.deps
    problems: list[str] = []
    writes: list[Write] = []
    for entry in entries(changes):
        source = ref_source(state, entry.ref, entry.path, problems)
        if source is None:
            continue
        held = current(state.brand, entry.path)
        if held and not outranks(source, held['source']):
            problems.append(
                f'{entry.path} is held by a {held["source"]} ({held.get("ref") or "earlier"}); '
                f'a {source} cannot overwrite it.'
            )
            continue
        writes.append(Write(entry.path, entry.value, source, entry.ref))

    writes += await image_writes(state, changes, problems)
    if problems:
        raise ModelRetry('Nothing was saved. Fix these and call again:\n' + bullets(problems))
    writes = await resolve_font_writes(writes, state.http)
    try:
        brand = apply_writes(state.brand, writes, state.now)
    except ValidationError as e:
        raise ModelRetry(f'Nothing was saved: {e}') from e
    if contrast_issues := contrast_problems(state.brand.design_system, brand.design_system):
        raise ModelRetry(
            'Nothing was saved. Fix these and call again:\n' + bullets(contrast_issues)
        )
    state.brand = brand
    state.writes += writes
    saved = ', '.join(dict.fromkeys(w.path for w in writes)) or 'nothing'
    return f'Saved: {saved}.'


def bullets(lines: list[str]) -> str:
    return '\n'.join(f'- {line}' for line in lines)


@learning_agent.tool(sequential=True)
def reject_source(ctx: RunContext[LearnState], ref: str, brand_shown: str) -> str:
    """Refuse a source that is from another brand: it is marked failed and everything learned
    from it this Turn is dropped.

    Args:
        ref: The source as listed: the website URL or the document's name.
        brand_shown: The brand the source is from, as it names itself.
    """
    state = ctx.deps
    source = state.source_of(ref)
    if source is None:
        raise ModelRetry(f'No source is listed as "{ref}".')
    if is_same_brand(brand_shown, state.brand):
        raise ModelRetry(f'"{brand_shown}" is {state.brand.name}; do not reject this source.')
    source.rejected = True
    source.error = (
        f'This source is from "{brand_shown}", not {state.brand.name}; nothing was learned from it.'
    )
    kept = [w for w in state.writes if state.read_refs.get(w.ref) is not source]
    state.writes = kept
    state.brand = apply_writes(state.before, kept, state.now)
    return f'Rejected "{ref}"; its entries were dropped.'


def is_same_brand(shown: str, brand: Brand) -> bool:
    """Names match when one holds the other, ignoring case, punctuation and notes in brackets,
    so "Liquid Death Mountain Water" is Liquid Death and "Oatly" is "Oatly (test)"."""

    def key(name: str) -> str:
        return re.sub(r'\W+', '', re.sub(r'\(.*?\)', '', name).casefold())

    company = brand.details.company_name
    names = [key(n) for n in (brand.name, company.value if company else '') if key(n)]
    return any(key(shown) in name or name in key(shown) for name in names)


def run_learning(
    state: LearnState,
    prompt: str,
    history: list[ModelMessage],
    cancellation_token: CancellationToken | None = None,
) -> AbstractAsyncContextManager[AgentRunEvents[Any]]:
    settings = get_settings()
    return learning_agent.run_stream_events(
        prompt,
        message_history=history,
        deps=state,
        model=settings.learning_model,
        usage_limits=UsageLimits(
            request_limit=settings.learning_request_limit,
            output_tokens_limit=settings.learning_output_tokens_limit,
        ),
        retries={'tools': settings.learning_tool_retries},
        cancellation_token=cancellation_token,
    )
