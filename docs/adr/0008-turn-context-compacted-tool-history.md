# Each Turn sees the chat with compacted tool calls, then the current Revision

Every Turn's model messages are saved, and a helper in `app/runs/messages.py` shrinks earlier Turns before each request: past `write_section` calls keep their kind, Section id, position and Rationale but drop their content fields, and tool results shrink to a short acknowledgement. The current Revision, with a note when the Design system changed, goes in a last part of the user's message that is sent but never saved. The model keeps the real record of what was asked, what it changed and why, the Revision stays the only truth about the Email's content, and the cost of a Turn does not grow with every Section ever written.

## Considered Options

- **Full model message history**: the model sees exactly what it did, but each Turn resends every past Section version, and stale content competes with the current Revision.
- **Chat text plus a code-written recap**: compact, but loses the native tool-call structure the model reads best.
- **Current Revision only**: cheapest, but the agent loses earlier requests ("as I said before").

## Consequences

- Screenshots from `view_email` are dropped from saved and compacted messages; the model sees each one only in the Turn that took it.
- Thinking parts are kept in saved messages but dropped when compacting, so past reasoning is never resent.
- Prompt order is stable to variable: tools, the instructions (Brand context, Memory), the compacted history, then the Turn's own state, so each Turn reuses the cached prefix up to its message. A live check read about 80% of a follow-up Turn's first request from cache.
- `view_email` is always in the tool list and refuses when there is nothing to check, so the list never changes mid-Turn.
- Cached tokens are not yet in the Cost log.
