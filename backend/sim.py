"""Simulated JS220.

The signal model is a vectorised port of the one in docs/capture-view-mockup.html:
8 uA sleep, a ~12 mA radio burst every 1 s (starting at 0.2 s), a 0.8 mA sensor wake
every 250 ms, GPI0 = TX_EN, GPI1 = SENSOR, GPI2 = UART, GPI3 idle.

Every sample is a pure function of its index, so any range can be regenerated exactly.
"""

from __future__ import annotations

import threading
import time

import numpy as np

from .device import ChunkCallback, DeviceInfo, SampleChunk


def signal_model(sample_id: int, n: int, fs: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return (current A, voltage V, gpi bits) for samples [sample_id, sample_id + n)."""
    idx = np.arange(sample_id, sample_id + n, dtype=np.int64)
    t = idx / fs
    # Phases come from integer arithmetic so burst edges land on the same samples every time.
    d = (idx % fs) / fs - 0.2  # time since the radio burst began, within each second
    q = ((idx * 4) % fs) / fs * 0.25  # time since the last 250 ms sensor tick

    in_radio = (d >= 0) & (d < 0.0125)
    ramp = (d >= 0) & (d < 0.0025)
    plateau = (d >= 0.0025) & (d < 0.0085)
    rx = (d >= 0.0085) & (d < 0.0105)
    tail = (d >= 0.0105) & (d < 0.0125)
    sensor = (q < 0.0012) & ~in_radio

    i = 8e-6 + 1.5e-6 * np.sin(t * 377)
    i = i + np.where(ramp, 4e-3 * (d / 0.0025), 0.0)
    i = i + np.where(plateau, 12e-3 + 0.6e-3 * np.sin(d * 9000), 0.0)
    i = i + np.where(rx, 5.5e-3, 0.0)
    i = i + np.where(tail, 1.2e-3 * (1 - (d - 0.0105) / 0.002), 0.0)
    i = i + np.where(sensor, 0.8e-3 * (1 + 0.2 * np.sin(q * 20000)), 0.0)

    v = 3.30 - 9 * i + 0.002 * np.sin(t * 911)

    g0 = (d >= 0.002) & (d < 0.0085)
    g1 = sensor
    uart_low = tail & (np.floor((d - 0.0105) / 0.00013).astype(np.int64) % 3 == 0)
    g2 = ~uart_low
    gpi = g0.astype(np.uint8) | (g1.astype(np.uint8) << 1) | (g2.astype(np.uint8) << 2)

    return i.astype(np.float32), v.astype(np.float32), gpi


class SimDevice:
    """Stand-in for the JS220 that implements the `Device` interface.

    `generate` returns any sample range on demand; `start` streams the same samples
    in real time from a background thread, the way the driver's callbacks will.
    """

    def __init__(self, sample_rate: int = 1_000_000, chunk_s: float = 0.01):
        self.info = DeviceInfo(
            model="JS220",
            serial="SIM00001",
            sample_rate=sample_rate,
            sim=True,
            gpi_labels=("TX_EN", "SENSOR", "UART", ""),
        )
        self._chunk = max(1, round(sample_rate * chunk_s))
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._lock = threading.Lock()

    def generate(self, sample_id: int, n: int) -> SampleChunk:
        i, v, gpi = signal_model(sample_id, n, self.info.sample_rate)
        return SampleChunk(sample_id, i, v, gpi)

    def open(self) -> None:
        pass

    def close(self) -> None:
        self.stop()

    def start(self, on_chunk: ChunkCallback) -> None:
        with self._lock:
            if self._thread is not None:
                raise RuntimeError("already streaming")
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, args=(on_chunk,), name="sim-stream", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        """Stop streaming. Safe to call from any thread except the stream thread,
        and safe to call twice; no chunk is delivered after it returns."""
        with self._lock:
            thread, self._thread = self._thread, None
            if thread is not None:
                self._stop.set()
                thread.join()

    def status(self) -> dict:
        return {
            "power": True,
            "fuse": {"tripped": False, "threshold_a": 1.0, "duration_s": 0.01},
            "range": "auto",
        }

    def _run(self, on_chunk: ChunkCallback) -> None:
        """Emit whole chunks paced against the wall clock, starting at sample 0."""
        fs = self.info.sample_rate
        began = time.monotonic()
        sent = 0
        while not self._stop.is_set():
            due = int((time.monotonic() - began) * fs)
            while due - sent >= self._chunk and not self._stop.is_set():
                on_chunk(self.generate(sent, self._chunk))
                sent += self._chunk
            self._stop.wait(self._chunk / fs / 2)
