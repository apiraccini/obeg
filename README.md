# obeg - On-Brand Email Generator

Solution for the AI Engineer [assignment](https://github.com/textyess/AI-email-agent-assignment).

## How to run it
### Run the app
- Needs [Docker](https://docs.docker.com/get-docker/), [uv](https://docs.astral.sh/uv/getting-started/installation/) and [just](https://github.com/casey/just) (`uv tool install rust-just`), plus an [OpenRouter](https://openrouter.ai) API key.
- `cp .env.example .env`, then set `OPENROUTER_API_KEY` in `.env`.
- `just up`, then open http://localhost:8000.
- Without just: `docker compose up --build -d`.
- `just logs` follows the logs, `just down` stops the app.

### Develop
- Also needs [bun](https://bun.sh) and [prek](https://github.com/j178/prek) (`uv tool install prek`).
- `just setup`: dependencies, Playwright's Chromium headless shell, git hooks and a `.env` to fill in.
- `just dev`: backend and frontend with hot reload, on http://localhost:5173.
- `just check`: lint and type checks.
- `just test`: tests with the coverage floor.

## Product
![Setup and Studio on Liquid Death](assets/demo-liquid-death.gif)

<img src="assets/setup-gamer-advantage.png" alt="Setup on Gamer Advantage" width="49%"> <img src="assets/studio-allbirds.png" alt="Studio on Allbirds" width="49%">

## Stack
- Backend: Python 3.14, FastAPI, Pydantic AI over OpenRouter, pydantic-settings, Jinja2.
- Brand sources: Playwright (Chromium headless shell), Beautiful Soup, LiteParse + LibreOffice.
- Frontend: React 19, TypeScript, Vite, React Router, TanStack Query; built with bun.
- Storage: JSON files in `data/`.
- Packaging: one Docker image (FastAPI serves the built frontend) run with Docker Compose; `data/` is a mounted volume.
- Tooling: uv, ruff, ty, pytest, Biome, prek, just.

## Architecture
![General architecture](docs/diagrams/general.svg)

## Agent
### Learning
![Learning](docs/diagrams/learning.svg)

### Studio
![Studio](docs/diagrams/studio.svg)

## Evaluation plan

## Next
