"""Trigger detection on known signals, and triggered captures on the simulator."""

import json
import time

import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.session import Session
from backend.sim import SimDevice
from backend.trigger import CurrentLevel, GpiEdge, TriggerConfig, TriggerDetector, TriggerError, parse_trigger

FS = 100_000


def first_fire(config, i, gpi, chunk):
    """Feed the signal in chunks; return the absolute index where it fires."""
    det = TriggerDetector(config, FS)
    for start in range(0, len(i), chunk):
        at = det.feed(i[start : start + chunk], gpi[start : start + chunk])
        if at is not None:
            return start + at
    return None


def every_chunking(config, i, gpi):
    hits = {first_fire(config, i, gpi, c) for c in (1, 7, 100, 1000, len(i))}
    assert len(hits) == 1, f"depends on chunking: {hits}"
    return hits.pop()


def signal(n=5000):
    return np.zeros(n, dtype=np.float32), np.zeros(n, dtype=np.uint8)


def test_rising_and_falling_edges_fire_on_the_first_changed_sample():
    i, gpi = signal()
    gpi[1200:1300] |= 0b0010
    assert every_chunking(TriggerConfig((GpiEdge(1, True),)), i, gpi) == 1200
    assert every_chunking(TriggerConfig((GpiEdge(1, False),)), i, gpi) == 1300
    assert every_chunking(TriggerConfig((GpiEdge(0, True),)), i, gpi) is None


def test_a_line_already_high_when_armed_is_not_an_edge():
    i, gpi = signal()
    gpi[:] = 1
    gpi[2000:] = 0
    assert every_chunking(TriggerConfig((GpiEdge(0, True),)), i, gpi) is None
    assert every_chunking(TriggerConfig((GpiEdge(0, False),)), i, gpi) == 2000


def test_level_must_hold_for_the_minimum_time():
    i, gpi = signal()
    i[1000:1030] = 6e-3  # 300 us: too short
    i[2000:2400] = 6e-3  # 4 ms
    cfg = TriggerConfig((CurrentLevel(True, 5e-3, 500e-6),))  # 50 samples
    # Fires on the sample that completes 500 us above the level.
    assert every_chunking(cfg, i, gpi) == 2049
    assert every_chunking(TriggerConfig((CurrentLevel(True, 5e-3, 0.0),)), i, gpi) == 1000
    assert every_chunking(TriggerConfig((CurrentLevel(True, 7e-3, 0.0),)), i, gpi) is None


def test_below_level():
    i, gpi = signal()
    i[:] = 1e-3
    i[3000:3200] = 1e-6
    assert every_chunking(TriggerConfig((CurrentLevel(False, 1e-4, 1e-3),)), i, gpi) == 3099


def test_any_fires_on_the_earliest_condition():
    i, gpi = signal()
    gpi[1500:] |= 1
    i[1000:] = 6e-3
    cfg = TriggerConfig((GpiEdge(0, True), CurrentLevel(True, 5e-3, 0.0)), combine="any")
    assert every_chunking(cfg, i, gpi) == 1000


def test_all_needs_an_edge_while_the_level_holds():
    i, gpi = signal()
    gpi[500:600] |= 1  # an edge while the current is low: ignored
    i[1000:3000] = 6e-3
    gpi[2000:2100] |= 1  # an edge while it is high
    cfg = TriggerConfig((GpiEdge(0, True), CurrentLevel(True, 5e-3, 0.0)), combine="all")
    assert every_chunking(cfg, i, gpi) == 2000


def test_all_with_two_levels_fires_when_both_first_hold():
    i, gpi = signal()
    i[1000:2000] = 6e-3
    i[2000:4000] = 2e-3
    cfg = TriggerConfig((CurrentLevel(True, 1e-3, 0.0), CurrentLevel(False, 5e-3, 0.0)), combine="all")
    assert every_chunking(cfg, i, gpi) == 2000


def test_parse_trigger_round_trips_and_rejects_bad_input():
    msg = {
        "conditions": [
            {"kind": "gpi_edge", "gpi": 1, "edge": "falling"},
            {"kind": "current_level", "direction": "above", "level_a": 0.005, "min_s": 0.0005},
        ],
        "combine": "all",
        "pre_s": 0.02,
        "mode": "repeat",
    }
    assert parse_trigger(msg).to_json() == msg
    assert not parse_trigger({"conditions": []}).enabled
    for bad in (
        {"conditions": "x"},
        {"conditions": [{"kind": "nope"}]},
        {"conditions": [{"kind": "gpi_edge", "gpi": 4, "edge": "rising"}]},
        {"conditions": [{"kind": "gpi_edge", "gpi": 0, "edge": "up"}]},
        {"conditions": [{"kind": "current_level", "direction": "above", "level_a": float("nan"), "min_s": 0}]},
        {"conditions": [], "combine": "xor"},
        {"conditions": [], "mode": "forever"},
        {"conditions": [], "pre_s": -1},
    ):
        with pytest.raises(TriggerError):
            parse_trigger(bad)


# ---- Triggered captures ----


@pytest.fixture
def session():
    s = Session(SimDevice(sample_rate=FS), capacity_s=1.0)
    yield s
    s.stop_capture()


def wait_until(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


RADIO = TriggerConfig((CurrentLevel(True, 5e-3, 500e-6),), pre_s=0.02)


def test_single_capture_puts_the_trigger_after_the_pre_trigger_history(session):
    session.set_trigger(RADIO)
    assert session.start_capture(0.1)
    assert session.state()["armed"] and len(session.store) == 0
    assert wait_until(lambda: not session.running)
    st = session.state()
    assert not st["armed"] and st["trigger_s"] == pytest.approx(0.02) and st["captured_s"] == pytest.approx(0.1)
    analog, gpi = session.store.raw(0, len(session.store))
    i = analog[0]
    at = round(0.02 * FS)
    # 500 us above 5 mA ends exactly at the trigger sample, and not before.
    assert (i[at - 49 : at + 1] > 5e-3).all() and i[at - 50] <= 5e-3
    assert i[: at - 400].max() < 1e-3  # sleep current before the burst
    # In the model the burst begins 0.2 s into each second; TX_EN (GPI0) is high across the trigger.
    assert gpi[at] & 1


def test_repeat_rearms_and_replaces_the_capture(session):
    sensor = TriggerConfig((GpiEdge(1, True),), pre_s=0.005, mode="repeat")
    session.set_trigger(sensor)
    session.start_capture(0.02)
    assert wait_until(lambda: session.state()["trigger_s"] is not None)
    first = session.store
    assert wait_until(lambda: session.store is not first and session.store.full)
    assert session.running  # still going: armed again or capturing
    _, gpi = session.store.raw(0, len(session.store))
    at = round(0.005 * FS)
    assert gpi[at] & 2 and not gpi[at - 1] & 2
    session.stop_capture()
    assert not session.running and not session.state()["armed"]


def test_stop_while_armed_keeps_the_previous_capture(session):
    session.start_capture(0.05)
    assert wait_until(lambda: not session.running)
    before = session.store
    session.set_trigger(TriggerConfig((GpiEdge(3, True),)))  # GPI3 never changes
    session.start_capture(0.05)
    time.sleep(0.15)
    assert session.state()["armed"] and session.store is before
    session.stop_capture()
    assert session.store is before and not session.state()["armed"]


def test_trigger_early_in_the_stream_keeps_what_history_there_is(session):
    # The first sensor wake comes at once, before 20 ms of history exists.
    session.set_trigger(TriggerConfig((GpiEdge(1, False),), pre_s=0.02))
    session.start_capture(0.05)
    assert wait_until(lambda: not session.running)
    st = session.state()
    assert 0 < st["trigger_s"] <= 0.02 and st["captured_s"] == pytest.approx(0.05)


def test_ws_trigger_flow(session):
    with TestClient(create_app(session)).websocket_connect("/ws") as ws:
        hello = json.loads(ws.receive_text())
        assert hello["state"]["trigger"]["conditions"] == [] and hello["state"]["trigger_s"] is None

        def read(kind):
            for _ in range(400):
                m = json.loads(ws.receive_text())
                if m["type"] == kind:
                    return m
            raise AssertionError(kind)

        cond = {"kind": "current_level", "direction": "above", "level_a": 0.005, "min_s": 0.0005}
        ws.send_text(json.dumps({"type": "trigger.set", "conditions": [cond], "combine": "any", "pre_s": 0.01, "mode": "single"}))
        assert read("state")["state"]["trigger"]["conditions"] == [cond]

        ws.send_text(json.dumps({"type": "capture.start", "duration_s": None, "req": 3}))
        assert "looping" in read("error")["message"]

        ws.send_text(json.dumps({"type": "capture.start", "duration_s": 0.05}))
        assert read("state")["state"]["armed"]
        while True:
            st = read("state")["state"]
            if not st["wave"]:
                break
        assert st["trigger_s"] == pytest.approx(0.01) and st["captured_s"] == pytest.approx(0.05)

        ws.send_text(json.dumps({"type": "trigger.set", "conditions": [{"kind": "gpi_edge", "gpi": 9, "edge": "rising"}], "req": 5}))
        assert read("error")["code"] == "bad_request"
