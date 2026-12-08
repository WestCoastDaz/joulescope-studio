"""The real JS220, through pyjoulescope_driver.

Every topic used here is listed in docs/driver-topics.md with where it was
confirmed. The way the device is opened, the fuse arithmetic and the statistics
handling follow the official UI, jetperch/pyjoulescope_ui (Apache 2.0,
Copyright Jetperch LLC): joulescope_ui/devices/jsdrv/js220.py and js220_fuse.py.

Nothing in this module changes what the target sees unless `set_power` or
`fuse_reset` is called, and those run only on an explicit user click. Opening
uses the driver's "restore" mode, which keeps the instrument's present
settings, and the current range is read but never written on open.
"""

from __future__ import annotations

import logging
import math
import queue
import threading
from dataclasses import replace

import numpy as np

from .align import StreamAligner, unpack_bits
from .device import METER_HZ, SAMPLE_RATES, ChunkCallback, DeviceInfo, MeterCallback, MeterReading

log = logging.getLogger(__name__)

SAMPLE_RATE = 1_000_000  # set on open; `set_sample_rate` changes it
FS_TOPIC = "h/fs"
STATS_RATE = 1_000_000  # on-instrument statistics always count full-rate samples

# signal name -> (streaming enable topic, data topic)
SIGNAL_TOPICS = {
    "i": ("s/i/ctrl", "s/i/!data"),
    "v": ("s/v/ctrl", "s/v/!data"),
    "gpi0": ("s/gpi/0/ctrl", "s/gpi/0/!data"),
    "gpi1": ("s/gpi/1/ctrl", "s/gpi/1/!data"),
    "gpi2": ("s/gpi/2/ctrl", "s/gpi/2/!data"),
    "gpi3": ("s/gpi/3/ctrl", "s/gpi/3/!data"),
}
RANGE_MODE = "s/i/range/mode"
FUSE_IDS = (0, 1, 30, 31)  # every fuse that reports "engaged"
FUSE_CONFIGURABLE = (0, 1)  # the two with thresholds
FUSE_NAMES = {0: "fuse 1", 1: "fuse 2", 30: "range fuse", 31: "max fuse"}  # as the official UI labels them
FUSE_MIN_VERSION = (1, 1, 0)  # firmware and FPGA version that added the fuse

# Fuse coefficient formats, from joulescope_ui/devices/jsdrv/js220_fuse.py.
_FUSE_I_SUM_LEN = 61
_FUSE_F_Q = 14
_FUSE_K_Q = 10


def fuse_from_coefficients(f_q: int, k_q: int) -> tuple[float, float] | None:
    """Turn the instrument's fuse coefficients back into (trip threshold in
    amperes, time constant in seconds). The inverse of the official UI's
    `fuse_to_config`; returns None for coefficients that describe no fuse."""
    f = f_q / 2**_FUSE_F_Q
    k = k_q / 2**_FUSE_K_Q
    if f <= 0 or k <= 0:
        return None
    t = 1 / (_FUSE_I_SUM_LEN * f) ** 2
    return math.sqrt(t * k), 1 / k


def _version(v: int) -> tuple[int, int, int]:
    return (v >> 24) & 0xFF, (v >> 16) & 0xFF, v & 0xFFFF


class JS220Device:
    """A JS220 that implements the `Device` interface.

    `driver` is injectable so the tests can run against a stand-in; by default
    a `pyjoulescope_driver.Driver` is created on `open`.

    Threads: the driver calls back on its own thread, where the handlers only
    update a flag or put the message on a queue. A "js220-align" thread turns
    queued stream messages into chunks.
    """

    def __init__(self, path: str | None = None, driver=None):
        self._path = path
        self._driver = driver
        self._owns_driver = driver is None
        self.info = DeviceInfo(model="JS220", serial="", sample_rate=SAMPLE_RATE, sim=False)
        self.sample_rates: tuple[int, ...] = (SAMPLE_RATE,)

        self._lock = threading.Lock()  # serialises start/stop and meter start/stop
        self._subs: list[tuple[str, object]] = []  # status subscriptions, kept for close
        self._present = False
        self._range_mode: str | None = None
        self._range_options: dict[int, str] = {}
        self._fuse_supported = False
        self._fuse_engaged = 0  # bitmap by fuse id
        self._fuse_config: dict | None = None  # {"enabled", "threshold_a", "duration_s"}

        self._stream: tuple[threading.Thread, threading.Event, list] | None = None
        self._meter: tuple[object, list] | None = None
        self.dropped = 0  # samples filled in for lost data during the last capture

    # ---- Open and close ----

    def _topic(self, sub: str) -> str:
        return f"{self._path}/{sub}"

    def open(self) -> None:
        if self._driver is None:
            from pyjoulescope_driver import Driver  # imported here so --sim works without it

            self._driver = Driver()
        d = self._driver
        if self._path is None:
            paths = [str(p) for p in d.device_paths() if "/js220/" in str(p)]
            if not paths:
                raise RuntimeError("no JS220 found; connect one, or run with --sim")
            if len(paths) > 1:
                raise RuntimeError(f"several JS220s found ({', '.join(paths)}); choose one with --device")
            self._path = paths[0]
        try:
            d.open(self._path, "restore")
        except Exception as e:
            raise RuntimeError(
                f"could not open {self._path}: {e}. Another program, such as the Joulescope UI, may be using it."
            ) from e
        self._present = True
        self.info = DeviceInfo(model="JS220", serial=self._path.split("/")[-1], sample_rate=SAMPLE_RATE, sim=False)

        d.publish(self._topic(FS_TOPIC), SAMPLE_RATE)  # host-side sample rate
        # Offer only the rates this instrument lists for itself.
        offered = self._options(FS_TOPIC)
        self.sample_rates = tuple(r for r in SAMPLE_RATES if r in offered) or (SAMPLE_RATE,)
        if SAMPLE_RATE not in self.sample_rates:
            self.sample_rates = (SAMPLE_RATE, *self.sample_rates)
        fw = _version(d.query(self._topic("c/fw/version")))
        fpga = _version(d.query(self._topic("s/fpga/version")))
        self._fuse_supported = fw >= FUSE_MIN_VERSION and fpga >= FUSE_MIN_VERSION
        log.info("opened %s: firmware %s, FPGA %s", self._path, fw, fpga)

        self._range_options = self._options(RANGE_MODE)
        self._subscribe(RANGE_MODE, "pub_retain", self._on_range_mode)
        if self._range_mode is None:  # nothing retained: ask once
            try:
                self._on_range_mode(RANGE_MODE, d.query(self._topic(RANGE_MODE)))
            except Exception as e:
                log.warning("could not read %s: %s", RANGE_MODE, e)
        if self._fuse_supported:
            for fuse_id in FUSE_IDS:
                self._subscribe(f"s/fuse/{fuse_id}/engaged", "pub_retain", self._on_fuse_engaged)
            self._read_fuse_config()
        self._subs.append(("@/!remove", self._on_remove))
        d.subscribe("@/!remove", "pub", self._on_remove)

    def close(self) -> None:
        self.stop()
        self.meter_stop()
        d = self._driver
        if d is None:
            return
        for topic, fn in self._subs:
            try:
                d.unsubscribe(topic, fn)
            except Exception as e:
                log.info("unsubscribe %s failed: %s", topic, e)
        self._subs.clear()
        if self._present:
            try:
                d.close(self._path)
            except Exception as e:
                log.info("close failed: %s", e)
            self._present = False
        if self._owns_driver:
            d.finalize()
            self._driver = None

    def _subscribe(self, sub: str, flags: str, fn) -> None:
        topic = self._topic(sub)
        self._driver.subscribe(topic, flags, fn)
        self._subs.append((topic, fn))

    def _options(self, sub: str) -> dict[int, str]:
        """The value -> name table from a topic's metadata, for decoding enums."""
        found: dict[int, str] = {}

        def on_meta(topic, value):
            if topic.rstrip("$").endswith(sub) and isinstance(value, dict):
                for option in value.get("options") or []:
                    if len(option) > 1:
                        found[int(option[0])] = str(option[1]).lower()

        try:
            self._driver.subscribe(self._topic(sub), "metadata_rsp_retain", on_meta)
            self._driver.unsubscribe(self._topic(sub), on_meta)
        except Exception as e:
            log.warning("no metadata for %s: %s", sub, e)
        return found

    # ---- Status (driver thread) ----

    def _on_remove(self, topic, value) -> None:
        if str(value) == self._path:
            log.warning("%s was unplugged", self._path)
            self._present = False

    def _on_range_mode(self, topic, value) -> None:
        if isinstance(value, str):
            self._range_mode = value.lower()
        elif value is not None:
            self._range_mode = self._range_options.get(int(value), str(value))

    def _on_fuse_engaged(self, topic, value) -> None:
        mask = 1 << int(topic.split("/")[-2])
        if value:
            self._fuse_engaged |= mask
        else:
            self._fuse_engaged &= ~mask

    def _read_fuse_config(self) -> None:
        """Which fuses are armed, and the thresholds of the armed configurable one.

        Fuses 0 and 1 are the user's, off unless enabled. Fuses 30 ("range")
        and 31 ("max") are the instrument's own protection and normally on.
        """
        d = self._driver
        try:
            armed = {n: bool(d.query(self._topic(f"s/fuse/{n}/en"))) for n in FUSE_IDS}
            limits = None
            for fuse_id in FUSE_CONFIGURABLE:
                if armed[fuse_id]:
                    limits = fuse_from_coefficients(
                        int(d.query(self._topic(f"s/fuse/{fuse_id}/F"))),
                        int(d.query(self._topic(f"s/fuse/{fuse_id}/K"))),
                    )
                    break
        except Exception as e:
            log.warning("could not read the fuse configuration: %s", e)
            self._fuse_config = None
            return
        self._fuse_config = {
            "enabled": any(armed.values()),
            "builtin": any(armed[n] for n in FUSE_IDS if n not in FUSE_CONFIGURABLE),
            "threshold_a": limits[0] if limits else None,
            "duration_s": limits[1] if limits else None,
        }

    def status(self) -> dict:
        mode = self._range_mode
        config = self._fuse_config or {"enabled": False, "builtin": False, "threshold_a": None, "duration_s": None}
        tripped = [FUSE_NAMES[n] for n in FUSE_IDS if self._fuse_engaged & (1 << n)]
        return {
            "present": self._present,
            # None when the instrument has not told us its range mode.
            "power": None if mode is None else mode != "off",
            "fuse": {"supported": self._fuse_supported, "tripped": bool(tripped), "tripped_names": tripped, **config},
            "range": mode or "unknown",
            "dropped": self.dropped,
        }

    # ---- Actions that affect the target: explicit user clicks only ----

    def set_power(self, on: bool) -> None:
        """Connect the target by returning to autoranging, or disconnect it by
        turning the current range off."""
        mode = "auto" if on else "off"
        self._driver.publish(self._topic(RANGE_MODE), mode)
        self._range_mode = mode

    def fuse_reset(self) -> None:
        if not self._fuse_supported:
            raise RuntimeError("this JS220's firmware has no fuse support")
        self._driver.publish(self._topic("s/fuse/+/!clear"), 0)
        self._read_fuse_config()

    # ---- Streaming ----

    def set_sample_rate(self, sample_rate: int) -> None:
        """Change the rate of the analog signals. A host-side setting: the
        instrument samples as before and the driver reduces the data."""
        if sample_rate not in self.sample_rates:
            raise ValueError(f"unsupported sample rate: {sample_rate}")
        with self._lock:
            if self._stream is not None:
                raise RuntimeError("stop the capture before changing the sample rate")
            self._driver.publish(self._topic(FS_TOPIC), sample_rate)
            self.info = replace(self.info, sample_rate=sample_rate)

    def start(self, on_chunk: ChunkCallback) -> None:
        with self._lock:
            if self._stream is not None:
                raise RuntimeError("already streaming")
            messages: queue.Queue = queue.Queue()
            stop = threading.Event()
            thread = threading.Thread(target=self._align, args=(messages, stop, on_chunk), name="js220-align", daemon=True)
            handlers = []
            self.dropped = 0
            thread.start()
            d = self._driver
            for name, (ctrl, data) in SIGNAL_TOPICS.items():
                fn = self._stream_handler(name, messages)
                d.subscribe(self._topic(data), "pub", fn)
                handlers.append((self._topic(data), fn))
            self._stream = (thread, stop, handlers)
            for ctrl, _ in SIGNAL_TOPICS.values():
                d.publish(self._topic(ctrl), 1)

    def stop(self) -> None:
        """Stop streaming. Safe to call twice; no chunk is delivered after it returns."""
        with self._lock:
            stream, self._stream = self._stream, None
            if stream is None:
                return
            thread, stop, handlers = stream
            d = self._driver
            for ctrl, _ in SIGNAL_TOPICS.values():
                try:
                    d.publish(self._topic(ctrl), 0)
                except Exception as e:  # such as an unplugged device
                    log.info("could not stop %s: %s", ctrl, e)
            for topic, fn in handlers:
                try:
                    d.unsubscribe(topic, fn)
                except Exception as e:
                    log.info("unsubscribe %s failed: %s", topic, e)
            stop.set()
            thread.join()

    @staticmethod
    def _stream_handler(name: str, messages: queue.Queue):
        def on_data(topic, value):  # driver thread: hand over and return
            messages.put((name, value))

        return on_data

    def _align(self, messages: queue.Queue, stop: threading.Event, on_chunk: ChunkCallback) -> None:
        aligner = StreamAligner()
        fs = self.info.sample_rate  # fixed while streaming
        warned: set[str] = set()
        while True:
            try:
                name, value = messages.get(timeout=0.05)
            except queue.Empty:
                if stop.is_set():
                    return
                continue
            if stop.is_set():
                return  # stop() promises no chunk after it returns
            data = value.get("data")
            if data is None:
                continue
            decimate = value["decimate_factor"] or 1
            rate = value["sample_rate"] // decimate
            sample_id = value["sample_id"] // decimate
            # The analog signals arrive at h/fs. The GPIs arrive at the full
            # 2 MHz unless the instrument's GPI filter is on; rather than change
            # that setting, keep the samples that fall on our sample times.
            step = rate // fs if name.startswith("gpi") else 1
            if rate != fs * step or step < 1:
                if name not in warned:
                    log.error("%s arrives at %d Hz, expected %d Hz; ignoring it", name, rate, fs)
                    warned.add(name)
                continue
            if name.startswith("gpi"):
                skip = -sample_id % step
                data = unpack_bits(data)[skip::step]
                sample_id = (sample_id + skip) // step
            else:
                data = np.asarray(data, dtype=np.float32)
            chunk = aligner.push(name, sample_id, data)
            self.dropped = aligner.filled
            if chunk is not None and len(chunk):
                on_chunk(chunk)

    # ---- Multimeter: on-instrument statistics ----

    def meter_start(self, on_reading: MeterCallback) -> None:
        with self._lock:
            if self._meter is not None:
                raise RuntimeError("multimeter already running")
            offsets: list[float] = []  # charge and energy when the multimeter started

            def on_stats(topic, value):  # driver thread
                charge = value["accumulators"]["charge"]["value"]
                energy = value["accumulators"]["energy"]["value"]
                if not offsets:
                    offsets.extend((charge, energy))
                signals = value["signals"]
                on_reading(
                    MeterReading(
                        i=signals["current"]["avg"]["value"],
                        v=signals["voltage"]["avg"]["value"],
                        p=signals["power"]["avg"]["value"],
                        charge=charge - offsets[0],
                        energy=energy - offsets[1],
                    )
                )

            d = self._driver
            topic = self._topic("s/stats/value")
            d.publish(self._topic("s/stats/scnt"), STATS_RATE // METER_HZ)
            d.subscribe(topic, "pub", on_stats)
            self._meter = (on_stats, [topic])
            d.publish(self._topic("s/stats/ctrl"), 1)

    def meter_stop(self) -> None:
        with self._lock:
            meter, self._meter = self._meter, None
            if meter is None:
                return
            on_stats, (topic,) = meter
            d = self._driver
            try:
                d.unsubscribe(topic, on_stats)
                d.publish(self._topic("s/stats/ctrl"), 0)
            except Exception as e:
                log.info("could not stop the multimeter: %s", e)
