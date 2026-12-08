"""Save and load captures as JLS files, and export a range as CSV.

The JLS layout matches what the official Joulescope tools write (see
`pyjoulescope_driver/record.py`, Apache 2.0, Jetperch LLC): one source named
after the instrument, and fixed-rate signals called `current`, `voltage`,
`power` and `gpi[0]`..`gpi[3]`. Files saved here open in the official UI, and
its recordings open here.
"""

from __future__ import annotations

import io
import json
import math
from dataclasses import dataclass
from typing import Iterator

import numpy as np
from pyjls import DataType, Reader, SignalType, Writer

from .device import DeviceInfo, SampleChunk
from .protocol import CH_CURRENT, CH_POWER, CH_VOLTAGE
from .pyramid import SampleStore

BLOCK = 1_000_000  # samples per read or write; a multiple of 8 so GPI bits pack whole bytes
MAX_LOAD_SAMPLES = 60_000_000  # about 1 GB in memory; the session passes its own limit
MAX_CSV_ROWS = 5_000_000
USER_DATA_META = 0x0A53  # 12 bits at most; marks this app's entry among a file's user data

_ANALOG = (("current", "A", CH_CURRENT), ("voltage", "V", CH_VOLTAGE), ("power", "W", CH_POWER))


class FileError(ValueError):
    """A problem with a file or a request, worded for the user."""


@dataclass
class Loaded:
    store: SampleStore
    trigger_s: float | None
    truncated: bool  # the file was longer than the memory limit allows
    missing: list[str]  # signals the file did not have, filled with zeros


def save_jls(store: SampleStore, path: str, info: DeviceInfo, trigger_s: float | None) -> int:
    """Write everything the store holds. Returns the number of samples written."""
    first, end = store.start, len(store)
    if end <= first:
        raise FileError("there is no capture to save")
    with Writer(path) as wr:
        wr.user_data(USER_DATA_META, json.dumps({"app": "joulescope-studio", "trigger_s": trigger_s}).encode())
        wr.source_def(
            source_id=1,
            name=f"{info.model}-{info.serial}",
            vendor="Jetperch",
            model=info.model,
            version="",
            serial_number=info.serial,
        )
        signal_id = 0
        for name, units, _ in _ANALOG:
            signal_id += 1
            wr.signal_def(signal_id, source_id=1, signal_type=SignalType.FSR, data_type=DataType.F32,
                          sample_rate=store.fs, name=name, units=units)  # fmt: skip
        for k in range(4):
            wr.signal_def(4 + k, source_id=1, signal_type=SignalType.FSR, data_type=DataType.U1,
                          sample_rate=store.fs, name=f"gpi[{k}]", units="")  # fmt: skip
        for a in range(first, end, BLOCK):
            b = min(end, a + BLOCK)
            analog, gpi = store.raw(a, b)
            at = a - first
            for n, (_, _, channel) in enumerate(_ANALOG, start=1):
                wr.fsr_f32(n, at, np.ascontiguousarray(analog[channel], dtype=np.float32))
            for k in range(4):
                # packbits pads the last byte with zeros; readers trim to the analog length.
                wr.fsr(4 + k, at, np.packbits((gpi >> k) & 1, bitorder="little"))
    return end - first


def load_jls(path: str, max_samples: int = MAX_LOAD_SAMPLES) -> Loaded:
    """Read a JLS file into a new store. Signals are found by name; any that
    are absent are zeros, and power is always recomputed per sample from
    current and voltage."""
    try:
        reader = Reader(path)
    except Exception as e:
        raise FileError(f"not a readable JLS file: {e}") from e
    with reader as rd:
        by_name = {s.name: s for s in rd.signals.values() if s.signal_id != 0 and s.signal_type == SignalType.FSR}
        current = by_name.get("current")
        if current is None or current.data_type != DataType.F32:
            raise FileError("the file has no current signal")
        fs = int(current.sample_rate)
        if fs <= 0 or current.length <= 0:
            raise FileError("the file's current signal is empty")
        voltage = by_name.get("voltage")
        gpis = [by_name.get(f"gpi[{k}]") for k in range(4)]
        missing = [n for n, s in [("voltage", voltage), *((f"gpi[{k}]", g) for k, g in enumerate(gpis))] if s is None]
        for s in (voltage, *gpis):
            if s is not None and int(s.sample_rate) != fs:
                raise FileError(f"signal {s.name} has a different sample rate from current, which is not supported")

        total = int(current.length)
        n = min(total, max(1, max_samples))
        store = SampleStore(fs, n)
        for a in range(0, n, BLOCK):
            k = min(BLOCK, n - a)

            def analog(sig) -> np.ndarray:
                if sig is None or a >= sig.length:
                    return np.zeros(k, dtype=np.float32)
                got = np.asarray(rd.fsr(sig.signal_id, a, min(k, sig.length - a)), dtype=np.float32)
                out = np.zeros(k, dtype=np.float32)
                out[: len(got)] = np.nan_to_num(got)  # JLS marks skipped samples with NaN
                return out

            gpi = np.zeros(k, dtype=np.uint8)
            for bit, sig in enumerate(gpis):
                if sig is None or sig.data_type != DataType.U1 or a >= sig.length:
                    continue
                m = min(k, sig.length - a)
                bits = np.unpackbits(np.asarray(rd.fsr(sig.signal_id, a, m), dtype=np.uint8), bitorder="little")[:m]
                gpi[: len(bits)] |= bits << bit
            store.append(SampleChunk(a, analog(current), analog(voltage), gpi))
        store.finish()

        trigger_s = None

        def on_user_data(meta, data) -> bool:
            nonlocal trigger_s
            if meta != USER_DATA_META:
                return False
            try:
                value = json.loads(bytes(data) if not isinstance(data, str) else data).get("trigger_s")
                if isinstance(value, (int, float)) and math.isfinite(value) and 0 <= value <= n / fs:
                    trigger_s = float(value)
            except (ValueError, AttributeError, TypeError):
                pass
            return True

        rd.user_data(on_user_data)
    return Loaded(store, trigger_s, total > n, missing)


CSV_HEADER = "time_s,current_A,voltage_V,power_W,gpi0,gpi1,gpi2,gpi3\n"


def csv_range(store: SampleStore, t0: float, t1: float) -> tuple[int, int]:
    """The sample range [a, b) a CSV export of [t0, t1) covers, checked against the limit."""
    a = min(max(round(t0 * store.fs), store.start), len(store))
    b = min(max(round(t1 * store.fs), a), len(store))
    if b <= a:
        raise FileError("the selection holds no samples")
    if b - a > MAX_CSV_ROWS:
        raise FileError(f"the selection has {b - a:,} samples; CSV export is limited to {MAX_CSV_ROWS:,}")
    return a, b


def csv_rows(store: SampleStore, a: int, b: int) -> Iterator[bytes]:
    """One row per sample of [a, b), in pieces. Time counts from the start of the capture."""
    decimals = max(0, math.ceil(math.log10(store.fs)))
    fmt = [f"%.{decimals}f", "%.9g", "%.9g", "%.9g", "%d", "%d", "%d", "%d"]
    yield CSV_HEADER.encode()
    step = 100_000
    for lo in range(a, b, step):
        hi = min(b, lo + step)
        analog, gpi = store.raw(lo, hi)
        table = np.empty((hi - lo, 8), dtype=np.float64)
        table[:, 0] = np.arange(lo, hi) / store.fs
        table[:, 1] = analog[CH_CURRENT]
        table[:, 2] = analog[CH_VOLTAGE]
        table[:, 3] = analog[CH_POWER]
        for k in range(4):
            table[:, 4 + k] = (gpi >> k) & 1
        out = io.BytesIO()
        np.savetxt(out, table, fmt=fmt, delimiter=",")
        yield out.getvalue()
