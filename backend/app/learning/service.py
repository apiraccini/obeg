"""Learning: new Brand sources, lowest precedence first, each read, extracted, merged and saved."""

import asyncio
import logging
import time
from collections.abc import AsyncGenerator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Literal

import httpx
from pydantic import BaseModel, Field
from pydantic_ai import capture_run_messages
from pydantic_ai.exceptions import (
    AgentRunError,
    ModelAPIError,
    ModelHTTPError,
    UnexpectedModelBehavior,
    UsageLimitExceeded,
    UserError,
)

from app.config import get_settings
from app.domain.brand import Brand, BrandSource
from app.domain.cost import Cost, CostEntry
from app.domain.design_system import SourceKind, sourced_values
from app.learning.extraction import extract
from app.learning.merge import RANK
from app.readers.base import ReadError
from app.readers.document import DocumentReading, read_document
from app.readers.website import WebsiteReading, read_website
from app.storage.brands import JsonBrandRepository
from app.storage.costs import CostLog

log = logging.getLogger('obeg.learning')


@dataclass(frozen=True)
class NewSource:
    kind: SourceKind
    ref: str
    """The website URL, or the uploaded file's name."""
    data: bytes | None = None
    """The uploaded file; None for a website."""


class SourceStarted(BaseModel):
    type: Literal['source_started'] = 'source_started'
    ref: str
    kind: SourceKind
    index: int
    total: int


class Step(BaseModel):
    type: Literal['step'] = 'step'
    ref: str
    message: str


class SourceLearned(BaseModel):
    type: Literal['source_learned'] = 'source_learned'
    ref: str
    notes: str
    warnings: list[str]
    changed: list[str]
    cost: Cost


class SourceFailed(BaseModel):
    type: Literal['source_failed'] = 'source_failed'
    ref: str
    error: str
    cost: Cost


class Done(BaseModel):
    type: Literal['done'] = 'done'
    brand: Brand
    learned: int
    failed: int
    cost: Cost


type LearningEvent = Annotated[
    SourceStarted | Step | SourceLearned | SourceFailed | Done, Field(discriminator='type')
]


class LearningBusyError(Exception):
    pass


_locks: dict[str, asyncio.Lock] = {}


def is_learning(brand_id: str) -> bool:
    lock = _locks.get(brand_id)
    return lock is not None and lock.locked()


async def learn(
    brand_id: str, sources: list[NewSource], repo: JsonBrandRepository, costs: CostLog
) -> AsyncGenerator[LearningEvent]:
    """Raises `KeyError` for an unknown Brand and `LearningBusyError` if it is learning."""
    load(repo, brand_id)
    if is_learning(brand_id):
        raise LearningBusyError(brand_id)
    async with _locks.setdefault(brand_id, asyncio.Lock()), httpx.AsyncClient() as http:
        ordered = sorted(sources, key=lambda s: RANK[s.kind])
        total, learned, failed = Cost(), 0, 0
        for index, source in enumerate(ordered, 1):
            yield SourceStarted(ref=source.ref, kind=source.kind, index=index, total=len(ordered))
            async for event in learn_source(brand_id, source, repo, costs, http):
                if isinstance(event, SourceLearned | SourceFailed):
                    total += event.cost
                    learned += isinstance(event, SourceLearned)
                    failed += isinstance(event, SourceFailed)
                yield event
        log.info('learned brand=%s learned=%s failed=%s %s', brand_id, learned, failed, total)
        yield Done(brand=load(repo, brand_id), cost=total, learned=learned, failed=failed)


async def learn_source(
    brand_id: str,
    source: NewSource,
    repo: JsonBrandRepository,
    costs: CostLog,
    http: httpx.AsyncClient,
) -> AsyncGenerator[Step | SourceLearned | SourceFailed]:
    """Logs the cost, then saves the Brand, before the outcome event, so a client leaving on it
    keeps the result; a client leaving mid-source still logs what the model cost."""
    start = time.perf_counter()
    now = datetime.now(UTC)
    brand = load(repo, brand_id)
    with capture_run_messages() as messages:
        try:
            yield Step(ref=source.ref, message=reading_message(source))
            reading = await read(source, http)
            for warning in reading.warnings:
                yield Step(ref=source.ref, message=warning)
            yield Step(ref=source.ref, message='Asking the model what it shows…')
            learned = await extract(reading, source.kind, brand, now, http)
        except Exception as e:
            error = failure_message(e)
            if isinstance(e, AgentRunError | ReadError):
                log.warning('source failed ref=%s: %r', source.ref, e)
            else:
                log.exception('source failed ref=%s', source.ref)
            cost = Cost.of(messages, time.perf_counter() - start)
            costs.append(cost_entry(brand_id, source, now, 'failed', cost))
            record = BrandSource(
                kind=source.kind, ref=source.ref, learned_at=now, status='failed', error=error
            )
            repo.save(with_source(brand, record))
            yield SourceFailed(ref=source.ref, error=error, cost=cost)
            return
        except BaseException:
            cost = Cost.of(messages, time.perf_counter() - start)
            costs.append(cost_entry(brand_id, source, now, 'failed', cost))
            raise

    cost = Cost.of(messages, time.perf_counter() - start)
    log.info('source learned ref=%s %s', source.ref, cost)
    costs.append(cost_entry(brand_id, source, now, 'learned', cost))
    record = BrandSource(kind=source.kind, ref=source.ref, learned_at=now, status='learned')
    repo.save(with_source(learned.brand, record))
    yield SourceLearned(
        ref=source.ref,
        notes=learned.notes,
        warnings=[*reading.warnings, *learned.warnings],
        changed=changed_values(brand, learned.brand),
        cost=cost,
    )


def load(repo: JsonBrandRepository, brand_id: str) -> Brand:
    if (brand := repo.get(brand_id)) is None:
        raise KeyError(brand_id)
    return brand


async def read(source: NewSource, http: httpx.AsyncClient) -> WebsiteReading | DocumentReading:
    if source.data is None:
        return await read_website(source.ref, http)
    return await read_document(source.ref, source.data)


def reading_message(source: NewSource) -> str:
    if source.data is None:
        return 'Reading the website and taking a screenshot…'
    return f'Reading "{source.ref}"…'


def cost_entry(
    brand_id: str,
    source: NewSource,
    now: datetime,
    outcome: Literal['learned', 'failed'],
    cost: Cost,
) -> CostEntry:
    return CostEntry(
        at=now,
        kind='source',
        brand_id=brand_id,
        ref=source.ref,
        outcome=outcome,
        model=get_settings().learning_model,
        cost=cost,
    )


def failure_message(error: Exception) -> str:
    match error:
        case ReadError():
            return str(error)
        case UserError():
            return 'The model is not set up (check OPENROUTER_API_KEY); see the server log.'
        case UsageLimitExceeded():
            return 'The model needed more than its token budget for this source.'
        case UnexpectedModelBehavior():
            return 'The model did not return a usable answer, even after a retry.'
        case ModelHTTPError(status_code=401 | 402 | 403 as code):
            return f'The model service refused the request ({code}): check the API key and credit.'
        case ModelAPIError():
            return f'The model service failed ({type(error).__name__}); try again later.'
        case _:
            return 'Something went wrong while learning this source; see the server log.'


def with_source(brand: Brand, record: BrandSource) -> Brand:
    others = [s for s in brand.sources if (s.kind, s.ref) != (record.kind, record.ref)]
    return brand.model_copy(update={'sources': [*others, record]})


def changed_values(before: Brand, after: Brand) -> list[str]:
    """Paths of the values this source set, changed or removed; re-confirmed ones excluded."""

    def values(brand: Brand) -> dict[str, tuple[object, object]]:
        found = sourced_values(brand.design_system) | sourced_values(brand.details, 'details')
        return {path: (node['value'], node['source']) for path, node in found.items()}

    old, new = values(before), values(after)
    return [path for path in new | old if old.get(path) != new.get(path)]
