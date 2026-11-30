# obeg backend

FastAPI service with two Pydantic AI agents: the Learning agent turns a Brand's website and documents into a Design system, and the Studio agent streams an on-brand Email, Section by Section, over SSE. Terms are in [GLOSSARY](../GLOSSARY.md), decisions in the [ADRs](../docs/adr).

## Stack
- Python 3.14, uv, FastAPI (SSE), Pydantic v2, pydantic-settings, PyYAML.
- Pydantic AI over OpenRouter (one API key; models are Settings).
- Playwright Chromium (page reads, screenshots, crops), LiteParse + LibreOffice (documents), httpx, Beautiful Soup, Jinja2.
- Storage: JSON, JSONL and markdown files in `../data` (single process, atomic writes, per-file locks).
- Docker and Docker Compose: one image serves the API and the built frontend; `data/` is a mounted volume.
- Tooling: ruff, ty, pytest with a 90% branch-coverage floor.

## Commands
- `just dev`: backend and frontend dev servers with hot reload (API on :8000, app on :5173).
- `cd backend && uv run --env-file ../.env fastapi dev`: the backend dev server alone.
- `just check`: ruff, ty (and Biome for the frontend).
- `just test`: pytest with the coverage floor.
- `uv run python -m scripts.learn <brand> [url] [file ...]`: run one Setup Turn from the terminal.

## Layout
```
backend/
├── pyproject.toml            dependencies, ruff, ty, pytest and coverage config, FastAPI entrypoint
├── uv.lock                   pinned dependency versions
├── app/
│   ├── main.py               app, lifespan (shared browser, agents), health, public config, routers, SPA mount
│   ├── config.py             Settings: every tunable, overridable as `OBEG_*` env vars
│   ├── browser.py            shared Playwright browser: page views, scrolling, element crops, HTML render
│   ├── api/                  HTTP layer
│   │   ├── deps.py           FastAPI dependencies: stores, current User, Brand, idle Brand, Memory
│   │   ├── brands.py         Brand CRUD, source upload, Learn (SSE), Setup chat, stop, images
│   │   ├── corrections.py    PATCH of the Design system (Corrections by form)
│   │   ├── sessions.py       Sessions, Studio Turn (SSE), stop, HTML download
│   │   ├── memory.py         read and edit a Brand's Memory
│   │   ├── costs.py          Cost totals from the log
│   │   └── users.py          list and create Users
│   ├── domain/               pure Pydantic models, no IO
│   │   ├── brand.py          Brand, sources, Brand details, Brand images
│   │   ├── design_system.py  Design system with a source reference on every value
│   │   ├── colour.py         hex parsing, luminance, contrast
│   │   ├── email.py          Email, Section kinds and their fields, URL safety
│   │   ├── session.py        Session, Turn, Revision, Section comments
│   │   ├── setup.py          Setup chat and Setup Turn records
│   │   ├── memory.py         Memory edit rules and size cap
│   │   ├── cost.py           token usage and Cost entries
│   │   ├── turn.py           the status of a finished Turn
│   │   └── user.py           User and the demo User id
│   ├── runs/                 what both agents share as model runs
│   │   ├── prompts.yaml      every agent prompt (instructions, notes), with Settings placeholders
│   │   ├── prompts.py        loads and validates prompts.yaml
│   │   ├── registry.py       one run at a time per key, and a way to stop it
│   │   ├── messages.py       saved and resent model messages: compaction, screenshots, Turn context, stopped Turns
│   │   └── failures.py       failed runs worded for the user
│   ├── learning/             Learning agent
│   │   ├── agent.py          agent and its tools: view_page, read_document, update_design_system, reject_source
│   │   ├── state.py          Brand sources and the running state of a Setup Turn
│   │   ├── context.py        the text the agent reads: sources, Design system, pages, style hints
│   │   ├── writes.py         entries to checked Writes: refs, images, crops, web fonts
│   │   ├── changes.py        typed Design system writes, source ranking, applying writes
│   │   ├── checks.py         contrast and image-load checks, raised as ModelRetry
│   │   ├── corrections.py    applies form Corrections to a Brand
│   │   ├── events.py         SSE events of a Setup Turn and the step labels
│   │   └── service.py        Setup Turn lifecycle: run, stream, roll back, persist, Cost
│   ├── studio/               Studio agent
│   │   ├── agent.py          agent and its tools: write_section, remove_section, set_style, edit_memory, view_email
│   │   ├── events.py         SSE events of a Studio Turn
│   │   ├── preview.py        streamed tool arguments to partial-Section preview events
│   │   └── service.py        Turn lifecycle: run, stream, save Revision, roll back, Cost
│   ├── readers/              Brand source readers
│   │   ├── base.py           User-Agent and ReadError
│   │   ├── fetch.py          bounded HTTP fetch and URL normalisation
│   │   ├── page.py           HTML to text, links, images and organisation metadata
│   │   ├── styles.py         colour, font and CSS-variable hints from stylesheets
│   │   ├── fonts.py          Google Fonts stylesheet lookup
│   │   ├── website.py        renders a URL with Playwright and parses it
│   │   └── document.py       PDF, Office, image and HTML upload reading: text and page screenshots
│   ├── rendering/            Email HTML
│   │   ├── look.py           Design system resolved into a concrete look, with a fingerprint
│   │   ├── render.py         Sections to table-based HTML, preview or send mode
│   │   ├── screenshot.py     Email HTML to PNG for the agent's own check
│   │   └── templates/        Jinja templates
│   │       ├── email.html.j2   document shell: head, fonts, header, footer
│   │       ├── _button.html.j2 button macro shared by Sections
│   │       ├── hero.html.j2    hero Section
│   │       ├── text.html.j2    text Section
│   │       ├── image.html.j2   image Section
│   │       ├── offer.html.j2   offer Section
│   │       └── button.html.j2  call-to-action Section
│   └── storage/              file persistence
│       ├── stores.py         the process-wide stores, built once from Settings
│       ├── files.py          per-path locks and atomic writes
│       ├── brands.py         `brands/<id>/brand.json`
│       ├── brand_files.py    Brand folder: Setup chat, stored sources, cropped images
│       ├── sessions.py       `sessions/<id>.json`
│       ├── users.py          `users/<id>.json`
│       ├── memory.py         `brands/<id>/memory.md`
│       └── costs.py          append-only `costs.jsonl`
├── scripts/                  dev tools, run as `uv run python -m scripts.<name>`
│   ├── learn.py              run one Setup Turn from the command line
│   └── read_source.py        print what the readers extract from a source, without a model
└── tests/                    pytest with fakes, no network
    ├── conftest.py           shared fixtures
    ├── helpers.py            fake models, fake pages and builders
    ├── fixtures/             sample HTML, PDF and DOCX inputs
    └── test_*.py             one file per module or API area
```
