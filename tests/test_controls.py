"""Multimeter, power and fuse through the session and the WebSocket, on the simulator."""

import json
import time

import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.session import Session
from backend.sim import SimDevice

FS = 100_000


@pytest.fixture
def session():
    s = Session(SimDevice(sample_rate=FS), capacity_s=1.0)
    yield s
    s.stop_capture()
    s.meter_stop()


def read_until(ws, kind, limit=200):
    for _ in range(limit):
        msg = json.loads(ws.receive_text())
        if msg["type"] == kind:
            return msg
    raise AssertionError(f"no {kind} message")


def test_cutting_power_zeroes_the_simulated_target():
    sim = SimDevice(sample_rate=FS)
    burst = sim.generate(FS // 5, 2000)
    assert burst.i.max() > 1e-3
    sim.set_power(False)
    off = sim.generate(FS // 5, 2000)
    assert not off.i.any() and not off.gpi.any() and np.allclose(off.v, 3.3)
    assert sim.status()["power"] is False and sim.status()["range"] == "off"
    sim.set_power(True)
    assert np.array_equal(sim.generate(FS // 5, 2000).i, burst.i)


def test_a_tripped_fuse_disconnects_until_reset():
    sim = SimDevice(sample_rate=FS)
    sim.trip_fuse()
    assert sim.status()["fuse"]["tripped"] and sim.status()["power"] is True
    assert not sim.generate(FS // 5, 2000).i.any()
    sim.fuse_reset()
    assert not sim.status()["fuse"]["tripped"]
    assert sim.generate(FS // 5, 2000).i.max() > 1e-3


def test_meter_averages_match_the_signal_model(session):
    session.meter_start()
    assert session.state()["meter"]
    deadline = time.monotonic() + 3
    while (session.meter is None or session.meter[0] < 2) and time.monotonic() < deadline:
        time.sleep(0.02)
    seq, r = session.meter
    assert seq >= 2
    # Over whole seconds the model averages about 96.6 uA; half-second windows alternate.
    truth = session.device.generate(0, FS * seq // 2)
    assert r.charge == pytest.approx(float(truth.i.astype(np.float64).sum()) / FS, rel=1e-6)
    assert r.energy == pytest.approx(float((truth.i.astype(np.float64) * truth.v).sum()) / FS, rel=1e-6)
    assert 3.2 < r.v < 3.31
    session.meter_stop()
    assert not session.state()["meter"] and session.meter is None


def test_ws_meter_power_and_fuse(session):
    with TestClient(create_app(session)).websocket_connect("/ws") as ws:
        hello = json.loads(ws.receive_text())
        assert hello["state"]["power"] is True and not hello["state"]["meter"]

        ws.send_text(json.dumps({"type": "meter.start"}))
        assert read_until(ws, "state")["state"]["meter"]
        reading = read_until(ws, "meter")
        assert set(reading) == {"type", "i", "v", "p", "charge", "energy"}
        ws.send_text(json.dumps({"type": "meter.stop"}))
        assert not read_until(ws, "state")["state"]["meter"]

        ws.send_text(json.dumps({"type": "power.set", "on": False}))
        assert read_until(ws, "state")["state"]["power"] is False
        ws.send_text(json.dumps({"type": "power.set", "on": True}))
        assert read_until(ws, "state")["state"]["power"] is True
        ws.send_text(json.dumps({"type": "power.set", "on": "yes", "req": 4}))
        assert read_until(ws, "error")["code"] == "bad_request"

        # A fuse that trips by itself reaches the client without any request.
        session.device.trip_fuse()
        assert read_until(ws, "state")["state"]["fuse"]["tripped"]
        ws.send_text(json.dumps({"type": "fuse.reset"}))
        assert not read_until(ws, "state")["state"]["fuse"]["tripped"]


def test_device_failures_become_error_replies(session):
    def broken():
        raise RuntimeError("device went away")

    session.device.fuse_reset = broken
    with TestClient(create_app(session)).websocket_connect("/ws") as ws:
        ws.receive_text()
        ws.send_text(json.dumps({"type": "fuse.reset", "req": 9}))
        err = read_until(ws, "error")
        assert err["code"] == "device_error" and err["req"] == 9 and "went away" in err["message"]


def test_sim_fuse_trip_endpoint(session):
    client = TestClient(create_app(session))
    assert client.post("/api/sim/fuse-trip").json() == {"ok": True}
    assert session.state()["fuse"]["tripped"]
