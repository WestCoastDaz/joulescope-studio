"""Capture session: owns the device and the sample buffer, and answers view requests."""

from __future__ import annotations

import queue
import threading

from .device import Device, MeterReading, SampleChunk
from .protocol import PROTOCOL_VERSION, View, channel_table
from .pyramid import SampleStore
from .sim import SimDevice

LOOP_WINDOW_S = 60.0  # how much a looping capture retains


class Session:
    """Everything one backend process knows about the device and its capture.

    The WebSocket layer calls into this; it holds no connection state of its own,
    so any number of clients can share it.

    Threads during a capture:
      device thread   -> puts chunks on a queue (and nothing else)
      capture thread  -> moves chunks from the queue into the store
      request threads -> read from the store
    """

    def __init__(self, device: Device, capacity_s: float = 10.0):
        self.device = device
        self.fs = device.info.sample_rate
        self.store = SampleStore(self.fs, round(capacity_s * self.fs))  # empty until a capture starts
        self.channels = channel_table(device.info.gpi_labels)

        self._control = threading.Lock()  # serialises start_capture / stop_capture
        self._consumer: threading.Thread | None = None
        self._stop = threading.Event()
        self._running = False
        self._version = 0
        self._meter_on = False
        self._meter: tuple[int, MeterReading] | None = None  # (sequence number, newest reading)

    @property
    def running(self) -> bool:
        return self._running

    @property
    def version(self) -> int:
        """Changes whenever a capture starts or ends, so connections know to push `state`."""
        return self._version

    def start_capture(self, duration_s: float | None) -> bool:
        """Begin a new capture, replacing the previous one. With a duration it
        stops by itself at that length; with None it loops, keeping the most
        recent LOOP_WINDOW_S seconds until stopped.
        Returns False if a capture is already running."""
        with self._control:
            if self._running:
                return False
            if self._consumer is not None:
                self._consumer.join()  # finished already; just reap it
            if duration_s is None:
                store = SampleStore(self.fs, round(LOOP_WINDOW_S * self.fs), loop=True)
            else:
                store = SampleStore(self.fs, round(duration_s * self.fs))
            chunks: queue.Queue[SampleChunk] = queue.Queue()
            stop = threading.Event()
            self.store = store
            self._stop = stop
            self._running = True
            self._version += 1
            self._consumer = threading.Thread(
                target=self._consume, args=(store, chunks, stop), name="capture", daemon=True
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

    def _consume(self, store: SampleStore, chunks: queue.Queue, stop: threading.Event) -> None:
        try:
            while True:
                try:
                    chunk = chunks.get(timeout=0.05)
                except queue.Empty:
                    if stop.is_set():
                        return
                    continue
                store.append(chunk)
                if store.full:  # the requested duration has been captured
                    self.device.stop()
                    return
        finally:
            store.finish()
            self._running = False
            self._version += 1

    # ---- Multimeter ----

    def meter_start(self) -> None:
        with self._control:
            if self._meter_on:
                return
            self._meter = None
            self.device.meter_start(self._on_meter)
            self._meter_on = True
            self._version += 1

    def meter_stop(self) -> None:
        with self._control:
            if not self._meter_on:
                return
            self.device.meter_stop()
            self._meter_on = False
            self._version += 1

    def _on_meter(self, reading: MeterReading) -> None:
        """Device thread: keep only the newest reading for connections to pick up."""
        seq = self._meter[0] + 1 if self._meter else 1
        self._meter = (seq, reading)

    @property
    def meter(self) -> tuple[int, MeterReading] | None:
        return self._meter if self._meter_on else None

    # ---- Target actions. Call these only for an explicit user click. ----

    def set_power(self, on: bool) -> None:
        self.device.set_power(on)
        self._version += 1

    def fuse_reset(self) -> None:
        self.device.fuse_reset()
        self._version += 1

    def prefill(self, sim: SimDevice, duration_s: float) -> None:
        """Load a finished capture straight from the simulator's signal model."""
        store = SampleStore(self.fs, round(duration_s * self.fs))
        done = 0
        while not store.full:
            done += store.append(sim.generate(done, self.fs))
        store.finish()
        self.store = store

    def view(self, t0: float, t1: float, px: int, channel_ids: list[int], live: bool = False) -> View:
        """Envelopes for [t0, t1). With `live`, only the span is used: the window
        is placed so it ends at the newest sample (or starts at the oldest
        retained sample until the capture is longer than the span)."""
        store = self.store
        if live:
            span = t1 - t0
            t0 = max(store.start / self.fs, len(store) / self.fs - span)
            t1 = t0 + span
        return store.view(t0, t1, px, channel_ids)

    def stats(self, t0: float, t1: float) -> dict:
        """Exact measurements over [t0, t1), for the A1-A2 selection."""
        return self.store.stats(t0, t1)

    def state(self) -> dict:
        store = self.store
        n = len(store)
        cap = store.nbytes
        room = store.capacity if store.loop else store.limit  # samples it can hold
        return {
            "wave": self._running,
            "meter": self._meter_on,
            **self.device.status(),
            "start_s": store.start / self.fs,
            "captured_s": n / self.fs,
            "avg_current_a": store.mean_current,
            "duration_s": None if store.loop else store.limit / self.fs,
            "buffer": {"used": round(cap * min(n, room) / room), "cap": cap},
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
