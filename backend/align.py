"""Line up the JS220's separate signal streams into joint sample chunks.

The driver delivers each signal (current, voltage, each GPI) in its own
messages, with its own block sizes and its own first sample. The capture store
wants one chunk holding every signal for the same samples, so this buffers each
stream by sample index and emits the range they all cover.
"""

from __future__ import annotations

import numpy as np

from .device import SampleChunk

ANALOG = ("i", "v")
DIGITAL = ("gpi0", "gpi1", "gpi2", "gpi3")
SIGNALS = ANALOG + DIGITAL

# A 1-bit message carries whole bytes, so up to 7 trailing samples may be
# padding that the next message overwrites. They are held back until then.
_BIT_PAD = 7


class _Stream:
    """One signal's pending samples, starting at sample index `base`."""

    def __init__(self, dtype, pad: int):
        self.dtype = dtype
        self.pad = pad
        self.base: int | None = None  # None until the first message
        self.data = np.empty(0, dtype=dtype)
        self.filled = 0  # samples invented to cover gaps
        self._last = dtype(0)  # newest sample handed out, for filling a gap after it

    @property
    def end(self) -> int:
        return self.base + len(self.data)

    @property
    def confirmed(self) -> int:
        """Index just past the last sample that cannot be overwritten."""
        return self.end - self.pad

    def write(self, sample_id: int, data: np.ndarray) -> None:
        if self.base is None:
            self.base = sample_id
            self.data = data.astype(self.dtype, copy=True)
            return
        if sample_id < self.base:  # older than anything still pending: drop the overlap
            data = data[self.base - sample_id :]
            sample_id = self.base
        gap = sample_id - self.end
        if gap > 0:
            # Samples were lost. Hold the last value so the time axis stays true.
            hold = self.data[-1] if len(self.data) else self._last
            self.data = np.concatenate([self.data, np.full(gap, hold, dtype=self.dtype)])
            self.filled += gap
        elif gap < 0:
            self.data = self.data[: sample_id - self.base]  # padding from the last message
        self.data = np.concatenate([self.data, data.astype(self.dtype, copy=False)])

    def take(self, start: int, stop: int) -> np.ndarray:
        """Remove and return samples [start, stop); anything before `start` is discarded."""
        out = self.data[start - self.base : stop - self.base]
        if len(out):
            self._last = out[-1]
        self.data = self.data[stop - self.base :]
        self.base = stop
        return out


class StreamAligner:
    """Collects per-signal messages and returns chunks numbered from zero.

    `push` takes the sample index at the stream's own rate (the driver's
    `sample_id // decimate_factor`). Analog data is float32 per sample; digital
    data is one byte per sample holding 0 or 1 (see `unpack_bits`).
    """

    def __init__(self) -> None:
        self._streams = {name: _Stream(np.float32, 0) for name in ANALOG}
        self._streams.update({name: _Stream(np.uint8, _BIT_PAD) for name in DIGITAL})
        self._origin: int | None = None  # device sample index that becomes sample 0
        self._next = 0  # device sample index of the next sample to emit

    @property
    def filled(self) -> int:
        """Samples invented to cover gaps, summed over all signals."""
        return sum(s.filled for s in self._streams.values())

    def push(self, signal: str, sample_id: int, data: np.ndarray) -> SampleChunk | None:
        """Add one message. Returns a chunk when every signal has new samples."""
        self._streams[signal].write(sample_id, data)
        streams = self._streams.values()
        if any(s.base is None for s in streams):
            return None
        if self._origin is None:
            # Start where the last signal to arrive begins, so all are present.
            self._origin = self._next = max(s.base for s in streams)
        stop = min(s.confirmed for s in streams)
        if stop <= self._next:
            return None
        start, self._next = self._next, stop
        cut = {name: s.take(start, stop) for name, s in self._streams.items()}
        gpi = cut["gpi0"] | (cut["gpi1"] << 1) | (cut["gpi2"] << 2) | (cut["gpi3"] << 3)
        return SampleChunk(start - self._origin, cut["i"], cut["v"], gpi)


def unpack_bits(packed: np.ndarray) -> np.ndarray:
    """Expand the driver's 1-bit samples (8 per byte, first sample in bit 0)."""
    return np.unpackbits(np.ascontiguousarray(packed, dtype=np.uint8), bitorder="little")
