"""The Turn service called directly: Stop, one Turn at a time, failure messages."""

import asyncio
from typing import Any

import pytest
from pydantic_ai import TextPart
from pydantic_ai.exceptions import ModelAPIError, ModelHTTPError, UsageLimitExceeded, UserError

from app.config import Settings
from app.domain.session import SectionComment, Session
from app.storage.sessions import JsonSessionRepository
from app.studio import service
from app.studio.agent import studio_agent
from app.studio.events import TurnDone
from app.studio.service import take_turn
from tests.helpers import NOW, Script, write


@pytest.mark.anyio
async def test_stop_keeps_the_chat_but_not_the_changes(stores: Any, settings: Settings) -> None:
    brands, sessions, costs = stores
    session = sessions.get(new_session_id(sessions))
    assert session is not None
    script = Script([TextPart('Starting.'), write('hero', 'hero')], [TextPart('x')], delay=0.01)
    streaming = asyncio.Event()

    async def client() -> None:
        with studio_agent.override(model=script.model()):
            async for event in take_turn(session.id, 'Go', [], sessions, brands, costs):
                if event.type == 'section_streaming':
                    streaming.set()

    task = asyncio.create_task(client())
    await streaming.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    saved = sessions.get(session.id)
    assert saved is not None and saved.revisions == []
    [stopped] = saved.turns
    assert (stopped.status, stopped.reply) == ('stopped', 'Starting.')
    assert 'discarded' in str(stopped.messages[-1].parts[0])
    assert [e.outcome for e in costs.entries(session_id=session.id)] == ['stopped']
    assert not service.is_busy(session.id)


def new_session_id(sessions: JsonSessionRepository) -> str:
    session = Session(id=sessions.new_id(), brand_id='acme', created_at=NOW)
    sessions.save(session)
    return session.id


@pytest.mark.anyio
@pytest.mark.parametrize(('message', 'title'), [('Go', 'Go'), ('', 'Comments on 1 Sections')])
async def test_stop_ends_the_turn_as_stopped(stores: Any, message: str, title: str) -> None:
    brands, sessions, costs = stores
    session_id = new_session_id(sessions)
    script = Script([TextPart('Starting.'), write('hero', 'hero')], [TextPart('x')], delay=0.01)
    comments = [SectionComment(section_id='hero', text='bolder')]
    seen = []
    with studio_agent.override(model=script.model()):
        async for event in take_turn(session_id, message, comments, sessions, brands, costs):
            seen.append(event)
            if event.type == 'section_streaming':
                assert service.stop_turn(session_id)
    done = seen[-1]
    assert isinstance(done, TurnDone) and done.turn.status == 'stopped'
    assert (done.revision, done.title) == (None, title)
    saved = sessions.get(session_id)
    assert saved is not None and saved.revisions == []
    assert 'bolder' in str(saved.turns[0].messages[0].parts[0])
    assert not service.stop_turn(session_id)


@pytest.mark.anyio
async def test_a_second_turn_while_one_runs_is_refused(stores: Any) -> None:
    brands, sessions, costs = stores
    session_id = new_session_id(sessions)
    script = Script([write('hero', 'hero')], [TextPart('x')], delay=0.01)
    with studio_agent.override(model=script.model()):
        first = take_turn(session_id, 'Go', [], sessions, brands, costs)
        await anext(first)
        with pytest.raises(service.TurnBusyError):
            await anext(take_turn(session_id, 'Again', [], sessions, brands, costs))
        assert isinstance([e async for e in first][-1], TurnDone)


@pytest.mark.parametrize(
    ('error', 'message'),
    [
        (UserError('Set OPENROUTER_API_KEY'), 'not set up'),
        (UsageLimitExceeded('request_limit'), 'hit its limit'),
        (ModelHTTPError(402, 'm'), 'refused the request (402)'),
        (ModelHTTPError(503, 'm'), 'failed (ModelHTTPError)'),
        (ModelAPIError('m', 'reset'), 'failed (ModelAPIError)'),
        (RuntimeError('/secret/path'), 'See the server log.'),
    ],
)
def test_failure_messages_are_for_the_user(error: Exception, message: str) -> None:
    assert message in service.failure_message(error)
