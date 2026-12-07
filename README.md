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

## Run (JS220)

```sh
uv run python -m backend
```

This opens the connected JS220 (use `--device u/js220/<serial>` if there are several). Quit the official Joulescope UI first: only one program can hold the instrument.

Opening keeps the instrument's present settings and never changes whether the target is powered. The target is only disconnected or reconnected when you click **Cut power**, **Restore power** or the fuse **Reset**. A freshly plugged-in JS220 starts with its current path off, so expect to click **Restore power** once.

The driver topics in use are listed in `docs/driver-topics.md`.

With `--sim`, `curl -X POST localhost:8000/api/sim/fuse-trip` trips the simulated fuse.

## Status

All seven milestones: simulator backend, frontend shell, live capture with Start/Stop (fixed length or looping), the timeline engine (min/max pyramid, zoom, pan, fit, overview), draggable timing markers with measurements, and device controls on the simulator and a real JS220 (multimeter, cut/restore power, fuse status and reset), and triggers (GPI edge and current level conditions, pre-trigger, single or repeat), and files (Open and Save in JLS format, compatible with the official Joulescope UI, and CSV export of the range between a marker pair). The WebSocket format is in `docs/protocol.md`.

Add `--prefill` to the backend command to start with a finished 10 s capture already loaded.
