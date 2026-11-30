import logging
from collections.abc import AsyncIterable
from contextlib import aclosing
from datetime import UTC, datetime
from functools import partial
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import BaseModel, Field, StringConstraints

from app.api.deps import (
    BrandDep,
    BrandFilesDep,
    BrandsDep,
    CostLogDep,
    CurrentUserDep,
    SessionsDep,
    get_brand,
)
from app.config import get_settings
from app.domain.brand import Brand
from app.domain.email import Email
from app.domain.session import SectionComment, Session, SessionSummary
from app.rendering.render import render_email
from app.runs.registry import RunBusyError
from app.studio.events import TurnView
from app.studio.service import is_busy, stop_turn, take_turn

BUSY = 'This Session is already working on a message.'
NOT_LEARNED = 'Learn this Brand first, in Setup.'
MAX_COMMENTS = 50

log = logging.getLogger('obeg.api')

router = APIRouter(prefix='/api', tags=['sessions'])


class RevisionView(BaseModel):
    number: int
    email: Email


class SessionView(BaseModel):
    id: str
    brand_id: str
    user_id: str
    title: str
    created_at: datetime
    turns: list[TurnView]
    current: RevisionView | None
    preview_html: str
    """The current Email (or an empty one), rendered now in preview mode."""

    @classmethod
    def of(cls, session: Session, brand: Brand) -> SessionView:
        current = session.current
        return cls(
            id=session.id,
            brand_id=session.brand_id,
            user_id=session.user_id,
            title=session.title,
            created_at=session.created_at,
            turns=[TurnView.of(t) for t in session.turns],
            current=RevisionView(number=current.number, email=current.email) if current else None,
            preview_html=render_email(current.email if current else Email(), brand, preview=True),
        )


class NewStudioTurn(BaseModel):
    message: Annotated[str, StringConstraints(strip_whitespace=True)]
    comments: list[SectionComment] = Field(default=[], max_length=MAX_COMMENTS)


@router.get('/brands/{brand_id}/sessions')
def list_sessions(
    brand: BrandDep, sessions: SessionsDep, user: CurrentUserDep
) -> list[SessionSummary]:
    return sessions.for_brand(brand.id, user.id)


@router.post('/brands/{brand_id}/sessions', status_code=status.HTTP_201_CREATED)
def create_session(brand: BrandDep, sessions: SessionsDep, user: CurrentUserDep) -> SessionView:
    session = Session(
        id=sessions.new_id(), brand_id=brand.id, user_id=user.id, created_at=datetime.now(UTC)
    )
    sessions.save(session)
    return SessionView.of(session, brand)


def get_session(session_id: str, sessions: SessionsDep) -> Session:
    if (session := sessions.get(session_id)) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f'No Session "{session_id}".')
    return session


def session_brand(session: Annotated[Session, Depends(get_session)], repo: BrandsDep) -> Brand:
    return get_brand(session.brand_id, repo)


SessionDep = Annotated[Session, Depends(get_session)]
SessionBrandDep = Annotated[Brand, Depends(session_brand)]


@router.get('/sessions/{session_id}')
def read_session(session: SessionDep, brand: SessionBrandDep) -> SessionView:
    return SessionView.of(session, brand)


@router.get('/sessions/{session_id}/email.html')
def download_email(session: SessionDep, brand: SessionBrandDep, files: BrandFilesDep) -> Response:
    """The latest Revision as sent, rendered with the current Design system like the preview."""
    if session.current is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, 'This Session has no Email yet.')
    name = f'{session.brand_id}-{session.id}-r{session.current.number}.html'
    return Response(
        render_email(
            session.current.email, brand, preview=False, crops=partial(files.image, brand.id)
        ),
        media_type='text/html',
        headers={'Content-Disposition': f'attachment; filename="{name}"'},
    )


def checked_turn(new: NewStudioTurn, session: SessionDep, brand: SessionBrandDep) -> NewStudioTurn:
    """Checked before the stream starts, so these errors stay HTTP errors."""
    limit = get_settings().max_message_chars
    if not new.message and not new.comments:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, 'Write a message.')
    if len(new.message) > limit:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f'Messages are up to {limit} characters.'
        )
    if any(len(c.text) > limit for c in new.comments):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f'Comments are up to {limit} characters.'
        )
    if not any(s.status == 'learned' for s in brand.sources):
        raise HTTPException(status.HTTP_409_CONFLICT, NOT_LEARNED)
    if is_busy(session.id):
        raise HTTPException(status.HTTP_409_CONFLICT, BUSY)
    return new


@router.post('/sessions/{session_id}/turns', response_class=EventSourceResponse)
async def post_turn(
    session_id: str,
    new: Annotated[NewStudioTurn, Depends(checked_turn)],
    sessions: SessionsDep,
    repo: BrandsDep,
    costs: CostLogDep,
) -> AsyncIterable[ServerSentEvent]:
    """One SSE event per Turn event, named by its `type`. Closing the stream stops the Turn."""
    turn = take_turn(session_id, new.message, new.comments, sessions, repo, costs)
    try:
        async with aclosing(turn) as events:
            async for event in events:
                yield ServerSentEvent(data=event, event=event.type)
    except RunBusyError:
        yield ServerSentEvent(data={'message': BUSY}, event='error')
    except Exception:
        log.exception('turn stream failed session=%s', session_id)
        yield ServerSentEvent(
            data={'message': 'The Turn stopped unexpectedly; see the server log.'}, event='error'
        )


@router.post('/sessions/{session_id}/stop', status_code=status.HTTP_202_ACCEPTED)
def stop(session: SessionDep) -> None:
    """The running Turn ends as a stopped Turn: its chat is kept, its changes are not."""
    if not stop_turn(session.id):
        raise HTTPException(status.HTTP_409_CONFLICT, 'No Turn is running in this Session.')
