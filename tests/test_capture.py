"""Start/Stop and the live data path, against a simulator slowed to 100 kS/s."""

import json
import time

import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.protocol import unpack_view
from backend.session import Session
from backend.sim import SimDevice

FS = 100_000


@pytest.fixture
def session():
    sim = SimDevice(sample_rate=FS)
    s = Session(sim, capacity_s=1.0)
    yield s
    s.stop_capture()


def wait_until(predicate, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


def test_capture_runs_for_its_duration_then_stops_itself(session):
    assert session.state()["captured_s"] == 0.0
    before = session.version
    assert session.start_capture(0.2)
    assert session.running and session.version == before + 1

    assert wait_until(lambda: not session.running)
    state = session.state()
    assert state["wave"] is False
    assert state["captured_s"] == 0.2 and state["duration_s"] == 0.2
    assert session.version == before + 2

    # What was stored is exactly what the device produced, with power = I x V.
    analog, gpi = session.store.raw(0, len(session.store))
    want = session.device.generate(0, len(gpi))
    assert np.array_equal(analog[0], want.i)
    assert np.array_equal(analog[2], want.i * want.v)
    assert np.array_equal(gpi, want.gpi)


def test_stop_keeps_what_was_captured(session):
    session.start_capture(30.0)
    assert wait_until(lambda: len(session.store) > 0.05 * FS)
    session.stop_capture()
    assert not session.running
    n = len(session.store)
    assert 0.05 * FS < n < 30 * FS
    time.sleep(0.05)
    assert len(session.store) == n  # nothing arrives after stop
    session.stop_capture()  # stopping twice is harmless


def test_second_start_is_refused_while_running_and_restart_clears(session):
    assert session.start_capture(30.0)
    assert not session.start_capture(30.0)
    session.stop_capture()
    assert session.start_capture(0.1)
    assert wait_until(lambda: not session.running)
    assert session.state()["captured_s"] == 0.1


def test_live_view_ends_at_the_newest_sample(session):
    session.prefill(session.device, 1.0)
    v = session.view(0.0, 0.25, 100, [0], live=True)
    assert (v.t0, v.t1) == (0.75, 1.0)
    assert not np.isnan(v.channels[0].planes[0]).any()


def test_live_view_starts_at_zero_until_the_span_is_filled(session):
    session.prefill(session.device, 0.1)
    v = session.view(0.0, 0.25, 100, [0], live=True)
    assert (v.t0, v.t1) == (0.0, 0.25)
    lo = v.channels[0].planes[0]
    # Bin edges follow pyramid entries, so allow one bin of slack at the boundary.
    assert not np.isnan(lo[:39]).any() and np.isnan(lo[41:]).all()


def recv_state(ws):
    msg = ws.receive_json()
    assert msg["type"] == "state"
    return msg["state"]


def test_capture_over_the_websocket(session):
    with TestClient(create_app(session)).websocket_connect("/ws") as ws:
        assert ws.receive_json()["state"]["wave"] is False

        ws.send_json({"type": "capture.start", "duration_s": 0.3})
        states = [recv_state(ws)]
        while states[-1]["wave"]:
            states.append(recv_state(ws))

        assert states[0]["wave"] is True
        captured = [s["captured_s"] for s in states]
        assert captured == sorted(captured)
        assert len(states) >= 4  # pushed repeatedly while running, not just at the end
        assert states[-1]["captured_s"] == 0.3

        ws.send_json({"type": "view.request", "req": 3, "t0": 0.0, "t1": 0.3, "px": 30, "channels": [0]})
        _, view = unpack_view(ws.receive_bytes())
        assert view.channels[0].planes[1][20] > 11e-3  # the radio burst at 0.2 s


def test_stop_and_live_view_over_the_websocket(session):
    with TestClient(create_app(session)).websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json({"type": "capture.start", "duration_s": 60})
        while recv_state(ws)["captured_s"] < 0.1:
            pass

        ws.send_json({"type": "capture.start", "req": 8, "duration_s": 1})
        ws.send_json(
            {"type": "view.request", "req": 9, "t0": 0.0, "t1": 0.05, "px": 50, "channels": [0], "live": True}
        )
        ws.send_json({"type": "capture.stop"})

        busy = frame = final = None
        while final is None:
            msg = ws.receive()
            if msg.get("bytes") is not None:
                frame = unpack_view(msg["bytes"])
                continue
            data = json.loads(msg["text"])
            if data["type"] == "error":
                busy = data
            elif data["state"]["wave"] is False:
                final = data["state"]

        assert busy["code"] == "busy" and busy["req"] == 8
        req, view = frame
        assert req == 9
        assert view.t1 - view.t0 == pytest.approx(0.05)
        assert view.t0 >= 0.05  # the window followed the capture
        assert 0.1 <= final["captured_s"] < 60
        assert final["duration_s"] == 60


@pytest.mark.parametrize("duration", [0, -1, 86401, "10", True])
def test_bad_durations_are_rejected(session, duration):
    with TestClient(create_app(session)).websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json({"type": "capture.start", "req": 2, "duration_s": duration})
        reply = ws.receive_json()
    assert reply["code"] == "bad_request" and reply["req"] == 2
    assert not session.running


def test_looping_capture_runs_until_stopped(session, monkeypatch):
    monkeypatch.setattr("backend.session.LOOP_WINDOW_S", 0.1)
    assert session.start_capture(None)
    assert wait_until(lambda: len(session.store) > 0.25 * FS)
    assert session.running  # well past the window and still going
    state = session.state()
    assert state["duration_s"] is None
    assert state["start_s"] > 0.1
    assert state["captured_s"] - state["start_s"] == pytest.approx(session.store.capacity / FS)

    session.stop_capture()
    state = session.state()
    n = len(session.store)
    # The retained window is exactly what the device produced for those samples.
    analog, gpi = session.store.raw(session.store.start, n)
    want = session.device.generate(session.store.start, n - session.store.start)
    assert np.array_equal(analog[0], want.i) and np.array_equal(gpi, want.gpi)

    # A live view sits at the end; anything older than the window is gone.
    v = session.view(0.0, 0.05, 50, [0], live=True)
    assert v.t1 == pytest.approx(state["captured_s"])
    assert not np.isnan(v.channels[0].planes[0][:-1]).any()
    old = session.view(0.0, 0.05, 50, [0])
    assert np.isnan(old.channels[0].planes[0]).all()


def test_looping_capture_over_the_websocket(session):
    with TestClient(create_app(session)).websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json({"type": "capture.start", "duration_s": None})
        state = recv_state(ws)
        assert state["wave"] is True and state["duration_s"] is None
        ws.send_json({"type": "capture.stop"})
        while recv_state(ws)["wave"]:
            pass
