import asyncio

import pytest
from pydantic_ai import (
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
from pydantic_ai.exceptions import (
    ModelAPIError,
    ModelHTTPError,
    UnexpectedModelBehavior,
    UsageLimitExceeded,
    UserError,
)

from app.config import get_settings
from app.runs.failures import failure_message
from app.runs.messages import compact, stopped_messages, without_screenshots
from app.runs.prompts import PROMPTS
from app.runs.registry import RunBusyError, Runs

pytestmark = pytest.mark.anyio


async def test_a_key_runs_one_at_a_time_and_can_be_stopped() -> None:
    runs = Runs()
    assert not runs.busy('a') and not runs.stop('a')
    async with runs.start('a') as token:
        assert runs.busy('a') and not runs.busy('b')
        with pytest.raises(RunBusyError):
            async with runs.start('a'):
                pass
        assert runs.stop('a')
        assert token.cancelled
    assert not runs.busy('a') and not runs.stop('a')


async def test_a_key_is_free_again_after_a_failed_run() -> None:
    runs = Runs()
    with pytest.raises(asyncio.CancelledError):
        async with runs.start('a'):
            raise asyncio.CancelledError
    assert not runs.busy('a')


@pytest.mark.parametrize(
    ('error', 'message'),
    [
        (UsageLimitExceeded('request_limit'), 'used up its limit for one Turn; the Email was'),
        (UnexpectedModelBehavior('bad'), 'kept failing the checks; the Email was not changed.'),
        (UserError('Set OPENROUTER_API_KEY'), 'not set up'),
        (ModelHTTPError(402, 'm'), 'refused the request (402)'),
        (ModelHTTPError(503, 'm'), 'failed (ModelHTTPError)'),
        (ModelAPIError('m', 'reset'), 'failed (ModelAPIError)'),
        (RuntimeError('/secret/path'), 'Something went wrong; the Email was not changed.'),
    ],
)
def test_failure_messages_are_for_the_user(error: Exception, message: str) -> None:
    result = failure_message(error, 'the Email')
    assert message in result
    assert 'secret' not in result


def test_failure_messages_name_what_was_left_as_it_was() -> None:
    assert 'the Design system was not changed' in failure_message(
        UsageLimitExceeded('request_limit'), 'the Design system'
    )


def test_past_turns_shrink_to_what_was_done() -> None:
    call = ToolCallPart('write_section', {'kind': 'hero', 'fields': {'headline': 'Hi'}}, 'c1')
    history: list[ModelMessage] = [
        ModelRequest(parts=[UserPromptPart('A spring sale email')]),
        ModelResponse(parts=[ThinkingPart('Plan.'), TextPart('On it.'), call]),
        ModelRequest(parts=[ToolReturnPart('write_section', 'Theme: light\n- hero ...', 'c1')]),
    ]
    kept = compact(history)
    assert kept[0] == history[0]
    text, kept_call = kept[1].parts
    assert text == TextPart('On it.')
    assert isinstance(kept_call, ToolCallPart) and kept_call.args == call.args
    [result] = kept[2].parts
    assert isinstance(result, ToolReturnPart) and result.content == 'ok'


def test_a_trimmed_argument_is_dropped_from_the_named_tool_only() -> None:
    other = ToolCallPart('set_style', {'fields': 1, 'x': 2}, 'c2')
    call = ToolCallPart('write_section', {'kind': 'hero', 'fields': {'headline': 'Hi'}}, 'c1')
    [message] = compact([ModelResponse(parts=[call, other])], {'write_section': 'fields'})
    kept_call, kept_other = message.parts
    assert isinstance(kept_call, ToolCallPart) and kept_call.args == {'kind': 'hero'}
    assert isinstance(kept_other, ToolCallPart) and kept_other.args == other.args


def test_screenshots_are_not_kept_or_resent() -> None:
    image = BinaryContent(data=b'png', media_type='image/png')
    history: list[ModelMessage] = [ModelRequest(parts=[UserPromptPart(['Here:', image])])]
    for messages in (without_screenshots(history), compact(history)):
        [part] = messages[0].parts
        assert isinstance(part, UserPromptPart) and part.content == ['Here:', '[screenshot]']


def test_a_stopped_turn_is_kept_as_chat_without_its_tool_calls() -> None:
    request, response = stopped_messages('Make it bold', 'Working on it.', 'the Email')
    assert [p.content for p in request.parts if isinstance(p, UserPromptPart)] == ['Make it bold']
    [note] = response.parts
    assert isinstance(note, TextPart)
    assert note.content.startswith('Working on it.\n[The user stopped this Turn')
    assert 'changes to the Email were discarded' in note.content


def test_the_learning_prompt_is_filled_from_settings() -> None:
    filled = PROMPTS.learning_instructions.format(max_brand_images=get_settings().max_brand_images)
    assert f'up to {get_settings().max_brand_images} lifestyle' in filled
    assert '{' not in filled
