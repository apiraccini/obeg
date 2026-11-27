from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic_ai import ModelResponse, TextPart
from pydantic_ai.messages import ModelResponseState
from pydantic_ai.usage import RequestUsage

from app.config import get_cost_log
from app.domain.cost import Cost, CostEntry
from app.main import app
from app.storage.costs import CostLog

AT = datetime(2026, 11, 26, 12, tzinfo=UTC)


def entry(brand_id: str, kind: str, session_id: str | None, dollars: float) -> CostEntry:
    return CostEntry.model_validate(
        {
            'at': AT,
            'kind': kind,
            'brand_id': brand_id,
            'session_id': session_id,
            'ref': 'x',
            'outcome': 'learned' if kind == 'source' else 'completed',
            'model': 'test',
            'cost': Cost(input_tokens=10, output_tokens=2, dollars=dollars, seconds=1.5),
        }
    )


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    log = CostLog(tmp_path / 'data' / 'costs.jsonl')
    for e in [
        entry('acme', 'source', None, 0.25),
        entry('acme', 'turn', 's1', 0.5),
        entry('acme', 'turn', 's2', 1.0),
        entry('zed', 'source', None, 2.0),
    ]:
        log.append(e)
    app.dependency_overrides[get_cost_log] = lambda: log
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.mark.parametrize(
    ('params', 'count', 'dollars', 'seconds'),
    [
        ({}, 4, 3.75, 6.0),
        ({'brand_id': 'acme'}, 3, 1.75, 4.5),
        ({'brand_id': 'acme', 'kind': 'source'}, 1, 0.25, 1.5),
        ({'session_id': 's2'}, 1, 1.0, 1.5),
        ({'brand_id': 'nope'}, 0, 0.0, 0.0),
    ],
)
def test_costs_are_filtered_and_totalled(
    client: TestClient, params: dict[str, str], count: int, dollars: float, seconds: float
) -> None:
    report = client.get('/api/costs', params=params).json()
    assert len(report['entries']) == count
    assert (report['total']['dollars'], report['total']['seconds']) == (dollars, seconds)


@pytest.mark.parametrize('content', [None, '', '{"at": "2026-11-26T12:0'])
def test_a_missing_empty_or_torn_log_has_no_entries(tmp_path: Path, content: str | None) -> None:
    path = tmp_path / 'costs.jsonl'
    if content is not None:
        path.write_text(content)
    assert CostLog(path).entries() == []


@pytest.mark.parametrize(
    ('state', 'usage', 'lower_bound'),
    [
        ('complete', RequestUsage(input_tokens=10, output_tokens=2), False),
        ('interrupted', RequestUsage(input_tokens=10, output_tokens=2), False),
        ('interrupted', RequestUsage(), True),
    ],
)
def test_a_response_cut_before_its_usage_makes_the_cost_a_lower_bound(
    state: ModelResponseState, usage: RequestUsage, lower_bound: bool
) -> None:
    cut = ModelResponse(parts=[TextPart('Hi')], usage=usage, state=state)
    cost = Cost.of([ModelResponse(parts=[], usage=RequestUsage(input_tokens=5)), cut], 1)
    assert cost.lower_bound is lower_bound
    assert (cost + Cost()).lower_bound is lower_bound
