# Joulescope Studio — project guide

A new desktop UI for the **Joulescope JS220** energy analyzer. It replaces the stock Joulescope UI's floating dock panels and clunky waveform navigation with a single fixed layout modelled on Saleae Logic 2: all channels on one timeline, fast zoom and pan, timing-marker measurements, and a right-hand panel.

The approved design is `docs/capture-view-mockup.html`. It is the visual and interaction spec. It is a design-tool file (Design Component format), so it won't run on its own. Read its markup for layout, colours and spacing, and read its `<script>` for the simulated signal model and the measurement math.

## Stack

- **Backend:** Python 3.12+, `pyjoulescope_driver` (the official C driver with Python bindings), FastAPI and a WebSocket for streaming. Use `uv` for the environment.
- **Frontend:** Vite, TypeScript and Svelte (or React if you have a strong reason). The waveform area is a **custom Canvas2D/WebGL renderer**, not a charting library.
- **Packaging (later):** pywebview or Tauri wrapping the local web app. In development, run the backend and open the frontend in a browser.
- Licence-compatible reuse: the official UI, `jetperch/pyjoulescope_ui`, is Apache 2.0. Borrow from it freely (calibration handling, range-switch filtering, JLS file I/O) and keep the attribution.

## Architecture

```
JS220 --USB--> pyjoulescope_driver --> backend
                                        ├─ ring buffer of raw samples (I, V, GPI0–3)
                                        ├─ min/max pyramid (decimation levels ×4 or ×10)
                                        ├─ statistics (multimeter + A1–A2 selection)
                                        └─ WebSocket API ──> frontend
                                                              ├─ timeline renderer
                                                              ├─ overview strip
                                                              └─ panels / top bar
```

- **The frontend never receives raw samples for a wide view.** It asks for `(t0, t1, pixel_width)` and gets back per-pixel `min/max` (plus `mean` for analog channels) from the right pyramid level. This keeps zoom from 10 s down to µs smooth, and stops short spikes from being averaged away.
- Power is computed as I × V per sample *before* decimation, not from decimated I and V.
- Use a binary WebSocket transport (Float32Array frames) for waveform data, and JSON for control messages.
- **Simulator first:** `backend/sim.py` implements the same device interface as the real driver, using the signal model in the mockup's script (8 µA sleep, ~12 mA radio burst every 1 s, 0.8 mA sensor wake every 250 ms, GPI0 = TX_EN, GPI1 = SENSOR, GPI2 = UART). Everything must work in simulator mode without hardware: run with `--sim`.

## Driver notes — verify before relying on them

`pyjoulescope_driver` uses a PubSub topic API (`Driver()`, `device_paths()`, `open()`, `publish(topic, value)`, `subscribe(topic, flags, fn)`). **Don't guess topic names.** Confirm each one against the installed package source and against how `pyjoulescope_ui` uses it, then record the confirmed names in `docs/driver-topics.md`. Topics needed:

- streaming enable for current, voltage, power and GPI, and their `!data` callbacks
- sample rate / frequency setting
- current range mode (auto vs fixed); **"cut power" = setting the current range to off**, which disconnects the target
- on-device statistics (used for the multimeter)
- the JS220 fuse: its thresholds, its tripped status, and how to reset it
- the GPI trigger inputs

## UI spec (from the mockup)

- **Top bar, left to right:** Start/Stop (green to start, red while running), Start/Stop multimeter, device chip (model, serial, sample rate), duration, trigger chip (summary, click opens the Trigger panel, × removes all triggers) · spacer · fuse status (OK/tripped, thresholds, Reset) · Cut/Restore power (red when cut) · settings.
- **Multimeter row:** shown while the multimeter runs. Large readouts for current, voltage, power, charge and energy.
- **Timeline:** overview strip with a viewport box, time ruler, then stacked channels: Current 170 px, Voltage 100, Power 100, GPI0–3 40 each. Each channel label has a colour strip, name, live value and range. Each trace is a min/max envelope.
- **Channel colours:** Current `#f5a524`, Voltage `#38bdf8`, Power `#a78bfa`, GPI0 `#4ade80`, GPI1 `#f472b6`, GPI2 `#facc15`, GPI3 `#94a3b8`. Theme: background `#17191c`, panels `#1f2226`/`#262a2f`, borders `#2c3036`, text `#e7e9ec`, muted text `#9aa1aa`, markers `#3b82f6`/`#7fb3ff`. Fonts: Inter, JetBrains Mono for numbers. 8 px corner radius.
- **Navigation:** scroll zooms around the cursor, drag pans, shift-drag creates a selection or marker pair, `F` fits, `+`/`−` zoom, `M` adds a marker, and there is a "Zoom to A1–A2" button. Clicking or dragging in the overview strip moves the view.
- **Right panel with icon rail:** Measurements (A1→A2: Δt, average/RMS/min/max current, charge, energy, average/peak power, projected battery life), Timing markers (list, add pair), Trigger (removable condition cards, "+ GPI edge", "+ Current level", "Remove all", combine any/all, pre-trigger, single/repeat).
- **Status bar:** waveform/meter/target state, captured duration, buffer use, range, supply voltage.

## Milestones (do them in order, each one demoable)

1. **Scaffold + simulator:** backend with `--sim`, frontend shell matching the mockup's static layout.
2. **Live streaming:** Start/Stop, WebSocket data path, current trace scrolling in real time.
3. **Timeline engine:** min/max pyramid, zoom/pan/fit, overview strip, ruler, all 7 channels.
4. **Markers + measurements:** A1/A2 markers you can drag, Measurements panel.
5. **Device controls:** real hardware connection, multimeter, cut/restore power, fuse status and reset.
6. **Triggers:** add/remove conditions, pre-trigger, single/repeat.
7. **Files:** save/load captures in JLS format (use `pyjls`), and CSV export of a selection.

## Conventions

- Tests: `pytest` for the backend; the pyramid and measurement math need unit tests against known signals (for example, a constant 1 mA for 10 ms gives exactly 10 µC).
- Keep device I/O off the asyncio event loop: driver callbacks push into a thread-safe queue.
- Hardware actions that affect the target (cut power, fuse reset) need an explicit user click. Never trigger them automatically.
