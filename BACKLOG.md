# Backlog

Work items for obeg. Due Monday 2026-11-30.

## Items
- [x] Repo layout (hello world)
  - [x] Backend: `backend/` uv project, Python 3.14, FastAPI app in `backend/app/`, `GET /api/health` + pytest
  - [x] Frontend: `frontend/` Vite + React + TS (bun), page calling `/api/health`
  - [x] Lint: ruff + ty (backend), Biome (frontend)
  - [x] Pre-commit: prek with ruff, ty, Biome + hygiene hooks
  - [x] Docker: one container (FastAPI serves built frontend), `docker-compose.yml`
  - [x] justfile: `setup`, `dev`, `check`, `test`, `up`, `down`, `logs`
  - [x] `.env.example` with `OPENROUTER_API_KEY`
- [x] Spike: tool-call argument streaming through OpenRouter (candidate models, timing, cost)
- [x] Dev brand set: 5 Brand sources, mostly website URLs plus a document or two, with contrasting identities; the README demo brands come from here
- [x] Learn a brand (Setup)
  - [x] Domain model (Brand, Design system) + JSON storage
  - [x] Website reader: fetch, parse, image URLs, style hints, screenshot, Chrome in Docker
  - [x] Document reader: LiteParse + LibreOffice for PDF, images, HTML emails; LibreOffice in Docker
  - [x] Extraction per source: one vision call with structured output, then checks (hex, contrast, logo exists; 1 retry)
  - [x] Learning service: sources in precedence order, source tags stamped by code, Corrections kept, failed source keeps the Design system
  - [x] API: create Brand, upload sources, Learn with SSE progress events; `data/` volume in compose
  - [x] Setup UI: brand picker, URL, file drop with Brand guideline checkbox (a tip explains precedence), progress log, Design system view with source badges, Brand details
  - [x] App look: light and dark theme
- [x] Studio
  - [x] Settings: one pydantic-settings object for every tunable, overridable by `OBEG_*` env vars; public limits at `GET /api/config`
  - [x] Cost log: Cost (tokens, dollars, seconds) per learned source and per Turn, append-only `data/costs.jsonl`; totals shown in Setup and Studio
  - [x] Frontend routing and server state: React Router + TanStack Query, header tabs Setup | Studio
  - [x] Email model + storage: Section kinds and fields, Email theme, Session, Turn, Revision; JSON files in `data/sessions/`
  - [x] Renderer: Jinja2 tables + inline CSS, header and footer as a fixed frame, other theme with a contrast fallback, partial Sections, preview vs send mode
  - [x] Studio agent: Section tools, Design system and current Revision in the instructions, past Turns compacted, per-Turn caps
  - [x] Turn API: SSE stream of preview events, one Turn at a time per Session, Stop, rollback on failure, HTML download
  - [x] Studio UI: chat left, live preview right, Rationale caption while a Section streams, Copy HTML and Download
  - [x] Rationale popover + Section comments, sent together as one Turn
  - [x] Screenshot check: the agent sees the new Email once as sent and fixes what looks wrong
  - [x] Info texts: empty-Session guide with example prompts, "How it works" popover
  - [x] Browser test in Docker with two Brands: first Email, follow-up, Section comments, dark theme, off-brand request, Stop, reload
- [x] Diagrams of each part with archify in `docs/diagrams/`: `general`, `learning`, `studio`
- [x] Refinements
  - [x] Revision keeps Sections only; preview and download render from the current Design system
  - [x] Failures: failed Turns keep their error, cut-off costs shown as lower bounds, live preview best effort
  - [x] Email style: `set_style` for theme, fonts, button, logo and footer wording, with its Rationale
  - [x] Footer in the Brand's language; Google web fonts linked in the email
  - [x] Placeholders highlighted; Copy and Download ask first
  - [x] Brand guard: a source about another brand is refused
  - [x] Rationale describes the Section, not the edit; `just dev` loads `.env`
- [x] Demo brands: the 4 dev brands learned clean locally (`data/` is gitignored)
- [x] README media in `assets/`: a video of both screens (GIF), then two screenshots side by side, three different Brands
- [ ] README: skeleton and fixed parts written together and committed, then final filling
- [ ] Evaluation plan (design only)

## Stretch (from the assignment)
- [ ] Learning loop: keep the user's preferences from edits and apply them to the next Email
- [ ] Corrections: edit the Design system in Setup before the first Email
- [x] Screenshot check: the agent renders the Email, looks at it and fixes what is off-brand
- [x] Sources disagree: precedence decides which wins (ADR 0003)
- [ ] Test send to a real inbox
- [x] Emails in the Brand's language

## Open points
- Evaluation plan: brainstorm what good means, test set, gold signal, judge trust and cost of one run
- Next: two more weeks, in priority order
