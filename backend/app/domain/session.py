from datetime import datetime
from typing import Literal

from pydantic import BaseModel
from pydantic_ai import ModelMessage

from app.domain.cost import Cost
from app.domain.email import Email
from app.domain.memory import MemoryEdit
from app.domain.user import DEMO_USER_ID


class SectionComment(BaseModel):
    section_id: str
    text: str


class Turn(BaseModel):
    id: str
    started_at: datetime
    message: str
    comments: list[SectionComment] = []
    reply: str = ''
    """The agent's text to the user, as shown in the chat."""
    status: Literal['completed', 'stopped', 'failed']
    error: str | None = None
    """Why a failed Turn failed, as shown to the user."""
    revision: int | None = None
    """Number of the Revision this Turn produced; None when it changed nothing."""
    memory_edits: list[MemoryEdit] = []
    """Kept even when the Turn is stopped or fails: Memory is saved as the agent edits it."""
    cost: Cost = Cost()
    messages: list[ModelMessage] = []
    """The model messages of this Turn only, as Pydantic AI saved them; a failed Turn keeps
    them for diagnosis, but they are never sent to the model again."""


class Revision(BaseModel):
    number: int
    turn_id: str
    created_at: datetime
    email: Email
    look: str
    """Fingerprint of the Brand's look when this Revision was made; HTML is always rendered
    from the current Design system."""


class Session(BaseModel):
    id: str
    brand_id: str
    user_id: str = DEMO_USER_ID
    """Sessions saved before Users existed belong to the Demo User."""
    title: str = 'New email'
    created_at: datetime
    turns: list[Turn] = []
    revisions: list[Revision] = []

    @property
    def current(self) -> Revision | None:
        return self.revisions[-1] if self.revisions else None


class SessionSummary(BaseModel):
    id: str
    brand_id: str
    user_id: str
    title: str
    created_at: datetime
    turns: int
