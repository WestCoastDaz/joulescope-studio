"""Capture session: owns the device and the sample buffer, and answers view requests."""

from __future__ import annotations

import queue
import threading

import numpy as np

from .device import Device, SampleChunk
from .envelope import compute_view
from .protocol import CH_CURRENT, CH_POWER, CH_VOLTAGE, PROTOCOL_VERSION, View, channel_table
from .sim import SimDevice

BYTES_PER_SAMPLE = 4 + 4 + 4 + 1  # i, v, p as float32 and gpi as uint8


class CaptureBuffer:
    """Fixed-capacity sample store. One writer appends; readers take snapshots.

    Samples below the committed length are never rewritten, so a snapshot's
    array views stay valid without holding the lock.
    """

    def __init__(self, capacity: int):
        self.capacity = capacity
        self._i = np.empty(capacity, dtype=np.float32)
        self._v = np.empty(capacity, dtype=np.float32)
        self._p = np.empty(capacity, dtype=np.float32)
        self._gpi = np.empty(capacity, dtype=np.uint8)
        self._n = 0
        self._lock = threading.Lock()

    def __len__(self) -> int:
        with self._lock:
            return self._n

    @property
    def full(self) -> bool:
        return len(self) >= self.capacity

    def append(self, chunk: SampleChunk) -> int:
        """Append as much of `chunk` as fits. Returns the number of samples stored."""
        with self._lock:
            start = self._n
        if chunk.sample_id != start:
            raise ValueError(f"expected sample {start}, got {chunk.sample_id}")
        k = min(len(chunk), self.capacity - start)
        end = start + k
        self._i[start:end] = chunk.i[:k]
        self._v[start:end] = chunk.v[:k]
        # Power is computed per sample here, before any decimation.
        np.multiply(chunk.i[:k], chunk.v[:k], out=self._p[start:end])
        self._gpi[start:end] = chunk.gpi[:k]
        with self._lock:
            self._n = end
        return k

    def snapshot(self) -> tuple[dict[int, np.ndarray], np.ndarray]:
        n = len(self)
        analog = {CH_CURRENT: self._i[:n], CH_VOLTAGE: self._v[:n], CH_POWER: self._p[:n]}
        return analog, self._gpi[:n]


class Session:
    """Everything one backend process knows about the device and its capture.

    The WebSocket layer calls into this; it holds no connection state of its own,
    so any number of clients can share it.

    Threads during a capture:
      device thread   -> puts chunks on a queue (and nothing else)
      capture thread  -> moves chunks from the queue into the buffer
      request threads -> read snapshots of the buffer
    """

    def __init__(self, device: Device, capacity_s: float = 10.0):
        self.device = device
        self.fs = device.info.sample_rate
        self.buffer = CaptureBuffer(round(capacity_s * self.fs))
        self.channels = channel_table(device.info.gpi_labels)

        self._control = threading.Lock()  # serialises start_capture / stop_capture
        self._consumer: threading.Thread | None = None
        self._stop = threading.Event()
        self._running = False
        self._version = 0

    @property
    def running(self) -> bool:
        return self._running

    @property
    def version(self) -> int:
        """Changes whenever a capture starts or ends, so connections know to push `state`."""
        return self._version

    def start_capture(self, duration_s: float) -> bool:
        """Begin a new capture of `duration_s`, replacing the previous one.
        Returns False if a capture is already running."""
        with self._control:
            if self._running:
                return False
            if self._consumer is not None:
                self._consumer.join()  # finished already; just reap it
            buffer = CaptureBuffer(round(duration_s * self.fs))
            chunks: queue.Queue[SampleChunk] = queue.Queue()
            stop = threading.Event()
            self.buffer = buffer
            self._stop = stop
            self._running = True
            self._version += 1
            self._consumer = threading.Thread(
                target=self._consume, args=(buffer, chunks, stop), name="capture", daemon=True
            )
            self._consumer.start()
            self.device.start(chunks.put)
            return True

    def stop_capture(self) -> None:
        """Stop the running capture, if any, keeping what was captured."""
        with self._control:
            consumer, self._consumer = self._consumer, None
            if consumer is None:
                return
            # Stop the device first so the queue is complete, then let the
            # capture thread drain it and exit.
            self.device.stop()
            self._stop.set()
            consumer.join()

    def _consume(self, buffer: CaptureBuffer, chunks: queue.Queue, stop: threading.Event) -> None:
        try:
            while True:
                try:
                    chunk = chunks.get(timeout=0.05)
                except queue.Empty:
                    if stop.is_set():
                        return
                    continue
                buffer.append(chunk)
                if buffer.full:  # the requested duration has been captured
                    self.device.stop()
                    return
        finally:
            self._running = False
            self._version += 1

    def prefill(self, sim: SimDevice, duration_s: float) -> None:
        """Load a finished capture straight from the simulator's signal model."""
        total = min(round(duration_s * self.fs), self.buffer.capacity)
        done = len(self.buffer)
        while done < total:
            done += self.buffer.append(sim.generate(done, min(self.fs, total - done)))

    def view(self, t0: float, t1: float, px: int, channel_ids: list[int], live: bool = False) -> View:
        """Envelopes for [t0, t1). With `live`, only the span is used: the window
        is placed so it ends at the newest sample (or starts at 0 until the
        capture is longer than the span)."""
        analog, gpi = self.buffer.snapshot()
        if live:
            span = t1 - t0
            t0 = max(0.0, len(gpi) / self.fs - span)
            t1 = t0 + span
        return compute_view(analog, gpi, self.fs, t0, t1, px, channel_ids)

    def state(self) -> dict:
        buffer = self.buffer
        n = len(buffer)
        return {
            "wave": self._running,
            "meter": False,
            **self.device.status(),
            "captured_s": n / self.fs,
            "duration_s": buffer.capacity / self.fs,
            "buffer": {"used": n * BYTES_PER_SAMPLE, "cap": buffer.capacity * BYTES_PER_SAMPLE},
        }

    def hello(self) -> dict:
        info = self.device.info
        return {
            "type": "hello",
            "protocol": PROTOCOL_VERSION,
            "device": {
                "model": info.model,
                "serial": info.serial,
                "sample_rate": info.sample_rate,
                "sim": info.sim,
            },
            "channels": self.channels,
            "state": self.state(),
        }
