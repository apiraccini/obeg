"""The Brands API over HTTP, with readers and the model replaced: no network, no paid calls."""

import json
from collections.abc import AsyncGenerator, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic_ai import TextPart, ToolCallPart

from app.api import brands, deps
from app.api.deps import BRAND_BUSY
from app.learning.agent import learning_agent
from app.learning.service import is_learning
from app.main import app
from app.runs.registry import RunBusyError
from app.storage.brand_files import BrandFiles
from app.storage.brands import JsonBrandRepository
from app.storage.costs import CostLog
from app.storage.stores import get_brand_files, get_brands, get_cost_log
from tests.helpers import HOME, Script, fake_learning_io

PDF = ('guide.pdf', b'%PDF', 'application/pdf')
SIX_FILES = [('files', (f'{i}.pdf', b'%PDF', '')) for i in range(6)]
STOPPED = 'Learning stopped unexpectedly; see the server log.'


@pytest.fixture
def repo(tmp_path: Path) -> JsonBrandRepository:
    return JsonBrandRepository(tmp_path)


@pytest.fixture
def client(repo: JsonBrandRepository, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    fake_learning_io(monkeypatch)
    script = Script(
        [ToolCallPart('view_page', {'url': HOME})],
        [ToolCallPart('update_design_system', {'theme': {'value': 'dark', 'ref': HOME}})],
        [TextPart('Dark.')],
    )
    app.dependency_overrides[get_brands] = lambda: repo
    app.dependency_overrides[get_brand_files] = lambda: BrandFiles(repo)
    app.dependency_overrides[get_cost_log] = lambda: CostLog(repo.root / 'costs.jsonl')
    with learning_agent.override(model=script.model()), TestClient(app) as client:
        client.post('/api/brands', json={'name': 'Acme'})
        yield client
    app.dependency_overrides.clear()


def events(body: str) -> list[tuple[str, dict[str, Any]]]:
    """(event name, data) of each SSE message."""
    parsed = []
    for block in body.strip().split('\n\n'):
        fields = dict(line.split(': ', 1) for line in block.splitlines() if ': ' in line)
        if 'event' in fields:
            parsed.append((fields['event'], json.loads(fields['data'])))
    return parsed


def test_create_list_and_get(client: TestClient) -> None:
    first = client.post('/api/brands', json={'name': 'Gamer Advantage'})
    second = client.post('/api/brands', json={'name': ' Gamer  advantage!'})
    assert first.status_code == 201
    assert (first.json()['id'], second.json()['id']) == ('gamer-advantage', 'gamer-advantage-2')
    assert second.json()['name'] == 'Gamer  advantage!'
    listed = {b['id'] for b in client.get('/api/brands').json()}
    assert listed == {'acme', 'gamer-advantage', 'gamer-advantage-2'}
    assert client.get('/api/brands/gamer-advantage').json()['name'] == 'Gamer Advantage'


@pytest.mark.parametrize(
    ('request_', 'status'),
    [
        ({'method': 'GET', 'url': '/api/brands/nope'}, 404),
        ({'method': 'POST', 'url': '/api/brands', 'json': {'name': '  '}}, 422),
        ({'method': 'POST', 'url': '/api/brands', 'json': {'name': 'x' * 81}}, 422),
    ],
)
def test_brand_requests_refused(client: TestClient, request_: dict[str, Any], status: int) -> None:
    assert client.request(**request_).status_code == status


def test_learn_streams_a_setup_turn_and_saves(client: TestClient) -> None:
    response = client.post(
        '/api/brands/acme/learn',
        data={'url': 'acme.test/', 'guidelines': ['guide.pdf']},
        files=[('files', PDF)],
    )
    assert response.status_code == 200
    assert response.headers['content-type'].startswith('text/event-stream')
    stream = events(response.text)
    assert [name for name, _ in stream] == ['step', 'step', 'design_system', 'text', 'done']
    done = stream[-1][1]
    assert done['brand']['design_system']['theme']['source'] == 'website'
    saved = client.get('/api/brands/acme').json()
    assert [(s['ref'], s['status']) for s in saved['sources']] == [
        ('https://acme.test/', 'learned'),
        ('guide.pdf', 'failed'),
    ]
    [turn] = client.get('/api/brands/acme/setup').json()
    assert (turn['user_id'], turn['reply'], turn['status']) == ('demo', 'Dark.', 'completed')
    assert 'messages' not in turn
    report = client.get('/api/costs', params={'brand_id': 'acme', 'kind': 'setup'}).json()
    assert [e['ref'] for e in report['entries']] == [turn['id']]


def test_cropped_images_are_served(client: TestClient, repo: JsonBrandRepository) -> None:
    BrandFiles(repo).save_image('acme', 'img-0000abcd', b'png')
    image = client.get('/api/brands/acme/images/img-0000abcd.png')
    assert (image.status_code, image.content) == (200, b'png')
    assert image.headers['content-type'] == 'image/png'
    for missing in ('img-0000ffff', 'logo', 'IMG-0000ABCD'):
        assert client.get(f'/api/brands/acme/images/{missing}.png').status_code == 404


def test_stop_without_a_running_turn_conflicts(client: TestClient) -> None:
    assert client.post('/api/brands/acme/learn/stop').status_code == 409
    assert client.post('/api/brands/nope/learn/stop').status_code == 404


@pytest.mark.parametrize(
    ('url', 'data', 'files', 'status', 'detail'),
    [
        ('nope', {'url': 'x.test'}, [], 404, 'No Brand "nope".'),
        ('acme', {'url': ' '}, [], 422, 'Give a website URL, upload a document or write'),
        ('acme', {'message': 'x' * 4001}, [], 422, 'Messages are up to 4000 characters.'),
        ('acme', {}, SIX_FILES, 422, 'Up to 5 files.'),
        ('acme', {}, [('files', PDF), ('files', PDF)], 422, 'Two files have the same name.'),
        ('acme', {'guidelines': ['b.pdf']}, [('files', PDF)], 422, 'No uploaded file is named'),
        ('acme', {'url': 'ftp://acme.test'}, [], 422, '"ftp://acme.test" is not a website'),
        ('acme', {}, [('files', ('a.zip', b'PK', ''))], 422, '"a.zip" is not a supported'),
        (
            'acme',
            {},
            [('files', ('big.pdf', b'%' * 20_000_001, ''))],
            422,
            '"big.pdf" is too large',
        ),
    ],
)
def test_learn_refuses_bad_requests(
    client: TestClient, url: str, data: dict[str, Any], files: list[Any], status: int, detail: str
) -> None:
    response = client.post(f'/api/brands/{url}/learn', data=data, files=files)
    assert response.status_code == status
    assert response.json()['detail'].startswith(detail)


def test_learn_refuses_a_second_run(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(deps, 'is_learning', lambda brand_id: True)
    response = client.post('/api/brands/acme/learn', data={'url': 'acme.test'})
    assert (response.status_code, response.json()['detail']) == (409, BRAND_BUSY)


def test_a_run_started_meanwhile_becomes_an_error_event(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def busy(*args: object) -> AsyncGenerator[Any]:
        raise RunBusyError('acme')
        yield

    monkeypatch.setattr(brands, 'take_setup_turn', busy)
    stream = events(client.post('/api/brands/acme/learn', data={'url': 'acme.test'}).text)
    assert stream == [('error', {'message': BRAND_BUSY})]


def test_a_failure_mid_stream_becomes_an_error_event_and_frees_the_brand(
    client: TestClient, repo: JsonBrandRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken_update(brand_id: str, change: object) -> None:
        raise OSError('disk full')

    monkeypatch.setattr(repo, 'update', broken_update)
    stream = events(client.post('/api/brands/acme/learn', data={'url': 'acme.test'}).text)
    assert stream[-1] == ('error', {'message': STOPPED})
    assert not is_learning('acme')
