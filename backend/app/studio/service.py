"""One Turn: the user's message in, a stream of preview events out, the Session saved at the end.

A completed Turn that changed the Email saves a Revision; a stopped Turn keeps the chat but not
its changes; a failed Turn is rolled back. Every outcome writes a cost entry.
"""

import logging
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from functools import partial

from pydantic_ai import AgentRunResultEvent, CancellationToken, ModelMessage, capture_run_messages
from pydantic_ai.exceptions import RunCancelled

from app.config import get_settings
from app.domain.brand import Brand
from app.domain.cost import CostEntry
from app.domain.email import Email
from app.domain.memory import MemoryStore
from app.domain.session import Revision, SectionComment, Session, Turn
from app.domain.turn import TurnStatus
from app.rendering.look import CropLoader, fingerprint
from app.runs.failures import failure_message
from app.runs.messages import history_of, stopped_messages, without_screenshots
from app.runs.prompts import PROMPTS
from app.runs.registry import Runs
from app.storage.brand_files import BrandFiles
from app.storage.brands import JsonBrandRepository
from app.storage.costs import CostLog
from app.storage.memory import memories_of
from app.storage.sessions import JsonSessionRepository
from app.studio.agent import TurnState, run_turn
from app.studio.events import TurnDone, TurnEvent, TurnFailed, TurnView
from app.studio.preview import Stream, preview_updates

log = logging.getLogger('obeg.studio')

TITLE_CHARS = 60
UNTITLED = Session.model_fields['title'].default

_runs = Runs()


def is_busy(session_id: str) -> bool:
    return _runs.busy(session_id)


def stop_turn(session_id: str) -> bool:
    """Asks the running Turn to stop; it then ends as a stopped Turn. False if none runs."""
    return _runs.stop(session_id)


async def take_turn(
    session_id: str,
    message: str,
    comments: list[SectionComment],
    sessions: JsonSessionRepository,
    brands: JsonBrandRepository,
    costs: CostLog,
) -> AsyncGenerator[TurnEvent]:
    """Raises `KeyError` for an unknown Session or Brand, `RunBusyError` if one is running."""
    async with _runs.start(session_id) as token:
        # a Turn may have finished since the request was checked
        session = sessions.get(session_id)
        brand = brands.get(session.brand_id) if session else None
        if session is None or brand is None:
            raise KeyError(session_id)
        memory = memories_of(brands).of(brand.id)
        crops = partial(BrandFiles(brands).image, brand.id)
        run = TurnRun(session, brand, memory, crops, message, comments, sessions, costs)
        async for event in run.events(token):
            yield event


class TurnRun:
    def __init__(
        self,
        session: Session,
        brand: Brand,
        memory: MemoryStore,
        crops: CropLoader,
        message: str,
        comments: list[SectionComment],
        sessions: JsonSessionRepository,
        costs: CostLog,
    ) -> None:
        self.session = session
        self.sessions = sessions
        self.costs = costs
        self.turn = Turn(
            id=sessions.new_id(),
            started_at=datetime.now(UTC),
            message=message,
            comments=comments,
            status='failed',
        )
        current = session.current
        email = current.email if current else Email()
        self.state = TurnState(
            brand=brand, email=email, memory=memory, crops=crops, new_email=not email.body
        )
        if current and current.look != fingerprint(brand):
            self.state.design_system_note = PROMPTS.design_system_changed
        self.stream = Stream()
        self.history = history_of(session.turns)
        self.prompt = turn_prompt(message, comments)
        self.revision: Revision | None = None

    async def events(self, token: CancellationToken) -> AsyncGenerator[TurnEvent]:
        with capture_run_messages() as messages:
            try:
                async with run_turn(self.state, self.prompt, self.history, token) as events:
                    async for event in events:
                        if isinstance(event, AgentRunResultEvent):
                            self.turn.messages = without_screenshots(event.result.new_messages())
                            continue
                        for update in preview_updates(event, self.stream, self.state):
                            yield update
                self.revise()
            except RunCancelled:
                saved = self.close('stopped', messages)
                yield TurnDone(turn=TurnView.of(self.turn), revision=None, title=saved.title)
                return
            except Exception as e:
                log.warning('turn failed session=%s: %r', self.session.id, e)
                error = failure_message(e, 'the Email')
                self.close('failed', messages, error)
                yield TurnFailed(message=error, turn=TurnView.of(self.turn))
                return
            except BaseException:
                self.close('stopped', messages)
                raise
            saved = self.close('completed', messages)
        yield TurnDone(turn=TurnView.of(self.turn), revision=self.turn.revision, title=saved.title)

    def revise(self) -> None:
        if not self.state.changed:
            return
        self.revision = Revision(
            number=len(self.session.revisions) + 1,
            turn_id=self.turn.id,
            created_at=datetime.now(UTC),
            email=self.state.email,
            look=fingerprint(self.state.brand),
        )
        self.turn.revision = self.revision.number

    def close(
        self, status: TurnStatus, messages: list[ModelMessage], error: str | None = None
    ) -> Session:
        """Logs the cost and saves the Session. Costs only this Turn's requests: `messages` also
        holds the history sent."""
        own = messages[len(self.history) :]
        if status == 'stopped':
            self.turn.messages = stopped_messages(self.prompt, self.stream.reply, 'the Email')
        elif status == 'failed':
            self.turn.messages = without_screenshots(own)
        self.turn = self.turn.model_copy(
            update={
                'status': status,
                'error': error,
                'cost': self.stream.cost(own),
                'reply': self.stream.reply,
                'memory_edits': self.state.memory_edits,
            }
        )
        revision = self.revision if status == 'completed' else None
        return record(self.session, self.turn, revision, self.sessions, self.costs)


def turn_prompt(message: str, comments: list[SectionComment]) -> str:
    if not comments:
        return message
    notes = '\n'.join(f'- Section "{c.section_id}": {c.text}' for c in comments)
    return f'{message}\n\nComments on Sections:\n{notes}'.strip()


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
