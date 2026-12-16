"""Settings: the memory limit, the sample rate, and keeping them between runs."""

import json
import queue

import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.pyramid import SampleStore, samples_that_fit, store_bytes
from backend.session import Session
from backend.settings import Settings, SettingsError, load, save
from backend.sim import SimDevice
from tests.test_capture import wait_until
from tests.test_js220 import PATH, FakeDriver, JS220Device

FS = 100_000


@pytest.fixture
def session():
    s = Session(SimDevice(sample_rate=FS), capacity_s=1.0)
    yield s
    s.stop_capture()


@pytest.mark.parametrize("limit", [1, 15, 16, 1000, 100_000, 1_234_567, 10_000_000])
def test_store_bytes_is_what_a_store_allocates(limit):
    assert store_bytes(limit) == SampleStore(FS, limit).nbytes


def test_samples_that_fit_is_the_largest_that_fits():
    for budget in (10_000, 1_000_000, 256_000_000):
        n = samples_that_fit(budget)
        assert store_bytes(n) <= budget
        assert store_bytes(round(n * 1.01) + 2048 * 16) > budget
    assert samples_that_fit(0) == 0


def test_a_capture_over_the_memory_limit_is_refused(session):
    session.update_settings({"memory_limit_mb": 256})
    per_s = session.state()["memory"]["bytes_per_s"]
    assert per_s == pytest.approx(FS * 17.2, rel=0.02)
    too_long = 256_000_000 / per_s * 1.1
    with pytest.raises(ValueError, match="memory limit"):
        session.start_capture(too_long)
    assert not session.running
    assert session.start_capture(0.05)  # one that fits still starts
    assert wait_until(lambda: not session.running)


def test_refusal_reaches_the_client_as_an_error(session):
    session.update_settings({"memory_limit_mb": 256})
    with TestClient(create_app(session)).websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json({"type": "capture.start", "req": 3, "duration_s": 3600})
        reply = ws.receive_json()
        while reply["type"] == "state":
            reply = ws.receive_json()
    assert reply["code"] == "bad_request" and "memory limit" in reply["message"]


def test_looping_keeps_what_the_memory_limit_allows(session):
    session.update_settings({"memory_limit_mb": 256})
    state = session.state()
    assert state["memory"]["limit"] == 256_000_000
    assert state["memory"]["loop_s"] == pytest.approx(256_000_000 / state["memory"]["bytes_per_s"], rel=0.01)
    assert session.start_capture(None)
    assert session.store.nbytes <= 256_000_000
    session.stop_capture()
    session.update_settings({"memory_limit_mb": 4000, "sample_rate": 1000})
    assert session.state()["memory"]["loop_s"] == 3600  # capped at an hour


def test_sample_rate_applies_to_the_next_capture(session):
    session.update_settings({"sample_rate": 10_000})
    assert session.state()["device_rate"] == 10_000
    assert session.start_capture(0.1)
    with pytest.raises(SettingsError, match="stop the capture"):
        session.update_settings({"sample_rate": 20_000})
    assert wait_until(lambda: not session.running)
    assert session.store.fs == 10_000 and len(session.store) == 1000
    with pytest.raises(SettingsError, match="does not offer"):
        session.update_settings({"sample_rate": 12_345})


@pytest.mark.parametrize(
    "changes",
    [{"memory_limit_mb": 1}, {"memory_limit_mb": "big"}, {"battery_mah": 0}, {"battery_mah": True}, {"nope": 1}],
)
def test_bad_settings_are_rejected(session, changes):
    with TestClient(create_app(session)).websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json({"type": "settings.set", "req": 4, "settings": changes})
        reply = ws.receive_json()
    assert reply["code"] == "bad_request"
    assert session.settings == Settings(sample_rate=FS)


def test_settings_are_kept_between_runs(tmp_path):
    path = tmp_path / "sub" / "settings.json"
    first = Session(SimDevice(), settings_path=path)
    first.update_settings({"memory_limit_mb": 500, "battery_mah": 1000, "sample_rate": 50_000})
    assert json.loads(path.read_text()) == {
        "memory_limit_mb": 500, "sample_rate": 50_000, "battery_mah": 1000.0, "ui": {}, "trigger": None,
        "meter": False, "window": None,
    }

    second = Session(SimDevice(), settings_path=path)
    assert second.fs == 50_000 and second.device.info.sample_rate == 50_000
    assert second.state()["settings"] == {"memory_limit_mb": 500, "battery_mah": 1000.0, "ui": {}}


def test_a_damaged_settings_file_means_defaults(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text("{not json")
    assert load(path) == Settings()
    path.write_text(json.dumps({"memory_limit_mb": -5, "battery_mah": 500, "extra": 1}))
    assert load(path) == Settings(battery_mah=500.0)
    save(Settings(), None)  # nowhere to save: no error


def test_js220_sample_rate(tmp_path):
    driver = FakeDriver()
    driver.meta[f"{PATH}/h/fs"] = {"options": [[2_000_000, "2 MHz"], [1_000_000, "1 MHz"], [100_000, "100 kHz"], [1000, "1 kHz"]]}
    device = JS220Device(driver=driver)
    device.open()
    try:
        assert device.sample_rates == (1_000_000, 100_000, 1000)  # only rates the instrument lists
        with pytest.raises(ValueError):
            device.set_sample_rate(50_000)
        device.set_sample_rate(100_000)
        assert driver.published[-1] == (f"{PATH}/h/fs", 100_000)
        assert device.info.sample_rate == 100_000
        assert not driver.target_publishes()

        # Analog arrives at 100 kS/s (decimated by 20); the GPIs still at 2 MHz.
        chunks = queue.Queue()
        device.start(chunks.put)
        with pytest.raises(RuntimeError):
            device.set_sample_rate(1000)
        n = 400
        i = np.linspace(0, 1, n, dtype=np.float32)
        analog = lambda data: {"sample_id": 7000 * 20, "decimate_factor": 20, "sample_rate": 2_000_000, "data": data}  # noqa: E731
        driver.emit("s/i/!data", analog(i))
        driver.emit("s/v/!data", analog(np.full(n, 3.3, dtype=np.float32)))
        fast = np.repeat(np.arange(n) % 2, 20).astype(np.uint8)  # each of our samples is 20 GPI samples
        gpi = {"sample_id": 7000 * 20, "decimate_factor": 1, "sample_rate": 2_000_000}
        driver.emit("s/gpi/0/!data", gpi | {"data": np.packbits(fast, bitorder="little")})
        for k in (1, 2, 3):
            driver.emit(f"s/gpi/{k}/!data", gpi | {"data": np.zeros(n * 20 // 8, dtype=np.uint8)})
        chunk = chunks.get(timeout=2)
        assert chunk.sample_id == 0 and len(chunk) >= n - 7  # the aligner holds back up to 7 GPI samples
        assert np.array_equal(chunk.i, i[: len(chunk)])
        assert np.array_equal(chunk.gpi, (np.arange(len(chunk)) % 2))
    finally:
        device.close()


def test_view_preferences_and_trigger_are_kept_between_runs(tmp_path):
    from backend.trigger import parse_trigger

    path = tmp_path / "settings.json"
    first = Session(SimDevice(), settings_path=path)
    first.update_settings({"ui": {"hideGrid": True, "minMax": "lines"}})
    first.update_settings({"ui": {"duration": 30}})  # one at a time: the others stay
    trigger = {"conditions": [{"kind": "gpi_edge", "gpi": 1, "edge": "falling"}], "combine": "all", "pre_s": 0.5, "mode": "repeat"}
    first.set_trigger(parse_trigger(trigger))

    second = Session(SimDevice(), settings_path=path)
    state = second.state()
    assert state["settings"]["ui"] == {"hideGrid": True, "minMax": "lines", "duration": 30}
    assert state["trigger"] == trigger

    second.set_trigger(parse_trigger({"conditions": []}))  # removing it is remembered too
    assert not Session(SimDevice(), settings_path=path).state()["trigger"]["conditions"]


def test_unchanged_settings_are_not_rewritten(tmp_path):
    path = tmp_path / "settings.json"
    s = Session(SimDevice(), settings_path=path)
    s.update_settings({"ui": {"pins": "lr"}})
    stamp, version = path.stat().st_mtime_ns, s.version
    s.update_settings({"ui": {"pins": "lr"}})
    assert path.stat().st_mtime_ns == stamp and s.version == version


@pytest.mark.parametrize("ui", [[], {"a": [1]}, {"a": "x" * 200}, {str(k): 1 for k in range(40)}])
def test_bad_view_preferences_are_rejected(session, ui):
    with pytest.raises(SettingsError):
        session.update_settings({"ui": ui})


def test_multimeter_and_window_are_kept_between_runs(tmp_path):
    path = tmp_path / "settings.json"
    first = Session(SimDevice(), settings_path=path)
    first.meter_start()
    first.update_settings({"window": {"x": 1700.0, "y": -20, "width": 1200, "height": 800}})
    first.meter_stop(remember=False)  # shutting down

    second = Session(SimDevice(), settings_path=path)
    try:
        assert second.state()["meter"]  # running again without being asked
        assert second.settings.window == {"x": 1700, "y": -20, "width": 1200, "height": 800}
    finally:
        second.meter_stop()  # the user stopped it: stays off next time
    third = Session(SimDevice(), settings_path=path)
    assert not third.state()["meter"]
    with pytest.raises(SettingsError):
        third.update_settings({"window": {"x": 0, "y": 0, "width": 5}})
