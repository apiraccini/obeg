# One Learning agent per Learn Turn, with four broad tools

Learning is a Pydantic AI agent, not a fixed pipeline. One agent runs per Learn Turn over all its Brand sources and the existing Design system, and decides what to read: `view_page` (same-site page, scroll position or element, returning text, links, style hints, image candidates and a screenshot), `read_document` (text and up to 4 page screenshots), `update_design_system` (one typed writer for colours, fonts, voice, look, Brand details, images and logo, each entry carrying its `ref`) and `reject_source` (the brand guard). Checks (hex, contrast, rank, images load, `ref` was read this Turn) run inside the writer as `ModelRetry`, and the Design system updates live on each writer call. Budget per Turn: 4 pages beyond the homepage, 25 model requests, 60k output tokens. A failed or stopped Turn rolls back.

The assignment asks for an agent that learns a brand; browsing selectively gives a richer Design system than one vision call per source, and the same agent serves Corrections by chat in the Setup chat.

## Considered Options

- **Keep the pipeline** (reader, one vision call per source, merge): predictable cost, but it only sees what the reader hands it and cannot be questioned in chat.
- **One agent per source**: simpler context, but cross-source decisions (guideline vs website) fall back to code merging.
- **Many narrow tools** (one per field): more tool choices for the model with no gain; the Studio agent also prefers few broad tools.

## Consequences

- Cost varies per run; the budget and the Cost log bound and report it.
- Cropped images (inline SVG, CSS logos) are stored as files in the Brand folder; the downloaded HTML inlines them as base64, which Gmail may not show.
- The Learning agent does not read Memory.
