from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.storage.stores import get_users
from app.storage.users import JsonUserRepository


@pytest.fixture
def client(users: JsonUserRepository) -> Iterator[TestClient]:
    app.dependency_overrides[get_users] = lambda: users
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def test_demo_always_exists_and_users_list_by_name(client: TestClient) -> None:
    assert client.post('/api/users', json={'name': '  ada lovelace '}).json()['id'] == (
        'ada-lovelace'
    )
    assert [(u['id'], u['name']) for u in client.get('/api/users').json()] == [
        ('ada-lovelace', 'ada lovelace'),
        ('bea', 'Bea'),
        ('demo', 'Demo'),
    ]


@pytest.mark.parametrize(
    ('name', 'status'),
    [('BEA', 409), ('demo', 409), ('', 422), ('x' * 41, 422), ('!!', 201)],
)
def test_new_user_names_are_checked(client: TestClient, name: str, status: int) -> None:
    assert client.post('/api/users', json={'name': name}).status_code == status


def test_a_user_survives_a_restart_and_demo_is_not_rewritten(tmp_path: Path) -> None:
    first = JsonUserRepository(tmp_path)
    first.create('Bea')
    again = JsonUserRepository(tmp_path)
    assert again.all() == first.all()


@pytest.mark.parametrize('user_id', ['ghost', '../demo', 'Demo'])
def test_unknown_or_unsafe_user_ids_read_as_none(tmp_path: Path, user_id: str) -> None:
    assert JsonUserRepository(tmp_path).get(user_id) is None
