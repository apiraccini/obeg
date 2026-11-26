# obeg — Agent Context

Rules for coding agents working in this repo. Project overview lives in `README.md`.

## Workflow
Plan → docs → code, one `BACKLOG.md` item at a time.
1. Plan: run the `grill-with-docs` skill; rounds of numbered questions with recommendations, until nothing is left assumed.
2. Docs: as answers settle, update `GLOSSARY.md` (terms), `docs/adr/` (hard-to-reverse trade-offs) and the item's substeps in `BACKLOG.md`.
3. Code: one substep at a time; propose it, build it, test it, then wait for the user's OK.
4. Diagram: when a part is built, draw or update its diagram in `docs/diagrams/` with the `archify` skill.
5. Commit: at the end of the item, propose one commit message; the user commits.

## Guidelines
- Do the task asked, then stop; no unrequested changes or dependencies.
- Commit style: one-liner conventional commits.
- If an appropriate skill for the task at hand is available, always use it.
- When developing, use the `agent-browser` skill to visually inspect the app.
- Never use subagents unless specifically asked.
- Comments are a liability to be maintained and tend to grow stale, add them only when really necessary (non-standard behaviour that is not easily inferred by code) and keep them short.
