from datetime import datetime
from typing import Literal

from pydantic import BaseModel
from pydantic_ai import ModelMessage

from app.domain.cost import Cost
from app.domain.email import Email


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
    revision: int | None = None
    """Number of the Revision this Turn produced; None when it changed nothing."""
    cost: Cost = Cost()
    messages: list[ModelMessage] = []
    """The model messages of this Turn only, as Pydantic AI saved them."""


class Revision(BaseModel):
    number: int
    turn_id: str
    created_at: datetime
    email: Email
    html: str
    """The Email as sent, rendered at the end of its Turn."""


class Session(BaseModel):
    id: str
    brand_id: str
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
    title: str
    created_at: datetime
    turns: int
