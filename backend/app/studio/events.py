"""What a Turn streams to the browser, one SSE event each, named by `type`."""

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field

from app.domain.cost import Cost
from app.domain.email import SectionKind
from app.domain.memory import MemoryEdit
from app.domain.session import SectionComment, Turn
from app.domain.turn import TurnStatus


class TextDelta(BaseModel):
    type: Literal['text'] = 'text'
    text: str


class SectionStreaming(BaseModel):
    """A Section the model is still writing, rendered from its partial arguments."""

    type: Literal['section_streaming'] = 'section_streaming'
    section_id: str
    kind: SectionKind
    position: int | None
    rationale: str
    fields: dict[str, Any]
    html: str


class SectionApplied(BaseModel):
    type: Literal['section_applied'] = 'section_applied'
    section_id: str
    kind: SectionKind
    rationale: str
    fields: dict[str, Any]
    html: str
    order: list[str]


class SectionRemoved(BaseModel):
    type: Literal['section_removed'] = 'section_removed'
    section_id: str
    order: list[str]


class StyleChanged(BaseModel):
    type: Literal['style'] = 'style'
    rationale: str
    html: str
    """The whole preview, since every Section's colours change."""


class Inspecting(BaseModel):
    type: Literal['inspecting'] = 'inspecting'


class MemoryUpdated(BaseModel):
    type: Literal['memory_updated'] = 'memory_updated'
    edit: MemoryEdit
    memory: str


class TurnView(BaseModel):
    id: str
    started_at: datetime
    message: str
    comments: list[SectionComment]
    reply: str
    status: TurnStatus
    error: str | None
    revision: int | None
    memory_edits: list[MemoryEdit]
    cost: Cost

    @classmethod
    def of(cls, turn: Turn) -> TurnView:
        return cls.model_validate(turn.model_dump(exclude={'messages'}))


class TurnDone(BaseModel):
    type: Literal['done'] = 'done'
    turn: TurnView
    revision: int | None
    title: str


class TurnFailed(BaseModel):
    type: Literal['error'] = 'error'
    message: str
    turn: TurnView


type TurnEvent = Annotated[
    TextDelta
    | SectionStreaming
    | SectionApplied
    | SectionRemoved
    | StyleChanged
    | Inspecting
    | MemoryUpdated
    | TurnDone
    | TurnFailed,
    Field(discriminator='type'),
]
