"""Capture session: owns the device and the sample buffer, and answers view requests."""

from __future__ import annotations

import queue
import threading
from collections import deque

import numpy as np

from pathlib import Path

from . import files, settings as settings_mod
from .device import Device, MeterReading, SampleChunk
from .protocol import PROTOCOL_VERSION, View, channel_table
from .pyramid import SampleStore, samples_that_fit, store_bytes
from .sim import SimDevice
from .trigger import TriggerConfig, TriggerDetector, TriggerError, parse_trigger

LOOP_WINDOW_S = 3600.0  # the most a looping capture retains; the memory limit usually allows less


class Session:
    """Everything one backend process knows about the device and its capture.

    The WebSocket layer calls into this; it holds no connection state of its own,
    so any number of clients can share it.

    With a trigger set, Start arms it: samples flow but only the pre-trigger
    history is kept, and the previous capture stays on show. When the trigger
    fires, a new capture begins with that history, so the trigger sits at
    `trigger_s`. In repeat mode the trigger re-arms after each capture.

    Threads during a capture:
      device thread   -> puts chunks on a queue (and nothing else)
      capture thread  -> moves chunks from the queue into the store
      request threads -> read from the store
    """

    def __init__(self, device: Device, capacity_s: float = 10.0, settings_path: Path | None = None):
        """`settings_path` is where settings are kept between runs; None keeps
        them in memory only."""
        self.device = device
        self._settings_path = settings_path
        self.settings = settings_mod.load(settings_path)
        # Start at the saved sample rate if this device has it.
        saved = self.settings.sample_rate
        if saved is not None and saved != device.info.sample_rate and saved in device.sample_rates:
            try:
                device.set_sample_rate(saved)
            except Exception:
                pass  # keep the device's own rate
        self.settings.sample_rate = device.info.sample_rate
        self.fs = device.info.sample_rate
        self.store = SampleStore(self.fs, round(capacity_s * self.fs))  # empty until a capture starts
        self.channels = channel_table(device.info.gpi_labels)

        self._control = threading.Lock()  # serialises start_capture / stop_capture
        self._consumer: threading.Thread | None = None
        self._stop = threading.Event()
        self._running = False
        self._version = 0
        self._capture_id = 0  # changes whenever a different capture goes on show
        self._source: str | None = None  # file name, when the capture came from a file
        self._trigger = TriggerConfig()
        if self.settings.trigger:  # the trigger from the previous run
            try:
                self._trigger = parse_trigger(self.settings.trigger)
            except TriggerError:
                pass
        self._armed = False  # waiting for the trigger to fire
        self._trigger_s: float | None = None  # where the trigger sits in self.store
        self._meter_on = False
        self._meter: tuple[int, MeterReading] | None = None  # (sequence number, newest reading)
        if self.settings.meter:  # it was running when the previous run ended
            try:
                self.meter_start()
            except Exception:
                pass

    @property
    def running(self) -> bool:
        return self._running

    @property
    def version(self) -> int:
        """Changes whenever a capture starts or ends, so connections know to push `state`."""
        return self._version

    def set_trigger(self, config: TriggerConfig) -> None:
        """Set the trigger used by the next Start, and remember it for the next
        run. A capture already running keeps its own."""
        self._trigger = config
        saved = config.to_json()
        if saved != self.settings.trigger:
            self.settings.trigger = saved
            settings_mod.save(self.settings, self._settings_path)
        self._version += 1

    # ---- Settings and memory ----

    @property
    def memory_limit(self) -> int:
        """Bytes one capture's buffer may take."""
        return self.settings.memory_limit_mb * 1_000_000

    @property
    def loop_samples(self) -> int:
        """How many samples a looping capture retains at the present settings."""
        return max(1, min(round(LOOP_WINDOW_S * self.fs), samples_that_fit(self.memory_limit)))

    def update_settings(self, changes: dict) -> None:
        """Apply and save validated settings. Raises SettingsError with a
        message for the user. They take effect from the next capture."""
        changes = settings_mod.checked(changes)
        with self._control:
            rate = changes.get("sample_rate")
            if rate is not None and rate != self.fs:
                if self._running:
                    raise settings_mod.SettingsError("stop the capture before changing the sample rate")
                if rate not in self.device.sample_rates:
                    raise settings_mod.SettingsError(f"this device does not offer {rate} samples per second")
                try:
                    self.device.set_sample_rate(rate)
                except Exception as e:
                    raise settings_mod.SettingsError(f"could not set the sample rate: {e}") from e
                self.fs = rate
            before = settings_mod.asdict(self.settings)
            for key, value in changes.items():
                if key == "ui":
                    value = {**self.settings.ui, **value}  # preferences are set one at a time
                    if len(value) > settings_mod.UI_MAX_KEYS:
                        raise settings_mod.SettingsError("too many view preferences")
                if key not in ("trigger", "meter"):  # those follow `trigger.set` and the multimeter itself
                    setattr(self.settings, key, value)
            if settings_mod.asdict(self.settings) != before:
                settings_mod.save(self.settings, self._settings_path)
                self._version += 1

    def _check_fits(self, samples: int) -> None:
        need = store_bytes(samples)
        if need > self.memory_limit:
            raise ValueError(
                f"that capture needs {need / 1e9:.1f} GB and the memory limit is "
                f"{self.memory_limit / 1e9:.1f} GB; choose a shorter duration or a lower sample rate, "
                "or raise the limit in Settings"
            )

    def start_capture(self, duration_s: float | None) -> bool:
        """Begin a new capture, replacing the previous one. With a duration it
        stops by itself at that length; with None it loops, keeping as much of
        the most recent data as the memory limit allows (LOOP_WINDOW_S at
        most) until stopped. With a trigger set it waits for the trigger
        first, and needs a duration. A duration that does not fit in the memory
        limit raises ValueError.
        Returns False if a capture is already running."""
        with self._control:
            if self._running:
                return False
            trigger = self._trigger if self._trigger.enabled else None
            if trigger is not None and duration_s is None:
                raise ValueError("a triggered capture needs a fixed duration, not looping")
            if duration_s is not None:
                self._check_fits(round(duration_s * self.fs))
            if self._consumer is not None:
                self._consumer.join()  # finished already; just reap it
            if trigger is not None:
                store = None  # made when the trigger fires
                limit = round(duration_s * self.fs)
            elif duration_s is None:
                store = SampleStore(self.fs, self.loop_samples, loop=True)
                limit = 0
            else:
                store = SampleStore(self.fs, round(duration_s * self.fs))
                limit = store.limit
            chunks: queue.Queue[SampleChunk] = queue.Queue()
            stop = threading.Event()
            if store is not None:
                self._show(store, None)
            self._armed = store is None
            self._stop = stop
            self._running = True
            self._version += 1
            self._consumer = threading.Thread(
                target=self._consume, args=(store, chunks, stop, trigger, limit), name="capture", daemon=True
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

    def _consume(
        self,
        store: SampleStore | None,
        chunks: queue.Queue,
        stop: threading.Event,
        trigger: TriggerConfig | None,
        limit: int,
    ) -> None:
        """Capture thread. `store` is None while armed and waiting for the trigger."""
        pre_keep = min(round(trigger.pre_s * self.fs), limit - 1) if trigger else 0
        detector = TriggerDetector(trigger, self.fs) if trigger else None
        history: deque[SampleChunk] = deque()  # the newest chunks, at least pre_keep samples
        held = 0
        try:
            while True:
                try:
                    chunk = chunks.get(timeout=0.05)
                except queue.Empty:
                    if stop.is_set():
                        return
                    continue
                if store is None:
                    at = detector.feed(chunk.i, chunk.gpi)
                    if at is None:
                        history.append(chunk)
                        held += len(chunk)
                        while held - len(history[0]) >= pre_keep:
                            held -= len(history.popleft())
                        continue
                    store = self._begin_triggered(history, chunk, at, pre_keep, limit)
                    history.clear()
                    held = 0
                elif trigger is not None:
                    # Device sample numbers no longer match the capture's own.
                    store.append(SampleChunk(len(store), chunk.i, chunk.v, chunk.gpi))
                else:
                    store.append(chunk)
                if store.full:  # the requested duration has been captured
                    if trigger is not None and trigger.mode == "repeat" and not stop.is_set():
                        store.finish()
                        store = None
                        detector = TriggerDetector(trigger, self.fs)
                        self._armed = True
                        self._version += 1
                        continue
                    self.device.stop()
                    return
        finally:
            if store is not None:
                store.finish()
            self._armed = False
            self._running = False
            self._version += 1

    def _begin_triggered(
        self, history: deque, chunk: SampleChunk, at: int, pre_keep: int, limit: int
    ) -> SampleStore:
        """The trigger fired on sample `at` of `chunk`: start the capture with
        up to `pre_keep` samples from before it."""
        parts = [*history, SampleChunk(0, chunk.i[:at], chunk.v[:at], chunk.gpi[:at])]
        i, v, gpi = (np.concatenate([getattr(c, name) for c in parts]) for name in ("i", "v", "gpi"))
        n = min(pre_keep, len(i))
        cut = len(i) - n
        store = SampleStore(self.fs, limit)
        store.append(SampleChunk(0, i[cut:], v[cut:], gpi[cut:]))
        store.append(SampleChunk(n, chunk.i[at:], chunk.v[at:], chunk.gpi[at:]))
        self._show(store, n / self.fs)
        self._armed = False
        self._version += 1
        return store

    # ---- Multimeter ----

    def meter_start(self) -> None:
        with self._control:
            if self._meter_on:
                return
            self._meter = None
            self.device.meter_start(self._on_meter)
            self._meter_on = True
            self._remember_meter(True)
            self._version += 1

    def meter_stop(self, remember: bool = True) -> None:
        """`remember=False` is for shutting down: the multimeter stops, but the
        next run still starts it."""
        with self._control:
            if not self._meter_on:
                return
            self.device.meter_stop()
            self._meter_on = False
            if remember:
                self._remember_meter(False)
            self._version += 1

    def _remember_meter(self, on: bool) -> None:
        if self.settings.meter != on:
            self.settings.meter = on
            settings_mod.save(self.settings, self._settings_path)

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
        self._show(store, None)

    def _show(self, store: SampleStore, trigger_s: float | None, source: str | None = None) -> None:
        """Put a different capture on show."""
        self._trigger_s = trigger_s
        self._source = source
        self.store = store
        self._capture_id += 1

    # ---- Files ----

    def save_jls(self, path: str) -> int:
        """Write the capture on show to a JLS file. Not while one is being recorded."""
        if self._running and not self._armed:
            raise files.FileError("stop the capture before saving it")
        return files.save_jls(self.store, path, self.device.info, self._trigger_s)

    def load_jls(self, path: str, name: str) -> files.Loaded:
        """Replace the capture on show with one read from a JLS file."""
        with self._control:
            if self._running:
                raise files.FileError("stop the capture before opening a file")
            loaded = files.load_jls(path, samples_that_fit(self.memory_limit))
            self._show(loaded.store, loaded.trigger_s, name)
            self._version += 1
            return loaded

    def view(self, t0: float, t1: float, px: int, channel_ids: list[int], live: bool = False) -> View:
        """Envelopes for [t0, t1). With `live`, only the span is used: the window
        is placed so it ends at the newest sample (or starts at the oldest
        retained sample until the capture is longer than the span)."""
        store = self.store
        if live:
            span = t1 - t0
            t0 = max(store.start / store.fs, len(store) / store.fs - span)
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
            "armed": self._armed,
            "trigger_s": self._trigger_s,
            "trigger": self._trigger.to_json(),
            **self.device.status(),
            "capture_id": self._capture_id,
            "source": self._source,
            "sample_rate": store.fs,  # of the capture on show; a file may differ from the device
            "start_s": store.start / store.fs,
            "captured_s": n / store.fs,
            "avg_current_a": store.mean_current,
            "duration_s": None if store.loop else store.limit / store.fs,
            "buffer": {"used": round(cap * min(n, room) / room), "cap": cap},
            # What the next capture will use.
            "device_rate": self.fs,
            "settings": {
                "memory_limit_mb": self.settings.memory_limit_mb,
                "battery_mah": self.settings.battery_mah,
                "ui": self.settings.ui,
            },
            "memory": {
                "limit": self.memory_limit,
                "bytes_per_s": store_bytes(self.fs * 60) / 60,
                "loop_s": self.loop_samples / self.fs,
                "ram": settings_mod.physical_memory(),
            },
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
                "sample_rates": list(self.device.sample_rates),
            },
            "channels": self.channels,
            "state": self.state(),
        }
