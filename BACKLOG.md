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
- [ ] Spike: tool-call argument streaming through OpenRouter (candidate models, timing, cost)
- [ ] Learn a brand (Setup)
- [ ] Studio
- [ ] Evaluation plan (design only, drafted mid-week)
- [ ] Two contrasting demo brands, with screenshots
- [ ] Cost and time log, kept from now on
- [ ] README, written incrementally from the ADRs

## Stretch
- Corrections: edit the Design system in Setup

## Open decisions
- None; design decisions live in `docs/adr/`.
