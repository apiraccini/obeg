# obeg — Agent Context

Rules for coding agents working in this repo. Project overview lives in `README.md`.

## Guidelines
- The initial request linked in `README.md` must guide the choices through the implementation.
- Never use subagents unless specifically asked.
- Comments are a liability to be maintained and tend to grow stale, add them only when really necessary (non-standard behaviour that is not easily inferred by code) and keep them short.
- Commit style: one-liner conventional commits.
- When developing, use the `agent-browser` skill to visually inspect the app.
- If app behaviour change, ask user approval and then regenerate `README.md` media.

## Skills
- Agent skills are managed with `npx skills` and pinned in `skills-lock.json`.
- You must use a skill if it applies to an item you're working on; if in doubt, use it.

## Workflow
Plan → docs → code, one `BACKLOG.md` item at a time.
1. Plan: run the `grill-with-docs` skill; rounds of numbered questions with recommendations, until nothing is left assumed.
2. Docs: as answers settle, update `GLOSSARY.md` (terms), `docs/adr/` (hard-to-reverse trade-offs) and the item's substeps in `BACKLOG.md`.
3. Code: one substep at a time; propose it, build it, test it, then wait for the user's OK.
4. Diagram: when a part is built, draw or update its diagram in `docs/diagrams/` with the `archify` skill.
5. Commit: at the end of the item, propose one or more commit messages; the user commits.
