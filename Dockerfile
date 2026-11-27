# One image: bun builds the frontend, FastAPI serves it next to the API.

FROM oven/bun:1 AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/bun.lock ./
RUN bun install --frozen-lockfile
COPY frontend/ ./
RUN bun run build

FROM python:3.14-slim
# LibreOffice, for LiteParse to read Office files (ADR 0006)
RUN apt-get update && apt-get install -y --no-install-recommends \
      libreoffice-writer-nogui libreoffice-impress-nogui \
    && rm -rf /var/lib/apt/lists/*
# uid 1000: files written to the mounted data/ belong to the host user
RUN useradd --uid 1000 --create-home obeg
COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
# Playwright's Chromium headless shell with its libraries and fonts (ADR 0006)
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/playwright
RUN .venv/bin/playwright install --with-deps --only-shell chromium \
    && rm -rf /var/lib/apt/lists/*
COPY backend/app ./app
COPY --from=frontend /frontend/dist ./static
ENV OBEG_FRONTEND_DIR=/app/static PATH="/app/.venv/bin:$PATH" \
    OBEG_DATA_DIR=/app/data PYDANTIC_AI_NO_BANNER=1
USER obeg
EXPOSE 8000
CMD ["fastapi", "run", "--host", "0.0.0.0", "--port", "8000"]
