import json
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError
from pydantic_ai import ModelRequest, ModelResponse, TextPart, ToolCallPart, UserPromptPart

from app.domain.email import Email, Section
from app.domain.session import Revision, Session, Turn
from app.storage.sessions import JsonSessionRepository
from tests.helpers import NOW, VALID, section


@pytest.mark.parametrize('kind', VALID)
def test_each_kind_takes_its_fields(kind: str) -> None:
    assert section(kind).fields == VALID[kind]


@pytest.mark.parametrize(
    ('kind', 'fields'),
    [
        ('button', VALID['hero']),
        ('hero', {**VALID['hero'], 'extra': 1}),
        ('text', {**VALID['text'], 'align': 'right'}),
        ('image', {'link_url': None, 'caption': None}),
        ('button', {**VALID['button'], 'url': 'javascript:alert(1)'}),
    ],
)
def test_fields_that_do_not_fit_the_kind_are_refused(kind: str, fields: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        Section.model_validate({'id': 's', 'kind': kind, 'rationale': 'r', 'fields': fields})


def test_subject_and_preheader_are_not_in_the_body() -> None:
    email = Email(sections=[section('subject', 'a'), section('hero', 'b'), section('text', 'c')])
    assert [s.id for s in email.body] == ['b', 'c']
    assert email.section('subject') == email.sections[0]
    assert email.section('preheader') is None


@pytest.mark.parametrize(
    'kinds_and_ids',
    [[('hero', 'a'), ('text', 'a')], [('subject', 'a'), ('subject', 'b')]],
)
def test_an_email_refuses_duplicate_ids_and_a_second_subject(
    kinds_and_ids: list[tuple[str, str]],
) -> None:
    with pytest.raises(ValidationError):
        Email(sections=[section(kind, section_id) for kind, section_id in kinds_and_ids])


def test_a_session_with_an_unsafe_id_is_not_saved(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match='Not a Session id'):
        JsonSessionRepository(tmp_path).save(new_session('../x', 'acme'))


def new_session(session_id: str, brand_id: str, minutes: int = 0) -> Session:
    return Session(id=session_id, brand_id=brand_id, created_at=NOW + timedelta(minutes=minutes))


def test_a_session_round_trips_with_its_model_messages(tmp_path: Path) -> None:
    repo = JsonSessionRepository(tmp_path)
    messages = [
        ModelRequest(parts=[UserPromptPart('A spring sale email')]),
        ModelResponse(parts=[TextPart('On it.'), ToolCallPart('write_section', {'kind': 'hero'})]),
    ]
    turn = Turn(
        id='t1', started_at=NOW, message='A spring sale email', status='completed', revision=1
    )
    session = new_session(repo.new_id(), 'acme').model_copy(
        update={
            'turns': [turn.model_copy(update={'messages': messages})],
            'revisions': [
                Revision(
                    number=1,
                    turn_id='t1',
                    created_at=NOW,
                    email=Email(sections=[section('hero')]),
                    look='abc123',
                )
            ],
        }
    )
    repo.save(session)
    loaded = repo.get(session.id)
    assert loaded == session
    assert loaded.current is not None and loaded.current.number == 1
    assert list(tmp_path.iterdir()) == [tmp_path / f'{session.id}.json']


@pytest.mark.parametrize('session_id', ['0123456789ab', '../brands/acme', 'nope'])
def test_unknown_or_unsafe_ids_are_not_found(tmp_path: Path, session_id: str) -> None:
    assert JsonSessionRepository(tmp_path).get(session_id) is None


def test_sessions_are_listed_per_brand_and_user_newest_first(tmp_path: Path) -> None:
    repo = JsonSessionRepository(tmp_path)
    for session in [
        new_session('aaaaaaaaaaaa', 'acme', 0),
        new_session('bbbbbbbbbbbb', 'acme', 5),
        new_session('cccccccccccc', 'zed', 9),
        new_session('dddddddddddd', 'acme', 7).model_copy(update={'user_id': 'bea'}),
    ]:
        repo.save(session)
    assert [s.id for s in repo.for_brand('acme', 'demo')] == ['bbbbbbbbbbbb', 'aaaaaaaaaaaa']
    assert [s.id for s in repo.for_brand('acme', 'bea')] == ['dddddddddddd']
    assert repo.for_brand('nope', 'demo') == []


def test_a_session_saved_before_users_belongs_to_demo(tmp_path: Path) -> None:
    legacy = new_session('aaaaaaaaaaaa', 'acme').model_dump(mode='json', exclude={'user_id'})
    (tmp_path / 'aaaaaaaaaaaa.json').write_text(json.dumps(legacy))
    session = JsonSessionRepository(tmp_path).get('aaaaaaaaaaaa')
    assert session is not None and session.user_id == 'demo'


def test_update_changes_the_stored_session(tmp_path: Path) -> None:
    repo = JsonSessionRepository(tmp_path)
    repo.save(new_session('aaaaaaaaaaaa', 'acme'))
    updated = repo.update('aaaaaaaaaaaa', lambda s: s.model_copy(update={'title': 'Spring'}))
    assert repo.get('aaaaaaaaaaaa') == updated
    assert updated.title == 'Spring'
    with pytest.raises(KeyError):
        repo.update('bbbbbbbbbbbb', lambda s: s)
