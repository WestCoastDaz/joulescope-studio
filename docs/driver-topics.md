# JS220 driver topics

Topics the backend uses through `pyjoulescope_driver`, each confirmed against three sources:

- **Device**: the metadata a real JS220 publishes (`python -m pyjoulescope_driver metadata --open restore`), read from serial 005958 with driver 2.5.9 on 2026-12-04.
- **Driver**: the installed `pyjoulescope_driver` 2.5.9 package source (`record.py`, `entry_points/statistics.py`, `entry_points/gpi.py`, `binding.pyx`).
- **UI**: the official Joulescope UI 1.8.3, `joulescope_ui/devices/jsdrv/js220.py`, `device.py` and `js220_fuse.py` (Apache 2.0, Jetperch LLC).

All topics are relative to the device path, such as `u/js220/005958`.

## Opening

| What | Confirmed by | Notes |
| --- | --- | --- |
| `Driver.open(path, 'restore')` | Driver, UI | Keeps the instrument's settings. The other mode, `'defaults'`, resets them, which sets the current range to off and so disconnects the target. The backend always uses `restore`. |
| `c/fw/version`, `s/fpga/version` (u32, read-only) | Device, UI | Major in bits 31–24, minor in 23–16, patch in 15–0. The fuse needs both at 1.1.0 or later. |
| `@/!remove` | Driver | Published with the device path when a device is unplugged. |

## Streaming

| Topic | Type | Confirmed by | Notes |
| --- | --- | --- | --- |
| `s/i/ctrl`, `s/i/!data` | bool / stream | Device, Driver, UI | Current, float32 amperes. |
| `s/v/ctrl`, `s/v/!data` | bool / stream | Device, Driver, UI | Voltage, float32 volts. |
| `s/p/ctrl`, `s/p/!data` | bool / stream | Device, Driver, UI | Power. **Not used**: the backend computes I × V per sample itself. |
| `s/gpi/0/ctrl` … `s/gpi/3/ctrl`, `s/gpi/N/!data` | bool / stream | Device, Driver, UI | General-purpose inputs, 1 bit per sample, eight to a byte, first sample in bit 0. |
| `s/gpi/7/ctrl`, `s/gpi/7/!data` | bool / stream | Device, Driver, UI | The BNC trigger input. For Milestone 6. |
| `h/fs` | u32 | Device, UI | Sample rate of the analog signals. The instrument's default is 2 000 000; the backend sets 1 000 000 on open, as the UI does. A host-side setting. The Sample rate setting publishes it with one of 1 000 000, 200 000, 100 000, 50 000, 20 000, 10 000, 5 000, 2 000 or 1 000, keeping only the values the instrument's own `h/fs` metadata lists. Rates below 1 000 000 are covered by tests against a stand-in driver but have **not yet been tried on a real JS220**. |

A `!data` message is a dict with `sample_id`, `sample_rate`, `decimate_factor`, `utc`, `time_map` and `data`. The sample index at the delivered rate is `sample_id // decimate_factor`, and the delivered rate is `sample_rate // decimate_factor` (Driver `record.py`, UI `_signal_forward_factory`).

Observed on the device:

- Each signal arrives in its own messages with its own block sizes, so the backend lines them up by sample index (`backend/align.py`).
- With `h/fs` at 1 MHz, current and voltage arrive at 1 MHz, but the **GPIs still arrive at 2 MHz** with `decimate_factor` 1. They are only reduced on the instrument when `s/gpi/+/dwnN/mode` (off, toggle, first, majority) is set, which the UI calls the GPI filter. The backend leaves that setting alone and keeps every second GPI sample instead, so a GPI pulse shorter than 1 µs can be missed.

## Current range and target power

| Topic | Type | Confirmed by | Notes |
| --- | --- | --- | --- |
| `s/i/range/mode` | u8 | Device, Driver, UI | 0 `off`, 4 `auto`, 5 `manual` (also 6 and 7, test modes). **The default is `off`.** |
| `s/i/range/select` | u8 | Device, UI | Range bitmap for manual mode. Not used. |

**Cut power** publishes `s/i/range/mode` = `off`; **Restore power** publishes `auto` (UI `_current_range_update`). The backend reads this topic on open and never writes it except for those two clicks.

## Multimeter (on-instrument statistics)

| Topic | Type | Confirmed by | Notes |
| --- | --- | --- | --- |
| `s/stats/scnt` | u32 | Device, Driver, UI | Samples per statistics block, counted at 1 Msps, up to 1 000 000. 500 000 gives 2 Hz. |
| `s/stats/ctrl` | bool | Device, Driver, UI | Enable. |
| `s/stats/value` | stream | Driver, UI | A dict: `signals.{current,voltage,power}.{avg,std,min,max}.value` and `accumulators.{charge,energy}.value`. |
| `s/stats/!clear` | bool | Device | Clears the accumulators. Not used: like the UI, the backend subtracts the values seen when the multimeter started. |

## Fuse

| Topic | Type | Confirmed by | Notes |
| --- | --- | --- | --- |
| `s/fuse/N/en` | bool | Device, UI | Enable, for N = 0, 1 (configurable, off by default) and 30, 31 (the instrument's "range fuse" and "max fuse", on by default, "disable at your own risk"). Read only by the backend. |
| `s/fuse/N/F`, `s/fuse/N/K` | u32 | Device, UI | Accumulation constant (4q14) and dissipation constant (8q10) for fuses 0 and 1. Read only. |
| `s/fuse/N/engaged` | bool | Device, UI | 1 when the fuse has tripped. |
| `s/fuse/+/!clear` | bool | Device, UI | Clears every engaged fuse. Published only on the **Reset** click. |

The instrument holds only F and K, not the thresholds the UI's fuse editor shows. From `js220_fuse.py`, with T = 1 / (61·F)², the trip threshold is √(T·K) and the time constant is about 1/K. The UI's default (1 A, 2 A, 0.25 s) gives F = 288, K = 1178, which is what serial 005958 reported, with fuses 0 and 1 disabled and fuses 30 and 31 enabled.

## Not yet confirmed by use

Everything above was exercised on hardware except the three writes that affect the target: `s/i/range/mode` = `off`, `s/i/range/mode` = `auto`, and `s/fuse/+/!clear`. Their names and values are confirmed from the device metadata and the UI source, and they are covered by tests against a stand-in driver, but they have not been sent to a real JS220 from this backend.
