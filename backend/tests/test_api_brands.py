"""The Brands API over HTTP, with readers and the model replaced: no network, no paid calls."""

import json
from collections.abc import AsyncGenerator, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic_ai import ModelMessage, ModelResponse, ToolCallPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from app.api import brands
from app.config import get_brands, get_cost_log
from app.learning import service
from app.learning.extraction import extraction_agent
from app.learning.service import LearningBusyError, NewSource, is_learning
from app.main import app
from app.readers.document import DocumentReading
from app.readers.styles import StyleHints
from app.storage.brands import JsonBrandRepository
from app.storage.costs import CostLog
from tests.helpers import colour, extraction_args

PDF = ('guide.pdf', b'%PDF', 'application/pdf')
SIX_FILES = [('files', (f'{i}.pdf', b'%PDF', '')) for i in range(6)]
STOPPED = 'Learning stopped unexpectedly; see the server log.'


@pytest.fixture
def repo(tmp_path: Path) -> JsonBrandRepository:
    return JsonBrandRepository(tmp_path)


@pytest.fixture
def client(repo: JsonBrandRepository, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    async def read(source: NewSource, http: httpx.AsyncClient) -> DocumentReading:
        return DocumentReading(name=source.ref, text='', screenshots=[], styles=StyleHints())

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        args = extraction_args(colours={'primary': colour('#c8102e')}, notes='Red.')
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, args)])

    monkeypatch.setattr(service, 'read', read)
    app.dependency_overrides[get_brands] = lambda: repo
    app.dependency_overrides[get_cost_log] = lambda: CostLog(repo.root / 'costs.jsonl')
    with extraction_agent.override(model=FunctionModel(respond)), TestClient(app) as client:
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


def test_learn_streams_progress_and_saves(client: TestClient) -> None:
    response = client.post(
        '/api/brands/acme/learn',
        data={'url': 'acme.test/', 'guidelines': ['guide.pdf']},
        files=[('files', PDF), ('files', ('email.html', b'<p>Hi</p>', 'text/html'))],
    )
    assert response.status_code == 200
    assert response.headers['content-type'].startswith('text/event-stream')
    stream = events(response.text)
    started = [(d['ref'], d['kind']) for name, d in stream if name == 'source_started']
    assert started == [
        ('email.html', 'document'),
        ('https://acme.test/', 'website'),
        ('guide.pdf', 'brand_guideline'),
    ]
    name, done = stream[-1]
    assert (name, done['learned'], done['failed']) == ('done', 3, 0)
    assert done['brand']['design_system']['colours']['primary']['source'] == 'brand_guideline'
    saved = client.get('/api/brands/acme').json()
    assert [s['ref'] for s in saved['sources']] == [ref for ref, _ in started]
    report = client.get('/api/costs', params={'brand_id': 'acme', 'kind': 'source'}).json()
    assert [e['ref'] for e in report['entries']] == [ref for ref, _ in started]
    assert report['total']['input_tokens'] == done['cost']['input_tokens'] > 0


@pytest.mark.parametrize(
    ('url', 'data', 'files', 'status', 'detail'),
    [
        ('nope', {'url': 'x.test'}, [], 404, 'No Brand "nope".'),
        ('acme', {'url': ' '}, [], 422, 'Give a website URL or upload a document.'),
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
    monkeypatch.setattr(brands, 'is_learning', lambda brand_id: True)
    response = client.post('/api/brands/acme/learn', data={'url': 'acme.test'})
    assert (response.status_code, response.json()['detail']) == (409, brands.BUSY)


def test_a_run_started_meanwhile_becomes_an_error_event(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def busy(*args: object) -> AsyncGenerator[Any]:
        raise LearningBusyError('acme')
        yield

    monkeypatch.setattr(brands, 'learn', busy)
    stream = events(client.post('/api/brands/acme/learn', data={'url': 'acme.test'}).text)
    assert stream == [('error', {'message': brands.BUSY})]


def test_a_failure_mid_stream_becomes_an_error_event_and_frees_the_brand(
    client: TestClient, repo: JsonBrandRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken_save(brand: object) -> None:
        raise OSError('disk full')

    monkeypatch.setattr(repo, 'save', broken_save)
    stream = events(client.post('/api/brands/acme/learn', data={'url': 'acme.test'}).text)
    assert stream[-1] == ('error', {'message': STOPPED})
    assert not is_learning('acme')
