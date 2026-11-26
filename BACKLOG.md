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
- [ ] Studio
- [ ] Evaluation plan (design only, drafted mid-week)
- [ ] Two contrasting demo brands, with screenshots
- [ ] Diagrams of each part with archify in `docs/diagrams/`, kept up to date as parts are built
- [ ] Cost and time log, kept from now on
- [ ] README, written incrementally from the ADRs

## Stretch
- Corrections: edit the Design system in Setup

## Next (for the README)
- Agent-driven website reader that navigates to About and Contact pages; decide after judging what the single-page reader extracts

## Open decisions
- None; design decisions live in `docs/adr/`.
