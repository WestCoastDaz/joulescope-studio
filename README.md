# Joulescope Studio

An improved desktop UI for the [Joulescope](https://www.joulescope.com) JS220 energy analyzer, inspired by [Saleae Logic 2](https://www.saleae.com).

Current, voltage, power and the four digital inputs share one timeline. Scroll to zoom, drag to pan, and shift-drag to measure the charge and energy of anything you see.

![Joulescope Studio showing a 10 second capture, with a marker pair measuring one part of it](docs/screenshot.png)

*A capture from the built-in simulator.*

## Features

- **One fixed layout.** Every channel is stacked on the same time axis, with an overview strip above and one side panel. There are no floating windows to arrange.
- **Fast zoom that keeps the spikes.** Go from the whole capture down to individual samples. Wide views draw the minimum and maximum of every pixel, so short current spikes stay visible.
- **Measurements between markers.** Average, RMS, minimum and maximum current, charge, energy, and average and peak power, calculated from the raw samples.
- **Battery life estimate.** Enter a battery capacity to see how long it would last at the measured average current.
- **Triggers.** Start a capture on a digital input edge or a current level, with pre-trigger, single or repeat.
- **Multimeter.** Large live readouts, with or without a capture running.
- **Target control.** Cut or restore power to the target, and see and reset the JS220's fuse.
- **Files.** Open and save JLS files, compatible with the official Joulescope UI, and export a marked range as CSV.
- **Simulator.** Try everything without hardware.

## Try it without hardware

You need [`uv`](https://docs.astral.sh/uv/) and [Node.js](https://nodejs.org) (the version in `.nvmrc`).

Start the backend from the repository root:

```sh
uv sync
uv run python -m backend --sim --prefill
```

Start the frontend in a second terminal:

```sh
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. `--prefill` loads a finished 10 s capture; press **Start** to record a new one.

## Use it with a JS220

Quit the official Joulescope UI first, because only one program can use the instrument at a time. Then start the backend without `--sim`, and the frontend as above:

```sh
uv run python -m backend
```

If several instruments are connected, choose one with `--device u/js220/<serial>`.

**Target power:** opening the instrument keeps its present settings and never changes whether the target is powered. That only changes when you click **Cut power**, **Restore power** or the fuse **Reset**. A freshly plugged-in JS220 starts with its current path off, so expect to click **Restore power** once.

## Build the macOS app

```sh
./packaging/build-mac.sh
```

This builds `dist/Joulescope Studio.app`, which runs everything in one native window. The app isn't signed or notarised, so macOS will block copies sent to another Mac. See [docs/building-macos.md](docs/building-macos.md) for requirements, options and limits.

## Mouse and keyboard

| Input | Action |
|---|---|
| Scroll | Zoom around the pointer |
| Drag, or scroll sideways | Pan |
| Shift-drag | Measure with a new marker pair |
| `F` | Fit the whole capture |
| `+` / `-` | Zoom in / out |
| `←` / `→` | Pan |
| `M` | Place a marker at the pointer |
| `Shift`+`M` | Place a marker pair |
| `1` / `2` | Move the pair's first / second marker to the pointer |
| `[` / `]` | Select the previous / next pair |
| `Delete` | Remove the selected pair |

## Development

The Python backend talks to the instrument and streams to a Svelte frontend over a WebSocket. The frontend only ever receives the detail it can draw, which keeps long captures responsive.

```sh
uv run pytest                        # backend tests
(cd frontend && npm run check)       # frontend types
```

- [docs/protocol.md](docs/protocol.md): the WebSocket format
- [docs/driver-topics.md](docs/driver-topics.md): the JS220 driver topics in use
- [CLAUDE.md](CLAUDE.md): the project guide and architecture

The dev server sends `/ws` and `/api` to the backend on port 8000; set `JS_BACKEND=http://host:port` to change that. With `--sim`, `curl -X POST localhost:8000/api/sim/fuse-trip` trips the simulated fuse.

## License

Copyright 2026 Darren Beckwith. Licensed under the [Apache License 2.0](LICENSE).

Portions follow the official [Joulescope UI](https://github.com/jetperch/pyjoulescope_ui) and [Joulescope driver](https://github.com/jetperch/joulescope_driver), Copyright Jetperch LLC, also under Apache 2.0. The source files concerned say so in their header comments.

This is an independent project, not affiliated with or endorsed by Jetperch or Saleae.
