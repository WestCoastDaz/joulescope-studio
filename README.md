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

## macOS app

`packaging/build-mac.sh` builds `dist/Joulescope Studio.app`: the backend and
the built frontend in one native window (pywebview, bundled with PyInstaller).
It needs `uv` and `npm`. The app opens the JS220 at launch; if it cannot, it
offers to try again or to use the simulator.

To run the same thing from a checkout without bundling:

```
(cd frontend && npm run build)
uv run --group desktop python -m backend.desktop [--sim]
```

The app is not signed or notarised, so it runs on the Mac that built it.
Another Mac will refuse to open a copy until it is signed.

See [docs/building-macos.md](docs/building-macos.md) for requirements, options and limits.

## Status

All seven milestones: simulator backend, frontend shell, live capture with Start/Stop (fixed length or looping), the timeline engine (min/max pyramid, zoom, pan, fit, overview), draggable timing markers with measurements, and device controls on the simulator and a real JS220 (multimeter, cut/restore power, fuse status and reset), and triggers (GPI edge and current level conditions, pre-trigger, single or repeat), and files (Open and Save in JLS format, compatible with the official Joulescope UI, and CSV export of the range between a marker pair). The WebSocket format is in `docs/protocol.md`.

Add `--prefill` to the backend command to start with a finished 10 s capture already loaded.

## License

Copyright 2026 Darren Beckwith. Licensed under the [Apache License 2.0](LICENSE).

Portions follow the official [Joulescope UI](https://github.com/jetperch/pyjoulescope_ui) and [Joulescope driver](https://github.com/jetperch/joulescope_driver), Copyright Jetperch LLC, also under Apache 2.0. The source files concerned say so in their header comments.

This is an independent project, not an official Jetperch product.
