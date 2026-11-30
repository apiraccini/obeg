# obeg - On-Brand Email Generator

Solution for the AI Engineer [assignment](https://github.com/textyess/AI-email-agent-assignment).

obeg learns how an e-commerce brand looks and sounds from its website and documents, then writes on-brand marketing emails from a chat. It has two screens: Setup, where the agent builds the brand's Design system, and Studio, where emails appear live in the preview while the agent works.

## How to run it
### Run the app
The tools needed for running the app are [Docker](https://docs.docker.com/get-docker/), [uv](https://docs.astral.sh/uv/getting-started/installation/) and [just](https://github.com/casey/just) (`uv tool install rust-just`), plus an [OpenRouter](https://openrouter.ai) API key.

Create your .env file by running `cp .env.example .env`, then set your personal `OPENROUTER_API_KEY`.

To serve the application locally (http://localhost:8000), simply run:
```bash
just up
```
You can use `just logs` to follow the container's logs, and `just down` to stop the app.

NB: Without `just` the launch command is simply `docker compose up --build -d`.

### Development
Development also needs [bun](https://bun.sh) and [prek](https://github.com/j178/prek) (`uv tool install prek`).

Commands:
- `just setup`: installs dependencies, Playwright's Chromium headless shell, git hooks and creates a `.env` to fill in.
- `just dev`: launches backend and frontend with hot reload, on http://localhost:5173.
- `just check`: runs lint and type checks.
- `just test`: runs tests with the coverage floor.

## Product

A marketer sets a Brand up once and then asks for emails in plain words. The agent reads the sources, shows what it understood and where each value comes from, and keeps its work visible: the Email forms Section by Section, every Section explains itself, and a follow-up changes the current Email instead of starting over.

![Setup and Studio on Liquid Death](assets/demo-liquid-death.gif)

### Learn

Setup learns a Brand from a website URL and, optionally, documents such as a PDF guideline, images or a past email as HTML. The agent's steps show live, the Design system appears as it is written, and every value shows where it came from.

- Sources can disagree: a document marked as "Brand guideline" wins over the website, which wins over other documents.
- Any field can be corrected manually, or by asking the agent in the Setup chat. A Correction is never overwritten by a later Learn.
- A source about another brand is refused, and a failed or stopped run leaves the Design system as it was.
- Brand details for the footer (company name, address, social links) are kept apart from the Design system.

<img src="assets/setup-gamer-advantage.png" alt="Setup on Gamer Advantage" width="60%">

### Studio

Studio has the chat on the left and the live Email preview on the right. The Email appears Section by Section while the agent works, and a follow-up edits the current Email.

- Each Section has a Rationale: why this subject line, colour or button. It shows while the Section streams and in a popover on click.
- Comments on several Sections can be sent together as one message.
- Missing facts, such as an end date, become highlighted placeholders instead of questions.
- On request an Email can depart from the Design system (other theme, fonts, button style), without changing the Design system.
- Lasting preferences ("no emojis") are saved by the agent as the Brand's Memory, which users can read and edit.

Cut on purpose: product grids in the Email and sending a test email to a real inbox.

<img src="assets/studio-allbirds.png" alt="Studio on Allbirds" width="60%">

### Stack
- Backend: Python 3.14, FastAPI, Pydantic AI over OpenRouter, pydantic-settings, Jinja2.
- Frontend: React 19, TypeScript, Vite, React Router, TanStack Query; built with bun.
- Web navigation and document parsing: Playwright (Chromium headless shell), Beautiful Soup, LiteParse + LibreOffice.
- Storage: JSON files in `data/`.
- Packaging: one Docker image (FastAPI serves the built frontend) run with Docker Compose; `data/` is a mounted volume.
- Tooling: uv, ruff, ty, pytest, Biome, prek, just.

## Architecture
![General architecture](docs/diagrams/general.svg)

The data model is plain Pydantic models stored as JSON files in `data/`. The backend is one FastAPI service that runs both agents and serves the built frontend, all in one Docker container.

- Design system: theme, colours by role (plus extra named colours), heading and body font with an email-safe fallback, button style, logo, imagery note and a voice profile (tone, do's and don'ts, formality, example phrases, language). Every value carries its source (website, guideline, correction), the page it came from and a timestamp. A Brand has exactly one.
- Email: a list of Sections (subject, preheader, hero, text, button, offer, image). The model never writes HTML: a renderer turns Sections into table-based HTML with inline CSS, the one layout that email clients such as Outlook and Gmail render reliably. The result is sendable HTML (not tested in real mail clients) and most brand rules do not depend on the model.
- Session: one Studio chat about one Email, with its Turns and Revisions. A Revision is the Email after a Turn that changed it.
- Brand folder: `data/brands/<id>/` keeps the Design system, the Setup chat, Memory and images. Sessions and users have their own files.
- Updates reach the UI as Server-Sent Events: one POST per user message answers with a stream of typed events.
- Main decisions, each with its [ADR](docs/adr):
  - One Python service and a React app in one container: one command, one URL, no CORS.
  - Email as typed Sections rendered by code: sendable HTML with brand rules applied by code, and a follow-up edits Sections instead of rewriting.
  - Preview rendered on the server: what streams in comes from the same renderer as the HTML that gets sent.
  - A Learning agent instead of a fixed pipeline: it reads only what it needs and also serves corrections in chat.
  - Source precedence (correction, guideline, website, other documents): the Brand's own written rules outrank a homepage.
  - Compacted history and a stable prompt prefix: cost per Turn stays flat and the cache stays warm.
- Terms are in the [glossary](GLOSSARY.md).

## Agent
Both agents are Pydantic AI agents with typed tools, reached through OpenRouter with one API key. Each has one instruction text and one model setting, so a step can change model without touching code.

- Model: `anthropic/claude-haiku-5.5` ($0.10 / $0.50 per million input / output tokens) for both, set separately by `OBEG_LEARNING_MODEL` and `OBEG_STUDIO_MODEL`, so a step can change model without touching code.
  - Learning: the work is tool calling over page text and screenshots, where a cheap, fast model is enough, and a Design system costs well under a cent.
  - Studio: the model fills typed Sections and the renderer owns layout and brand rules, so copy is the only free part, and a Turn costs a fraction of a cent. It streams tool arguments in small chunks, so Sections build up in the preview; `gpt-6-luna`, the first choice at the same price, returns them whole through OpenRouter, so a response's Sections landed at once.
  - Quality was not compared across models, only price and streaming: a proper choice needs the evaluation suite first, and has to weigh constraints such as provider and zero data retention (ZDR).
- Prompts: both are written as short imperative sections, in [`prompts.yaml`](backend/app/runs/prompts.yaml).
  - Learning: read what is new first and stop once the Design system is complete enough; report only what a source shows; prefer exact hex codes; cite the page or document page for every value; respect source precedence; refuse a source about another brand; treat chat messages as Corrections.
  - Studio: build the Email as Sections, never HTML; say a line, call the tools, then wrap up; write the Rationale for each Section; never invent facts, use placeholders instead; do off-brand requests but say so; keep the Brand's Memory short and lasting; check the finished Email once with `view_email`.

The agents decide what to read, what to write and how to phrase it. Whatever must always hold is enforced by code, not by the prompt:
- The model never writes HTML, header, footer or unsubscribe link; the renderer does, with colours and fonts taken from the Design system.
- Source tags, precedence, Corrections and the cited page are checked on every write, not left to the agent's judgment.
- Colours must be valid hex and readable; a swapped theme falls back to safe contrast by itself.
- Limits per run, one running Turn per Session, rollback on failure and Memory size are handled by the harness.
- Invalid tool arguments go back to the model as an error to retry.

### Learning
![Learning](docs/diagrams/learning.svg)

The Learning agent runs once per Learn or Setup chat message. It browses the website and reads the documents only as far as needed, then writes the Design system.

- Tools:
  - `view_page`: opens a page of the website in the shared Playwright browser and returns its text and a screenshot. It can scroll or crop to one element, which is also how logos without an image file are saved.
  - `read_document`: returns the text and page screenshots of an uploaded document.
  - `update_design_system`: saves only the fields that change, each with the page or document page it comes from.
  - `reject_source`: refuses a source about another brand.
- Every write goes through checks: valid hex, enough contrast, no overwrite of a higher-ranked value, and the cited source must have been read in this Turn. A failed check is sent back to the model to retry.
- Steps and the Design system stream to the Setup screen while the agent works.
- Limits per run: 4 pages beyond the homepage, 25 model requests and 60k output tokens.
- Cost, measured on the demo Brands (Liquid Death, Allbirds, Gamer Advantage): one Design system takes about $0.004 to $0.01 and 30 to 75 seconds, the upper end with a guideline PDF.
- A failed or stopped run restores the Design system as it was.

### Studio
![Studio](docs/diagrams/studio.svg)

The Studio agent runs once per user message. It edits the Email through tools, and their arguments stream to the preview.

- Tools:
  - `write_section`: adds or replaces a Section, writing its Rationale before its content. Arguments stream to the preview.
  - `remove_section`: removes a Section.
  - `set_style`: sets how this Email differs from the Design system (theme, fonts, button style, logo, footer wording).
  - `edit_memory`: edits the Brand's Memory.
  - `view_email`: returns a screenshot of the Email as it will be sent, used once after a new Email.
- Streaming and reasoning: `write_section` takes the Rationale before the content, so the preview shows why a Section exists as it forms. The server renders each partial Section and sends its HTML over SSE.
- Context: the Design system and Memory, the earlier chat with its tool calls shortened, then the current Revision. This keeps the prompt cache warm and the cost flat.
- After a new Email the agent calls `view_email` and fixes what looks wrong.
- Limits per message: 15 model requests and 100k output tokens.
- Cost: a new Email takes about $0.003 and 10 to 15 seconds, with the first Section after 4 to 7; a follow-up about $0.002 and 6 to 10 seconds.
- A failed message keeps its error, and the Email goes back to the previous Revision.

## Evaluation plan
The full plan is in [docs/evaluation.md](docs/evaluation.md). Evals call real models, so they run apart from `just test`, in one suite per agent.

- What "good" means:
  - Learning: the Design system matches the sources, and a field the source does not support stays empty.
  - Studio: the Email is faithful to the Design system and to the request.
  - Code checks what it can: structure, colours, fonts, language, provenance. A model judge scores what code cannot: voice fidelity (Learning), prompt fit, brand voice, copy quality and Rationale truth (Studio).
- Test set: at least 10 sources for Learning, in four tiers by richness of the source, and 24 Studio cases (4 Design system tiers by 6 prompt tiers). The core subset (4 sources, 10 cases) runs on every change and holds the hard cases: a thin website, Lavazza in Italian, a dark theme requested on a light Brand, and a prompt that conflicts with the Brand.
- Gold signal: a hand-labelled Design system per source. Studio has no gold Email: the Design system and the prompt are the specification, and follow-ups are compared with the previous Revision.
- Trust: each case runs 3 times and reports its spread. The judge is a top-tier model from another provider, calibrated on about 30 human-labelled outputs (at least 80% agreement, otherwise its questions are rewritten). Failing transcripts are read.
- Cost: about $6 for a full run and about $2.5 for the core subset, over 90% of it the judge.

## Next
Two more weeks, in priority order; the last items may not fit.
1. Evaluation: build the core suites (4 Learning sources, 10 Studio cases) with gold files, the judge and its calibration. It comes first because every later change needs it to be measured.
2. Web navigation: tune the browser tools and the agent's behaviour so it navigates sites well and fills the Design system at a high level, with precise screenshots and Brand images kept for use in Emails. Images need public URLs, so they must be hosted. The same navigation extracts the Brand's products into a product database, which unlocks the product grids cut from this version.
3. Knowledge base: a wiki per Brand (specifics, history, campaigns, stores) that the agents reach through tools, possibly over MCP, replacing the single Memory text and consolidated on a schedule. The Design system stays typed data; a short summary stays in the prompt.
4. Hardening: three containers (frontend with nginx, backend, Postgres), JWT auth, and the JSON files in `data/` moved to Postgres.
