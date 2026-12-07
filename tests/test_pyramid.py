"""The pyramid against known signals and against the brute-force reference."""

import numpy as np
import pytest

from backend.device import SampleChunk
from backend.envelope import compute_view
from backend.protocol import CH_CURRENT, CH_GPI0, CH_POWER, CH_VOLTAGE
from backend.pyramid import SampleStore, plan_reductions

N = 1 << 20
ALL = [CH_CURRENT, CH_VOLTAGE, CH_POWER, CH_GPI0, CH_GPI0 + 1, CH_GPI0 + 2, CH_GPI0 + 3]


def signals(n, seed=1):
    rng = np.random.default_rng(seed)
    i = rng.normal(1e-3, 2e-4, n).astype(np.float32)
    v = rng.normal(3.3, 0.01, n).astype(np.float32)
    gpi = (rng.random(n) < 0.001).astype(np.uint8) | ((rng.random(n) < 0.999).astype(np.uint8) << 1)
    return i, v, gpi


def fill(store, i, v, gpi, chunk=10_007, start=0):
    """Append in awkward chunk sizes so block boundaries fall mid-chunk."""
    for a in range(0, len(i), chunk):
        b = min(a + chunk, len(i))
        store.append(SampleChunk(start + a, i[a:b], v[a:b], gpi[a:b]))


def reference(i, v, gpi, t0, t1, px, fs=1):
    return compute_view({CH_CURRENT: i, CH_VOLTAGE: v, CH_POWER: i * v}, gpi, fs, t0, t1, px, ALL)


def assert_views_equal(got, want):
    assert (got.t0, got.t1, got.n_bins, got.raw) == (want.t0, want.t1, want.n_bins, want.raw)
    for g, w in zip(got.channels, want.channels, strict=True):
        assert (g.channel_id, g.kind) == (w.channel_id, w.kind)
        lo, hi, *rest = g.planes
        assert np.array_equal(lo, w.planes[0], equal_nan=True)
        assert np.array_equal(hi, w.planes[1], equal_nan=True)
        if rest:
            mean, std = rest
            assert np.allclose(mean, w.planes[2], rtol=1e-5, equal_nan=True)
            scale = np.nanmax(w.planes[3]) if np.isfinite(w.planes[3]).any() else 1.0
            assert np.allclose(std, w.planes[3], rtol=1e-3, atol=1e-5 * scale, equal_nan=True)


def test_level_plan():
    assert plan_reductions(N) == [16, 64, 256, 1024]
    assert plan_reductions(10_000_000) == [16, 64, 256, 1024, 4096, 16384]
    assert plan_reductions(1000) == [16]
    assert plan_reductions(5) == []


# px chosen so each bin is a whole number of entries at the level it uses.
@pytest.mark.parametrize("px, level_reduction", [(256, 1024), (1024, 1024), (4096, 256), (1 << 14, 64), (1 << 16, 16), (1 << 18, 1)])
def test_aligned_views_match_brute_force_at_every_level(px, level_reduction):
    i, v, gpi = signals(N)
    store = SampleStore(1, N)
    fill(store, i, v, gpi)
    store.finish()
    assert store.full and len(store) == N
    assert_views_equal(store.view(0, N, px, ALL), reference(i, v, gpi, 0, N, px))
    # And a window in the middle, still aligned.
    assert_views_equal(store.view(N / 4, N / 2, px // 4, ALL), reference(i, v, gpi, N / 4, N / 2, px // 4))


def test_chunking_does_not_change_the_pyramid():
    i, v, gpi = signals(100_000)
    a, b = SampleStore(1, 100_000), SampleStore(1, 100_000)
    fill(a, i, v, gpi, chunk=100_000)
    fill(b, i, v, gpi, chunk=37)
    for px in (10, 100, 1000, 5000):
        assert_views_equal(a.view(0, 100_000, px, ALL), b.view(0, 100_000, px, ALL))


@pytest.mark.parametrize("px", [1, 7, 100, 333, 1000, 1870, 8192])
def test_single_sample_spike_is_visible_at_every_zoom(px):
    n = 3_000_000
    i = np.full(n, 8e-6, dtype=np.float32)
    spike = 1_234_567
    i[spike] = 0.5
    store = SampleStore(1_000_000, n)
    fill(store, i, np.ones(n, np.float32), np.zeros(n, np.uint8), chunk=250_000)
    store.finish()

    lo, hi, mean, _std = store.view(0.0, 3.0, px, [CH_CURRENT]).channels[0].planes
    where = np.flatnonzero(hi == 0.5)
    assert len(where) == 1
    assert abs(int(where[0]) - spike * px // n) <= 1  # within a bin of its true place
    assert np.all(lo == np.float32(8e-6))
    assert np.all(mean[np.arange(px) != where[0]] == pytest.approx(8e-6, rel=1e-5))


def test_unaligned_views_preserve_extremes_and_average():
    i, v, gpi = signals(N, seed=3)
    store = SampleStore(1, N)
    fill(store, i, v, gpi)
    store.finish()
    lo, hi, mean, _std = store.view(0, N, 777, [CH_CURRENT]).channels[0].planes
    assert lo.min() == i.min() and hi.max() == i.max()
    assert np.all(lo <= mean) and np.all(mean <= hi)
    assert mean.mean() == pytest.approx(i.mean(), rel=1e-3)


def test_partial_final_block_is_included_after_finish():
    n = 100_003  # not a multiple of any reduction
    i = np.zeros(n, dtype=np.float32)
    i[-1] = 1.0
    store = SampleStore(1, n)
    fill(store, i, i, np.zeros(n, np.uint8))
    during = store.view(0, n, 50, [CH_CURRENT]).channels[0].planes[1]
    assert np.nanmax(during) == 0.0  # the last few samples are not in a whole block yet
    store.finish()
    after = store.view(0, n, 50, [CH_CURRENT]).channels[0].planes[1]
    assert after[-1] == 1.0 and not np.isnan(after).any()


def test_fixed_capture_ignores_samples_past_its_length():
    store = SampleStore(1, 1000)
    i = np.arange(1500, dtype=np.float32)
    assert store.append(SampleChunk(0, i, i, np.zeros(1500, np.uint8))) == 1000
    assert store.full and len(store) == 1000
    analog, _ = store.raw(0, 1000)
    assert np.array_equal(analog[CH_CURRENT], i[:1000])
    assert np.array_equal(analog[CH_POWER], i[:1000] * i[:1000])


def test_looping_store_keeps_the_most_recent_window():
    cap = 1 << 16
    n = cap * 5 // 2
    i, v, gpi = signals(n, seed=5)
    store = SampleStore(1, cap, loop=True)
    fill(store, i, v, gpi)
    assert not store.full and len(store) == n
    assert store.capacity == cap and store.start == n - cap

    analog, g = store.raw(store.start, n)
    assert np.array_equal(analog[CH_CURRENT], i[-cap:]) and np.array_equal(g, gpi[-cap:])

    # Every level agrees with brute force over the retained window (which wraps in the ring).
    for px in (64, 256, 1024, 4096, cap):
        got = store.view(n - cap, n, px, ALL)
        want = reference(i, v, gpi, n - cap, n, px)
        assert_views_equal(got, want)

    # Overwritten data reads as empty, at pyramid levels and at raw zoom.
    older = store.view(0, n, 100, [CH_CURRENT]).channels[0].planes[0]
    assert np.isnan(older[:59]).all() and not np.isnan(older[61:]).any()
    assert np.isnan(store.view(100, 110, 100, [CH_CURRENT]).channels[0].planes[0]).all()


def test_raw_zoom_returns_samples():
    i, v, gpi = signals(4096)
    store = SampleStore(1024, 4096)
    fill(store, i, v, gpi)
    view = store.view(2.0, 2.0 + 8 / 1024, 1000, [CH_CURRENT, CH_GPI0 + 1])
    assert view.raw and view.n_bins == 8 and (view.t0, view.t1) == (2.0, 2.0 + 8 / 1024)
    assert np.array_equal(view.channels[0].planes[0], i[2048:2056])
    assert np.array_equal(view.channels[1].planes[1], (gpi[2048:2056] >> 1) & 1)


def test_empty_store():
    store = SampleStore(1000, 10_000)
    view = store.view(0.0, 10.0, 100, ALL)
    assert all(np.isnan(p).all() and len(p) == 100 for c in view.channels for p in c.planes)
    assert np.isnan(store.view(0.0, 0.01, 100, [CH_CURRENT]).channels[0].planes[0]).all()


def test_std_of_known_signals():
    fs, n = 1_000_000, 1_000_000
    # A square wave between 1 and 3 mA has a standard deviation of exactly 1 mA.
    i = np.where(np.arange(n) % 2 == 0, 1e-3, 3e-3).astype(np.float32)
    # 2 mV of ripple on 3.3 V: small against the level, so rounding would hide it
    # if the variance were taken from a mean of squares.
    v = (3.3 + 2e-3 * np.sin(2 * np.pi * np.arange(n) / 1000)).astype(np.float32)
    store = SampleStore(fs, n)
    fill(store, i, v, np.zeros(n, np.uint8), chunk=77_777)
    store.finish()
    for px in (1, 10, 500, 5000):
        view = store.view(0.0, 1.0, px, [CH_CURRENT, CH_VOLTAGE])
        assert view.channels[0].planes[3] == pytest.approx(1e-3, rel=1e-4)
        if px <= 10:  # bins that hold many whole ripple cycles
            assert view.channels[1].planes[3] == pytest.approx(2e-3 / np.sqrt(2), rel=1e-3)
    constant = SampleStore(fs, n)
    fill(constant, np.full(n, 1e-3, np.float32), np.full(n, 3.3, np.float32), np.zeros(n, np.uint8))
    assert not constant.view(0.0, 1.0, 100, [CH_CURRENT, CH_VOLTAGE]).channels[1].planes[3].any()
