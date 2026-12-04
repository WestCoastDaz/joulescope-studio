import queue
import time

import numpy as np

from backend.sim import SimDevice, signal_model

FS = 1_000_000


def at(t: float):
    i, v, gpi = signal_model(round(t * FS), 1, FS)
    return float(i[0]), float(v[0]), int(gpi[0])


def test_sleep_current_is_about_8_microamps():
    i, v, gpi = at(0.1)
    assert 6e-6 < i < 10e-6
    assert abs(v - 3.30) < 0.003
    assert gpi == 0b0100  # only UART idles high


def test_radio_burst_plateau_and_tx_en():
    i, _, gpi = at(0.205)
    assert 11.3e-3 < i < 12.7e-3
    assert gpi & 1  # TX_EN high
    assert not at(0.2015)[2] & 1  # still ramping, TX_EN not yet raised
    assert not at(0.209)[2] & 1  # RX tail, TX_EN dropped


def test_burst_repeats_every_second():
    assert at(0.205)[0] > 11e-3
    assert at(3.205)[0] > 11e-3
    assert at(3.6)[0] < 10e-6


def test_sensor_wake_every_250_ms_but_not_during_radio():
    for t in (0.0005, 0.2505, 0.5005, 0.7505):
        i, _, gpi = at(t)
        assert 0.6e-3 < i < 1.0e-3
        assert gpi & 0b0010
    assert not at(0.2505 + 0.002)[2] & 0b0010


def test_uart_toggles_in_the_burst_tail():
    _, _, gpi = signal_model(round(0.2105 * FS), 2000, FS)
    bit = (gpi >> 2) & 1
    assert bit.min() == 0 and bit.max() == 1
    assert np.count_nonzero(np.diff(bit.astype(np.int8))) >= 8


def test_voltage_sags_under_load():
    assert at(0.205)[1] < at(0.1)[1] - 0.09


def test_generation_is_deterministic_across_chunk_boundaries():
    sim = SimDevice(sample_rate=FS)
    whole = sim.generate(199_000, 4000)
    a, b = sim.generate(199_000, 1500), sim.generate(200_500, 2500)
    assert np.array_equal(whole.i, np.concatenate([a.i, b.i]))
    assert np.array_equal(whole.v, np.concatenate([a.v, b.v]))
    assert np.array_equal(whole.gpi, np.concatenate([a.gpi, b.gpi]))
    assert whole.i.dtype == np.float32 and whole.gpi.dtype == np.uint8


def test_streaming_delivers_contiguous_chunks_in_real_time():
    sim = SimDevice(sample_rate=100_000, chunk_s=0.01)
    chunks: queue.Queue = queue.Queue()
    sim.start(chunks.put)
    time.sleep(0.25)
    sim.stop()

    got = []
    while not chunks.empty():
        got.append(chunks.get())
    assert got, "no chunks arrived"
    expected = 0
    for c in got:
        assert c.sample_id == expected
        assert len(c) == 1000
        expected += len(c)
    # 0.25 s at 100 kS/s is 25 000 samples; allow for scheduler jitter.
    assert 15_000 <= expected <= 30_000
    assert np.array_equal(got[3].i, sim.generate(3000, 1000).i)
