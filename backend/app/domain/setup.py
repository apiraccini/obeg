from datetime import datetime
from typing import Literal

from pydantic import BaseModel
from pydantic_ai import ModelMessage

from app.domain.cost import Cost


class SetupTurn(BaseModel):
    """One Learn run or chat message in the Setup chat, and the Learning agent's answer."""

    id: str
    started_at: datetime
    user_id: str | None = None
    message: str = ''
    sources: list[str] = []
    """Refs of the Brand sources added with this Turn."""
    steps: list[str] = []
    """What the agent did, one line per tool call, as the chat shows it."""
    reply: str = ''
    status: Literal['completed', 'stopped', 'failed']
    error: str | None = None
    changed: list[str] = []
    """Paths of the Design system and Brand details values this Turn set."""
    cost: Cost = Cost()
    messages: list[ModelMessage] = []
    """This Turn's model messages, without screenshots; failed Turns are never sent again."""


class SetupChat(BaseModel):
    turns: list[SetupTurn] = []
