"""Per-pixel min/max/mean/standard deviation of a time window.

This is the brute-force reference: it reduces the raw samples on every request,
with bin edges on exact sample boundaries. The app answers view requests from the
pyramid in pyramid.py; the tests use this to check the pyramid's results.
"""

from __future__ import annotations

import math

import numpy as np

from .protocol import CH_GPI0, KIND_ANALOG, KIND_DIGITAL, ChannelPlanes, View


def compute_view(
    analog: dict[int, np.ndarray],
    gpi: np.ndarray,
    fs: float,
    t0: float,
    t1: float,
    px: int,
    channel_ids: list[int],
) -> View:
    """Reduce [t0, t1) to at most `px` bins for each requested channel.

    `analog` maps channel id to its float32 samples; `gpi` holds the packed digital
    inputs. All arrays have the same length (the number of captured samples).
    """
    n = len(gpi)
    spp = (t1 - t0) * fs / px  # samples per bin

    if spp <= 1.0:
        return _raw_view(analog, gpi, fs, t0, t1, n, channel_ids)

    edges = np.floor(t0 * fs + np.arange(px + 1) * spp).astype(np.int64)
    np.clip(edges, 0, n, out=edges)
    filled = np.flatnonzero(edges[1:] > edges[:-1])  # bins that contain captured samples

    def empty() -> np.ndarray:
        return np.full(px, np.nan, dtype=np.float32)

    if len(filled) == 0:
        first = last = base = end = 0
        starts = counts = None
    else:
        # Clipping a monotonic sequence leaves the filled bins as one contiguous run.
        first, last = int(filled[0]), int(filled[-1])
        base, end = int(edges[first]), int(edges[last + 1])
        starts = edges[first : last + 1] - base
        counts = np.diff(edges[first : last + 2])

    def reduce(ufunc: np.ufunc, data: np.ndarray, dtype=None) -> np.ndarray:
        return ufunc.reduceat(data[base:end], starts, dtype=dtype)

    gpi_or = gpi_and = None
    channels = []
    for cid in channel_ids:
        if cid in analog:
            lo, hi, mean, std = empty(), empty(), empty(), empty()
            if starts is not None:
                data = analog[cid]
                lo[first : last + 1] = reduce(np.minimum, data)
                hi[first : last + 1] = reduce(np.maximum, data)
                m = reduce(np.add, data, np.float64) / counts
                mean[first : last + 1] = m
                # Population standard deviation, centred first so it is exact.
                d = data[base:end].astype(np.float64) - np.repeat(m, counts)
                std[first : last + 1] = np.sqrt(np.add.reduceat(d * d, starts) / counts)
            channels.append(ChannelPlanes(cid, KIND_ANALOG, [lo, hi, mean, std]))
        else:
            lo, hi = empty(), empty()
            if starts is not None:
                if gpi_or is None:
                    gpi_or = reduce(np.bitwise_or, gpi)
                    gpi_and = reduce(np.bitwise_and, gpi)
                bit = cid - CH_GPI0
                lo[first : last + 1] = (gpi_and >> bit) & 1
                hi[first : last + 1] = (gpi_or >> bit) & 1
            channels.append(ChannelPlanes(cid, KIND_DIGITAL, [lo, hi]))
    return View(t0, t1, px, False, channels)


def _raw_view(analog, gpi, fs, t0, t1, n, channel_ids) -> View:
    s0 = math.floor(t0 * fs)
    s1 = max(math.ceil(t1 * fs), s0 + 1)
    n_bins = s1 - s0
    lo, hi = min(max(s0, 0), n), min(max(s1, 0), n)

    def place(samples: np.ndarray) -> np.ndarray:
        out = np.full(n_bins, np.nan, dtype=np.float32)
        out[lo - s0 : hi - s0] = samples
        return out

    channels = []
    for cid in channel_ids:
        if cid in analog:
            a = place(analog[cid][lo:hi])
            channels.append(ChannelPlanes(cid, KIND_ANALOG, [a, a, a, np.where(np.isnan(a), a, np.float32(0))]))
        else:
            d = place((gpi[lo:hi] >> (cid - CH_GPI0)) & 1)
            channels.append(ChannelPlanes(cid, KIND_DIGITAL, [d, d]))
    return View(s0 / fs, s1 / fs, n_bins, True, channels)
