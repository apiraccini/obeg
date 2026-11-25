# Email as structured Sections rendered by code

The model never writes HTML. For each Section it outputs a typed kind, the content fields and a Rationale, and our code renders that Section into email-client-safe HTML (tables, inline CSS) using the Design system's colours, fonts and logo. This makes the Email on-brand and sendable by construction, lets each Section stream into the preview as it completes along with its Rationale, and turns a follow-up into "change these Sections of the previous Revision" instead of a rewrite.

## Considered Options

- **Raw HTML from the model**: the most layout freedom, but brand rules, email-client safety, per-Section Rationale and partial edits would all depend on the model getting them right every time.
- **HTML fragment per Section inside our layout**: a middle ground that still leaves styling and email safety to the model.

## Consequences

- Layout variety is limited to the Section kinds and variants we implement.
- Evaluation can check brand compliance and rendering deterministically, because colours and fonts come from the Design system, not the model.
