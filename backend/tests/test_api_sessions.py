"""Sessions and Turns over HTTP, with a scripted model: no network, no paid calls."""

import json
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic_ai import TextPart, ToolCallPart, UserPromptPart

from app.api import sessions as sessions_api
from app.config import Settings
from app.main import app
from app.runs.messages import TURN_CONTEXT
from app.runs.prompts import PROMPTS
from app.storage.brands import JsonBrandRepository
from app.storage.costs import CostLog
from app.storage.sessions import JsonSessionRepository
from app.storage.stores import get_brands, get_cost_log, get_sessions, get_users
from app.storage.users import JsonUserRepository
from app.studio import agent
from app.studio.agent import studio_agent
from tests.helpers import VALID, Script, learned_brand, style, write

FIRST_EMAIL: list[list[TextPart | ToolCallPart]] = [
    [TextPart('Building it.'), write('subject', 'subject')],
    [write('hero', 'hero', image_id=None)],
    [write('text', 'intro')],
    [TextPart('Done; send me the [CODE].')],
]


@pytest.fixture
def client(
    stores: tuple[JsonBrandRepository, JsonSessionRepository, CostLog],
    users: JsonUserRepository,
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
) -> Iterator[TestClient]:
    brands, sessions, costs = stores
    monkeypatch.setattr(settings, 'preview_render_interval_seconds', 0)
    app.dependency_overrides[get_brands] = lambda: brands
    app.dependency_overrides[get_sessions] = lambda: sessions
    app.dependency_overrides[get_cost_log] = lambda: costs
    app.dependency_overrides[get_users] = lambda: users
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def events(body: str) -> list[tuple[str, dict[str, Any]]]:
    parsed = []
    for block in body.strip().split('\n\n'):
        fields = dict(line.split(': ', 1) for line in block.splitlines() if ': ' in line)
        if 'event' in fields:
            parsed.append((fields['event'], json.loads(fields['data'])))
    return parsed


def new_session(client: TestClient, brand_id: str = 'acme', user: str | None = None) -> str:
    headers = {'x-obeg-user': user} if user else {}
    return client.post(f'/api/brands/{brand_id}/sessions', headers=headers).json()['id']


def turn(client: TestClient, session_id: str, script: Script, **body: Any) -> list[tuple[str, Any]]:
    with studio_agent.override(model=script.model()):
        response = client.post(
            f'/api/sessions/{session_id}/turns', json={'message': 'A spring email'} | body
        )
    assert response.status_code == 200, response.text
    return events(response.text)


def test_a_first_email_streams_into_the_preview_and_is_saved(
    client: TestClient, stores: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fake_screenshot(html: str) -> bytes:
        return b'png'

    monkeypatch.setattr(agent, 'screenshot', fake_screenshot)
    session_id = new_session(client)
    script = Script(*FIRST_EMAIL[:-1], [ToolCallPart('view_email', {})], FIRST_EMAIL[-1])
    stream = turn(client, session_id, script)
    assert ('inspecting', {'type': 'inspecting'}) in stream
    names = [name for name, _ in stream]
    assert names[0] == 'text' and names[-1] == 'done'
    streaming = [d for name, d in stream if name == 'section_streaming']
    assert {d['section_id'] for d in streaming} == {'subject', 'hero', 'intro'}
    assert any('data-section-id="hero"' in d['html'] for d in streaming)
    applied = [(d['section_id'], d['order']) for name, d in stream if name == 'section_applied']
    assert applied == [('subject', []), ('hero', ['hero']), ('intro', ['hero', 'intro'])]
    done = stream[-1][1]
    assert (done['revision'], done['title'], done['turn']['status']) == (
        1,
        'A spring email',
        'completed',
    )
    assert done['turn']['reply'] == 'Building it.\n\nDone; send me the [CODE].'
    assert done['turn']['cost']['seconds_to_first_section'] is not None

    view = client.get(f'/api/sessions/{session_id}').json()
    assert [s['id'] for s in view['current']['email']['sections']] == ['subject', 'hero', 'intro']
    assert 'data-section-id="hero"' in view['preview_html']
    assert 'messages' not in view['turns'][0]
    download = client.get(f'/api/sessions/{session_id}/email.html')
    assert 'attachment' in download.headers['content-disposition']
    assert '{{unsubscribe_url}}' in download.text and 'data-section-id' not in download.text
    _, sessions, costs = stores
    saved = sessions.get(session_id)
    assert saved is not None
    prompts = [
        p.content
        for m in saved.turns[0].messages
        for p in m.parts
        if isinstance(p, UserPromptPart) and not isinstance(p.content, str)
    ]
    assert prompts and all('[screenshot]' in content for content in prompts)
    assert TURN_CONTEXT not in str(saved.turns[0].messages)
    [entry] = costs.entries(session_id=session_id)
    assert (entry.kind, entry.outcome, entry.ref) == ('turn', 'completed', done['turn']['id'])
    assert [s['id'] for s in client.get('/api/brands/acme/sessions').json()] == [session_id]


def test_a_follow_up_with_comments_builds_on_the_last_revision(client: TestClient) -> None:
    session_id = new_session(client)
    turn(client, session_id, Script(*FIRST_EMAIL))
    script = Script(
        [write('hero', 'hero', headline='Shorter', image_id=None)], [TextPart('Shortened.')]
    )
    comments = [{'section_id': 'hero', 'text': 'shorter headline'}]
    stream = turn(client, session_id, script, message='', comments=comments)
    assert stream[-1][1]['revision'] == 2
    sent = script.requests[0]
    [request] = sent[-1].parts
    assert isinstance(request, UserPromptPart)
    assert request.content[0] == 'Comments on Sections:\n- Section "hero": shorter headline'
    assert '"headline": "Run slow"' in script.turn_context()
    assert "'fields'" not in str(sent[1].parts)
    view = client.get(f'/api/sessions/{session_id}').json()
    hero = view['current']['email']['sections'][1]
    assert (view['current']['number'], hero['fields']['headline']) == (2, 'Shorter')
    assert view['title'] == 'A spring email'


def test_a_question_only_turn_makes_no_revision(client: TestClient) -> None:
    session_id = new_session(client)
    stream = turn(client, session_id, Script([TextPart('Which product?')]))
    assert stream[-1][1]['revision'] is None
    view = client.get(f'/api/sessions/{session_id}').json()
    assert view['current'] is None and '<html' in view['preview_html']
    assert client.get(f'/api/sessions/{session_id}/email.html').status_code == 404


def test_a_refused_call_restores_the_preview(client: TestClient) -> None:
    session_id = new_session(client)
    script = Script(
        [write('hero', 'bad', background='banana')], [write('hero', 'hero')], [TextPart('Ok.')]
    )
    stream = turn(client, session_id, script)
    assert (
        'section_removed',
        {'type': 'section_removed', 'section_id': 'bad', 'order': []},
    ) in stream


def test_a_failed_turn_is_rolled_back_costed_and_kept_out_of_the_history(
    client: TestClient, stores: Any
) -> None:
    session_id = new_session(client)
    turn(client, session_id, Script(*FIRST_EMAIL))
    bad = write('hero', 'hero', background='banana')
    stream = turn(
        client, session_id, Script([write('text', 'intro', body='New')], [bad], [bad], [bad])
    )
    name, error = stream[-1]
    assert (name, error['turn']['status']) == ('error', 'failed')
    assert 'kept failing the checks' in error['message']
    view = client.get(f'/api/sessions/{session_id}').json()
    assert view['current']['number'] == 1
    assert view['current']['email']['sections'][2]['fields']['body'] == VALID['text']['body']
    assert view['turns'][1]['error'] == error['message']
    _, sessions, costs = stores
    assert [e.outcome for e in costs.entries(session_id=session_id)] == ['completed', 'failed']
    saved = sessions.get(session_id)
    assert saved is not None and 'banana' in str(saved.turns[1].messages)

    after = Script([TextPart('Ok.')])
    turn(client, session_id, after)
    assert 'banana' not in str(after.requests[0])


def test_set_style_sends_the_whole_preview(client: TestClient) -> None:
    session_id = new_session(client)
    script = Script(
        [
            ToolCallPart(
                'set_style', {'style': style(theme='dark').model_dump(), 'rationale': 'Asked.'}
            )
        ],
        [TextPart('Dark.')],
    )
    stream = turn(client, session_id, script)
    [changed] = [d for name, d in stream if name == 'style']
    assert changed['rationale'] == 'Asked.' and '<html' in changed['html']


def test_a_changed_design_system_shows_in_the_download_and_is_mentioned_next_turn(
    client: TestClient, stores: Any
) -> None:
    session_id = new_session(client)
    turn(client, session_id, Script(*FIRST_EMAIL))
    brands, _, _ = stores
    brands.save(learned_brand(primary='#0000aa'))
    download = client.get(f'/api/sessions/{session_id}/email.html')
    assert '#0000aa' in download.text
    script = Script([TextPart('Noted.')])
    turn(client, session_id, script)
    assert PROMPTS.design_system_changed in script.turn_context()


@pytest.mark.parametrize(
    ('brand_id', 'body', 'status', 'detail'),
    [
        ('new', {'message': 'Hi'}, 409, sessions_api.NOT_LEARNED),
        ('acme', {'message': '   '}, 422, 'Write a message.'),
        ('acme', {'message': 'x' * 4001}, 422, 'Messages are up to 4000 characters.'),
        (
            'acme',
            {'message': '', 'comments': [{'section_id': 'hero', 'text': 'x' * 4001}]},
            422,
            'Comments are up to 4000 characters.',
        ),
    ],
)
def test_turns_are_refused_before_streaming(
    client: TestClient, brand_id: str, body: dict[str, Any], status: int, detail: str
) -> None:
    session_id = new_session(client, brand_id)
    response = client.post(f'/api/sessions/{session_id}/turns', json=body)
    assert (response.status_code, response.json()['detail']) == (status, detail)


def test_one_turn_at_a_time(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    session_id = new_session(client)
    monkeypatch.setattr(sessions_api, 'is_busy', lambda session_id: True)
    response = client.post(f'/api/sessions/{session_id}/turns', json={'message': 'Hi'})
    assert (response.status_code, response.json()['detail']) == (409, sessions_api.BUSY)


@pytest.mark.parametrize(
    ('method', 'url'),
    [
        ('GET', '/api/sessions/0123456789ab'),
        ('GET', '/api/sessions/nope/email.html'),
        ('POST', '/api/brands/nope/sessions'),
        ('GET', '/api/brands/nope/sessions'),
    ],
)
def test_unknown_sessions_and_brands_are_404(client: TestClient, method: str, url: str) -> None:
    assert client.request(method, url).status_code == 404


def test_a_memory_edit_streams_and_stays_on_the_turn(client: TestClient) -> None:
    session_id = new_session(client)
    script = Script(
        [ToolCallPart('edit_memory', {'old': 'Use emojis.', 'new': ''})],
        [ToolCallPart('edit_memory', {'old': '', 'new': 'No emojis.'})],
        [TextPart('Noted: no emojis from now on.')],
    )
    stream = turn(client, session_id, script, message='Remember: never use emojis')
    updated = [d for name, d in stream if name == 'memory_updated']
    assert updated == [
        {'type': 'memory_updated', 'edit': {'old': '', 'new': 'No emojis.'}, 'memory': 'No emojis.'}
    ]
    view = client.get(f'/api/sessions/{session_id}').json()
    assert view['turns'][0]['memory_edits'] == [{'old': '', 'new': 'No emojis.'}]
    assert client.get('/api/brands/acme/memory').json() == {'text': 'No emojis.', 'max_chars': 1500}


@pytest.mark.parametrize(
    ('text', 'status', 'saved'),
    [(' Short subjects. ', 200, 'Short subjects.'), ('x' * 1501, 422, '')],
)
def test_memory_can_be_written_directly(
    client: TestClient, text: str, status: int, saved: str
) -> None:
    response = client.put('/api/brands/acme/memory', json={'text': text})
    assert response.status_code == status
    assert client.get('/api/brands/acme/memory').json()['text'] == saved


def test_each_user_lists_only_their_own_sessions(client: TestClient) -> None:
    demo, bea = new_session(client), new_session(client, user='bea')
    listed = {
        user: [s['id'] for s in client.get('/api/brands/acme/sessions', headers=h).json()]
        for user, h in [('demo', {}), ('bea', {'x-obeg-user': 'bea'})]
    }
    assert listed == {'demo': [demo], 'bea': [bea]}
    assert client.get(f'/api/sessions/{bea}').json()['user_id'] == 'bea'


def test_an_unknown_user_is_refused(client: TestClient) -> None:
    response = client.get('/api/brands/acme/sessions', headers={'x-obeg-user': 'ghost'})
    assert response.status_code == 422
    assert response.json()['detail'] == 'No User "ghost".'


def test_stop_without_a_running_turn_is_refused(client: TestClient) -> None:
    session_id = new_session(client)
    assert client.post(f'/api/sessions/{session_id}/stop').status_code == 409


def test_a_failed_first_turn_leaves_the_title_to_the_next(client: TestClient) -> None:
    session_id = new_session(client)
    bad = write('hero', 'hero', background='banana')
    turn(client, session_id, Script([bad], [bad], [bad]), message='Broken')
    stream = turn(client, session_id, Script([TextPart('Hi.')]), message='Second try')
    assert stream[-1][1]['title'] == 'Second try'


def test_several_sections_in_one_response_stream_and_apply_in_order(client: TestClient) -> None:
    session_id = new_session(client)
    script = Script(
        [write('hero', 'hero', image_id=None), write('text', 'intro'), write('button', 'cta')],
        [TextPart('Done.')],
    )
    stream = turn(client, session_id, script)
    streamed = {d['section_id'] for name, d in stream if name == 'section_streaming'}
    applied = [d['section_id'] for name, d in stream if name == 'section_applied']
    assert streamed == {'hero', 'intro', 'cta'}
    assert applied == ['hero', 'intro', 'cta']
    assert len(script.requests) == 2


def test_a_follow_up_costs_only_its_own_requests(client: TestClient, stores: Any) -> None:
    session_id = new_session(client)
    turn(client, session_id, Script(*FIRST_EMAIL))
    turn(client, session_id, Script([TextPart('Sure.')]))
    _, _, costs = stores
    first, follow_up = costs.entries(session_id=session_id)
    assert 0 < follow_up.cost.output_tokens < first.cost.output_tokens
