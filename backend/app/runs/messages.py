"""The model messages a Turn saves and the history a Turn sends (ADR 0008)."""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import replace
from typing import Any, Protocol

from pydantic_ai import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    ThinkingPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)

from app.runs.prompts import PROMPTS

TURN_CONTEXT = '[Turn context]'
"""Starts the part of a user prompt that carries the state at the start of the Turn; it is
sent to the model but never saved, so past Turns do not each keep a copy."""


class SavedTurn(Protocol):
    @property
    def status(self) -> str: ...

    @property
    def messages(self) -> list[ModelMessage]: ...


def history_of(turns: Iterable[SavedTurn]) -> list[ModelMessage]:
    """The model messages of the Turns that did not fail, in order."""
    return [m for t in turns if t.status != 'failed' for m in t.messages]


def map_parts(messages: list[ModelMessage], change: Callable[[Any], Any]) -> list[ModelMessage]:
    """`change` returns the new part, or None to drop it."""
    return [
        replace(m, parts=[q for p in m.parts if (q := change(p)) is not None])
        if isinstance(m, ModelRequest | ModelResponse)
        else m
        for m in messages
    ]


def _plain_prompt(part: Any) -> Any:
    """A user prompt without its screenshots and Turn context."""
    if isinstance(part, UserPromptPart) and not isinstance(part.content, str):
        kept = [c for c in part.content if not (isinstance(c, str) and c.startswith(TURN_CONTEXT))]
        content = [c if isinstance(c, str) else '[screenshot]' for c in kept]
        if len(kept) < len(part.content) and len(content) == 1:
            return replace(part, content=content[0])
        return replace(part, content=content)
    return part


def without_screenshots(messages: list[ModelMessage]) -> list[ModelMessage]:
    """The messages as stored: each screenshot a short note, the Turn context left out."""
    return map_parts(messages, _plain_prompt)


def compact(
    messages: list[ModelMessage], trimmed_arguments: Mapping[str, str] | None = None
) -> list[ModelMessage]:
    """Past Turns as the model sees them: tool results shrink to "ok", screenshots and thinking
    go, and the calls of the tools in `trimmed_arguments` lose the argument it names."""
    trimmed = trimmed_arguments or {}

    def part(p: Any) -> Any:
        if isinstance(p, ThinkingPart):
            return None
        if isinstance(p, ToolCallPart) and p.tool_name in trimmed:
            args = {k: v for k, v in p.args_as_dict().items() if k != trimmed[p.tool_name]}
            return replace(p, args=args)
        if isinstance(p, ToolReturnPart):
            return replace(p, content='ok')
        return _plain_prompt(p)

    return map_parts(messages, part)


def stopped_messages(prompt: str, reply: str, changed: str) -> list[ModelMessage]:
    """A stopped Turn's chat, without tool calls: its changes to `changed` were not kept."""
    note = f'{reply}\n{PROMPTS.stopped_turn.format(changed=changed)}'
    return [
        ModelRequest(parts=[UserPromptPart(prompt)]),
        ModelResponse(parts=[TextPart(note.strip())]),
    ]
