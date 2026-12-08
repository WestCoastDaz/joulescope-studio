# WebSocket protocol (version 1)

One socket at `/ws`. Text frames carry JSON control messages; binary frames carry waveform data.
Time is always float64 seconds from the start of the capture.

The implementations are `backend/protocol.py` and `frontend/src/lib/protocol.ts`. Change all three together.

## JSON messages

Every message is an object with a `type`. Requests carry a client-chosen `req` (unsigned 32-bit integer) that the reply echoes.

### Implemented

**`hello`** (server → client, once on connect)

```json
{
  "type": "hello",
  "protocol": 1,
  "device": { "model": "JS220", "serial": "SIM00001", "sample_rate": 1000000, "sim": true,
              "sample_rates": [1000000, 200000, 100000, 50000, 20000, 10000, 5000, 2000, 1000] },
  "channels": [
    { "id": 0, "key": "i", "name": "Current", "kind": "analog", "unit": "A", "color": "#f5a524" },
    { "id": 3, "key": "gpi0", "name": "GPI0 · TX_EN", "kind": "digital", "unit": "", "color": "#4ade80" }
  ],
  "state": { }
}
```

Channel ids: 0 current, 1 voltage, 2 power, 3–6 GPI0–3.

**`state`** (server → client)

```json
{
  "wave": false,
  "capture_id": 3,
  "source": null,
  "sample_rate": 1000000,
  "armed": false,
  "trigger_s": null,
  "trigger": { "conditions": [], "combine": "any", "pre_s": 0.02, "mode": "single" },
  "meter": false,
  "power": true,
  "present": true,
  "fuse": { "supported": true, "enabled": true, "builtin": true, "tripped": false, "tripped_names": [], "threshold_a": 1.0, "duration_s": 0.01 },
  "dropped": 0,
  "range": "auto",
  "start_s": 0.0,
  "captured_s": 10.0,
  "duration_s": 10.0,
  "avg_current_a": 0.000101,
  "buffer": { "used": 162000000, "cap": 162000000 },
  "device_rate": 1000000,
  "settings": { "memory_limit_mb": 2000, "battery_mah": 220, "ui": { "hideGrid": true, "duration": 30 } },
  "memory": { "limit": 2000000000, "bytes_per_s": 17170000, "loop_s": 116.4, "ram": 17179869184 }
}
```

This object is the `state` field of `hello`. It is also pushed as `{"type": "state", "state": {...}}` at 20 Hz while a capture is running, and once when a capture starts or ends.

- `wave` is true while a capture is running.
- `captured_s` is the time of the newest sample, counted from the start of the capture.
- `start_s` is the oldest time still held. It is 0 except in a looping capture that has run longer than its window, where only `[start_s, captured_s]` can be viewed.
- `duration_s` is the length a fixed capture will reach, or null for a looping capture.
- `avg_current_a` is the average current over the whole capture so far (including data a looping capture has dropped), or null before the first sample. The battery-life estimate uses it.
- `buffer` is the memory used and reserved, in bytes, including the pyramid.
- `device_rate` is the sample rate the next capture will use (`sample_rate` is that of the capture on show).
- `settings` holds the saved settings that are not reported elsewhere. `memory.limit` is the most bytes one capture may take, `bytes_per_s` what a capture takes per second at `device_rate`, `loop_s` how much a looping capture keeps, and `ram` the computer's memory (null if unknown).

**`capture.start`** (client → server)

```json
{ "type": "capture.start", "duration_s": 10 }
```

Starts a new capture, discarding the previous one. `duration_s` is a number of seconds up to 86400, and the capture stops by itself when it reaches that length. A duration whose buffer would exceed the memory limit is refused with `bad_request`. With `"duration_s": null` the capture loops: it runs until stopped and keeps as much of the most recent data as the memory limit allows (`memory.loop_s`, an hour at most). There is no direct reply; the next `state` shows `wave: true`. If a capture is already running the reply is an `error` with code `busy`.

**`capture.stop`** (client → server)

```json
{ "type": "capture.stop" }
```

Stops the running capture and keeps what was captured. It does nothing if no capture is running.

**`view.request`** (client → server)

```json
{ "type": "view.request", "req": 7, "t0": 4.1915, "t1": 4.2215, "px": 1870, "channels": [0, 1, 2, 3, 4, 5, 6], "live": false }
```

`t1 > t0`, `1 ≤ px ≤ 8192`, `channels` is a non-empty list of distinct ids. The reply is a binary view frame.

`live` is optional. When it is true only the span `t1 − t0` is used: the backend places the window so it ends at the newest sample (or starts at the oldest held sample until the capture is longer than the span), and the frame's `t0`/`t1` say where it landed. The client follows a running capture by sending a live request on each animation frame, one at a time.

**`stats.request`** (client → server) and **`stats.result`** (server → client)

```json
{ "type": "stats.request", "req": 8, "t0": 4.2, "t1": 4.213 }
```

```json
{
  "type": "stats.result", "req": 8, "t0": 4.2, "t1": 4.213, "n": 13000,
  "i_avg": 0.0069, "i_rms": 0.0083, "i_min": 0.0000065, "i_max": 0.0126,
  "charge": 0.0000892, "energy": 0.000286, "p_avg": 0.022, "p_max": 0.0402
}
```

Exact measurements over `[t0, t1)`, with `t1 ≥ t0`. They are computed from the raw samples, not from the pyramid.

- The times are rounded to the nearest sample and clipped to what is held. The reply's `t0`, `t1` and `n` (sample count) say what was used.
- Units are SI: amperes, coulombs (`charge`), joules (`energy`) and watts.
- When no samples fall in the range, `n` is 0 and the eight values are null.

**`error`** (server → client)

```json
{ "type": "error", "req": 7, "code": "bad_request", "message": "px must be an integer from 1 to 8192" }
```

Codes: `bad_request`, `unknown_type`, `busy`. `req` is null when the request could not be parsed.

#### Settings

```json
{ "type": "settings.set", "settings": { "memory_limit_mb": 4000, "sample_rate": 100000, "battery_mah": 1000 } }
```

Any subset of these keys, plus `ui`: an object of view preferences (booleans, numbers or short strings, at most 32) that the backend merges into what it has, stores without interpreting, and returns in `state.settings.ui`. The trigger set with `trigger.set` is saved the same way and restored on the next run. `memory_limit_mb` is in decimal megabytes (100 to 256000). `sample_rate` must be one of `device.sample_rates` and cannot change while a capture runs. `battery_mah` is the capacity used for the battery-life estimate. They apply from the next capture, are echoed in `state`, and are saved to a settings file (see `backend/settings.py`) so they survive a restart. A bad value gets `bad_request`.

#### Device controls

| Message | Direction | Meaning |
| --- | --- | --- |
| `meter.start`, `meter.stop` | C→S | Start or stop the multimeter. `state.meter` follows. |
| `meter {i, v, p, charge, energy}` | S→C | Sent at 2 Hz while the multimeter runs. `i`, `v`, `p` are averages over the last half second (A, V, W); `charge` (C) and `energy` (J) count from when the multimeter started. On hardware these are the instrument's own statistics. |
| `power.set {on}` | C→S | Connect (`true`) or disconnect (`false`) the target. **Send only from an explicit user click.** |
| `fuse.reset` | C→S | Clear a tripped fuse, which reconnects the target. **Send only from an explicit user click.** |

A failed device command gets `error` with code `device_error`.

State fields for the device:

- `present`: false once a real device has been unplugged.
- `power`: whether the target is connected. `null` if the instrument has not reported its range mode. A tripped fuse also disconnects the target without changing `power`.
- `range`: current range mode, `auto`, `off`, `manual` or `unknown`.
- `fuse.supported`: false on firmware older than 1.1.0. `fuse.enabled`: whether any fuse is armed. `fuse.builtin`: whether the instrument's own range or max fuse is armed (they normally are). `fuse.threshold_a` and `fuse.duration_s`: trip threshold and time constant of the armed user-configured fuse, `null` when only the built-in fuses are armed. `fuse.tripped_names`: which fuses have tripped.
- `dropped`: samples filled in (by holding the last value) for data lost between the instrument and the backend during this capture.

The backend pushes `state` whenever any of these change, including a fuse that trips by itself.

In simulator mode only, `POST /api/sim/fuse-trip` trips the simulated fuse so the reset can be tried.

#### Triggers

`trigger.set` (C→S) sets the trigger the next `capture.start` will use. It is shared by all clients and echoed in `state.trigger`.

```json
{
  "type": "trigger.set",
  "conditions": [
    { "kind": "gpi_edge", "gpi": 1, "edge": "falling" },
    { "kind": "current_level", "direction": "above", "level_a": 0.005, "min_s": 0.0005 }
  ],
  "combine": "any",
  "pre_s": 0.02,
  "mode": "single"
}
```

- `gpi_edge`: `gpi` 0–3, `edge` `rising` or `falling`. True on the first sample after the change.
- `current_level`: `direction` `above` or `below`, `level_a` in amperes, `min_s` the time it must hold (0 to 10 s). True from the sample that completes `min_s` until the current crosses back.
- `combine`: `any` fires on the first edge, or when a level condition becomes true. `all` fires on the first sample where every condition is true at once, so an edge counts only while the level conditions hold.
- `pre_s`: history kept before the trigger. `mode`: `single` or `repeat`.
- At most 8 conditions. An empty list turns the trigger off.

With a trigger set, `capture.start` needs a `duration_s` (looping is refused with `bad_request`) and arms the trigger:

1. `state.wave` and `state.armed` are true. The previous capture stays available, unchanged.
2. When the trigger fires, a new capture replaces it. It starts with up to `pre_s` of history (less if the trigger came sooner after arming), so the trigger sits at `state.trigger_s`. `armed` becomes false.
3. At `duration_s` total length the capture ends. In `single` mode `wave` becomes false. In `repeat` mode `armed` becomes true again and the finished capture stays on show until the next trigger.

`capture.stop` works at any point. `state.trigger_s` is `null` for an untriggered capture.

## Files (HTTP)

Files go over plain HTTP rather than the WebSocket, so the browser's own save and open dialogs can be used.

| Request | Meaning |
|---|---|
| `GET /api/capture.jls` | The capture on show as a JLS file, sent as a download. `409` while a capture is being recorded or when there is nothing to save. |
| `POST /api/capture?name=<file name>` | Open a JLS file: the request body is the file's bytes. Replaces the capture on show. Replies `{ok, samples, sample_rate, truncated, missing[]}`; `400` with `detail` if it cannot be read or a capture is running. |
| `GET /api/export.csv?t0=<s>&t1=<s>` | Raw samples of `[t0, t1)` as CSV, one row per sample: `time_s,current_A,voltage_V,power_W,gpi0,gpi1,gpi2,gpi3`. `400` for an empty range or more than 5,000,000 samples. |

JLS files use the official layout: one source named `<model>-<serial>` and fixed-rate signals `current`, `voltage`, `power` (float32) and `gpi[0]`..`gpi[3]` (1 bit), so they open in the official Joulescope UI and its recordings open here. On opening:

- Only `current` is required. Missing signals are zeros and are listed in `missing`. Power is recomputed per sample from current and voltage.
- Samples the file marks as skipped (NaN) become zero.
- At most 60,000,000 samples are loaded; `truncated` says the file was longer.
- A trigger position saved by this app is restored to `state.trigger_s`.

Related state fields: `capture_id` changes whenever a different capture goes on show (a new capture, a trigger firing, a file opened); `source` is the file name of an opened file, else `null`; `sample_rate` is that of the capture on show, which for an opened file may differ from the device's.

## Binary view frame

Little-endian. Every section is a multiple of 4 bytes, so the planes can be read in place as `Float32Array`.

| Offset | Type | Field |
|---|---|---|
| 0 | 4 bytes | magic `JSV1` |
| 4 | u32 | `req` |
| 8 | f64 | `t0` |
| 16 | f64 | `t1` |
| 24 | u32 | `n_bins` |
| 28 | u16 | `n_ch` |
| 30 | u16 | `flags` (bit 0 = raw) |
| 32 | `n_ch` × 4 bytes | channel table: u8 channel id, u8 kind (0 analog, 1 digital), u16 reserved |
| 32 + 4·`n_ch` | float32 planes | `n_bins` values each, in table order |

Planes per channel: analog has `min`, `max`, `mean`, `std` (the standard deviation of the samples in the bin); digital has `min`, `max` (values 0 or 1).

- With `dt = (t1 − t0) / n_bins`, bin `k` covers `[t0 + k·dt, t0 + (k+1)·dt)`.
- Bins with no captured samples are NaN.
- Bins are built from whole entries of the min/max pyramid, so a bin's edges can sit up to one entry (always less than one bin) away from the exact boundary. Extremes are never lost: every sample in the window lands in some bin.
- While a capture is running, the last few samples (less than one bin's worth) may not appear until their pyramid entry is complete.
- **Raw mode:** when the request asks for one sample per pixel or finer, `n_bins` is the number of samples in the window (fewer than `px`), `t0`/`t1` are snapped outward to sample boundaries, and bin `k` is the single sample at `t0 + k·dt`. In this mode `min = max = mean` and `std` is 0.
- Power is I × V computed per sample before any reduction.
