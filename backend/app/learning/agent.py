"""The Learning agent (ADR 0009): one run per Setup Turn over the Brand's sources and its
Design system, with four broad tools; checks run inside the writer as `ModelRetry`."""

import asyncio
import hashlib
import json
import re
from collections.abc import Awaitable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import httpx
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

from app.browser import crop
from app.config import get_settings
from app.domain.brand import Brand
from app.domain.design_system import Font, SourceKind, SourceTag, sourced_values
from app.learning.changes import (
    DesignSystemChanges,
    ImageEntry,
    Write,
    apply_writes,
    current,
    entries,
    outranks,
)
from app.learning.checks import contrast_problems, loads_as_image
from app.readers import document as documents
from app.readers.base import ReadError
from app.readers.document import DocumentReading, image_media_type
from app.readers.fetch import normalise_url
from app.readers.fonts import with_web_font
from app.readers.page import ImageCandidate, site_host
from app.readers.styles import StyleHints
from app.readers.website import WebsiteReading, read_website
from app.storage.brand_files import BrandFiles

VIEW_PAGE = 'view_page'
READ_DOCUMENT = 'read_document'
UPDATE_DESIGN_SYSTEM = 'update_design_system'
REJECT_SOURCE = 'reject_source'
YOU = 'you'

KIND_LABELS: dict[SourceKind, str] = {
    'website': 'website',
    'brand_guideline': "Brand guideline (the Brand's own rules)",
    'document': 'document (one example of the look and voice, not rules)',
}

INSTRUCTIONS = """\
You learn how an e-commerce Brand looks and sounds, so that marketing emails can be written in
its style, and keep its Design system: theme, colours by role, fonts, button style, imagery,
voice, Brand details for the footer, and Brand images with the logo.

How to work:
- Explore only what adds information, and stop early. Start with what is new this Turn: view
  each new website's homepage, and read the pages of new documents that show colours, fonts,
  voice or the logo (the list below previews each document).
- View another page of the site only when the homepage leaves something out (an about page for
  voice and address, a product page for imagery). Scroll or view one element to look closer.
- Save what you learn with update_design_system as you go, in a few calls; the user watches the
  Design system fill in. Every entry cites its ref: a page URL you viewed, "<document> p.<n>"
  you read this Turn, or "you" for what the user said in this chat.
- Report only what a source shows; never guess. Prefer exact hex codes printed in a source or
  listed in the style hints over colours estimated from screenshots.
- When sources disagree: the user ("you") wins over a Brand guideline, which wins over the
  website, which wins over other documents such as a past email. Code refuses a lower-ranked
  overwrite of a field; the Design system below shows each field's source and ref.
- Colours: text on background, and button text on button background, must stay readable.
- Fonts: the family name plus an email-safe fallback stack.
- Voice matters most: describe how the Brand writes; copy example phrases and button labels
  verbatim.
- Theme "dark" only when most backgrounds are dark; a black-and-red palette on white pages is
  "light".
- Ignore cookie banners, country pickers, pop-ups, menus, payment logos and legal text.
- Images: up to 12 worth showing in an Email (lifestyle and product photos), picked by URL
  from the candidates of pages you viewed. Always set the logo (is_logo): the Brand's logo or
  wordmark as an image file; crop its element by selector only when there is no image file,
  such as an inline SVG or CSS logo.
- Brand details: company name, postal address, social links; when the Brand does not write in
  English, the footer line and "Unsubscribe" translated into its language.
- Brand guard: if a source is from another brand, call reject_source and learn nothing from it.
- A user's message in this chat is a Correction: apply it with ref "you". You may re-open a
  source to check it, and say so if the source disagrees; the user still wins. Answer questions
  about the Design system from what it holds.
- Finish with a short reply, two or three plain sentences without Markdown: what you learned or
  changed, and anything you could not read.
"""


@dataclass
class Source:
    """A Brand source this Turn can read."""

    kind: SourceKind
    ref: str
    """The website URL, or the file name."""
    new: bool
    data: bytes | None = None
    """A new upload; stored ones are read from the Brand folder."""
    pages: int | None = None
    preview: str = ''
    read: bool = False
    error: str | None = None
    rejected: bool = False

    @property
    def is_website(self) -> bool:
        return self.kind == 'website'


@dataclass
class LearnState:
    brand: Brand
    """The Brand as this Turn's writes leave it; saved only when the Turn completes."""
    sources: list[Source]
    message: str
    files: BrandFiles
    http: httpx.AsyncClient
    now: datetime
    before: Brand = field(init=False)
    writes: list[Write] = field(default_factory=list)
    read_refs: dict[str, Source] = field(default_factory=dict)
    viewed: set[str] = field(default_factory=set)
    """Pages viewed beyond the homepages."""
    candidates: dict[str, tuple[str, ImageCandidate]] = field(default_factory=dict)
    """Image candidates by URL, with the page they were seen on."""
    documents: dict[str, DocumentReading] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.before = self.brand

    @property
    def changed(self) -> list[str]:
        return list(dict.fromkeys(w.path for w in self.writes))

    def source_of(self, ref: str) -> Source | None:
        return next((s for s in self.sources if s.ref == ref), None)


learning_agent = Agent(
    name='learning_agent',
    deps_type=LearnState,
    instructions=INSTRUCTIONS,
    capabilities=[Caching()],
)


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


def describe_sources(state: LearnState) -> str:
    settings = get_settings()
    lines = []
    for s in state.sources:
        status = 'new' if s.new else 'learned before'
        if s.error:
            status = f'could not be read: {s.error}'
        if s.is_website:
            lines.append(f'- Website {s.ref} ({status})')
        else:
            pages = f'{s.pages} page{"s" * (s.pages != 1)}' if s.pages else 'unread'
            preview = f' Starts: {json.dumps(s.preview, ensure_ascii=False)}' if s.preview else ''
            lines.append(f'- "{s.ref}": {KIND_LABELS[s.kind]}, {pages} ({status}).{preview}')
    budget = settings.learning_max_pages
    lines.append(
        f'Budget this Turn: {budget} pages beyond each homepage, '
        f'{settings.learning_document_pages_per_call} document pages per read_document call.'
    )
    return '\n'.join(lines)


def describe_brand(brand: Brand) -> str:
    rows = sourced_values(brand.design_system) | sourced_values(brand.details, 'details')
    lines = [
        f'{path} [{n["source"]}, {n.get("ref") or "?"}]: '
        + json.dumps(n['value'], ensure_ascii=False)
        for path, n in rows.items()
    ]
    logo = brand.design_system.logo.value if brand.design_system.logo else None
    for image in brand.images:
        role = 'logo' if image.id == logo else image.origin
        lines.append(f'image {image.id} ({role}): {json.dumps(image.label, ensure_ascii=False)}')
    return '\n'.join(lines) or 'Empty: nothing learned yet.'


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


def page_summary(reading: WebsiteReading, text_chars: int) -> str:
    page = reading.page
    org = page.organization
    meta = {
        'title': page.title,
        'description': page.description,
        'language': page.language,
        'site name': page.site_name,
        'organization': org.name,
        'address': org.address,
        'social links': ', '.join(page.social_links),
    }
    sections = ['## Page\n' + '\n'.join(f'{k}: {v}' for k, v in meta.items() if v)]
    if hints := style_hints(reading.styles):
        sections.append(f'## Style hints (exact values from the code)\n{hints}')
    if page.links:
        sections.append('## Links\n' + '\n'.join(f'- {t}: {u}' for t, u in page.links))
    if page.images:
        lines = [f'- [{c.hint}] {c.width or "?"}px {c.url} alt="{c.alt}"' for c in page.images]
        sections.append('## Image candidates\n' + '\n'.join(lines))
    sections.append(f'## Text\n{page.text[:text_chars] or "(no text: read the screenshot)"}')
    if page.footer_text:
        sections.append(f'## Footer\n{page.footer_text}')
    return '\n\n'.join(sections)


def style_hints(styles: StyleHints) -> str:
    rows = {
        'theme colour': styles.theme_color,
        'colour variables': ', '.join(f'{n} {v}' for n, v in styles.colour_variables),
        'font variables': ', '.join(f'{n} {v}' for n, v in styles.font_variables),
        'most used colours (count)': ', '.join(f'{c} ({n})' for c, n in styles.colours),
        'most used fonts (count)': ', '.join(f'{f} ({n})' for f, n in styles.fonts),
        'fonts loaded': ', '.join(styles.font_faces),
    }
    return '\n'.join(f'{key}: {value}' for key, value in rows.items() if value)


@learning_agent.tool(sequential=True)
async def read_document(
    ctx: RunContext[LearnState], name: str, pages: list[int]
) -> ToolReturn | str:
    """Read pages of an uploaded document: their text and screenshots. An image is a document
    of one page.

    Args:
        name: The document's name, as listed in the sources.
        pages: Page numbers, from 1; at most 4 per call.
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
    writes = await with_web_fonts(writes, state.http)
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


def ref_source(state: LearnState, ref: str, path: str, problems: list[str]) -> SourceTag | None:
    if ref == YOU:
        if state.message.strip():
            return 'correction'
        problems.append(f'{path}: "you" is only for what the user said in this chat.')
        return None
    source = state.read_refs.get(ref)
    if source is None:
        problems.append(
            f'{path}: ref "{ref}" was not read this Turn; cite a page URL you viewed, '
            f'"<document> p.<n>" you read, or "you".'
        )
        return None
    if source.rejected:
        problems.append(f'{path}: "{source.ref}" was rejected; learn nothing from it.')
        return None
    return source.kind


async def image_writes(
    state: LearnState, changes: DesignSystemChanges, problems: list[str]
) -> list[Write]:
    """Removals, then new images: candidates must load, crops are shot and stored."""
    ids = {image.id for image in state.brand.images}
    logo = state.brand.design_system.logo
    writes: list[Write] = []
    for image_id in changes.remove_images:
        if image_id not in ids:
            problems.append(f'There is no Brand image "{image_id}".')
        elif logo and logo.value == image_id:
            problems.append(f'"{image_id}" is the logo; set another logo before removing it.')
        elif not state.message.strip():
            problems.append('Removing an image needs a message from the user.')
        else:
            writes.append(Write(f'images.{image_id}', None, 'correction', YOU))
            ids.discard(image_id)

    pending: list[tuple[ImageEntry, SourceTag, dict[str, Any], Awaitable[bool | str]]] = []
    for entry in changes.images:
        source = ref_source(state, entry.ref, 'images', problems)
        if source is None:
            continue
        if entry.url:
            if entry.url not in state.candidates:
                problems.append(f'{entry.url} is not an image candidate of a page you viewed.')
                continue
            image = {'id': new_image_id(entry.url), 'url': entry.url, 'origin': 'website'}
            pending.append((entry, source, image, loads_as_image(entry.url, state.http)))
        elif entry.selector:
            page = state.read_refs.get(entry.ref)
            if page is None or not page.is_website:
                problems.append(f'Crop {entry.selector!r} from a page URL you viewed.')
                continue
            image = {'id': new_image_id(f'{entry.ref}#{entry.selector}'), 'origin': 'crop'}
            pending.append((entry, source, image, save_crop(state, entry, image['id'])))
        else:
            problems.append(f'Image "{entry.label}": give a candidate url or a selector to crop.')

    outcomes = await asyncio.gather(*(check for *_, check in pending))
    for (entry, source, image, _), outcome in zip(pending, outcomes, strict=True):
        if outcome is not True:
            problems.append(outcome or f'{entry.url} does not load as an image.')
            continue
        value = image | {'label': entry.label, 'alt_text': entry.alt_text, 'ref': entry.ref}
        writes.append(Write(f'images.{image["id"]}', value, source, entry.ref))
        ids.add(image['id'])
        if entry.is_logo:
            held = current(state.brand, 'logo')
            if held and not outranks(source, held['source']):
                problems.append(
                    f'The logo is held by a {held["source"]}; a {source} cannot change it.'
                )
            else:
                writes.append(Write('logo', image['id'], source, entry.ref))
    if len(ids) > (limit := get_settings().max_brand_images):
        problems.append(f'Keep at most {limit} Brand images; remove some first.')
    return writes


def new_image_id(key: str) -> str:
    """Stable across re-learns, so the logo reference survives."""
    return 'img-' + hashlib.sha1(key.encode()).hexdigest()[:8]


async def save_crop(state: LearnState, entry: ImageEntry, image_id: str) -> bool | str:
    try:
        png = await crop(entry.ref, entry.selector or '')
    except ReadError as e:
        return str(e)
    state.files.save_image(state.brand.id, image_id, png)
    return True


async def with_web_fonts(writes: list[Write], http: httpx.AsyncClient) -> list[Write]:
    resolved = []
    for write in writes:
        if write.path in ('heading_font', 'body_font'):
            font = await with_web_font(Font.model_validate(write.value), http)
            write = Write(
                write.path, font.model_dump(mode='json') if font else None, write.source, write.ref
            )
        resolved.append(write)
    return resolved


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


def step_label(tool: str, args: dict[str, Any]) -> str:
    """One line for the step list."""
    match tool:
        case 'view_page':
            detail = ''
            if args.get('selector'):
                detail = f' ({args["selector"]})'
            elif args.get('scroll_to'):
                detail = ' (scrolled)'
            return f'Viewing {args.get("url", "a page")}{detail}'
        case 'read_document':
            pages = ', '.join(str(p) for p in args.get('pages') or [])
            return f'Reading "{args.get("name", "a document")}" p. {pages}'.strip()
        case 'update_design_system':
            return 'Updating the Design system'
        case 'reject_source':
            brand = args.get('brand_shown', 'another brand')
            return f'Rejecting {args.get("ref", "a source")}: it is from {brand}'
    return tool
