# Building the macOS app

`packaging/build-mac.sh` produces `dist/Joulescope Studio.app`: the Python
backend and the built frontend in one native window. The window is a system
web view (pywebview) and the bundle is made with PyInstaller, so the app
carries its own Python and needs nothing installed to run.

## What you need

- macOS 12 or later
- [`uv`](https://docs.astral.sh/uv/), which fetches Python 3.12 and the Python packages
- Node.js with `npm`, for the frontend

## Build

From the repository root:

```
./packaging/build-mac.sh
```

The script does two things:

1. `npm ci && npm run build` in `frontend/`, which writes `frontend/dist/`.
2. `uv run --group desktop pyinstaller packaging/joulescope-studio.spec`,
   which bundles `backend/`, the driver, `pyjls` and `frontend/dist/` into the app.

It takes about a minute. The result is `dist/Joulescope Studio.app` (about
60 MB). `build/` holds PyInstaller's working files and can be deleted. Both
folders are ignored by git.

The app does not pick up source changes: run the script again after editing
the backend or the frontend.

## Run

```
open "dist/Joulescope Studio.app"
```

or double-click it in Finder; it can be moved to `/Applications`.

The app opens the JS220 when it starts. If it cannot (nothing plugged in, or
another program such as the stock Joulescope UI is using it), it shows a page
with **Try again** and **Use the simulator**.

Options, when started from a terminal:

```
"dist/Joulescope Studio.app/Contents/MacOS/Joulescope Studio" [--sim] [--device u/js220/<serial>] [--port N]
```

- `--sim` starts on the simulator without looking for hardware.
- `--device` chooses one JS220 when several are connected.
- `--port` fixes the local port the app serves on (by default, any free port).
  The app only listens on `127.0.0.1`.

## Run without bundling

To try the same window from a checkout, which is quicker while changing the
desktop launcher:

```
(cd frontend && npm run build)
uv run --group desktop python -m backend.desktop [--sim]
```

For everyday frontend work the browser setup in the README is better, since it
reloads on save.

## How it fits together

| File | Role |
|---|---|
| `backend/desktop.py` | Opens the device, runs the server on a background thread, opens the window, and shuts everything down when the window closes |
| `backend/app.py` | `create_app(session, static_dir)` serves the built frontend at `/` next to the API |
| `packaging/launcher.py` | Entry point PyInstaller starts |
| `packaging/joulescope-studio.spec` | What goes in the bundle, the app's name, identifier and version |
| `packaging/build-mac.sh` | The two build steps above |

The version shown in Finder is `VERSION` in the spec file; keep it in step
with `pyproject.toml`.

## Settings

Everything the app remembers is in `~/Library/Application Support/Joulescope Studio/settings.json`: the memory limit, sample rate and battery capacity, the view preferences (grid, min/max mode, pins, duration, GPI rows, open panel), the last trigger, whether the multimeter was running, and the window's size and position. A window saved on a screen that is no longer connected opens at the default place with its saved size. Delete the file to go back to the defaults.

## Icon

`packaging/icon.icns` is drawn by `packaging/make_icon.py`. To change the design, edit the script and run `uv run --no-project --with pillow python packaging/make_icon.py`, then build again. Finder can keep showing the old icon for a while; `touch "dist/Joulescope Studio.app"` usually refreshes it.

## Limits

- **Not signed or notarised.** The app runs on the Mac that built it. A copy
  sent to another Mac is blocked by Gatekeeper until it is signed with an Apple
  Developer ID and notarised.
- **One architecture.** The bundle matches the Mac it was built on (Apple
  Silicon or Intel); it is not a universal build.
- **One program per device.** Quit the stock Joulescope UI, and any backend
  started with `python -m backend`, before opening the app on real hardware.
