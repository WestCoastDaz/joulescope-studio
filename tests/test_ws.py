import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.protocol import unpack_view
from backend.session import Session
from backend.sim import SimDevice

FS = 100_000


@pytest.fixture(scope="module")
def client():
    sim = SimDevice(sample_rate=FS)
    session = Session(sim)
    session.prefill(sim, 2.0)
    return TestClient(create_app(session))


def test_health(client):
    assert client.get("/api/health").json() == {"ok": True, "sim": True}


def test_hello(client):
    with client.websocket_connect("/ws") as ws:
        hello = ws.receive_json()
    assert hello["type"] == "hello" and hello["protocol"] == 1
    device = hello["device"]
    rates = device.pop("sample_rates")
    assert device == {"model": "JS220", "serial": "SIM00001", "sample_rate": FS, "sim": True}
    assert FS in rates and rates == sorted(rates, reverse=True)
    assert len(hello["channels"]) == 7
    state = hello["state"]
    assert state["captured_s"] == 2.0
    assert state["start_s"] == 0.0 and state["duration_s"] == 2.0
    assert state["buffer"]["used"] == state["buffer"]["cap"] > 2 * FS * 13
    assert state["power"] is True and state["fuse"]["tripped"] is False
    assert state["wave"] is False and state["range"] == "auto"


def test_view_request_returns_envelopes(client):
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json({"type": "view.request", "req": 9, "t0": 0.0, "t1": 2.0, "px": 200, "channels": [0, 2, 3]})
        req, view = unpack_view(ws.receive_bytes())

    assert req == 9
    assert (view.t0, view.t1, view.n_bins, view.raw) == (0.0, 2.0, 200, False)
    assert [c.channel_id for c in view.channels] == [0, 2, 3]
    i_min, i_max, i_mean, i_std = view.channels[0].planes
    # 10 ms bins: the radio bursts at 0.2 s and 1.2 s land in bins 20-21 and 120-121.
    assert i_max[20] > 11e-3 and i_max[120] > 11e-3
    assert i_max[60] < 10e-6
    assert np.all(i_min <= i_mean) and np.all(i_mean <= i_max)
    assert i_std[20] > 1e-3 > i_std[60] >= 0  # spread is large across a burst, tiny in sleep
    # Power is I x V per sample, so its peak is close to 12 mA x ~3.19 V.
    assert 35e-3 < view.channels[1].planes[1][20] < 42e-3
    tx_max = view.channels[2].planes[1]
    assert tx_max[20] == 1 and tx_max[60] == 0


@pytest.mark.parametrize(
    "msg",
    [
        {"type": "view.request", "req": 1, "t0": 1.0, "t1": 1.0, "px": 100, "channels": [0]},
        {"type": "view.request", "req": 1, "t0": 0.0, "t1": 1.0, "px": 0, "channels": [0]},
        {"type": "view.request", "req": 1, "t0": 0.0, "t1": 1.0, "px": 100, "channels": [7]},
        {"type": "view.request", "req": 1, "t0": 0.0, "t1": 1.0, "px": 100, "channels": []},
        {"type": "view.request", "req": 1, "t0": "a", "t1": 1.0, "px": 100, "channels": [0]},
        {"type": "view.request", "req": -1, "t0": 0.0, "t1": 1.0, "px": 100, "channels": [0]},
    ],
)
def test_bad_view_requests_get_an_error(client, msg):
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json(msg)
        reply = ws.receive_json()
    assert reply["type"] == "error" and reply["code"] == "bad_request"
    assert reply["req"] == msg["req"]


def test_unknown_type_and_malformed_json(client):
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json({"type": "nope", "req": 4})
        assert ws.receive_json() == {
            "type": "error",
            "req": 4,
            "code": "unknown_type",
            "message": "unknown message type: 'nope'",
        }
        ws.send_text("{not json")
        assert ws.receive_json()["code"] == "bad_request"
        # The socket is still usable afterwards.
        ws.send_json({"type": "view.request", "req": 5, "t0": 0.0, "t1": 1.0, "px": 10, "channels": [0]})
        assert unpack_view(ws.receive_bytes())[0] == 5
