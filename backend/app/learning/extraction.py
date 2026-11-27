"""One vision-model call per Brand source; checks on the merged result send the model back once."""

import asyncio
import hashlib
import json
import re
from dataclasses import dataclass, field, replace
from datetime import datetime

import httpx
from pydantic_ai import Agent, BinaryContent, ModelRetry, RunContext, ToolOutput, UserContent
from pydantic_ai.capabilities import Caching
from pydantic_ai.usage import UsageLimits

from app.config import get_settings
from app.domain.brand import Brand, BrandImage
from app.domain.design_system import SourceKind, sourced_values
from app.learning.checks import contrast_problems, loads_as_image
from app.learning.merge import merge
from app.learning.schema import Extraction, WebsiteExtraction
from app.readers.document import DocumentReading, image_media_type
from app.readers.fonts import with_web_fonts
from app.readers.page import ImageCandidate, ParsedPage
from app.readers.styles import StyleHints
from app.readers.website import WebsiteReading

REPORT_TOOL = 'report_brand'
REPORT_DESCRIPTION = 'Report how the Brand looks and sounds in this source.'

SOURCE_LABELS: dict[SourceKind, str] = {
    'website': "the Brand's website (its homepage)",
    'brand_guideline': "a Brand guideline: the Brand's own written rules",
    'document': 'a document from the Brand, such as a past email: one example of its look and '
    'voice, not its rules',
}

INSTRUCTIONS = """\
You read one source about an e-commerce Brand and describe how the Brand looks and sounds,
so that marketing emails can be written in its style.

Rules:
- Report only what this source shows. Use null (or an empty list) for anything it does not
  show; never guess. The current Design system is there so you keep names and colour roles
  consistent; it is not evidence. Code decides which source wins when sources disagree.
- Colours are 6-digit hex codes. Prefer exact codes printed in the source or listed in the
  style hints over colours estimated from screenshots. Pick text and background, and button
  text and button background, so they are readable together.
- Fonts: the Brand font's family name, plus an email-safe CSS fallback stack. If the source
  names fallbacks for email, use them.
- Voice matters most: describe how the Brand writes, and copy example phrases and button
  labels verbatim from the source.
- Ignore cookie banners, country or language pickers, pop-ups, navigation menus, payment
  logos and legal boilerplate.
- Theme: "dark" only when most backgrounds are dark; a black-and-red palette on white pages
  is "light".
- Colours set by this source must stay readable against the current Design system colours
  they will be paired with (text on background, button text on button background).
- Website images: keep the ones worth showing in an email, by index. The logo should be the
  Brand's logo or wordmark as an image file; use null if there is none.
- Footer wording is the one thing you write rather than report: when the source is not in
  English, translate the footer line and "Unsubscribe" into its language.
- In notes, tell the user in one or two plain sentences what this source showed and any
  conflict you resolved (e.g. a printed hex that differs from the colour on the page).
"""


class OtherBrandError(Exception):
    """The source is about another brand; the message is shown to the user."""


@dataclass(frozen=True)
class ExtractionDeps:
    brand: Brand
    source: SourceKind
    now: datetime
    http: httpx.AsyncClient
    website_url: str | None = None
    social_links: list[str] = field(default_factory=list)
    candidates: list[ImageCandidate] = field(default_factory=list)


@dataclass(frozen=True)
class Learned:
    brand: Brand
    notes: str
    warnings: list[str] = field(default_factory=list)


extraction_agent = Agent(
    name='extraction_agent',
    deps_type=ExtractionDeps,
    instructions=INSTRUCTIONS,
    capabilities=[Caching()],
)


async def extract(
    reading: WebsiteReading | DocumentReading,
    source: SourceKind,
    brand: Brand,
    now: datetime,
    http: httpx.AsyncClient,
) -> Learned:
    output: ToolOutput[Learned]
    if isinstance(reading, WebsiteReading):
        deps = ExtractionDeps(
            brand,
            source,
            now,
            http,
            website_url=reading.url,
            social_links=reading.page.social_links,
            candidates=reading.page.images,
        )
        output = ToolOutput(apply_website, name=REPORT_TOOL, description=REPORT_DESCRIPTION)
    else:
        social_links = reading.page.social_links if reading.page else []
        deps = ExtractionDeps(brand, source, now, http, social_links=social_links)
        output = ToolOutput(apply_document, name=REPORT_TOOL, description=REPORT_DESCRIPTION)
    settings = get_settings()
    result = await extraction_agent.run(
        source_prompt(reading, source, brand),
        model=settings.learning_model,
        retries={'output': settings.learning_output_retries},
        deps=deps,
        output_type=output,
        usage_limits=UsageLimits(
            request_limit=settings.learning_request_limit,
            output_tokens_limit=settings.learning_output_tokens_limit,
        ),
    )
    learned = result.output
    design_system = await with_web_fonts(learned.brand.design_system, http)
    return replace(learned, brand=learned.brand.model_copy(update={'design_system': design_system}))


async def apply_document(ctx: RunContext[ExtractionDeps], extraction: Extraction) -> Learned:
    return apply(ctx, extraction)


async def apply_website(ctx: RunContext[ExtractionDeps], extraction: WebsiteExtraction) -> Learned:
    deps = ctx.deps
    chosen, logo_index, problems = chosen_images(extraction, deps.candidates, deps.brand.name)
    loads = await asyncio.gather(*(loads_as_image(str(i.url), deps.http) for i in chosen.values()))
    working = {index: image for (index, image), ok in zip(chosen.items(), loads, strict=True) if ok}
    if logo_index is not None and logo_index not in working:
        problems.append(f'The logo (candidate {logo_index}) does not load as an image.')
        logo_index = None
    if not working and deps.brand.images:
        warning = 'No image found or loaded; kept the Brand images learned before.'
        return apply(ctx, extraction, problems=problems, warnings=[warning])

    dropped = sum(1 for i in chosen if i not in working and i != extraction.logo_index)
    warnings = [f'Left out {dropped} of the chosen images: they did not load.'] if dropped else []
    return apply(
        ctx,
        extraction,
        images=list(working.values()),
        logo_id=working[logo_index].id if logo_index is not None else None,
        problems=problems,
        warnings=warnings,
    )


def chosen_images(
    extraction: WebsiteExtraction, candidates: list[ImageCandidate], brand_name: str
) -> tuple[dict[int, BrandImage], int | None, list[str]]:
    """The chosen candidates by index, the logo's index, and problems to send back."""

    def image(index: int, label: str, alt_text: str) -> BrandImage:
        url = candidates[index].url
        return BrandImage(id=image_id(url), url=url, label=label, alt_text=alt_text)

    chosen = {
        choice.index: image(choice.index, choice.label, choice.alt_text)
        for choice in extraction.images[: get_settings().max_brand_images]
        if 0 <= choice.index < len(candidates)
    }
    logo_index, problems = extraction.logo_index, []
    if logo_index is not None and not 0 <= logo_index < len(candidates):
        problems.append(f'logo_index {logo_index} is not a candidate index.')
        logo_index = None
    if logo_index is not None and logo_index not in chosen:
        chosen[logo_index] = image(logo_index, 'logo', brand_name)
    return chosen, logo_index, problems


def apply(
    ctx: RunContext[ExtractionDeps],
    extraction: Extraction,
    *,
    images: list[BrandImage] | None = None,
    logo_id: str | None = None,
    problems: list[str] | None = None,
    warnings: list[str] | None = None,
) -> Learned:
    deps = ctx.deps
    shown = extraction.brand_shown
    if shown and not is_same_brand(shown, deps.brand):
        raise OtherBrandError(
            f'This source is from "{shown}", not {deps.brand.name}; nothing was learned from it.'
        )
    brand = merge(
        deps.brand,
        extraction,
        deps.source,
        deps.now,
        website_url=deps.website_url,
        social_links=deps.social_links or None,
        images=images,
        logo_id=logo_id,
    )
    problems = (problems or []) + contrast_problems(deps.brand.design_system, brand.design_system)
    if problems and ctx.retry < ctx.max_retries:
        raise ModelRetry(
            'Fix these and answer again; use null where the source has nothing better:\n'
            + '\n'.join(f'- {p}' for p in problems)
        )
    return Learned(brand=brand, notes=extraction.notes, warnings=[*(warnings or []), *problems])


def is_same_brand(shown: str, brand: Brand) -> bool:
    """Names match when one holds the other, ignoring case, punctuation and notes in brackets,
    so "Liquid Death Mountain Water" is Liquid Death and "Oatly" is "Oatly (test)"."""

    def key(name: str) -> str:
        return re.sub(r'\W+', '', re.sub(r'\(.*?\)', '', name).casefold())

    company = brand.details.company_name
    names = [key(n) for n in (brand.name, company.value if company else '') if key(n)]
    return any(key(shown) in name or name in key(shown) for name in names)


def image_id(url: str) -> str:
    """Stable across re-learns, so the logo reference survives."""
    return 'img-' + hashlib.sha1(url.encode()).hexdigest()[:8]


def source_prompt(
    reading: WebsiteReading | DocumentReading, source: SourceKind, brand: Brand
) -> list[UserContent]:
    name = reading.url if isinstance(reading, WebsiteReading) else f'"{reading.name}"'
    sections = [
        f'Brand: {brand.name}\nSource: {name}, {SOURCE_LABELS[source]}.',
        f'## Current Design system\n{describe_design_system(brand)}',
    ]
    if reading.page:
        sections.append(f'## Page metadata\n{page_metadata(reading.page)}')
    if hints := style_hints(reading.styles):
        sections.append(f'## Style hints (exact values from the code or file)\n{hints}')
    if isinstance(reading, WebsiteReading) and reading.page.images:
        lines = [
            f'{i}. [{c.hint}] {c.width or "?"}px {c.url} alt="{c.alt}"'
            for i, c in enumerate(reading.page.images)
        ]
        sections.append('## Image candidates\n' + '\n'.join(lines))
    sections.append(f'## Text\n{reading.text or "(no text: read the screenshots)"}')
    if isinstance(reading, WebsiteReading) and reading.page.footer_text:
        sections.append(f'## Footer\n{reading.page.footer_text}')
    sections.append(f'## Screenshots\n{len(reading.screenshots)} attached, in order.')
    return [
        '\n\n'.join(sections),
        *(
            BinaryContent(shot, media_type=image_media_type(shot) or 'image/png')
            for shot in reading.screenshots
        ),
    ]


def describe_design_system(brand: Brand) -> str:
    lines = [
        f'{path} [{node["source"]}]: {json.dumps(node["value"], ensure_ascii=False)}'
        for path, node in sourced_values(brand.design_system).items()
    ]
    return '\n'.join(lines) or 'Empty: this is the first source.'


def page_metadata(page: ParsedPage) -> str:
    org = page.organization
    rows = {
        'title': page.title,
        'description': page.description,
        'language': page.language,
        'site name': page.site_name,
        'organization': org.name,
        'address': org.address,
        'social links': ', '.join(page.social_links),
    }
    return '\n'.join(f'{key}: {value}' for key, value in rows.items() if value)


def style_hints(styles: StyleHints) -> str:
    rows = {
        'theme colour': styles.theme_color,
        'colour variables': ', '.join(f'{n} {v}' for n, v in styles.colour_variables),
        'font variables': ', '.join(f'{n} {v}' for n, v in styles.font_variables),
        'most used colours (count)': ', '.join(f'{c} ({n})' for c, n in styles.colours),
        'most used fonts (count)': ', '.join(f'{f} ({n})' for f, n in styles.fonts),
        'fonts the page loads': ', '.join(styles.font_faces),
    }
    return '\n'.join(f'{key}: {value}' for key, value in rows.items() if value)
