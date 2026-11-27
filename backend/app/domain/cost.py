from datetime import datetime
from typing import Literal

from pydantic import BaseModel
from pydantic_ai import ModelMessage, ModelResponse


class Cost(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    dollars: float = 0.0
    seconds: float = 0.0
    seconds_to_first_section: float | None = None
    """Turns only: from the user's message to the first Section in the preview."""
    lower_bound: bool = False
    """A response was cut off before the model reported its usage, so the real cost is higher."""

    def __add__(self, other: Cost) -> Cost:
        return Cost(
            input_tokens=self.input_tokens + other.input_tokens,
            output_tokens=self.output_tokens + other.output_tokens,
            dollars=self.dollars + other.dollars,
            seconds=round(self.seconds + other.seconds, 1),
            lower_bound=self.lower_bound or other.lower_bound,
        )

    @classmethod
    def of(cls, messages: list[ModelMessage], seconds: float) -> Cost:
        responses = [m for m in messages if isinstance(m, ModelResponse)]
        return cls(
            input_tokens=sum(r.usage.input_tokens for r in responses),
            output_tokens=sum(r.usage.output_tokens for r in responses),
            dollars=float(sum(r.usage.cost or 0 for r in responses)),
            seconds=round(seconds, 1),
            lower_bound=any(
                r.state == 'interrupted' and not r.usage.input_tokens + r.usage.output_tokens
                for r in responses
            ),
        )


class CostEntry(BaseModel):
    """One line of `data/costs.jsonl`: a Session Turn, a Setup Turn, or (before the
    Learning agent) one learned Brand source."""

    at: datetime
    kind: Literal['source', 'turn', 'setup']
    brand_id: str
    session_id: str | None = None
    ref: str
    """The Turn's id, or the Brand source's URL or file name."""
    outcome: Literal['learned', 'completed', 'stopped', 'failed']
    model: str
    cost: Cost
