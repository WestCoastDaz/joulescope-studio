"""Sample storage with a min/max pyramid.

`SampleStore` keeps the raw samples (I, V, P, GPI) in a ring and, above them, a
pyramid of pre-reduced levels. Level k holds one entry per `reductions[k]` raw
samples: min, max, mean and variance for the analog signals, AND and OR for the
GPI bits.
The first level reduces by 16 and each further level by 4, so the pyramid costs
about a quarter of the raw analog storage.

A view request is answered from the coarsest level that still has at least one
entry per pixel, so it touches at most a few entries per pixel at any zoom, and
a one-sample spike is never averaged away.

Sample and entry positions are absolute (counted from the start of the capture).
In looping mode the ring overwrites the oldest data and only the most recent
`capacity` samples can be read.
"""

from __future__ import annotations

import math
import threading

import numpy as np

from .device import SampleChunk
from .protocol import CH_CURRENT, CH_GPI0, CH_POWER, CH_VOLTAGE, KIND_ANALOG, KIND_DIGITAL, ChannelPlanes, View

FIRST_REDUCTION = 16
LEVEL_FACTOR = 4
TOP_LEVEL_MAX_ENTRIES = 2048  # stop adding levels once one is this small
_STATS_BLOCK = 1 << 20  # samples read at a time when computing statistics

# Each reducer gets every plane's child entries, as blocks of one parent each,
# and returns its own plane's parent entries.
#
# Variance is kept per entry and combined by the law of total variance: the
# variance of a parent is the mean of its children's variances plus the variance
# of their means. Subtracting before squaring keeps small ripple on a large
# level (millivolts on 3.3 V) from being lost to rounding, which a stored mean
# of squares would not. At the bottom the children are the raw samples, whose
# own variance is zero.
_ANALOG_REDUCERS = (
    lambda b: b[0].min(axis=1),
    lambda b: b[1].max(axis=1),
    lambda b: b[2].mean(axis=1, dtype=np.float64).astype(np.float32),
    lambda b: (b[3].mean(axis=1, dtype=np.float64) + b[2].var(axis=1, dtype=np.float64)).astype(np.float32),
)
_DIGITAL_REDUCERS = (
    lambda b: np.bitwise_and.reduce(b[0], axis=1),
    lambda b: np.bitwise_or.reduce(b[1], axis=1),
)
_VARIANCE = 3  # index of the analog variance plane


def plan_reductions(samples: int) -> list[int]:
    """Reduction factor of each pyramid level for a store of `samples` samples."""
    reductions = []
    red = FIRST_REDUCTION
    while samples // red >= 1:
        reductions.append(red)
        if samples // red <= TOP_LEVEL_MAX_ENTRIES:
            break
        red *= LEVEL_FACTOR
    return reductions


def _capacity(limit: int) -> tuple[list[int], int]:
    """Reductions and ring size (a whole number of top-level blocks) for `limit` samples."""
    reductions = plan_reductions(limit)
    top = reductions[-1] if reductions else 1
    return reductions, max(1, math.ceil(limit / top)) * top


# Bytes per raw sample (I, V, P as float32, GPI as a byte) and per pyramid
# entry (four float32 planes for each analog signal, two bytes for the GPIs).
_RAW_BYTES = 3 * 4 + 1
_ENTRY_BYTES = 3 * 4 * 4 + 2


def store_bytes(limit: int) -> int:
    """Memory a `SampleStore` of `limit` samples takes once it is full."""
    reductions, capacity = _capacity(limit)
    return capacity * _RAW_BYTES + sum(capacity // red for red in reductions) * _ENTRY_BYTES


def samples_that_fit(budget: int) -> int:
    """The largest capture, in samples, whose store fits in `budget` bytes."""
    # The pyramid adds a little under 1/12 of an entry per sample.
    n = max(0, int(budget / (_RAW_BYTES + _ENTRY_BYTES / 12)))
    while n > 0 and store_bytes(n) > budget:
        n -= max(1, n // 1000)
    return n


def _ring_write(ring: np.ndarray, pos: int, data: np.ndarray) -> None:
    """Write `data` at absolute position `pos`. `len(data)` must not exceed the ring."""
    size, k = len(ring), len(data)
    i = pos % size
    first = min(k, size - i)
    ring[i : i + first] = data[:first]
    if first < k:
        ring[: k - first] = data[first:]


def _ring_read(ring: np.ndarray, a: int, b: int) -> np.ndarray:
    """Entries at absolute positions [a, b) as one contiguous array (a view when
    the range does not wrap, a copy when it does)."""
    size, k = len(ring), b - a
    i = a % size
    if i + k <= size:
        return ring[i : i + k]
    return np.concatenate([ring[i:], ring[: k - (size - i)]])


class _Pyramid:
    """The reduced levels of one signal. Each level has one ring per plane
    (min/max/mean/variance, or and/or) and a carry of child entries that do not
    yet make up a whole block."""

    def __init__(self, capacity: int, reductions: list[int], dtype, reducers):
        self.reductions = reductions
        self.reducers = reducers
        self.levels = [[np.empty(capacity // red, dtype=dtype) for _ in reducers] for red in reductions]
        self.counts = [0] * len(reductions)  # entries written so far, per level
        self._carry = [[np.empty(0, dtype=dtype) for _ in reducers] for _ in reductions]

    def push(self, raw: np.ndarray, flush: bool = False) -> None:
        """Feed new raw samples up through every level. With `flush`, partial
        blocks are written out as entries too (used once, when a capture ends)."""
        planes = [raw] * len(self.reducers)
        if len(planes) > _VARIANCE:
            planes[_VARIANCE] = np.zeros(len(raw), dtype=raw.dtype)  # a single sample has no spread
        below = 1
        for k, red in enumerate(self.reductions):
            planes = self._reduce(k, planes, red // below, flush)
            below = red

    def _reduce(self, k: int, planes: list[np.ndarray], factor: int, flush: bool) -> list[np.ndarray]:
        # Every plane's carry has the same length, so the blocks line up.
        bufs = [np.concatenate([c, p]) if len(c) else p for c, p in zip(self._carry[k], planes)]
        whole = len(bufs[0]) // factor * factor
        blocks = [buf[:whole].reshape(-1, factor) for buf in bufs]
        rests = [buf[whole:] for buf in bufs]
        tail = [rest[None, :] for rest in rests] if flush and len(rests[0]) else None
        out = []
        for j, reducer in enumerate(self.reducers):
            new = reducer(blocks)
            if tail is not None:
                new = np.concatenate([new, reducer(tail)])
            self._carry[k][j] = rests[j][:0].copy() if tail is not None else rests[j].copy()
            # Data goes in before the count moves, so a reader never sees unwritten entries.
            _ring_write(self.levels[k][j], self.counts[k], new)
            out.append(new)
        self.counts[k] += len(out[0])
        return out

    @property
    def nbytes(self) -> int:
        return sum(plane.nbytes for level in self.levels for plane in level)


class SampleStore:
    """Raw samples plus pyramid for one capture. One thread appends; any number read.

    `limit` is the capture length in samples. With `loop`, there is no end: the
    store keeps the most recent `limit` samples (rounded up to a whole number of
    top-level blocks).

    A reader that is drawing the oldest retained data of a looping capture can
    race with the writer overwriting it. The result is a momentarily wrong
    pixel column at the far left edge, which the next frame corrects.
    """

    def __init__(self, fs: int, limit: int, loop: bool = False):
        self.fs = fs
        self.limit = limit
        self.loop = loop
        self.reductions, self.capacity = _capacity(limit)

        self._i = np.empty(self.capacity, dtype=np.float32)
        self._v = np.empty(self.capacity, dtype=np.float32)
        self._p = np.empty(self.capacity, dtype=np.float32)
        self._gpi = np.empty(self.capacity, dtype=np.uint8)
        self._raw = {CH_CURRENT: self._i, CH_VOLTAGE: self._v, CH_POWER: self._p}
        self._analog = {
            cid: _Pyramid(self.capacity, self.reductions, np.float32, _ANALOG_REDUCERS) for cid in self._raw
        }
        self._digital = _Pyramid(self.capacity, self.reductions, np.uint8, _DIGITAL_REDUCERS)

        self._n = 0  # samples appended since the start of the capture
        self._sum_i = 0.0  # running total of current, for the whole-capture average
        self._lock = threading.Lock()

    def __len__(self) -> int:
        """Samples appended since the start of the capture."""
        with self._lock:
            return self._n

    @property
    def start(self) -> int:
        """Absolute index of the oldest sample that can still be read."""
        return max(0, len(self) - self.capacity) if self.loop else 0

    @property
    def full(self) -> bool:
        """True once a fixed-length capture has reached its length."""
        return not self.loop and len(self) >= self.limit

    @property
    def nbytes(self) -> int:
        raw = self._i.nbytes + self._v.nbytes + self._p.nbytes + self._gpi.nbytes
        return raw + sum(p.nbytes for p in self._analog.values()) + self._digital.nbytes

    def append(self, chunk: SampleChunk) -> int:
        """Append `chunk`, or as much of it as a fixed-length capture has room for.
        Returns the number of samples stored."""
        n = len(self)
        if chunk.sample_id != n:
            raise ValueError(f"expected sample {n}, got {chunk.sample_id}")
        total = len(chunk) if self.loop else min(len(chunk), self.limit - n)
        done = 0
        while done < total:  # pieces no longer than the ring
            k = min(total - done, self.capacity)
            i, v, gpi = (a[done : done + k] for a in (chunk.i, chunk.v, chunk.gpi))
            p = i * v  # power per sample, before any reduction
            pos = n + done
            _ring_write(self._i, pos, i)
            _ring_write(self._v, pos, v)
            _ring_write(self._p, pos, p)
            _ring_write(self._gpi, pos, gpi)
            self._analog[CH_CURRENT].push(i)
            self._analog[CH_VOLTAGE].push(v)
            self._analog[CH_POWER].push(p)
            self._digital.push(gpi)
            done += k
            with self._lock:
                self._n = n + done
                self._sum_i += float(i.sum(dtype=np.float64))
        return total

    def finish(self) -> None:
        """Write out the partial block at the end of each level. Call once, when
        the capture ends; nothing may be appended afterwards."""
        for pyramid in self._analog.values():
            pyramid.push(np.empty(0, dtype=np.float32), flush=True)
        self._digital.push(np.empty(0, dtype=np.uint8), flush=True)

    @property
    def mean_current(self) -> float | None:
        """Average current over everything captured so far (including data a
        looping capture has since dropped), or None before the first sample."""
        with self._lock:
            return self._sum_i / self._n if self._n else None

    def stats(self, t0: float, t1: float) -> dict:
        """Exact statistics of the samples in [t0, t1).

        Unlike `view`, this reads the raw samples with edges on exact sample
        boundaries, and accumulates in float64. Times are rounded to the nearest
        sample and clipped to what is held; the result reports the range used.
        """
        n = len(self)
        start = max(0, n - self.capacity) if self.loop else 0
        s0 = min(max(round(t0 * self.fs), start), n)
        s1 = min(max(round(t1 * self.fs), s0), n)
        count = s1 - s0
        out = {"t0": s0 / self.fs, "t1": s1 / self.fs, "n": count}
        if count == 0:
            keys = ("i_avg", "i_rms", "i_min", "i_max", "charge", "energy", "p_avg", "p_max")
            return out | dict.fromkeys(keys)

        sum_i = sum_i2 = sum_p = 0.0
        i_min, i_max, p_max = math.inf, -math.inf, -math.inf
        for a in range(s0, s1, _STATS_BLOCK):  # bounded temporaries
            b = min(a + _STATS_BLOCK, s1)
            i = _ring_read(self._i, a, b)
            p = _ring_read(self._p, a, b)
            i64 = i.astype(np.float64)
            sum_i += float(i64.sum())
            sum_i2 += float(i64 @ i64)
            sum_p += float(p.sum(dtype=np.float64))
            i_min, i_max = min(i_min, float(i.min())), max(i_max, float(i.max()))
            p_max = max(p_max, float(p.max()))
        return out | {
            "i_avg": sum_i / count,
            "i_rms": math.sqrt(sum_i2 / count),
            "i_min": i_min,
            "i_max": i_max,
            "charge": sum_i / self.fs,  # coulombs
            "energy": sum_p / self.fs,  # joules
            "p_avg": sum_p / count,
            "p_max": p_max,
        }

    def raw(self, a: int, b: int) -> tuple[dict[int, np.ndarray], np.ndarray]:
        """Raw samples at absolute positions [a, b), which must be retained."""
        return {cid: _ring_read(ring, a, b) for cid, ring in self._raw.items()}, _ring_read(self._gpi, a, b)

    def view(self, t0: float, t1: float, px: int, channel_ids: list[int]) -> View:
        """Per-bin envelopes of [t0, t1) in at most `px` bins.

        Bins are built from whole pyramid entries, so their edges can sit up to
        one entry (less than one bin) away from the exact sample boundary.
        """
        n = len(self)
        start = max(0, n - self.capacity) if self.loop else 0
        spp = (t1 - t0) * self.fs / px  # samples per bin
        if spp <= 1.0:
            return self._raw_view(t0, t1, start, n, channel_ids)

        # Coarsest level with at least one entry per bin; level 0 is the raw samples.
        level = sum(1 for red in self.reductions if red <= spp)
        red = self.reductions[level - 1] if level else 1
        if level:
            count = self._digital.counts[level - 1]  # every signal's levels advance together
            first_ok = max(-(-start // red), count - self.capacity // red, 0)
            last_ok = count
        else:
            first_ok, last_ok = start, n

        edges = np.floor(t0 * self.fs + np.arange(px + 1) * spp).astype(np.int64)
        # An edge at or past the newest sample takes every entry there is, which
        # brings in the partial final block that `finish` writes.
        edges = np.where(edges >= n, last_ok, edges // red)
        np.clip(edges, first_ok, max(first_ok, last_ok), out=edges)
        filled = np.flatnonzero(edges[1:] > edges[:-1])

        def empty() -> np.ndarray:
            return np.full(px, np.nan, dtype=np.float32)

        if len(filled) == 0:
            planes = {cid: [empty() for _ in range(4 if cid in self._raw else 2)] for cid in channel_ids}
            return View(
                t0,
                t1,
                px,
                False,
                [ChannelPlanes(c, KIND_ANALOG if c in self._raw else KIND_DIGITAL, planes[c]) for c in channel_ids],
            )

        # Clipping a monotonic sequence leaves the filled bins as one contiguous run.
        first, last = int(filled[0]), int(filled[-1])
        base, end = int(edges[first]), int(edges[last + 1])
        starts = edges[first : last + 1] - base
        counts = np.diff(edges[first : last + 2])
        run = slice(first, last + 1)

        def entries(pyramid: _Pyramid, raw_ring: np.ndarray, plane: int) -> np.ndarray:
            ring = pyramid.levels[level - 1][plane] if level else raw_ring
            return _ring_read(ring, base, end)

        gpi_and = gpi_or = None
        channels = []
        for cid in channel_ids:
            if cid in self._raw:
                pyramid, ring = self._analog[cid], self._raw[cid]
                lo, hi, mean, std = empty(), empty(), empty(), empty()
                lo[run] = np.minimum.reduceat(entries(pyramid, ring, 0), starts)
                hi[run] = np.maximum.reduceat(entries(pyramid, ring, 1), starts)
                # Total variance of a bin: spread of its entries' means, plus
                # the mean of their own variances (zero for raw samples).
                m = entries(pyramid, ring, 2).astype(np.float64)
                m -= m.mean()  # centred, so the squares below keep their precision
                bin_mean = np.add.reduceat(m, starts) / counts
                var = np.add.reduceat(m * m, starts) / counts - bin_mean * bin_mean
                if level:
                    var += np.add.reduceat(entries(pyramid, ring, _VARIANCE), starts, dtype=np.float64) / counts
                mean[run] = np.add.reduceat(entries(pyramid, ring, 2), starts, dtype=np.float64) / counts
                std[run] = np.sqrt(np.maximum(var, 0.0))
                channels.append(ChannelPlanes(cid, KIND_ANALOG, [lo, hi, mean, std]))
            else:
                if gpi_and is None:
                    gpi_and = np.bitwise_and.reduceat(entries(self._digital, self._gpi, 0), starts)
                    gpi_or = np.bitwise_or.reduceat(entries(self._digital, self._gpi, 1), starts)
                bit = cid - CH_GPI0
                lo, hi = empty(), empty()
                lo[run] = (gpi_and >> bit) & 1
                hi[run] = (gpi_or >> bit) & 1
                channels.append(ChannelPlanes(cid, KIND_DIGITAL, [lo, hi]))
        return View(t0, t1, px, False, channels)

    def _raw_view(self, t0: float, t1: float, start: int, n: int, channel_ids: list[int]) -> View:
        """One bin per sample, for views zoomed in past one sample per pixel."""
        s0 = math.floor(t0 * self.fs)
        s1 = max(math.ceil(t1 * self.fs), s0 + 1)
        n_bins = s1 - s0
        lo, hi = min(max(s0, start), n), min(max(s1, start), n)
        hi = max(hi, lo)

        def place(samples: np.ndarray) -> np.ndarray:
            out = np.full(n_bins, np.nan, dtype=np.float32)
            out[lo - s0 : hi - s0] = samples
            return out

        channels = []
        for cid in channel_ids:
            if cid in self._raw:
                a = place(_ring_read(self._raw[cid], lo, hi))
                channels.append(ChannelPlanes(cid, KIND_ANALOG, [a, a, a, np.where(np.isnan(a), a, np.float32(0))]))
            else:
                d = place((_ring_read(self._gpi, lo, hi) >> (cid - CH_GPI0)) & 1)
                channels.append(ChannelPlanes(cid, KIND_DIGITAL, [d, d]))
        return View(s0 / self.fs, s1 / self.fs, n_bins, True, channels)
