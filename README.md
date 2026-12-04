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

Open http://localhost:5173 and press Start. The dev server proxies `/ws` and `/api` to the backend on port 8000 (override with `JS_BACKEND=http://host:port`).

## Checks

```sh
uv run pytest                 # backend
cd frontend && npm run check  # types
```

## Status

Milestones 1 to 3: simulator backend, frontend shell, live capture with Start/Stop (fixed length or looping), the timeline engine (min/max pyramid, zoom, pan, fit, overview), and draggable timing markers with measurements. The WebSocket format is in `docs/protocol.md`.

Add `--prefill` to the backend command to start with a finished 10 s capture already loaded.
