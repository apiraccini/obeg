"""One Setup Turn: new Brand sources and/or a user message in, the Learning agent's steps and
Design system updates out (ADR 0009).

A completed Turn saves the Brand; a stopped or failed Turn rolls the Design system back. Every
outcome is added to the Setup chat and writes a cost entry.
"""

import logging
import time
import uuid
from collections.abc import AsyncGenerator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx
from pydantic_ai import (
    AgentRunResultEvent,
    AgentStreamEvent,
    CancellationToken,
    FunctionToolCallEvent,
    FunctionToolResultEvent,
    ModelMessage,
    PartDeltaEvent,
    PartStartEvent,
    TextPart,
    TextPartDelta,
    capture_run_messages,
)
from pydantic_ai.exceptions import RunCancelled

from app.config import get_settings
from app.domain.brand import Brand, BrandSource
from app.domain.cost import Cost, CostEntry
from app.domain.design_system import SourceKind
from app.domain.setup import SetupTurn
from app.domain.turn import TurnStatus
from app.learning.agent import REJECT_SOURCE, UPDATE_DESIGN_SYSTEM, run_learning
from app.learning.events import (
    DesignSystemChanged,
    SetupDone,
    SetupEvent,
    SetupFailed,
    SetupTurnView,
    Step,
    TextDelta,
    step_label,
)
from app.learning.state import LearnState, Source
from app.readers.base import ReadError
from app.readers.document import DocumentReading, read_document
from app.runs.failures import failure_message
from app.runs.messages import compact, history_of, stopped_messages, without_screenshots
from app.runs.registry import Runs
from app.storage.brand_files import BrandFiles
from app.storage.brands import JsonBrandRepository
from app.storage.costs import CostLog

log = logging.getLogger('obeg.learning')

PREVIEW_CHARS = 200

_runs = Runs()


@dataclass(frozen=True)
class NewSource:
    kind: SourceKind
    ref: str
    """The website URL, or the uploaded file's name."""
    data: bytes | None = None
    """The uploaded file; None for a website."""


def is_learning(brand_id: str) -> bool:
    return _runs.busy(brand_id)


def stop_learning(brand_id: str) -> bool:
    """Asks the running Setup Turn to stop; it then ends rolled back. False if none runs."""
    return _runs.stop(brand_id)


async def take_setup_turn(
    brand_id: str,
    sources: list[NewSource],
    message: str,
    user_id: str | None,
    repo: JsonBrandRepository,
    files: BrandFiles,
    costs: CostLog,
) -> AsyncGenerator[SetupEvent]:
    """Raises `KeyError` for an unknown Brand and `RunBusyError` if a Turn is running."""
    require_brand(repo, brand_id)
    async with _runs.start(brand_id) as token, httpx.AsyncClient() as http:
        # read again under the lock: the Brand may have changed while this Turn waited
        run = SetupRun(
            require_brand(repo, brand_id), sources, message, user_id, repo, files, costs, http
        )
        async for event in run.events(token):
            yield event


def require_brand(repo: JsonBrandRepository, brand_id: str) -> Brand:
    if (brand := repo.get(brand_id)) is None:
        raise KeyError(brand_id)
    return brand


@dataclass
class SetupRun:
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

    async def events(self, token: CancellationToken) -> AsyncGenerator[SetupEvent]:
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
        history = history_of(chat.turns)
        prompt = setup_prompt(sources, self.message)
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

    def updates(self, event: AgentStreamEvent, state: LearnState) -> list[SetupEvent]:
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
        status: TurnStatus,
        state: LearnState,
        own: list[ModelMessage],
        prompt: str,
        error: Exception | None = None,
    ) -> SetupDone | SetupFailed:
        """Logs the cost, saves the Brand (rolled back unless completed) and the Setup Turn."""
        cost = Cost.of(own, time.perf_counter() - self.started)
        message = failure_message(error, 'the Design system') if error else None
        if status == 'stopped':
            self.messages = stopped_messages(prompt, self.reply, 'the Design system')
            self.discard_uploads()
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

    def discard_uploads(self) -> None:
        """A stopped Turn records no Brand source, so it keeps no file it stored."""
        known = {s.ref for s in self.brand.sources}
        for new in self.new:
            if new.data is not None and new.ref not in known:
                self.files.delete_source(self.brand.id, new.ref)

    def saved(
        self, stored: Brand, state: LearnState, status: TurnStatus, error: str | None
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


def setup_prompt(sources: list[Source], message: str) -> str:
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
