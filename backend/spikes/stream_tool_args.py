"""Spike: do tool-call arguments stream in small chunks through OpenRouter?

Runs one `write_section` call (hero only; kind, then Rationale, then content) and prints, for every
arguments delta, its size and arrival time, plus when each argument field first
appears. Ends with chunk stats, tokens and cost.

Usage (from backend/): uv run --env-file ../.env python spikes/stream_tool_args.py [model]
"""

import asyncio
import json
import statistics
import sys
import time
from typing import Any, Literal

from pydantic import BaseModel
from pydantic_ai import Agent
from pydantic_ai.messages import PartDeltaEvent, PartStartEvent, ToolCallPart, ToolCallPartDelta
from pydantic_ai.run import AgentRunResultEvent
from pydantic_ai.usage import UsageLimits
from pydantic_core import from_json

DEFAULT_MODEL = 'openai/gpt-6-luna'
PROMPT = "Write the hero for a fictional coffee roaster's autumn sale email."


class HeroFields(BaseModel):
    headline: str
    subheading: str
    button_label: str


agent = Agent(
    name='stream_spike_agent',
    instructions=(
        'You build marketing emails one Section at a time with write_section. '
        'Call write_section exactly once for a hero Section, then reply "done".'
    ),
)


@agent.tool_plain
def write_section(
    kind: Literal['hero'],
    rationale: str,
    section_id: str,
    position: int,
    fields: HeroFields,
) -> str:
    """Add or replace one Section of the Email. Write the rationale before the fields.

    Args:
        kind: The Section kind.
        rationale: One or two sentences for the user on why this Section looks and reads this way.
        section_id: Short stable id for the Section, e.g. "hero".
        position: Zero-based position of the Section in the Email.
        fields: The Section's content.
    """
    return 'ok'


def field_paths(value: Any, prefix: str = '') -> set[str]:
    """Dotted paths of every key present in a (partial) JSON object."""
    if not isinstance(value, dict):
        return set()
    paths: set[str] = set()
    for key, child in value.items():
        path = f'{prefix}{key}'
        paths.add(path)
        paths |= field_paths(child, f'{path}.')
    return paths


async def main(model_name: str) -> None:
    buffer = ''
    seen: set[str] = set()
    chunk_sizes: list[int] = []
    first_delta_ms: float | None = None
    result = None

    t0 = time.perf_counter()
    async with agent.run_stream_events(
        PROMPT,
        model=f'openrouter:{model_name}',
        usage_limits=UsageLimits(request_limit=3, output_tokens_limit=4000),
    ) as events:
        async for event in events:
            ms = (time.perf_counter() - t0) * 1000
            chunk: str | None = None
            if isinstance(event, PartStartEvent) and isinstance(event.part, ToolCallPart):
                print(f'{ms:8.0f} ms  tool call started: {event.part.tool_name}')
                args = event.part.args
                chunk = json.dumps(args) if isinstance(args, dict) else args
            elif isinstance(event, PartDeltaEvent) and isinstance(event.delta, ToolCallPartDelta):
                delta = event.delta.args_delta
                chunk = json.dumps(delta) if isinstance(delta, dict) else delta
            elif isinstance(event, AgentRunResultEvent):
                result = event.result
            if not chunk:
                continue

            first_delta_ms = first_delta_ms if first_delta_ms is not None else ms
            chunk_sizes.append(len(chunk))
            buffer += chunk
            try:
                partial = from_json(buffer, allow_partial='trailing-strings')
            except ValueError:
                partial = None
            new = sorted(field_paths(partial) - seen)
            seen |= set(new)
            note = f'  + {", ".join(new)}' if new else ''
            print(f'{ms:8.0f} ms  {len(chunk):4d} chars{note}')

    total_ms = (time.perf_counter() - t0) * 1000
    print('\n--- summary')
    print(f'model: {model_name}')
    if chunk_sizes:
        print(
            f'arg chunks: {len(chunk_sizes)}, median {statistics.median(chunk_sizes):.0f} chars, '
            f'max {max(chunk_sizes)} chars, total {sum(chunk_sizes)} chars'
        )
        print(f'first arg chunk: {first_delta_ms:.0f} ms, run total: {total_ms:.0f} ms')
    else:
        print('no tool-call argument chunks received')
    if result is None:
        print('no run result')
        return
    usage = result.usage
    print(f'tokens: {usage.input_tokens} in, {usage.output_tokens} out, {usage.requests} requests')
    print(f'cost: ${usage.cost:.6f}' if usage.cost is not None else 'cost: unknown')


if __name__ == '__main__':
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else DEFAULT_MODEL))
