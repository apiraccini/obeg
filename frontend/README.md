# obeg frontend

Single-page app with two screens: Setup (give Brand sources, view and correct the learned Design system) and Studio (chat on the left, live Email preview on the right, a Rationale per Section). It talks to the backend under `/api`; agent Turns stream as Server-Sent Events.

## Stack

- React 19, TypeScript, Vite, React Router (data router with loaders), TanStack Query.
- Plain CSS split by area, no UI kit; Biome for lint and format; bun as package manager.
- Docker and Docker Compose: the root `Dockerfile` builds the app with bun and the backend image serves `dist/`.

## Commands

- `just dev`: backend and frontend dev servers with hot reload (app on :5173, `/api` proxied to :8000).
- `cd frontend && bun run dev`: the frontend dev server alone.
- `bun run build`: type-check and build to `dist/`.
- `bun run check`: Biome and type-check (also run by `just check`).

## Layout

```
frontend/
├── index.html              Vite entry; inline script applies the saved theme before first paint
├── package.json            dependencies and scripts
├── bun.lock                lockfile
├── biome.json              lint and format rules
├── tsconfig.json           project references
├── tsconfig.app.json       strict TS config for `src/`
├── tsconfig.node.json      TS config for `vite.config.ts`
├── vite.config.ts          React plugin and the `/api` dev proxy
└── src/
    ├── main.tsx            mounts the QueryClient and the router
    ├── router.tsx          routes and loaders: pick the first Brand, open or create a Session, send an unlearned Brand to Setup
    ├── App.tsx             shell: tabs, user picker, theme toggle, outlet
    ├── RouteError.tsx      error page for failed routes
    ├── queries.ts          QueryClient and query options per resource
    ├── config.ts           UI constants: example prompts, timings, Section kind labels
    ├── format.ts           cost, plural and placeholder formatting
    ├── brand.ts            whether a Brand has learned a source
    ├── user.ts             current User id (localStorage) and the "agent working" flag
    ├── useLeaveGuard.ts    asks before leaving a screen while an agent runs
    ├── CostNote.tsx        a quiet "Cost" label with the figures on hover
    ├── UserPicker.tsx      header select to switch or add a User
    ├── ThemeToggle.tsx     light and dark switch, persisted
    ├── memory.tsx          Memory views: chat marker and read-only listing
    ├── index.css           imports the stylesheets below, in cascade order
    ├── api/
    │   ├── index.ts        endpoint functions; re-exports the types
    │   ├── types.ts        API types: Design system, Email, Session, Turn and SSE events
    │   ├── http.ts         fetch wrapper (User header) and error wording
    │   └── sse.ts          Server-Sent Events reader; a Turn must end with `done` or `error`
    ├── chat/
    │   └── Chat.tsx              chat UI shared by both screens: turns, steps, composer, Stop
    ├── setup/
    │   ├── Setup.tsx             Setup screen: sources or Setup chat, Learn stream
    │   ├── BrandPicker.tsx       choose or create a Brand
    │   ├── SourcesForm.tsx       website URL, document drop zone, Brand guideline flag, Learn button
    │   ├── DesignSystemView.tsx  Design system with a source badge per value, images and sources
    │   ├── Corrections.tsx       pencil-to-edit scope and form that PATCHes one field
    │   ├── editors.ts            which editor each Design system path uses, drafts and final values
    │   └── Fields.tsx            the inputs of each editor kind
    ├── studio/
    │   ├── Studio.tsx            Studio screen: Turn stream reducer, preview updates, comments
    │   ├── known.ts              the Sections the Studio knows of, and the one streaming
    │   ├── StudioHeader.tsx      Brand and Email selects, New email, Memory
    │   ├── Preview.tsx           inbox lines, sandboxed Email iframe, streaming Rationale caption, Copy and Download
    │   ├── frame.ts              DOM helpers that patch the iframe Section by Section
    │   ├── RationalePopover.tsx  a Section's Rationale and its comment form
    │   ├── MemoryPopover.tsx     view and edit the Brand's Memory
    │   └── HowItWorks.tsx        static explainer popover
    └── styles/
        ├── base.css            tokens, theme, header, page and split layouts, panels
        ├── controls.css        inputs, buttons, shared list and hidden-text helpers
        ├── setup.css           sources panel: drop zone, file list, steps, reply
        ├── utilities.css       status colours, muted and small text, cost note
        ├── design-system.css   Design system view: swatches, rows, badges, images
        ├── studio.css          Studio header
        ├── chat.css            messages, steps, comment chips, composer, empty-chat guide
        ├── preview.css         preview toolbar, inbox lines, popovers, placeholders
        ├── user.css            user picker
        ├── memory.css          Memory popover and chat marker
        └── corrections.css     pencil and correction form
```
