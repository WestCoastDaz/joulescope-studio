import numpy as np

from backend.envelope import compute_view
from backend.protocol import CH_CURRENT, CH_GPI0, KIND_ANALOG, KIND_DIGITAL

FS = 1_000_000


def view(i, gpi, t0, t1, px, channels, fs=FS):
    return compute_view({CH_CURRENT: i}, gpi, fs, t0, t1, px, channels)


def test_single_sample_spike_survives_decimation():
    i = np.zeros(FS, dtype=np.float32)
    i[123_456] = 1.0
    v = view(i, np.zeros(FS, dtype=np.uint8), 0.0, 1.0, 500, [CH_CURRENT])

    assert (v.n_bins, v.raw) == (500, False)
    ch = v.channels[0]
    assert ch.kind == KIND_ANALOG
    lo, hi, mean, std = ch.planes
    assert np.flatnonzero(hi).tolist() == [61]  # 123456 // 2000
    assert hi[61] == 1.0
    assert not lo.any()
    assert mean[61] == np.float32(1 / 2000)


def test_mean_of_a_constant_is_exact():
    i = np.full(FS, 1e-3, dtype=np.float32)
    lo, hi, mean, std = view(i, np.zeros(FS, dtype=np.uint8), 0.0, 1.0, 333, [CH_CURRENT]).channels[0].planes
    assert np.all(lo == np.float32(1e-3)) and np.all(hi == np.float32(1e-3))
    assert np.allclose(mean, 1e-3, rtol=1e-6)


def test_bins_outside_the_capture_are_nan():
    i = np.ones(FS, dtype=np.float32)
    lo, hi, mean, std = view(i, np.zeros(FS, dtype=np.uint8), -0.5, 1.5, 400, [CH_CURRENT]).channels[0].planes
    for plane in (lo, hi, mean):
        assert np.isnan(plane[:100]).all()
        assert (plane[100:300] == 1.0).all()
        assert np.isnan(plane[300:]).all()


def test_window_entirely_outside_the_capture():
    i = np.ones(1000, dtype=np.float32)
    v = view(i, np.zeros(1000, dtype=np.uint8), 5.0, 6.0, 100, [CH_CURRENT, CH_GPI0])
    assert all(np.isnan(p).all() for c in v.channels for p in c.planes)


def test_empty_capture():
    v = view(np.zeros(0, dtype=np.float32), np.zeros(0, dtype=np.uint8), 0.0, 1.0, 100, [CH_CURRENT, CH_GPI0])
    assert all(np.isnan(p).all() and len(p) == 100 for c in v.channels for p in c.planes)


def test_digital_min_max():
    gpi = np.full(FS, 0b0100, dtype=np.uint8)  # GPI2 constant high
    gpi[500_000] |= 0b0010  # one-sample pulse on GPI1
    v = view(np.zeros(FS, dtype=np.float32), gpi, 0.0, 1.0, 100, [CH_GPI0 + 1, CH_GPI0 + 2, CH_GPI0])
    g1, g2, g0 = v.channels
    assert g1.kind == KIND_DIGITAL and len(g1.planes) == 2
    assert not g1.planes[0].any()
    assert np.flatnonzero(g1.planes[1]).tolist() == [50]
    assert (g2.planes[0] == 1).all() and (g2.planes[1] == 1).all()
    assert not g0.planes[1].any()


def test_raw_mode_returns_individual_samples():
    fs = 1024
    i = np.arange(fs, dtype=np.float32)
    gpi = (np.arange(fs) % 2).astype(np.uint8)
    v = view(i, gpi, 512 / fs, 520 / fs, 1000, [CH_CURRENT, CH_GPI0], fs=fs)

    assert v.raw and v.n_bins == 8
    assert (v.t0, v.t1) == (512 / fs, 520 / fs)
    lo, hi, mean, std = v.channels[0].planes
    assert lo.tolist() == hi.tolist() == mean.tolist() == list(range(512, 520))
    assert not std.any()
    assert v.channels[1].planes[0].tolist() == [0, 1] * 4


def test_raw_mode_pads_past_the_end_with_nan():
    fs = 1024
    i = np.arange(fs, dtype=np.float32)
    v = view(i, np.zeros(fs, dtype=np.uint8), 1020 / fs, 1028 / fs, 1000, [CH_CURRENT], fs=fs)
    plane = v.channels[0].planes[0]
    assert plane[:4].tolist() == [1020, 1021, 1022, 1023]
    assert np.isnan(plane[4:]).all() and len(plane) == 8
