"""One Turn: the user's message in, a stream of preview events out, the Session saved at the end.

A completed Turn that changed the Email saves a Revision; a stopped Turn keeps the chat but not
its changes; a failed Turn is rolled back. Every outcome writes a cost entry.
"""

import asyncio
import logging
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from typing import Literal

from pydantic_ai import (
    AgentRunResultEvent,
    CancellationToken,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    UserPromptPart,
    capture_run_messages,
)
from pydantic_ai.exceptions import (
    AgentRunError,
    ModelAPIError,
    ModelHTTPError,
    RunCancelled,
    UnexpectedModelBehavior,
    UsageLimitExceeded,
    UserError,
)

from app.config import get_settings
from app.domain.brand import Brand
from app.domain.cost import CostEntry
from app.domain.email import Email
from app.domain.session import Revision, SectionComment, Session, Turn
from app.rendering.render import render_email
from app.storage.brands import JsonBrandRepository
from app.storage.costs import CostLog
from app.storage.sessions import JsonSessionRepository
from app.studio.agent import TurnState, run_turn, without_screenshots
from app.studio.events import TurnDone, TurnEvent, TurnFailed, TurnView
from app.studio.preview import Stream, preview_updates

log = logging.getLogger('obeg.studio')

TITLE_CHARS = 60
UNTITLED = Session.model_fields['title'].default
DESIGN_SYSTEM_CHANGED = (
    "The Brand's Design system changed since the last Revision, so the Email now shows the "
    'new look. Mention this in one short sentence in your reply.'
)


class TurnBusyError(Exception):
    pass


_locks: dict[str, asyncio.Lock] = {}
_tokens: dict[str, CancellationToken] = {}


def is_busy(session_id: str) -> bool:
    lock = _locks.get(session_id)
    return lock is not None and lock.locked()


async def take_turn(
    session_id: str,
    message: str,
    comments: list[SectionComment],
    sessions: JsonSessionRepository,
    brands: JsonBrandRepository,
    costs: CostLog,
) -> AsyncGenerator[TurnEvent]:
    """Raises `KeyError` for an unknown Session or Brand, `TurnBusyError` if one is running."""
    session = sessions.get(session_id)
    brand = brands.get(session.brand_id) if session else None
    if session is None or brand is None:
        raise KeyError(session_id)
    if is_busy(session_id):
        raise TurnBusyError(session_id)
    async with _locks.setdefault(session_id, asyncio.Lock()):
        _tokens[session_id] = token = CancellationToken()
        try:
            async for event in run(session, brand, message, comments, token, sessions, costs):
                yield event
        finally:
            _tokens.pop(session_id, None)


def stop_turn(session_id: str) -> bool:
    """Asks the running Turn to stop; it then ends as a stopped Turn. False if none runs."""
    token = _tokens.get(session_id)
    if token is None:
        return False
    token.cancel()
    return True


async def run(
    session: Session,
    brand: Brand,
    message: str,
    comments: list[SectionComment],
    token: CancellationToken,
    sessions: JsonSessionRepository,
    costs: CostLog,
) -> AsyncGenerator[TurnEvent]:
    turn = Turn(
        id=sessions.new_id(),
        started_at=datetime.now(UTC),
        message=message,
        comments=comments,
        status='failed',
    )
    current = session.current
    email = current.email if current else Email()
    state = TurnState(brand=brand, email=email, new_email=not email.body)
    if current and render_email(current.email, brand, preview=False) != current.html:
        state.design_system_note = DESIGN_SYSTEM_CHANGED
    stream = Stream()
    history = [m for t in session.turns if t.status != 'failed' for m in t.messages]
    text = prompt(message, comments)
    revision = None
    with capture_run_messages() as messages:

        def close(status: Literal['completed', 'stopped', 'failed']) -> Session:
            """Costs only this Turn's requests: `messages` also holds the history sent."""
            nonlocal turn
            if status == 'stopped':
                turn.messages = stopped_messages(text, stream.reply)
            cost = stream.cost(messages[len(history) :])
            turn = turn.model_copy(update={'status': status, 'cost': cost, 'reply': stream.reply})
            return record(
                session, turn, revision if status == 'completed' else None, sessions, costs
            )

        try:
            async with run_turn(state, text, history, token) as events:
                async for event in events:
                    if isinstance(event, AgentRunResultEvent):
                        turn.messages = without_screenshots(event.result.new_messages())
                        continue
                    for update in preview_updates(event, stream, state):
                        yield update
            if state.changed:
                revision = Revision(
                    number=len(session.revisions) + 1,
                    turn_id=turn.id,
                    created_at=datetime.now(UTC),
                    email=state.email,
                    html=render_email(state.email, brand, preview=False),
                )
                turn.revision = revision.number
        except RunCancelled:
            saved = close('stopped')
            yield TurnDone(turn=TurnView.of(turn), revision=None, title=saved.title)
            return
        except Exception as e:
            log.warning('turn failed session=%s: %r', session.id, e)
            close('failed')
            yield TurnFailed(message=failure_message(e), turn=TurnView.of(turn))
            return
        except BaseException:
            close('stopped')
            raise
        saved = close('completed')
    yield TurnDone(turn=TurnView.of(turn), revision=turn.revision, title=saved.title)


def prompt(message: str, comments: list[SectionComment]) -> str:
    if not comments:
        return message
    notes = '\n'.join(f'- Section "{c.section_id}": {c.text}' for c in comments)
    return f'{message}\n\nComments on Sections:\n{notes}'.strip()


def stopped_messages(message: str, reply: str) -> list[ModelMessage]:
    """A stopped Turn's chat, without tool calls: its changes were not kept."""
    note = f'{reply}\n[The user stopped this Turn; its changes to the Email were discarded.]'
    return [
        ModelRequest(parts=[UserPromptPart(message)]),
        ModelResponse(parts=[TextPart(note.strip())]),
    ]


def record(
    session: Session,
    turn: Turn,
    revision: Revision | None,
    sessions: JsonSessionRepository,
    costs: CostLog,
) -> Session:
    """Logs the cost, then saves the Session with the Turn (and Revision)."""
    costs.append(
        CostEntry(
            at=turn.started_at,
            kind='turn',
            brand_id=session.brand_id,
            session_id=session.id,
            ref=turn.id,
            outcome=turn.status,
            model=get_settings().studio_model,
            cost=turn.cost,
        )
    )

    def change(stored: Session) -> Session:
        title = stored.title
        if title == UNTITLED and turn.status != 'failed':
            first_line = next(iter(turn.message.strip().splitlines()), '')
            title = first_line[:TITLE_CHARS] or f'Comments on {len(turn.comments)} Sections'
        return stored.model_copy(
            update={
                'title': title,
                'turns': [*stored.turns, turn],
                'revisions': [*stored.revisions, *([revision] if revision else [])],
            }
        )

    return sessions.update(session.id, change)


def failure_message(error: Exception) -> str:
    match error:
        case UserError():
            return 'The model is not set up (check OPENROUTER_API_KEY); see the server log.'
        case UsageLimitExceeded():
            return 'The agent hit its limit for one Turn; nothing was changed. Try a smaller ask.'
        case UnexpectedModelBehavior():
            return 'The model kept giving invalid Sections; nothing was changed. Try again.'
        case ModelHTTPError(status_code=401 | 402 | 403 as code):
            return f'The model service refused the request ({code}): check the API key and credit.'
        case ModelAPIError():
            return f'The model service failed ({type(error).__name__}); try again later.'
        case AgentRunError():
            return 'The agent stopped unexpectedly; nothing was changed.'
        case _:
            log.exception('turn failed', exc_info=error)
            return 'Something went wrong; nothing was changed. See the server log.'
