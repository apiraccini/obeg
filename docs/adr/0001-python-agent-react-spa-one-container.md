# Python agent backend and React SPA, shipped as one container

The agent runs in a Python FastAPI backend and the UI is a React SPA (Vite, TypeScript). FastAPI serves both the API and the built SPA from a single Docker image, so the app starts with one command on one URL, needs no CORS setup, and streams to the browser with no proxy in between.

## Considered Options

- **Streamlit or Gradio**: all Python, but too rigid for a split chat/preview screen with an HTML email streaming in part by part.
- **Next.js full stack**: one language, but it would put the agent in TypeScript instead of the Python ecosystem where the agent tooling and the team's skills are strongest.
- **Separate frontend and backend containers**: more moving parts for no product gain; the brief asks for no deployment work.

## Consequences

- Everything the agent needs at runtime, including any browser used to capture websites, must ship in this one image.
- Learned data lives in a mounted volume, so it survives container rebuilds.
- In development the SPA runs on the Vite dev server, which forwards `/api` to FastAPI.
