"""The Studio agent with a scripted model: no network, no paid calls."""

from typing import Any

import pytest
from pydantic_ai import (
    AgentRunResultEvent,
    BinaryContent,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    ThinkingPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.exceptions import UnexpectedModelBehavior, UsageLimitExceeded

from app.config import Settings
from app.domain.brand import Brand, BrandImage
from app.domain.design_system import DesignSystem
from app.domain.email import Email, Section
from app.readers.base import ReadError
from app.studio import agent
from app.studio.agent import (
    TurnState,
    compact,
    placed,
    run_turn,
    studio_agent,
    without_screenshots,
)
from tests.helpers import NOW, FakeMemory, Script, colour, section, style, write

pytestmark = pytest.mark.anyio

DARK = style(theme='dark')
IMAGE = BrandImage(id='img-1', url='https://acme.test/a.jpg', label='hero', alt_text='Runner')


def brand() -> Brand:
    sourced = {'source': 'website', 'updated_at': NOW}
    return Brand(
        id='acme',
        name='Acme',
        created_at=NOW,
        images=[IMAGE],
        design_system=DesignSystem.model_validate(
            {
                'colours': {'primary': {'value': colour('#c8102e'), **sourced}},
                'extra_colours': {'sale yellow': {'value': colour('#f8c51b'), **sourced}},
            }
        ),
    )


async def run(script: Script, state: TurnState, history: list[ModelMessage] | None = None) -> Any:
    with studio_agent.override(model=script.model()):
        async with run_turn(state, 'A spring sale email', history or []) as events:
            [result] = [e.result async for e in events if isinstance(e, AgentRunResultEvent)]
            return result


async def test_a_first_email_is_built_section_by_section() -> None:
    script = Script(
        [TextPart('Building your spring email.'), write('subject', 'whatever')],
        [write('hero', 'hero', image_id='img-1', background='Sale Yellow')],
        [write('text', 'intro', position=0)],
        [write('preheader', 'p')],
        [TextPart('Done. Fill in [CODE].')],
    )
    state = TurnState(brand=brand(), memory=FakeMemory(), email=Email())
    result = await run(script, state)
    assert [(s.kind, s.id) for s in state.email.sections] == [
        ('subject', 'subject'),
        ('preheader', 'preheader'),
        ('text', 'intro'),
        ('hero', 'hero'),
    ]
    assert state.changed
    assert result.output == 'Done. Fill in [CODE].'
    last_tool_result = script.requests[-1][-1].parts[0]
    assert isinstance(last_tool_result, ToolReturnPart)
    assert '- preheader (id "preheader")' in str(last_tool_result.content)


@pytest.mark.parametrize(
    ('bad_call', 'complaint'),
    [
        (write('hero', 'hero', button_url='javascript:x'), 'Links must start with'),
        (
            ToolCallPart('write_section', {**write('hero', 'h').args_as_dict(), 'kind': 'offer'}),
            'not offer fields',
        ),
        (write('hero', 'hero', background='banana'), '"banana" is not a Colour role'),
        (write('hero', 'hero', background='#ff0000\n'), 'is not a Colour role'),
        (write('image', 'pic', image_id='img-404'), '"img-404" is not a Brand image id'),
        (write('text', 'subject'), '"subject" is reserved'),
        (ToolCallPart('remove_section', {'section_id': 'nope'}), 'There is no Section "nope"'),
        (write('text', 'existing-hero'), 'Section "existing-hero" is a hero'),
    ],
)
async def test_invalid_calls_are_sent_back_to_the_model(
    bad_call: ToolCallPart, complaint: str
) -> None:
    script = Script([bad_call], [write('hero', 'hero')], [TextPart('Fixed.')])
    state = TurnState(
        brand=brand(), memory=FakeMemory(), email=Email(sections=[section('hero', 'existing-hero')])
    )
    await run(script, state)
    retry = script.requests[1][-1].parts[0]
    assert isinstance(retry, ToolReturnPart) and retry.outcome == 'retried'
    assert complaint in str(retry.content)
    assert [s.id for s in state.email.sections] == ['existing-hero', 'hero']


async def test_three_invalid_calls_in_a_row_end_the_turn() -> None:
    bad = write('hero', 'hero', background='banana')
    state = TurnState(brand=brand(), memory=FakeMemory(), email=Email())
    with pytest.raises(UnexpectedModelBehavior):
        await run(Script([bad], [bad], [bad], [bad]), state)
    assert not state.changed


async def test_the_request_cap_comes_from_settings(
    monkeypatch: pytest.MonkeyPatch, settings: Settings
) -> None:
    monkeypatch.setattr(settings, 'turn_request_limit', 1)
    script = Script([write('hero', 'hero')], [TextPart('Done.')])
    with pytest.raises(UsageLimitExceeded):
        await run(script, TurnState(brand=brand(), memory=FakeMemory(), email=Email()))


async def test_remove_and_theme_change_the_email_and_instructions_show_the_brand() -> None:
    email = Email(sections=[section('hero', 'hero'), section('text', 'intro')])
    script = Script(
        [ToolCallPart('remove_section', {'section_id': 'intro'})],
        [ToolCallPart('set_style', {'style': DARK.model_dump(), 'rationale': 'Asked for dark.'})],
        [TextPart('Darker now.')],
    )
    state = TurnState(
        brand=brand(),
        memory=FakeMemory('No emojis.'),
        email=email,
        design_system_note='The Design system changed.',
    )
    await run(script, state)
    assert [s.id for s in state.email.sections] == ['hero']
    assert (state.email.style, state.email.style_rationale) == (DARK, 'Asked for dark.')
    instructions = script.instructions[0] or ''
    for expected in [
        'colours.primary: {"hex": "#c8102e"',
        '- img-1: {"label": "hero", "alt": "Runner"}',
        '- text (id "intro")',
        'The Design system changed.',
        'as it changes):\nNo emojis.',
    ]:
        assert expected in instructions
    assert set(script.instructions) == {instructions}


async def test_memory_edits_are_saved_and_refused_edits_retried() -> None:
    memory = FakeMemory('No emojis.')
    script = Script(
        [ToolCallPart('edit_memory', {'old': 'Use emojis.', 'new': 'x'})],
        [ToolCallPart('edit_memory', {'old': '', 'new': 'Always mention free shipping.'})],
        [TextPart('Saved: always mention free shipping.')],
    )
    state = TurnState(brand=brand(), memory=memory, email=Email())
    await run(script, state)
    retry = script.requests[1][-1].parts[0]
    assert isinstance(retry, ToolReturnPart) and retry.outcome == 'retried'
    assert memory.text == state.memory_text == 'No emojis.\nAlways mention free shipping.'
    assert [(e.old, e.new) for e in state.memory_edits] == [('', 'Always mention free shipping.')]
    saved = script.requests[2][-1].parts[0]
    assert isinstance(saved, ToolReturnPart)
    assert 'No emojis.\nAlways mention free shipping.' in str(saved.content)
    assert script.instructions[0] == script.instructions[-1]
    assert not state.changed


BODY = Email(
    sections=[
        section('subject', 'subject'),
        section('hero', 'a'),
        section('text', 'b'),
        section('button', 'c'),
    ]
)


@pytest.mark.parametrize(
    ('new', 'position', 'order'),
    [
        (section('text', 'b'), None, ['subject', 'a', 'b', 'c']),
        (section('text', 'b'), 0, ['subject', 'b', 'a', 'c']),
        (section('image', 'd'), None, ['subject', 'a', 'b', 'c', 'd']),
        (section('image', 'd'), 1, ['subject', 'a', 'd', 'b', 'c']),
        (section('image', 'd'), 99, ['subject', 'a', 'b', 'c', 'd']),
        (section('image', 'd'), -5, ['subject', 'd', 'a', 'b', 'c']),
        (section('preheader', 'preheader'), 3, ['subject', 'preheader', 'a', 'b', 'c']),
    ],
)
def test_sections_are_placed_among_the_body(
    new: Section, position: int | None, order: list[str]
) -> None:
    assert [s.id for s in placed(BODY, new, position).sections] == order


def test_past_turns_keep_what_was_done_and_why_but_not_the_content() -> None:
    call = write('hero', 'hero', position=0)
    history: list[ModelMessage] = [
        ModelRequest(parts=[UserPromptPart('A spring sale email')]),
        ModelResponse(parts=[ThinkingPart('Plan the hero.'), TextPart('On it.'), call]),
        ModelRequest(
            parts=[ToolReturnPart('write_section', 'Theme: light\n- hero ...', call.tool_call_id)]
        ),
        ModelResponse(parts=[ToolCallPart('set_style', '{"style": null, "rationale": "x"}')]),
    ]
    compacted = compact(history)
    assert compacted[0] == history[0]
    text, tool_call = compacted[1].parts
    assert text == TextPart('On it.')
    assert isinstance(tool_call, ToolCallPart)
    assert tool_call.args == {
        'kind': 'hero',
        'rationale': 'Why hero.',
        'section_id': 'hero',
        'position': 0,
    }
    [result] = compacted[2].parts
    assert isinstance(result, ToolReturnPart) and result.content == 'ok'
    assert compacted[3] == history[3]
    assert call.args_as_dict()['fields']


async def test_earlier_turns_reach_the_model_compacted() -> None:
    call = write('hero', 'hero')
    history: list[ModelMessage] = [
        ModelRequest(parts=[UserPromptPart('First')]),
        ModelResponse(parts=[call]),
        ModelRequest(parts=[ToolReturnPart('write_section', 'long listing', call.tool_call_id)]),
        ModelResponse(parts=[TextPart('Done.')]),
    ]
    script = Script([TextPart('Sure.')])
    await run(script, TurnState(brand=brand(), memory=FakeMemory(), email=Email()), history)
    sent = script.requests[0]
    [past_call], [past_result] = sent[1].parts, sent[2].parts
    assert isinstance(past_call, ToolCallPart) and isinstance(past_result, ToolReturnPart)
    assert past_call.args_as_dict().keys() == {'kind', 'rationale', 'section_id', 'position'}
    assert past_result.content == 'ok'


VIEW = ToolCallPart('view_email', {})


@pytest.fixture
def camera(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    shot: list[str] = []

    async def fake(html: str) -> bytes:
        shot.append(html)
        return b'png'

    monkeypatch.setattr(agent, 'screenshot', fake)
    return shot


async def test_a_new_email_is_viewed_once_as_sent(camera: list[str]) -> None:
    script = Script([write('hero', 'hero', image_id=None)], [VIEW], [VIEW], [TextPart('Done.')])
    state = TurnState(brand=brand(), memory=FakeMemory(), email=Email(), new_email=True)
    await run(script, state)
    assert 'view_email' not in script.tools[0]
    assert 'view_email' in script.tools[1] and 'view_email' not in script.tools[2]
    [html] = camera
    assert 'data-section-id' not in html and 'Run slow' in html
    screenshot = script.requests[2][-1].parts[-1]
    assert isinstance(screenshot, UserPromptPart)
    assert BinaryContent(data=b'png', media_type='image/png') in list(screenshot.content)


@pytest.mark.parametrize(
    ('email', 'new_email', 'viewed'),
    [
        (Email(), True, False),
        (Email(sections=[section('hero', 'hero')]), False, False),
        (Email(sections=[section('hero', 'hero')]), True, True),
    ],
)
async def test_view_email_is_offered_only_after_building_a_new_email(
    camera: list[str], email: Email, new_email: bool, viewed: bool
) -> None:
    script = Script([TextPart('Sure.')])
    state = TurnState(
        brand=brand(), memory=FakeMemory(), email=email, new_email=new_email, viewed=viewed
    )
    await run(script, state)
    assert 'view_email' not in script.tools[0]


async def test_a_failed_screenshot_lets_the_turn_finish(monkeypatch: pytest.MonkeyPatch) -> None:
    async def broken(html: str) -> bytes:
        raise ReadError('The browser could not start.')

    monkeypatch.setattr(agent, 'screenshot', broken)
    script = Script([write('hero', 'hero', image_id=None)], [VIEW], [TextPart('Done.')])
    await run(script, TurnState(brand=brand(), memory=FakeMemory(), email=Email(), new_email=True))
    result = script.requests[2][-1].parts[0]
    assert isinstance(result, ToolReturnPart) and 'could not be taken' in str(result.content)


def test_screenshots_are_not_kept_or_resent() -> None:
    image = BinaryContent(data=b'png', media_type='image/png')
    history: list[ModelMessage] = [ModelRequest(parts=[UserPromptPart(['Here:', image])])]
    for messages in (without_screenshots(history), compact(history)):
        [part] = messages[0].parts
        assert isinstance(part, UserPromptPart) and part.content == ['Here:', '[screenshot]']
