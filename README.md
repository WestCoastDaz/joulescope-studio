# Joulescope Studio

A desktop UI for the Joulescope JS220 energy analyzer. See `CLAUDE.md` for the project guide and `docs/capture-view-mockup.html` for the design.

## Run (simulator)

Backend, from the repo root:

```sh
uv sync
uv run python -m backend --sim
```

Frontend, in a second terminal:

```sh
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. The dev server proxies `/ws` and `/api` to the backend on port 8000 (override with `JS_BACKEND=http://host:port`).

## Checks

```sh
uv run pytest                 # backend
cd frontend && npm run check  # types
```

## Status

Milestone 1: simulator backend and the static frontend shell. The WebSocket format is in `docs/protocol.md`.
