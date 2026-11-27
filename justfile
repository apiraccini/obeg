# List recipes
default:
    @just --list

# Install dependencies, Chrome headless shell (skipped if present), git hooks and a `.env` to fill in
setup:
    test -f .env || cp .env.example .env
    cd backend && uv sync
    scripts/install-chrome.sh
    cd frontend && bun install
    prek install

# Run backend and frontend with hot reload (http://localhost:5173)
[parallel]
dev: _dev-backend _dev-frontend

_dev-backend:
    cd backend && uv run --env-file ../.env fastapi dev

_dev-frontend:
    cd frontend && bun run dev < /dev/null

# Lint and type-check everything
check:
    cd backend && uv run ruff check . && uv run ruff format --check . && uv run ty check
    cd frontend && bun run check

# Run all tests, failing under the coverage floor in backend/pyproject.toml
test:
    cd backend && uv run pytest -q --cov

# Build and start the app in Docker (http://localhost:8000)
up:
    mkdir -p data
    docker compose up --build -d

# Stop the app
down:
    docker compose down

# Follow app logs
logs:
    docker compose logs -f
