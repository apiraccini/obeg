"""What a Setup Turn streams to the browser, one SSE event each, named by `type`."""

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field

from app.domain.brand import Brand
from app.domain.cost import Cost
from app.domain.setup import SetupTurn
from app.domain.turn import TurnStatus


class TextDelta(BaseModel):
    type: Literal['text'] = 'text'
    text: str


class Step(BaseModel):
    """One tool call of the Learning agent, as a short line."""

    type: Literal['step'] = 'step'
    label: str


class DesignSystemChanged(BaseModel):
    """The Brand as this Turn has changed it so far; saved only when the Turn completes."""

    type: Literal['design_system'] = 'design_system'
    brand: Brand


class SetupTurnView(BaseModel):
    id: str
    started_at: datetime
    user_id: str | None
    message: str
    sources: list[str]
    steps: list[str]
    reply: str
    status: TurnStatus
    error: str | None
    changed: list[str]
    cost: Cost

    @classmethod
    def of(cls, turn: SetupTurn) -> SetupTurnView:
        return cls.model_validate(turn.model_dump(exclude={'messages'}))


class SetupDone(BaseModel):
    type: Literal['done'] = 'done'
    turn: SetupTurnView
    brand: Brand
    """As saved: changed by a completed Turn, as before a stopped one."""


class SetupFailed(BaseModel):
    type: Literal['error'] = 'error'
    message: str
    turn: SetupTurnView
    brand: Brand
    """As before the Turn: a failed Turn is rolled back."""


type SetupEvent = Annotated[
    TextDelta | Step | DesignSystemChanged | SetupDone | SetupFailed, Field(discriminator='type')
]


def step_label(tool: str, args: dict[str, Any]) -> str:
    """One line for the step list."""
    match tool:
        case 'view_page':
            detail = ''
            if args.get('selector'):
                detail = f' ({args["selector"]})'
            elif args.get('scroll_to'):
                detail = ' (scrolled)'
            return f'Viewing {args.get("url", "a page")}{detail}'
        case 'read_document':
            pages = ', '.join(str(p) for p in args.get('pages') or [])
            return f'Reading "{args.get("name", "a document")}" p. {pages}'.strip()
        case 'update_design_system':
            return 'Updating the Design system'
        case 'reject_source':
            brand = args.get('brand_shown', 'another brand')
            return f'Rejecting {args.get("ref", "a source")}: it is from {brand}'
    return tool
