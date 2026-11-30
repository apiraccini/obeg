# Each Turn sees the chat with compacted tool calls and the current Revision

Every Turn's model messages are saved, and a helper in `app/runs/messages.py` shrinks earlier Turns before each request: past `write_section` calls keep their kind, Section id, position and Rationale but drop their content fields, and tool results shrink to a short acknowledgement. The current Revision is written into the instructions. The model keeps the real record of what was asked, what it changed and why, the Revision stays the only truth about the Email's content, and the cost of a Turn does not grow with every Section ever written.

## Considered Options

- **Full model message history**: the model sees exactly what it did, but each Turn resends every past Section version, and stale content competes with the current Revision.
- **Chat text plus a code-written recap**: compact, but loses the native tool-call structure the model reads best.
- **Current Revision only**: cheapest, but the agent loses earlier requests ("as I said before").

## Consequences

- Screenshots from `view_email` are dropped from saved and compacted messages; the model sees each one only in the Turn that took it.
- Thinking parts are kept in saved messages but dropped when compacting, so past reasoning is never resent.
