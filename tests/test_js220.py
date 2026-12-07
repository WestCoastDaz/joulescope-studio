"""The JS220 device class against a stand-in for pyjoulescope_driver.

The stand-in records every publish, so these tests also pin down the rule that
nothing touches the target unless the user asks.
"""

import queue
import time

import numpy as np
import pytest

from backend.js220 import RANGE_MODE, JS220Device, fuse_from_coefficients

PATH = "u/js220/000123"
V_1_3_0 = (1 << 24) | (3 << 16)
TARGET_TOPICS = ("s/i/range", "s/fuse", "s/gpo", "c/trigger")


class FakeDriver:
    def __init__(self, paths=(PATH,), retained=None):
        self.paths = list(paths)
        self.retained = {
            f"{PATH}/c/fw/version": V_1_3_0,
            f"{PATH}/s/fpga/version": V_1_3_0,
            f"{PATH}/{RANGE_MODE}": 1,
            f"{PATH}/s/fuse/0/en": 1,
            f"{PATH}/s/fuse/0/F": 288,  # 1 A threshold, the official UI's default
            f"{PATH}/s/fuse/0/K": 1178,
            f"{PATH}/s/fuse/1/en": 0,
            f"{PATH}/s/fuse/1/F": 288,
            f"{PATH}/s/fuse/1/K": 1178,
            f"{PATH}/s/fuse/30/en": 1,
            f"{PATH}/s/fuse/31/en": 1,
            **(retained or {}),
        }
        self.meta = {f"{PATH}/{RANGE_MODE}": {"options": [[0, "off"], [1, "auto"], [2, "manual"]]}}
        self.published = []
        self.subs = []
        self.opened = None
        self.open_error = None

    def device_paths(self):
        return self.paths

    def open(self, path, mode=None):
        if self.open_error:
            raise self.open_error
        self.opened = (path, mode)

    def close(self, path):
        self.opened = None

    def finalize(self):
        pass

    def publish(self, topic, value, timeout=None):
        self.published.append((topic, value))

    def query(self, topic, timeout=None):
        return self.retained[topic]

    def subscribe(self, topic, flags, fn, timeout=None):
        self.subs.append((topic, fn))
        if flags == "metadata_rsp_retain" and topic in self.meta:
            fn(topic + "$", self.meta[topic])
        elif flags == "pub_retain" and topic in self.retained:
            fn(topic, self.retained[topic])

    def unsubscribe(self, topic, fn, timeout=None):
        self.subs.remove((topic, fn))

    def emit(self, sub, value):
        topic = sub if sub.startswith("@") else f"{PATH}/{sub}"
        for t, fn in list(self.subs):
            if t == topic:
                fn(topic, value)

    def target_publishes(self):
        return [(t, v) for t, v in self.published if any(k in t for k in TARGET_TOPICS)]


@pytest.fixture
def rig():
    driver = FakeDriver()
    device = JS220Device(driver=driver)
    device.open()
    yield device, driver
    device.close()


def test_open_restores_settings_and_never_touches_the_target(rig):
    device, driver = rig
    assert driver.opened == (PATH, "restore")
    assert device.info.serial == "000123" and device.info.sample_rate == 1_000_000 and not device.info.sim
    assert (f"{PATH}/h/fs", 1_000_000) in driver.published
    assert driver.target_publishes() == []


def test_status_reads_range_mode_and_fuse(rig):
    device, driver = rig
    s = device.status()
    assert s["present"] and s["power"] is True and s["range"] == "auto"
    assert s["fuse"]["supported"] and s["fuse"]["enabled"] and not s["fuse"]["tripped"]
    assert s["fuse"]["threshold_a"] == pytest.approx(1.0, abs=2e-3)

    driver.emit(RANGE_MODE, 0)
    assert device.status()["power"] is False and device.status()["range"] == "off"
    driver.emit("s/fuse/1/engaged", 1)
    driver.emit("s/fuse/31/engaged", 1)
    assert device.status()["fuse"]["tripped"]
    assert device.status()["fuse"]["tripped_names"] == ["fuse 2", "max fuse"]
    driver.emit("s/fuse/31/engaged", 0)
    driver.emit("s/fuse/1/engaged", 0)
    assert not device.status()["fuse"]["tripped"]
    assert driver.target_publishes() == []


def test_builtin_fuses_count_as_armed_when_the_user_fuses_are_off():
    # How a JS220 normally sits: fuses 1 and 2 disabled, range and max fuses on.
    driver = FakeDriver(retained={f"{PATH}/s/fuse/0/en": 0})
    device = JS220Device(driver=driver)
    device.open()
    fuse = device.status()["fuse"]
    assert fuse["enabled"] and fuse["builtin"]
    assert fuse["threshold_a"] is None and fuse["duration_s"] is None


def test_power_is_unknown_when_the_instrument_does_not_report_it():
    driver = FakeDriver()
    del driver.retained[f"{PATH}/{RANGE_MODE}"]
    device = JS220Device(driver=driver)
    device.open()
    assert device.status()["power"] is None and device.status()["range"] == "unknown"
    assert driver.target_publishes() == []


def test_old_firmware_has_no_fuse():
    old = (1 << 24) | 5
    driver = FakeDriver(retained={f"{PATH}/c/fw/version": old})
    device = JS220Device(driver=driver)
    device.open()
    assert not device.status()["fuse"]["supported"]
    with pytest.raises(RuntimeError):
        device.fuse_reset()
    assert driver.target_publishes() == []


def test_set_power_and_fuse_reset_publish_only_when_called(rig):
    device, driver = rig
    device.set_power(False)
    assert driver.target_publishes() == [(f"{PATH}/{RANGE_MODE}", "off")]
    assert device.status()["power"] is False
    device.set_power(True)
    assert driver.target_publishes()[-1] == (f"{PATH}/{RANGE_MODE}", "auto")
    device.fuse_reset()
    assert driver.target_publishes()[-1] == (f"{PATH}/s/fuse/+/!clear", 0)


def test_open_errors_are_explained():
    with pytest.raises(RuntimeError, match="no JS220"):
        JS220Device(driver=FakeDriver(paths=[])).open()
    with pytest.raises(RuntimeError, match="--device"):
        JS220Device(driver=FakeDriver(paths=[PATH, "u/js220/000456"])).open()
    busy = FakeDriver()
    busy.open_error = RuntimeError("jsdrv_open failed 18 PERMISSIONS")
    with pytest.raises(RuntimeError, match="Another program"):
        JS220Device(driver=busy).open()


def stream_message(sample_id, data):
    # The JS220 counts sample ids at 2 MHz and delivers 1 MS/s with decimate_factor 2.
    return {"sample_id": sample_id * 2, "decimate_factor": 2, "sample_rate": 2_000_000, "data": data}


def test_streaming_enables_signals_and_delivers_aligned_chunks(rig):
    device, driver = rig
    chunks = queue.Queue()
    device.start(chunks.put)
    for ctrl in ("s/i/ctrl", "s/v/ctrl", "s/gpi/0/ctrl", "s/gpi/3/ctrl"):
        assert (f"{PATH}/{ctrl}", 1) in driver.published
    assert not any("s/p/ctrl" in t for t, _ in driver.published)  # power is computed here, per sample

    n = 800
    i = np.linspace(0, 1, n, dtype=np.float32)
    driver.emit("s/i/!data", stream_message(5000, i))
    driver.emit("s/v/!data", stream_message(5000, np.full(n, 3.3, dtype=np.float32)))
    square = np.packbits((np.arange(n) // 4 % 2).astype(np.uint8), bitorder="little")
    driver.emit("s/gpi/0/!data", stream_message(5000, square))
    for k in (1, 2, 3):
        driver.emit(f"s/gpi/{k}/!data", stream_message(5000, np.zeros(n // 8, dtype=np.uint8)))

    chunk = chunks.get(timeout=2)
    assert chunk.sample_id == 0 and len(chunk) == n - 7
    assert np.array_equal(chunk.i, i[: n - 7])
    assert np.array_equal(chunk.gpi, (np.arange(n - 7) // 4 % 2))

    device.stop()
    assert (f"{PATH}/s/i/ctrl", 0) in driver.published
    assert not [t for t, _ in driver.subs if t.endswith("!data")]
    assert driver.target_publishes() == []


def test_gpi_at_full_rate_is_thinned_to_the_analog_rate(rig):
    # With the instrument's GPI filter off, GPIs arrive at 2 MHz, undecimated.
    device, driver = rig
    chunks = queue.Queue()
    device.start(chunks.put)
    n = 400
    for name in ("i", "v"):
        driver.emit(f"s/{name}/!data", stream_message(1000, np.zeros(n, dtype=np.float32)))
    fast = (np.arange(2 * n) // 2 % 2).astype(np.uint8)  # at 1 MS/s this reads 0, 1, 0, 1, ...
    for k in range(4):
        # An odd first sample id: the first sample falls between two of ours.
        driver.emit(
            f"s/gpi/{k}/!data",
            {"sample_id": 1999, "decimate_factor": 1, "sample_rate": 2_000_000,
             "data": np.packbits(np.concatenate([[1], fast]).astype(np.uint8), bitorder="little")},
        )
    chunk = chunks.get(timeout=2)
    device.stop()
    assert chunk.sample_id == 0 and len(chunk) > 300
    assert np.array_equal(chunk.gpi, (np.arange(len(chunk)) % 2) * 0b1111)


def stats_message(i, v, charge, energy):
    return {
        "signals": {
            "current": {"avg": {"value": i}},
            "voltage": {"avg": {"value": v}},
            "power": {"avg": {"value": i * v}},
        },
        "accumulators": {"charge": {"value": charge}, "energy": {"value": energy}},
    }


def test_multimeter_reports_charge_and_energy_since_it_started(rig):
    device, driver = rig
    readings = []
    device.meter_start(readings.append)
    assert (f"{PATH}/s/stats/scnt", 500_000) in driver.published
    assert (f"{PATH}/s/stats/ctrl", 1) in driver.published
    driver.emit("s/stats/value", stats_message(0.002, 3.3, 10.0, 33.0))
    driver.emit("s/stats/value", stats_message(0.004, 3.2, 10.5, 34.5))
    assert readings[0].charge == 0 and readings[0].energy == 0
    assert readings[1].i == 0.004 and readings[1].p == pytest.approx(0.0128)
    assert readings[1].charge == pytest.approx(0.5) and readings[1].energy == pytest.approx(1.5)
    device.meter_stop()
    assert (f"{PATH}/s/stats/ctrl", 0) in driver.published
    assert driver.target_publishes() == []


def test_unplugging_marks_the_device_absent(rig):
    device, driver = rig
    driver.emit("@/!remove", "u/js220/999999")
    assert device.status()["present"]
    driver.emit("@/!remove", PATH)
    assert not device.status()["present"]


def test_fuse_coefficients_round_trip_the_official_defaults():
    # fuse_to_config(1.0, 2.0, 0.25) in the official UI gives F=288 (4q14), K=1178 (8q10).
    threshold, tau = fuse_from_coefficients(288, 1178)
    assert threshold == pytest.approx(1.0, abs=2e-3)
    assert tau == pytest.approx(1 / (-4 * np.log(0.75)), rel=1e-3)
    assert fuse_from_coefficients(0, 0) is None
