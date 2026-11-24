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
  - [x] `.env.example` with `OPENAI_API_KEY`
- [ ] Learn a brand (Screen 1)
- [ ] Studio (Screen 2)
- [ ] README

## Open decisions
- Design system format: Pydantic schema, DESIGN.md-style file, or both.
- Website capture: Playwright or something lighter (e.g. `agent-browser`); needs fetch + screenshots only.
