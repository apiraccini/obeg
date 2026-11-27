"""The extraction run with a scripted model: no paid calls."""

from typing import Any

import httpx
import pytest
from pydantic_ai import ModelMessage, ModelResponse, ToolCallPart, ToolReturnPart, UserPromptPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from app.domain.brand import Brand
from app.learning.extraction import Learned, extract, extraction_agent, image_id, is_same_brand
from app.learning.merge import merge
from app.readers.document import DocumentReading
from app.readers.page import ImageCandidate, Organization, ParsedPage
from app.readers.styles import StyleHints
from app.readers.website import WebsiteReading
from tests.helpers import NOW, colour, extraction, extraction_args, new_brand, website_args

pytestmark = pytest.mark.anyio

LOW_CONTRAST = {'text': colour('#aaaaaa'), 'background': colour('#ffffff')}
GOOD_CONTRAST = {'text': colour('#222222'), 'background': colour('#ffffff')}
LOW_CONTRAST_WARNING = 'text #aaaaaa on background #ffffff has contrast 2.3:1, below 4.5:1.'

PAGE = ParsedPage(
    title='Acme',
    description=None,
    language='en',
    site_name=None,
    organization=Organization(),
    social_links=['https://instagram.com/acme'],
    images=[
        ImageCandidate('https://acme.test/logo.png', '', 'logo'),
        ImageCandidate('https://acme.test/hero.jpg', 'Runner', 'body', 1200),
        ImageCandidate('https://acme.test/gone.jpg', '', 'body'),
    ],
    inline_css=[],
    stylesheet_urls=[],
    theme_color=None,
    text='# Run slow',
    footer_text='Acme Ltd, 1 Road',
)
WEBSITE = WebsiteReading(url='https://acme.test/', page=PAGE, styles=StyleHints(), screenshot=None)
DOCUMENT = DocumentReading(
    name='guide.pdf', text='Primary red', screenshots=[b'\x89PNG\r\n\x1a\n'], styles=StyleHints()
)
HERO = {'index': 1, 'label': 'hero', 'alt_text': 'A runner'}


def scripted(*answers: dict[str, Any]) -> tuple[FunctionModel, list[list[ModelMessage]]]:
    """A model that calls the output tool with each answer in turn; records what it saw."""
    seen: list[list[ModelMessage]] = []

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        seen.append(messages)
        tool = info.output_tools[0].name
        return ModelResponse(parts=[ToolCallPart(tool, answers[len(seen) - 1])])

    return FunctionModel(respond), seen


async def run(
    model: FunctionModel,
    reading: WebsiteReading | DocumentReading,
    *,
    broken: tuple[str, ...] = (),
    brand: Brand | None = None,
) -> Learned:
    """Image URLs whose path is in `broken` answer 404; the rest are PNGs."""

    def images(request: httpx.Request) -> httpx.Response:
        if request.url.path in broken:
            return httpx.Response(404)
        return httpx.Response(200, headers={'content-type': 'image/png'})

    source = 'website' if isinstance(reading, WebsiteReading) else 'brand_guideline'
    async with httpx.AsyncClient(transport=httpx.MockTransport(images)) as http:
        with extraction_agent.override(model=model):
            return await extract(reading, source, brand or new_brand(), NOW, http)


def retry_text(messages: list[ModelMessage]) -> str:
    """What the model was told when sent back to fix its answer."""
    part = messages[-1].parts[-1]
    assert isinstance(part, ToolReturnPart) and part.outcome == 'retried'
    return str(part.content)


def prompt_of(messages: list[ModelMessage]) -> tuple[str, list[Any]]:
    part = messages[0].parts[-1]
    assert isinstance(part, UserPromptPart) and not isinstance(part.content, str)
    text, *attachments = part.content
    return str(text), attachments


async def test_document_is_merged_with_its_source_tag() -> None:
    model, seen = scripted(extraction_args(colours=GOOD_CONTRAST, notes='Black on white.'))
    learned = await run(model, DOCUMENT)
    assert learned.brand.design_system.colours['text'].source == 'brand_guideline'
    assert (learned.notes, learned.warnings) == ('Black on white.', [])
    assert len(seen) == 1


async def test_low_contrast_gets_one_retry_then_is_fixed() -> None:
    model, seen = scripted(
        extraction_args(colours=LOW_CONTRAST), extraction_args(colours=GOOD_CONTRAST)
    )
    learned = await run(model, DOCUMENT)
    assert LOW_CONTRAST_WARNING.removesuffix(', below 4.5:1.') in retry_text(seen[1])
    assert learned.brand.design_system.colours['text'].value.hex == '#222222'
    assert learned.warnings == []


@pytest.mark.parametrize(
    'first_answer',
    [
        extraction_args(colours=LOW_CONTRAST),
        extraction_args(colours={'background': colour('#FFFFFFF')}),
    ],
    ids=['low contrast', 'bad hex'],
)
async def test_a_check_failing_after_the_one_retry_is_kept_with_a_warning(
    first_answer: dict[str, Any],
) -> None:
    model, seen = scripted(first_answer, extraction_args(colours=LOW_CONTRAST))
    learned = await run(model, DOCUMENT)
    assert len(seen) == 2
    assert learned.brand.design_system.colours['text'].value.hex == '#aaaaaa'
    assert learned.warnings == [LOW_CONTRAST_WARNING]


async def test_website_images_logo_and_details() -> None:
    images = [
        HERO,
        {'index': 2, 'label': 'product', 'alt_text': 'Shoe'},
        {'index': 99, 'label': 'made up', 'alt_text': ''},
    ]
    model, _ = scripted(website_args(images=images, logo_index=0, company_name='Acme Ltd'))
    learned = await run(model, WEBSITE, broken=('/gone.jpg',))
    brand = learned.brand
    assert [(str(i.url), i.label) for i in brand.images] == [
        ('https://acme.test/hero.jpg', 'hero'),
        ('https://acme.test/logo.png', 'logo'),
    ]
    assert brand.design_system.logo is not None
    assert brand.design_system.logo.value == image_id('https://acme.test/logo.png')
    assert learned.warnings == ['Left out 1 of the chosen images: they did not load.']
    details = brand.details
    assert details.company_name is not None and details.company_name.value == 'Acme Ltd'
    assert details.website_url is not None and str(details.website_url.value) == WEBSITE.url
    assert details.social_links is not None
    assert [str(u) for u in details.social_links.value] == ['https://instagram.com/acme']


@pytest.mark.parametrize(
    ('logo_index', 'broken', 'problem'),
    [
        (0, ('/logo.png',), 'The logo (candidate 0) does not load as an image.'),
        (7, (), 'logo_index 7 is not a candidate index.'),
    ],
)
async def test_a_bad_logo_is_retried_then_dropped(
    logo_index: int, broken: tuple[str, ...], problem: str
) -> None:
    answer = website_args(images=[HERO], logo_index=logo_index)
    model, seen = scripted(answer, answer)
    learned = await run(model, WEBSITE, broken=broken)
    assert problem in retry_text(seen[1])
    assert learned.brand.design_system.logo is None
    assert learned.warnings == [problem]


@pytest.mark.parametrize(
    ('images', 'broken'),
    [([], ()), ([HERO], ('/hero.jpg',))],
    ids=['none chosen', 'none loads'],
)
async def test_a_website_read_without_images_keeps_the_earlier_ones(
    images: list[dict[str, Any]], broken: tuple[str, ...]
) -> None:
    first, _ = scripted(website_args(images=[HERO]))
    earlier = (await run(first, WEBSITE)).brand
    again, _ = scripted(website_args(images=images))
    learned = await run(again, WEBSITE, broken=broken, brand=earlier)
    assert learned.brand.images == earlier.images
    assert learned.warnings == ['No image found or loaded; kept the Brand images learned before.']


async def test_website_prompt_lists_current_values_candidates_and_footer() -> None:
    brand = merge(new_brand(), extraction(colours={'primary': colour('#c8102e')}), 'website', NOW)
    model, seen = scripted(website_args())
    await run(model, WEBSITE, brand=brand)
    prompt, attachments = prompt_of(seen[0])
    assert "Source: https://acme.test/, the Brand's website" in prompt
    assert 'colours.primary [website]: {"hex": "#c8102e", "usage_note": ""}' in prompt
    assert '0. [logo] ?px https://acme.test/logo.png' in prompt
    assert '## Footer\nAcme Ltd, 1 Road' in prompt
    assert attachments == []


async def test_document_prompt_attaches_screenshots_and_says_the_design_system_is_empty() -> None:
    model, seen = scripted(extraction_args())
    await run(model, DOCUMENT)
    prompt, attachments = prompt_of(seen[0])
    assert 'Source: "guide.pdf", a Brand guideline' in prompt
    assert 'Empty: this is the first source.' in prompt
    assert '## Image candidates' not in prompt
    assert [a.media_type for a in attachments] == ['image/png']


@pytest.mark.parametrize(
    ('shown', 'same'),
    [
        ('ACME Running Co.', True),
        ('acme', True),
        ('Caffè Lento', False),
    ],
)
def test_a_source_is_about_the_brand_when_the_names_match(shown: str, same: bool) -> None:
    brand = new_brand().model_copy(update={'name': 'Acme (test brand)'})
    assert is_same_brand(shown, brand) is same
