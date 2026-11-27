"""One Setup Turn: new Brand sources and/or a user message in, the Learning agent's steps and
Design system updates out (ADR 0009).

A completed Turn saves the Brand; a stopped or failed Turn rolls the Design system back. Every
outcome is added to the Setup chat and writes a cost entry.
"""

import logging
import time
import uuid
from collections.abc import AsyncGenerator
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any, Literal

import httpx
from pydantic_ai import (
    AgentRunResultEvent,
    CancellationToken,
    FunctionToolCallEvent,
    FunctionToolResultEvent,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    PartDeltaEvent,
    PartStartEvent,
    TextPart,
    TextPartDelta,
    ThinkingPart,
    ToolReturnPart,
    UserPromptPart,
    capture_run_messages,
)
from pydantic_ai.exceptions import RunCancelled, UnexpectedModelBehavior, UsageLimitExceeded

from app.config import get_settings
from app.domain.brand import Brand, BrandSource
from app.domain.cost import Cost, CostEntry
from app.domain.design_system import SourceKind
from app.domain.setup import SetupTurn
from app.learning.agent import (
    REJECT_SOURCE,
    UPDATE_DESIGN_SYSTEM,
    LearnState,
    Source,
    run_learning,
    step_label,
)
from app.learning.events import (
    DesignSystemChanged,
    SetupDone,
    SetupEvent,
    SetupFailed,
    SetupTurnView,
    Step,
    TextDelta,
)
from app.readers.base import ReadError
from app.readers.document import DocumentReading, read_document
from app.runs import OneAtATime, model_service_failure
from app.storage.brand_files import BrandFiles
from app.storage.brands import JsonBrandRepository
from app.storage.costs import CostLog
from app.studio.agent import drop_screenshot, map_parts, without_screenshots

log = logging.getLogger('obeg.learning')

PREVIEW_CHARS = 200


@dataclass(frozen=True)
class NewSource:
    kind: SourceKind
    ref: str
    """The website URL, or the uploaded file's name."""
    data: bytes | None = None
    """The uploaded file; None for a website."""


class LearningBusyError(Exception):
    pass


_learning = OneAtATime()
_tokens: dict[str, CancellationToken] = {}


def is_learning(brand_id: str) -> bool:
    return _learning.busy(brand_id)


def stop_learning(brand_id: str) -> bool:
    """Asks the running Setup Turn to stop; it then ends rolled back. False if none runs."""
    token = _tokens.get(brand_id)
    if token is None:
        return False
    token.cancel()
    return True


async def take_setup_turn(
    brand_id: str,
    sources: list[NewSource],
    message: str,
    user_id: str | None,
    repo: JsonBrandRepository,
    files: BrandFiles,
    costs: CostLog,
) -> AsyncGenerator[SetupEvent]:
    """Raises `KeyError` for an unknown Brand and `LearningBusyError` if a Turn is running."""
    load(repo, brand_id)
    if is_learning(brand_id):
        raise LearningBusyError(brand_id)
    async with _learning.lock(brand_id), httpx.AsyncClient() as http:
        _tokens[brand_id] = token = CancellationToken()
        try:
            turn = Turn(load(repo, brand_id), sources, message, user_id, repo, files, costs, http)
            async for event in turn.run(token):
                yield event
        finally:
            _tokens.pop(brand_id, None)


@dataclass
class Turn:
    brand: Brand
    new: list[NewSource]
    message: str
    user_id: str | None
    repo: JsonBrandRepository
    files: BrandFiles
    costs: CostLog
    http: httpx.AsyncClient
    started: float = field(default_factory=time.perf_counter)
    now: datetime = field(default_factory=lambda: datetime.now(UTC))
    reply: str = ''
    steps: list[str] = field(default_factory=list)
    messages: list[ModelMessage] = field(default_factory=list)
    readings: dict[str, DocumentReading] = field(default_factory=dict)

    async def run(self, token: CancellationToken) -> AsyncGenerator[SetupEvent]:
        sources = await self.sources()
        state = LearnState(
            brand=self.brand,
            sources=sources,
            message=self.message,
            files=self.files,
            http=self.http,
            now=self.now,
        )
        state.documents.update(self.readings)
        for source in sources:
            if source.new and source.error:
                yield self.step(f'Could not read "{source.ref}": {source.error}')
        chat = self.files.setup_chat(self.brand.id)
        history = [m for t in chat.turns if t.status != 'failed' for m in t.messages]
        prompt = turn_prompt(sources, self.message)
        with capture_run_messages() as messages:
            try:
                async with run_learning(state, prompt, compact(history), token) as events:
                    async for event in events:
                        if isinstance(event, AgentRunResultEvent):
                            self.messages = without_screenshots(event.result.new_messages())
                            continue
                        for update in self.updates(event, state):
                            yield update
            except RunCancelled:
                yield self.close('stopped', state, messages[len(history) :], prompt)
                return
            except Exception as e:
                log.warning('setup turn failed brand=%s: %r', self.brand.id, e)
                self.messages = without_screenshots(messages[len(history) :])
                yield self.close('failed', state, messages[len(history) :], prompt, e)
                return
            except BaseException:
                self.close('stopped', state, messages[len(history) :], prompt)
                raise
            yield self.close('completed', state, messages[len(history) :], prompt)

    async def sources(self) -> list[Source]:
        """The Brand's learned sources, then the new ones; new documents are stored and read
        here, so the agent sees their page count and a preview."""
        new_refs = {s.ref for s in self.new}
        known = [
            Source(kind=s.kind, ref=s.ref, new=False, pages=s.pages, preview=s.preview or '')
            for s in self.brand.sources
            if s.status == 'learned' and s.ref not in new_refs
        ]
        added = []
        for new in self.new:
            source = Source(kind=new.kind, ref=new.ref, new=True, data=new.data)
            if new.data is not None:
                self.files.save_source(self.brand.id, new.ref, new.data)
                try:
                    reading = await read_document(new.ref, new.data)
                except ReadError as e:
                    source.error = str(e)
                else:
                    self.readings[new.ref] = reading
                    source.pages = reading.page_count
                    source.preview = ' '.join(reading.text.split())[:PREVIEW_CHARS]
            added.append(source)
        return [*known, *added]

    def step(self, label: str) -> Step:
        self.steps.append(label)
        return Step(label=label)

    def updates(self, event: Any, state: LearnState) -> list[SetupEvent]:
        match event:
            case PartStartEvent(part=TextPart(content=text)):
                text = f'\n\n{text}' if self.reply else text
                self.reply += text
                return [TextDelta(text=text)] if text else []
            case PartDeltaEvent(delta=TextPartDelta(content_delta=text)) if text:
                self.reply += text
                return [TextDelta(text=text)]
            case FunctionToolCallEvent(part=part):
                try:
                    args = part.args_as_dict()
                except ValueError:
                    args = {}
                return [self.step(step_label(part.tool_name, args))]
            case FunctionToolResultEvent(part=result) if result.outcome == 'retried':
                return [self.step('Sent back by the checks to fix')]
            case FunctionToolResultEvent(part=result) if result.tool_name in (
                UPDATE_DESIGN_SYSTEM,
                REJECT_SOURCE,
            ):
                return [DesignSystemChanged(brand=state.brand)]
        return []

    def close(
        self,
        status: Literal['completed', 'stopped', 'failed'],
        state: LearnState,
        own: list[ModelMessage],
        prompt: str,
        error: Exception | None = None,
    ) -> SetupDone | SetupFailed:
        """Logs the cost, saves the Brand (rolled back unless completed) and the Setup Turn."""
        cost = Cost.of(own, time.perf_counter() - self.started)
        message = failure_message(error) if error else None
        if status == 'stopped':
            self.messages = stopped_messages(prompt, self.reply)
        turn = SetupTurn(
            id=uuid.uuid4().hex[:12],
            started_at=self.now,
            user_id=self.user_id,
            message=self.message,
            sources=[s.ref for s in self.new],
            steps=self.steps,
            reply=self.reply,
            status=status,
            error=message,
            changed=state.changed if status == 'completed' else [],
            cost=cost,
            messages=self.messages,
        )
        self.costs.append(
            CostEntry(
                at=self.now,
                kind='setup',
                brand_id=self.brand.id,
                ref=turn.id,
                outcome=status,
                model=get_settings().learning_model,
                cost=cost,
            )
        )
        brand = self.repo.update(
            self.brand.id, lambda stored: self.saved(stored, state, status, message)
        )
        self.files.prune_images(brand.id, {i.id for i in brand.images if i.origin == 'crop'})
        self.files.add_setup_turn(brand.id, turn)
        view = SetupTurnView.of(turn)
        if status == 'failed':
            return SetupFailed(message=message or '', turn=view, brand=brand)
        return SetupDone(turn=view, brand=brand)

    def saved(
        self,
        stored: Brand,
        state: LearnState,
        status: Literal['completed', 'stopped', 'failed'],
        error: str | None,
    ) -> Brand:
        if status == 'stopped':
            return stored
        records = {s.ref: s for s in stored.sources}
        for source in state.sources:
            if status == 'failed' and source.new:
                records[source.ref] = self.record(source, error)
            elif status == 'completed' and (source.new or source.rejected):
                records[source.ref] = self.record(source)
        update: dict[str, Any] = {'sources': list(records.values())}
        if status == 'completed':
            update |= {
                'design_system': state.brand.design_system,
                'details': state.brand.details,
                'images': state.brand.images,
            }
        return stored.model_copy(update=update)

    def record(self, source: Source, error: str | None = None) -> BrandSource:
        if error is None and not source.read and not source.error:
            error = 'The agent did not read it; ask it to in the chat.'
        error = error or source.error
        return BrandSource(
            kind=source.kind,
            ref=source.ref,
            learned_at=self.now,
            status='failed' if error or source.rejected else 'learned',
            error=error,
            pages=source.pages,
            preview=source.preview or None,
        )


def load(repo: JsonBrandRepository, brand_id: str) -> Brand:
    if (brand := repo.get(brand_id)) is None:
        raise KeyError(brand_id)
    return brand


def turn_prompt(sources: list[Source], message: str) -> str:
    new = [s for s in sources if s.new]
    lines = []
    if new:
        lines.append('New Brand sources to learn from:')
        lines += [
            f'- {"website " + s.ref if s.is_website else repr(s.ref)}'
            + (f' (could not be read: {s.error})' if s.error else '')
            for s in new
        ]
    if message.strip():
        lines.append(f'The user says:\n{message.strip()}' if new else message.strip())
    return '\n'.join(lines)


def compact(messages: list[ModelMessage]) -> list[ModelMessage]:
    """Past Turns as the model sees them (ADR 0008): calls keep their arguments, tool results
    shrink to "ok"; screenshots and thinking go."""

    def part(p: Any) -> Any:
        if isinstance(p, ThinkingPart):
            return None
        if isinstance(p, ToolReturnPart):
            return replace(p, content='ok')
        return drop_screenshot(p)

    return map_parts(messages, part)


def stopped_messages(prompt: str, reply: str) -> list[ModelMessage]:
    """A stopped Turn's chat, without tool calls: its changes were not kept."""
    note = (
        f'{reply}\n[The user stopped this Turn; its changes to the Design system were discarded.]'
    )
    return [
        ModelRequest(parts=[UserPromptPart(prompt)]),
        ModelResponse(parts=[TextPart(note.strip())]),
    ]


def failure_message(error: Exception) -> str:
    match error:
        case UsageLimitExceeded():
            return 'The agent used up its budget for one Turn; the Design system was not changed.'
        case UnexpectedModelBehavior():
            return 'The model kept failing the checks; the Design system was not changed.'
        case _ if message := model_service_failure(error):
            return message
        case _:
            log.exception('setup turn failed', exc_info=error)
            return 'Something went wrong; the Design system was not changed. See the server log.'
