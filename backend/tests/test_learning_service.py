"""The Learning service with readers and the model replaced: no network, no paid calls."""

import asyncio
from pathlib import Path
from typing import Any
from unittest.mock import ANY

import httpx
import pytest
from pydantic_ai import ModelMessage, ModelResponse, ToolCallPart
from pydantic_ai.exceptions import (
    ModelAPIError,
    ModelHTTPError,
    UnexpectedModelBehavior,
    UsageLimitExceeded,
    UserError,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel

from app.learning import service
from app.learning.extraction import extraction_agent
from app.learning.merge import merge
from app.learning.service import (
    Done,
    LearningBusyError,
    NewSource,
    SourceFailed,
    SourceLearned,
    SourceStarted,
    Step,
    is_learning,
    learn,
)
from app.readers.base import ReadError
from app.readers.document import DocumentReading
from app.readers.styles import StyleHints
from app.storage.brands import JsonBrandRepository
from app.storage.costs import CostLog
from tests.helpers import NOW, colour, extraction, extraction_args, new_brand

pytestmark = pytest.mark.anyio

ANSWERS: dict[str, dict[str, Any]] = {
    'past-email.html': extraction_args(colours={'primary': colour('#111111')}, notes='email'),
    'guide.pdf': extraction_args(colours={'primary': colour('#c8102e')}, notes='guide'),
    'long.pdf': extraction_args(notes='long'),
    'garbage.pdf': {'notes': 'not the schema'},
    'cafe-email.pdf': extraction_args(
        brand_shown='Caffè Lento', colours={'primary': colour('#d2b48c')}
    ),
}
GUIDE = NewSource('brand_guideline', 'guide.pdf', b'%PDF')


@pytest.fixture
def repo(tmp_path: Path) -> JsonBrandRepository:
    repo = JsonBrandRepository(tmp_path)
    repo.save(new_brand())
    return repo


@pytest.fixture(autouse=True)
def fake_readers_and_model(monkeypatch: pytest.MonkeyPatch) -> Any:
    async def read(source: NewSource, http: httpx.AsyncClient) -> DocumentReading:
        if source.ref == 'empty.pdf':
            raise ReadError('"empty.pdf" is empty.')
        if source.ref == 'crash.pdf':
            raise RuntimeError('/tmp/obeg-document-x/document.pdf')
        warnings = ['Only the first 20 of 31 pages were read.'] if source.ref == 'long.pdf' else []
        return DocumentReading(
            name=source.ref, text='', screenshots=[], styles=StyleHints(), warnings=warnings
        )

    async def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        prompt = str(messages[0].parts[0])
        if 'slow.pdf' in prompt:
            await asyncio.sleep(30)
        name = next(name for name in ANSWERS if name in prompt)
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, ANSWERS[name])])

    monkeypatch.setattr(service, 'read', read)
    with extraction_agent.override(model=FunctionModel(respond)):
        yield


def cost_log(repo: JsonBrandRepository) -> CostLog:
    return CostLog(repo.root / 'costs.jsonl')


async def run(repo: JsonBrandRepository, *sources: NewSource) -> list[Any]:
    return [event async for event in learn('acme', list(sources), repo, cost_log(repo))]


def saved(repo: JsonBrandRepository) -> Any:
    brand = repo.get('acme')
    assert brand is not None
    return brand


async def test_sources_run_lowest_precedence_first_and_are_saved(
    repo: JsonBrandRepository,
) -> None:
    events = await run(repo, GUIDE, NewSource('document', 'past-email.html', b'<html>'))
    assert [e.ref for e in events if isinstance(e, SourceStarted)] == [
        'past-email.html',
        'guide.pdf',
    ]
    learned = [e for e in events if isinstance(e, SourceLearned)]
    assert [(e.notes, e.changed) for e in learned] == [
        ('email', ['colours.primary']),
        ('guide', ['colours.primary']),
    ]
    done = events[-1]
    assert isinstance(done, Done) and (done.learned, done.failed) == (2, 0)
    assert done.cost.input_tokens == sum(e.cost.input_tokens for e in learned) > 0
    assert saved(repo) == done.brand
    assert done.brand.design_system.colours['primary'].value.hex == '#c8102e'
    assert [(s.ref, s.status) for s in done.brand.sources] == [
        ('past-email.html', 'learned'),
        ('guide.pdf', 'learned'),
    ]


async def test_reader_warnings_are_shown_as_steps_and_kept_with_the_result(
    repo: JsonBrandRepository,
) -> None:
    events = await run(repo, NewSource('document', 'long.pdf', b'%PDF'))
    warning = 'Only the first 20 of 31 pages were read.'
    assert warning in [e.message for e in events if isinstance(e, Step)]
    assert next(e for e in events if isinstance(e, SourceLearned)).warnings == [warning]


@pytest.mark.parametrize(
    ('ref', 'error', 'paid'),
    [
        ('empty.pdf', '"empty.pdf" is empty.', False),
        ('garbage.pdf', service.failure_message(UnexpectedModelBehavior('')), True),
        ('crash.pdf', service.failure_message(RuntimeError()), False),
        (
            'cafe-email.pdf',
            'This source is from "Caffè Lento", not Acme; nothing was learned from it.',
            True,
        ),
    ],
)
async def test_a_failed_source_keeps_the_design_system_and_is_recorded(
    repo: JsonBrandRepository, ref: str, error: str, paid: bool
) -> None:
    await run(repo, GUIDE)
    events = await run(repo, NewSource('document', ref, b'%PDF'))
    failed = next(e for e in events if isinstance(e, SourceFailed))
    assert failed.error == error
    assert (failed.cost.input_tokens > 0) is paid
    brand = saved(repo)
    assert brand.design_system.colours['primary'].value.hex == '#c8102e'
    assert [(s.ref, s.status, s.error) for s in brand.sources] == [
        ('guide.pdf', 'learned', None),
        (ref, 'failed', error),
    ]
    assert events[-1].failed == 1
    logged = [(e.ref, e.outcome, e.cost) for e in cost_log(repo).entries(brand_id='acme')]
    assert logged == [('guide.pdf', 'learned', ANY), (ref, 'failed', failed.cost)]


async def test_relearning_a_source_replaces_its_record_and_reports_no_change(
    repo: JsonBrandRepository,
) -> None:
    await run(repo, GUIDE)
    events = await run(repo, GUIDE)
    assert next(e for e in events if isinstance(e, SourceLearned)).changed == []
    assert [s.ref for s in saved(repo).sources] == ['guide.pdf']


async def test_one_run_per_brand_at_a_time(repo: JsonBrandRepository) -> None:
    events = learn('acme', [NewSource('document', 'past-email.html', b'x')], repo, cost_log(repo))
    first = await anext(events)
    assert isinstance(first, SourceStarted) and is_learning('acme')
    with pytest.raises(LearningBusyError):
        await anext(learn('acme', [], repo, cost_log(repo)))
    async for _ in events:
        pass
    assert not is_learning('acme')


async def test_a_source_cancelled_mid_model_still_logs_its_cost(
    repo: JsonBrandRepository,
) -> None:
    asking = asyncio.Event()

    async def client() -> None:
        async for event in learn(
            'acme', [NewSource('document', 'slow.pdf', b'x')], repo, cost_log(repo)
        ):
            if isinstance(event, Step) and event.message.startswith('Asking'):
                asking.set()

    task = asyncio.create_task(client())
    await asking.wait()
    await asyncio.sleep(0.05)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert [(e.ref, e.outcome) for e in cost_log(repo).entries()] == [('slow.pdf', 'failed')]
    assert not is_learning('acme')


async def test_unknown_brand(repo: JsonBrandRepository) -> None:
    with pytest.raises(KeyError):
        await anext(learn('nope', [], repo, cost_log(repo)))


async def test_client_leaving_right_after_a_source_keeps_it(repo: JsonBrandRepository) -> None:
    events = learn('acme', [GUIDE], repo, cost_log(repo))
    async for event in events:
        if isinstance(event, SourceLearned):
            break
    await events.aclose()
    assert [s.status for s in saved(repo).sources] == ['learned']
    assert not is_learning('acme')


async def test_corrections_survive_learning(repo: JsonBrandRepository) -> None:
    corrected = extraction(colours={'primary': colour('#00ff00')})
    repo.save(merge(saved(repo), corrected, 'correction', NOW))
    await run(repo, GUIDE)
    assert saved(repo).design_system.colours['primary'].source == 'correction'


@pytest.mark.parametrize(
    ('error', 'message'),
    [
        (ReadError('"a.pdf" is empty.'), '"a.pdf" is empty.'),
        (UserError('Set the OPENROUTER_API_KEY environment variable'), 'not set up'),
        (UsageLimitExceeded('output_tokens_limit'), 'token budget'),
        (UnexpectedModelBehavior('bad'), 'even after a retry'),
        (ModelHTTPError(402, 'openai/gpt-6-luna'), 'refused the request (402)'),
        (ModelHTTPError(503, 'openai/gpt-6-luna'), 'failed (ModelHTTPError); try again'),
        (ModelAPIError('openai/gpt-6-luna', 'reset'), 'failed (ModelAPIError); try again'),
        (ValueError('/tmp/secret/path'), 'see the server log'),
    ],
)
def test_failure_messages_are_for_the_user(error: Exception, message: str) -> None:
    assert message in service.failure_message(error)
    assert '/tmp' not in service.failure_message(error)
