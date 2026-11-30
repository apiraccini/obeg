"""The Learning agent's tools, called directly on a Turn's state, with the browser, documents
and image checks replaced."""

from collections.abc import AsyncIterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import httpx
import pytest
from pydantic_ai import BinaryContent, ModelRetry, RunContext, ToolReturn

from app.config import Settings
from app.domain.design_system import SourceTag
from app.learning.agent import (
    LearnState,
    Source,
    read_document,
    reject_source,
    update_design_system,
    view_page,
)
from app.learning.changes import DesignSystemChanges
from app.learning.events import step_label
from app.storage.brand_files import BrandFiles
from app.storage.brands import JsonBrandRepository
from tests.helpers import ABOUT, HOME, LOGO, NOW, colour, fake_learning_io, new_brand, written

pytestmark = pytest.mark.anyio


@pytest.fixture
async def state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[LearnState]:
    fake_learning_io(monkeypatch)
    repo = JsonBrandRepository(tmp_path)
    repo.save(new_brand())
    sources = [
        Source(kind='website', ref=HOME, new=True),
        Source(kind='brand_guideline', ref='guide.pdf', new=True, data=b'%PDF', pages=2),
        Source(kind='document', ref='old.pdf', new=False, pages=1),
    ]
    async with httpx.AsyncClient() as http:
        yield LearnState(
            brand=new_brand(),
            sources=sources,
            message='Make it greener',
            files=BrandFiles(repo),
            http=http,
            now=NOW,
        )


def ctx(state: LearnState) -> RunContext[LearnState]:
    return cast(RunContext[LearnState], SimpleNamespace(deps=state))


async def update(state: LearnState, **changes: Any) -> str:
    return await update_design_system(ctx(state), DesignSystemChanges.model_validate(changes))


async def test_the_first_view_of_a_page_has_its_summary_and_screenshot(state: LearnState) -> None:
    result = await view_page(ctx(state), HOME)
    assert isinstance(result, ToolReturn)
    text = str(result.return_value)
    assert text.startswith(f'Cite ref "{HOME}"')
    for part in (
        'theme colour: #c8102e',
        f'- About us: {ABOUT}',
        f'[logo] ?px {LOGO}',
        '# Run slow',
    ):
        assert part in text
    assert result.content == [BinaryContent(b'png', media_type='image/png')]
    assert state.sources[0].read
    assert state.brand.details.website_url and str(state.brand.details.website_url.value) == HOME

    again = await view_page(ctx(state), HOME, selector='header')
    assert isinstance(again, ToolReturn)
    assert '# Run slow' not in str(again.return_value)


async def test_pages_beyond_the_homepage_are_budgeted(
    state: LearnState, monkeypatch: pytest.MonkeyPatch, settings: Settings
) -> None:
    monkeypatch.setattr(settings, 'learning_max_pages', 1)
    assert isinstance(await view_page(ctx(state), ABOUT), ToolReturn)
    assert isinstance(await view_page(ctx(state), ABOUT, scroll_to=900), ToolReturn)
    assert isinstance(await view_page(ctx(state), HOME), ToolReturn)
    assert 'budget' in str(await view_page(ctx(state), 'https://www.acme.test/shop'))


@pytest.mark.parametrize('url', ['https://other.test/', 'ftp://acme.test/'])
async def test_only_brand_websites_can_be_viewed(state: LearnState, url: str) -> None:
    with pytest.raises(ModelRetry):
        await view_page(ctx(state), url)


async def test_a_homepage_that_cannot_be_read_marks_its_source(state: LearnState) -> None:
    state.sources[0] = Source(kind='website', ref='https://down.test/', new=True)
    result = await view_page(ctx(state), 'https://down.test/')
    assert result == 'Could not read https://down.test/: The website did not load within 30 s.'
    assert state.sources[0].error == 'The website did not load within 30 s.'


async def test_a_later_successful_read_clears_the_source_error(state: LearnState) -> None:
    state.sources[0].error = 'The website did not load within 30 s.'
    await view_page(ctx(state), HOME)
    assert state.sources[0].error is None


async def test_removing_an_image_needs_a_chat_message(state: LearnState) -> None:
    await read_all(state)
    await update(state, images=[{'url': LOGO, 'label': 'logo', 'alt_text': 'Acme', 'ref': HOME}])
    [image] = state.brand.images
    state.message = ''
    with pytest.raises(ModelRetry, match='needs a message'):
        await update(state, remove_images=[image.id])


async def test_document_pages_come_with_their_refs_and_screenshots(state: LearnState) -> None:
    result = await read_document(ctx(state), 'guide.pdf', [2])
    assert isinstance(result, ToolReturn)
    assert 'most used colours (count): #c8102e (3)' in str(result.return_value)
    assert '## guide.pdf p.2 (cite ref "guide.pdf p.2")\nRed #c8102e' in str(result.return_value)
    assert result.content == [
        'Screenshot of guide.pdf p.2:',
        BinaryContent(b'p2', media_type='image/png'),
    ]
    assert set(state.read_refs) == {'guide.pdf p.2'}


@pytest.mark.parametrize(
    ('name', 'pages', 'retry'),
    [
        ('nope.pdf', [1], 'the documents are: "guide.pdf", "old.pdf"'),
        (HOME, [1], 'No document is named'),
        ('guide.pdf', [], 'Ask for 1 to 4 pages'),
        ('guide.pdf', [1, 2, 3, 4, 5], 'Ask for 1 to 4 pages'),
        ('guide.pdf', [3], 'has pages 1 to 2; [3]'),
    ],
)
async def test_bad_document_requests_are_sent_back(
    state: LearnState, name: str, pages: list[int], retry: str
) -> None:
    with pytest.raises(ModelRetry, match=retry.replace('[', r'\[').replace(']', r'\]')):
        await read_document(ctx(state), name, pages)


async def test_a_stored_document_that_is_gone_marks_its_source(state: LearnState) -> None:
    result = await read_document(ctx(state), 'old.pdf', [1])
    assert result == 'Could not read "old.pdf": The file is no longer stored; upload it again.'
    assert state.sources[2].error


async def read_all(state: LearnState) -> None:
    await view_page(ctx(state), HOME)
    await read_document(ctx(state), 'guide.pdf', [1, 2])


async def test_writes_take_their_source_from_the_ref(state: LearnState) -> None:
    await read_all(state)
    font = {'family': 'Lora', 'fallback': 'Georgia, serif'}
    result = await update(
        state,
        colours={'primary': colour('#c8102e') | {'ref': 'guide.pdf p.2'}},
        heading_font=font | {'ref': HOME},
        voice={'tone_words': {'value': ['green'], 'ref': 'you'}},
    )
    assert result == 'Saved: colours.primary, heading_font, voice.tone_words.'
    ds = state.brand.design_system
    assert (ds.colours['primary'].source, ds.colours['primary'].ref) == (
        'brand_guideline',
        'guide.pdf p.2',
    )
    assert ds.heading_font and (ds.heading_font.source, ds.heading_font.value.family) == (
        'website',
        'Lora',
    )
    assert ds.voice.tone_words and ds.voice.tone_words.source == 'correction'
    assert state.changed == [
        'details.website_url',
        'colours.primary',
        'heading_font',
        'voice.tone_words',
    ]


@pytest.mark.parametrize(
    ('held', 'changes', 'problem'),
    [
        ({}, {'theme': {'value': 'dark', 'ref': ABOUT}}, f'ref "{ABOUT}" was not read this Turn'),
        (
            {'theme': ('light', 'brand_guideline')},
            {'theme': {'value': 'dark', 'ref': HOME}},
            'theme is held by a brand_guideline (x); a website cannot overwrite it.',
        ),
        (
            {'theme': ('light', 'correction')},
            {'theme': {'value': 'dark', 'ref': 'guide.pdf p.1'}},
            'held by a correction',
        ),
        (
            {'colours.background': (colour('#ffffff'), 'website')},
            {'colours': {'text': colour('#eeeeee') | {'ref': HOME}}},
            'text #eeeeee on background #ffffff has contrast',
        ),
        (
            {},
            {
                'images': [
                    {'url': 'https://cdn.test/x.png', 'label': 'x', 'alt_text': '', 'ref': HOME}
                ]
            },
            'is not an image candidate',
        ),
        (
            {},
            {'images': [{'label': 'x', 'alt_text': '', 'ref': HOME}]},
            'give a candidate url or a selector',
        ),
        (
            {},
            {'images': [{'selector': 'svg', 'label': 'x', 'alt_text': '', 'ref': 'guide.pdf p.1'}]},
            'Crop',
        ),
        (
            {},
            {'images': [{'selector': '#missing', 'label': 'x', 'alt_text': '', 'ref': HOME}]},
            'No visible element',
        ),
        ({}, {'remove_images': ['img-00000000']}, 'There is no Brand image'),
    ],
    ids=[
        'unread ref',
        'lower rank',
        'correction kept',
        'contrast',
        'unseen image',
        'no image',
        'crop off-site',
        'crop fails',
        'unknown image',
    ],
)
async def test_checks_send_the_whole_update_back(
    state: LearnState, held: dict[str, tuple[Any, SourceTag]], changes: dict[str, Any], problem: str
) -> None:
    await read_all(state)
    for path, (value, source) in held.items():
        state.brand = written(state.brand, {path: value}, source, 'x')
    before = state.brand
    with pytest.raises(ModelRetry, match='Nothing was saved') as retry:
        await update(state, **changes)
    assert problem in str(retry.value)
    assert state.brand == before


async def test_you_is_only_for_a_chat_message(state: LearnState) -> None:
    state.message = ''
    with pytest.raises(ModelRetry, match='"you" is only for what the user said'):
        await update(state, theme={'value': 'dark', 'ref': 'you'})


async def test_images_from_candidates_and_crops_with_the_logo(state: LearnState) -> None:
    await read_all(state)
    await update(
        state,
        images=[
            {'url': LOGO, 'label': 'logo', 'alt_text': 'Acme', 'ref': HOME, 'is_logo': True},
            {'selector': 'header svg', 'label': 'wordmark', 'alt_text': 'Acme', 'ref': HOME},
        ],
    )
    [logo, wordmark] = state.brand.images
    assert (str(logo.url), logo.origin, logo.ref) == (LOGO, 'website', HOME)
    assert (wordmark.url, wordmark.origin) == (None, 'crop')
    assert state.files.image('acme', wordmark.id) == b'crop-png'
    assert state.brand.design_system.logo and state.brand.design_system.logo.value == logo.id

    with pytest.raises(ModelRetry, match='is the logo; set another logo'):
        await update(state, remove_images=[logo.id])
    await update(state, remove_images=[wordmark.id])
    assert [i.id for i in state.brand.images] == [logo.id]


@pytest.mark.parametrize(
    ('url', 'max_images', 'problem'),
    [
        ('https://acme.test/broken.png', 12, 'does not load as an image'),
        (LOGO, 0, 'Keep at most 0'),
    ],
)
async def test_images_that_fail_or_overflow_are_sent_back(
    state: LearnState,
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
    url: str,
    max_images: int,
    problem: str,
) -> None:
    await read_all(state)
    state.candidates[url] = state.candidates[LOGO]
    monkeypatch.setattr(settings, 'max_brand_images', max_images)
    with pytest.raises(ModelRetry, match=problem):
        await update(state, images=[{'url': url, 'label': 'x', 'alt_text': '', 'ref': HOME}])


async def test_a_logo_held_by_a_higher_rank_stays(state: LearnState) -> None:
    await read_all(state)
    state.brand = written(state.brand, {'logo': 'img-00000000'}, 'brand_guideline', 'guide.pdf p.1')
    with pytest.raises(ModelRetry, match='The logo is held by a brand_guideline'):
        await update(
            state,
            images=[{'url': LOGO, 'label': 'l', 'alt_text': '', 'ref': HOME, 'is_logo': True}],
        )


async def test_a_rejected_source_loses_its_entries_and_is_refused_after(state: LearnState) -> None:
    await read_all(state)
    await update(
        state,
        theme={'value': 'dark', 'ref': HOME},
        imagery_note={'value': 'Bold', 'ref': 'guide.pdf p.1'},
    )
    with pytest.raises(ModelRetry, match='is Acme'):
        reject_source(ctx(state), 'guide.pdf', 'ACME (test)')
    with pytest.raises(ModelRetry, match='No source is listed'):
        reject_source(ctx(state), 'nope.pdf', 'Other')

    assert (
        reject_source(ctx(state), 'guide.pdf', 'Other Co')
        == 'Rejected "guide.pdf"; its entries were dropped.'
    )
    assert state.sources[1].rejected and 'from "Other Co"' in (state.sources[1].error or '')
    assert state.changed == ['details.website_url', 'theme']
    assert state.brand.design_system.imagery_note is None
    with pytest.raises(ModelRetry, match='was rejected'):
        await update(state, imagery_note={'value': 'Bold', 'ref': 'guide.pdf p.1'})
    assert 'rejected' in str(await read_document(ctx(state), 'guide.pdf', [1]))


@pytest.mark.parametrize(
    ('tool', 'args', 'label'),
    [
        ('view_page', {'url': HOME}, f'Viewing {HOME}'),
        ('view_page', {'url': HOME, 'selector': 'header'}, f'Viewing {HOME} (header)'),
        ('view_page', {'url': HOME, 'scroll_to': 800}, f'Viewing {HOME} (scrolled)'),
        ('read_document', {'name': 'g.pdf', 'pages': [1, 2]}, 'Reading "g.pdf" p. 1, 2'),
        ('update_design_system', {}, 'Updating the Design system'),
        ('reject_source', {'ref': 'g.pdf', 'brand_shown': 'X'}, 'Rejecting g.pdf: it is from X'),
        ('other', {}, 'other'),
    ],
)
def test_step_labels(tool: str, args: dict[str, Any], label: str) -> None:
    assert step_label(tool, args) == label
