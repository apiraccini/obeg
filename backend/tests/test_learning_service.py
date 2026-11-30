"""Setup Turns end to end with a scripted model, readers replaced (no network, no paid calls)."""

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from pydantic_ai import BinaryContent, TextPart, ToolCallPart, ToolReturnPart, UserPromptPart
from pydantic_ai.models.function import FunctionModel

from app.config import Settings
from app.learning.agent import learning_agent
from app.learning.events import (
    DesignSystemChanged,
    SetupDone,
    SetupEvent,
    SetupFailed,
    Step,
    TextDelta,
)
from app.learning.service import (
    NewSource,
    is_learning,
    stop_learning,
    take_setup_turn,
)
from app.runs.registry import RunBusyError
from app.storage.brand_files import BrandFiles
from app.storage.brands import JsonBrandRepository
from app.storage.costs import CostLog
from tests.helpers import HOME, LOGO, Script, colour, fake_learning_io, new_brand

pytestmark = pytest.mark.anyio

WEBSITE = NewSource(kind='website', ref=HOME)
GUIDE = NewSource(kind='brand_guideline', ref='guide.pdf', data=b'%PDF')

VIEW = ToolCallPart('view_page', {'url': HOME})
READ = ToolCallPart('read_document', {'name': 'guide.pdf', 'pages': [2]})
UPDATE = ToolCallPart(
    'update_design_system',
    {
        'colours': {'primary': colour('#c8102e') | {'ref': 'guide.pdf p.2'}},
        'theme': {'value': 'light', 'ref': HOME},
        'images': [
            {'url': LOGO, 'label': 'logo', 'alt_text': 'Acme', 'ref': HOME, 'is_logo': True},
            {'selector': 'svg', 'label': 'mark', 'alt_text': 'Acme', 'ref': HOME},
        ],
    },
)


class Store:
    def __init__(self, root: Path) -> None:
        self.brands = JsonBrandRepository(root / 'brands')
        self.brands.save(new_brand())
        self.files = BrandFiles(self.brands)
        self.costs = CostLog(root / 'costs.jsonl')

    async def turn(
        self, script: Script, sources: list[NewSource], message: str = '', stop_after: str = ''
    ) -> list[SetupEvent]:
        found: list[SetupEvent] = []
        with learning_agent.override(model=script.model()):
            events = take_setup_turn(
                'acme', sources, message, 'u1', self.brands, self.files, self.costs
            )
            async for event in events:
                found.append(event)
                if isinstance(event, Step) and stop_after and event.label.startswith(stop_after):
                    assert stop_learning('acme')
        return found


@pytest.fixture
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Store:
    fake_learning_io(monkeypatch)
    return Store(tmp_path)


async def test_a_learn_turn_streams_steps_and_saves_the_brand(store: Store) -> None:
    script = Script([VIEW, READ], [UPDATE], [TextPart('Learned the red.')])
    events = await store.turn(script, [WEBSITE, GUIDE])

    assert [e.label for e in events if isinstance(e, Step)] == [
        f'Viewing {HOME}',
        'Reading "guide.pdf" p. 2',
        'Updating the Design system',
    ]
    [changed] = [e for e in events if isinstance(e, DesignSystemChanged)]
    assert changed.brand.design_system.colours['primary'].ref == 'guide.pdf p.2'
    assert ''.join(e.text for e in events if isinstance(e, TextDelta)) == 'Learned the red.'
    done = events[-1]
    assert isinstance(done, SetupDone)
    assert done.turn.status == 'completed'
    assert done.turn.changed[:3] == ['details.website_url', 'theme', 'colours.primary']
    assert 'logo' in done.turn.changed

    saved = store.brands.get('acme')
    assert saved == done.brand
    assert [(s.ref, s.status, s.pages) for s in saved.sources] == [
        (HOME, 'learned', None),
        ('guide.pdf', 'learned', 2),
    ]
    assert [i.origin for i in saved.images] == ['website', 'crop']
    assert store.files.image('acme', saved.images[1].id) == b'crop-png'
    assert store.files.source('acme', 'guide.pdf') == b'%PDF'

    [turn] = store.files.setup_chat('acme').turns
    assert (turn.user_id, turn.sources, turn.reply) == (
        'u1',
        [HOME, 'guide.pdf'],
        'Learned the red.',
    )
    assert not any(
        isinstance(c, BinaryContent)
        for m in turn.messages
        for p in m.parts
        if isinstance(p, UserPromptPart)
        for c in p.content
    )
    [entry] = store.costs.entries(brand_id='acme', kind='setup')
    assert (entry.ref, entry.outcome) == (turn.id, 'completed')


async def test_a_chat_turn_sees_past_turns_compacted_and_corrects(store: Store) -> None:
    await store.turn(Script([VIEW], [TextPart('Done.')]), [WEBSITE])
    correction = ToolCallPart('update_design_system', {'theme': {'value': 'dark', 'ref': 'you'}})
    script = Script([correction], [TextPart('Dark now.')])
    events = await store.turn(script, [], message='Make it dark')

    first_request = script.requests[0]
    returns = [p for m in first_request for p in m.parts if isinstance(p, ToolReturnPart)]
    assert [r.content for r in returns] == ['ok']
    images = [
        c
        for m in first_request
        for p in m.parts
        if isinstance(p, UserPromptPart)
        for c in p.content
        if not isinstance(c, str)
    ]
    assert images == []
    last = first_request[-1].parts[-1]
    assert isinstance(last, UserPromptPart) and last.content == 'Make it dark'
    assert f'Website {HOME} (learned before)' in (script.instructions[0] or '')
    done = events[-1]
    assert isinstance(done, SetupDone)
    assert done.brand.design_system.theme and (
        done.brand.design_system.theme.source,
        done.brand.design_system.theme.ref,
    ) == ('correction', 'you')


@pytest.mark.parametrize(
    ('sources', 'failed'),
    [
        ([WEBSITE], {HOME: 'The agent did not read it; ask it to in the chat.'}),
        (
            [NewSource(kind='document', ref='bad.pdf', data=b'%PDF')],
            {'bad.pdf': 'Could not read "bad.pdf"; the file may be damaged.'},
        ),
    ],
    ids=['unread', 'unreadable'],
)
async def test_new_sources_not_read_are_marked_failed(
    store: Store, sources: list[NewSource], failed: dict[str, str]
) -> None:
    events = await store.turn(Script([TextPart('Nothing to see.')]), sources)
    saved = store.brands.get('acme')
    assert saved and {s.ref: s.error for s in saved.sources} == failed
    assert all(s.status == 'failed' for s in saved.sources)
    if sources[0].data:
        assert isinstance(events[0], Step) and events[0].label.startswith(
            'Could not read "bad.pdf"'
        )


async def test_a_turn_over_budget_fails_and_rolls_back(
    store: Store, monkeypatch: pytest.MonkeyPatch, settings: Settings
) -> None:
    monkeypatch.setattr(settings, 'learning_request_limit', 2)
    events = await store.turn(Script([VIEW], [UPDATE], [TextPart('never')]), [WEBSITE])
    failed = events[-1]
    assert isinstance(failed, SetupFailed)
    assert failed.message.startswith('The agent used up its limit')
    assert failed.brand.design_system == new_brand().design_system
    saved = store.brands.get('acme')
    assert saved and saved.images == [] and saved.design_system == new_brand().design_system
    assert [(s.status, s.error) for s in saved.sources] == [('failed', failed.message)]
    assert list((store.brands.folder('acme') / 'images').glob('*')) == []
    [turn] = store.files.setup_chat('acme').turns
    assert (turn.status, turn.error, turn.changed) == ('failed', failed.message, [])


async def test_a_stopped_turn_rolls_back_and_keeps_the_chat(store: Store) -> None:
    script = Script([VIEW], [UPDATE], [TextPart('never')], delay=0.01)
    events = await store.turn(script, [WEBSITE], stop_after='Updating')
    done = events[-1]
    assert isinstance(done, SetupDone) and done.turn.status == 'stopped'
    saved = store.brands.get('acme')
    assert saved == new_brand()
    [turn] = store.files.setup_chat('acme').turns
    assert 'discarded' in str(turn.messages[-1].parts[0])
    assert not is_learning('acme')


async def test_one_turn_at_a_time_and_unknown_brands(store: Store) -> None:
    started = asyncio.Event()
    release = asyncio.Event()

    async def slow(messages: Any, info: Any) -> AsyncIterator[str]:
        started.set()
        await release.wait()
        yield 'ok'

    async def first_turn() -> list[SetupEvent]:
        turn = take_setup_turn('acme', [], 'hi', None, store.brands, store.files, store.costs)
        return [event async for event in turn]

    with learning_agent.override(model=FunctionModel(stream_function=slow)):
        task = asyncio.create_task(first_turn())
        await started.wait()
        assert is_learning('acme')
        with pytest.raises(RunBusyError):
            await anext(
                take_setup_turn('acme', [], 'hi', None, store.brands, store.files, store.costs)
            )
        release.set()
        assert isinstance((await task)[-1], SetupDone)
    with pytest.raises(KeyError):
        await anext(take_setup_turn('nope', [], 'hi', None, store.brands, store.files, store.costs))
    assert not stop_learning('acme')
