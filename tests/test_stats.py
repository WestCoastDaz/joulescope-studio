"""Measurement math against known signals."""

import math

import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.device import SampleChunk
from backend.pyramid import SampleStore
from backend.session import Session
from backend.sim import SimDevice

FS = 1_000_000


def store_of(i, v=None, fs=FS, loop=False, limit=None):
    i = np.asarray(i, dtype=np.float32)
    v = np.full(len(i), 3.0, dtype=np.float32) if v is None else np.asarray(v, dtype=np.float32)
    store = SampleStore(fs, limit or len(i), loop=loop)
    store.append(SampleChunk(0, i, v, np.zeros(len(i), np.uint8)))
    return store


def test_constant_1_mA_for_10_ms_is_10_microcoulombs():
    store = store_of(np.full(50_000, 1e-3))
    s = store.stats(0.005, 0.015)
    assert s["n"] == 10_000 and (s["t0"], s["t1"]) == (0.005, 0.015)
    assert s["charge"] == pytest.approx(10e-6, rel=1e-7)
    assert s["i_avg"] == pytest.approx(1e-3, rel=1e-7)
    assert s["i_rms"] == pytest.approx(1e-3, rel=1e-7)
    assert s["i_min"] == s["i_max"] == pytest.approx(1e-3, rel=1e-7)
    # 1 mA at 3 V for 10 ms is 30 uJ.
    assert s["energy"] == pytest.approx(30e-6, rel=1e-7)
    assert s["p_avg"] == pytest.approx(3e-3, rel=1e-7) and s["p_max"] == pytest.approx(3e-3, rel=1e-7)


def test_square_wave_average_and_rms():
    # 0 A / 2 mA at 50% duty: average 1 mA, RMS sqrt(2) mA.
    i = np.tile(np.repeat([0.0, 2e-3], 500), 100)
    s = store_of(i).stats(0.0, 0.1)
    assert s["n"] == 100_000
    assert s["i_avg"] == pytest.approx(1e-3, rel=1e-7)
    assert s["i_rms"] == pytest.approx(math.sqrt(2) * 1e-3, rel=1e-7)
    assert (s["i_min"], s["i_max"]) == (0.0, pytest.approx(2e-3, rel=1e-7))
    assert s["charge"] == pytest.approx(100e-6, rel=1e-7)


def test_edges_are_exact_sample_boundaries():
    i = np.zeros(10_000)
    i[1000:2000] = 1.0  # exactly 1 ms of 1 A
    store = store_of(i)
    assert store.stats(0.001, 0.002)["charge"] == pytest.approx(1e-3, rel=1e-9)
    assert store.stats(0.001, 0.002)["i_min"] == 1.0
    # One sample wider on each side brings in two zeros, and nothing else changes.
    wider = store.stats(0.000999, 0.002001)
    assert wider["n"] == 1002 and wider["i_min"] == 0.0
    assert wider["charge"] == pytest.approx(1e-3, rel=1e-9)
    # Times round to the nearest sample.
    assert store.stats(0.0010004, 0.0019996)["n"] == 1000


def test_power_is_per_sample_i_times_v():
    # I and V move together, so mean(I*V) differs from mean(I)*mean(V).
    i = np.tile([1e-3, 3e-3], 5000)
    v = np.tile([1.0, 3.0], 5000)
    s = store_of(i, v).stats(0.0, 0.01)
    assert s["p_avg"] == pytest.approx(5e-3, rel=1e-6)  # (1 + 9) / 2 mW, not 2 mA x 2 V = 4 mW
    assert s["p_max"] == pytest.approx(9e-3, rel=1e-6)
    assert s["energy"] == pytest.approx(50e-6, rel=1e-6)


def test_range_is_clipped_to_the_capture_and_empty_ranges_are_null():
    store = store_of(np.full(10_000, 2e-3))
    s = store.stats(-1.0, 5.0)
    assert (s["t0"], s["t1"], s["n"]) == (0.0, 0.01, 10_000)
    assert s["charge"] == pytest.approx(20e-6, rel=1e-7)

    for t0, t1 in [(0.02, 0.03), (0.004, 0.004), (-2.0, -1.0)]:
        empty = store.stats(t0, t1)
        assert empty["n"] == 0
        assert all(empty[k] is None for k in ("i_avg", "i_rms", "i_min", "i_max", "charge", "energy", "p_avg", "p_max"))


def test_large_ranges_span_several_blocks():
    n = 2_500_000
    i = np.linspace(0, 1e-3, n, dtype=np.float32)
    s = store_of(i).stats(0.0, 2.5)
    assert s["n"] == n
    assert s["i_avg"] == pytest.approx(float(i.astype(np.float64).mean()), rel=1e-12)
    assert s["i_max"] == pytest.approx(1e-3, rel=1e-6) and s["i_min"] == 0.0


def test_looping_store_measures_only_what_it_still_holds():
    cap = 1 << 12
    i = np.concatenate([np.full(cap, 5.0), np.full(cap, 1.0)]).astype(np.float32)
    store = store_of(i, fs=1, loop=True, limit=cap)
    s = store.stats(0, 2 * cap)
    assert (s["t0"], s["t1"], s["n"]) == (cap, 2 * cap, cap)
    assert s["i_avg"] == 1.0 and s["i_max"] == 1.0
    # The whole-capture average still counts the dropped half.
    assert store.mean_current == pytest.approx(3.0)


def test_mean_current_tracks_the_whole_capture():
    store = SampleStore(FS, 10_000)
    assert store.mean_current is None
    i = np.full(5000, 2e-3, dtype=np.float32)
    store.append(SampleChunk(0, i, i, np.zeros(5000, np.uint8)))
    store.append(SampleChunk(5000, i * 2, i, np.zeros(5000, np.uint8)))
    assert store.mean_current == pytest.approx(3e-3, rel=1e-7)


def test_stats_over_the_websocket():
    sim = SimDevice(sample_rate=100_000)
    session = Session(sim)
    session.prefill(sim, 2.0)
    with TestClient(create_app(session)).websocket_connect("/ws") as ws:
        hello = ws.receive_json()
        assert 50e-6 < hello["state"]["avg_current_a"] < 200e-6

        # The radio burst: 12.5 ms starting at 0.2 s.
        ws.send_json({"type": "stats.request", "req": 11, "t0": 0.2, "t1": 0.2125})
        s = ws.receive_json()
        assert s["type"] == "stats.result" and s["req"] == 11 and s["n"] == 1250
        assert 11e-3 < s["i_max"] < 12.7e-3
        assert s["i_min"] < s["i_avg"] < s["i_rms"] < s["i_max"]
        assert s["charge"] == pytest.approx(s["i_avg"] * 0.0125, rel=1e-9)
        assert s["energy"] == pytest.approx(s["p_avg"] * 0.0125, rel=1e-9)
        assert 3.1 < s["p_avg"] / s["i_avg"] < 3.3  # roughly the supply voltage

        ws.send_json({"type": "stats.request", "req": 12, "t0": 0.5, "t1": 0.4})
        assert ws.receive_json()["code"] == "bad_request"
