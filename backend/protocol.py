"""WebSocket protocol: channel table and the binary view frame. See docs/protocol.md."""

from __future__ import annotations

import struct
from dataclasses import asdict, dataclass

import numpy as np

PROTOCOL_VERSION = 1

MAGIC = b"JSV1"
KIND_ANALOG = 0  # planes: min, max, mean, std
KIND_DIGITAL = 1  # planes: min, max
FLAG_RAW = 1  # each bin is one sample

CH_CURRENT, CH_VOLTAGE, CH_POWER = 0, 1, 2
CH_GPI0 = 3  # GPI n is channel CH_GPI0 + n
N_CHANNELS = 7

_HEADER = struct.Struct("<4sIddIHH")  # magic, req, t0, t1, n_bins, n_ch, flags
_ENTRY = struct.Struct("<BBH")  # channel id, kind, reserved
_PLANES = {KIND_ANALOG: 4, KIND_DIGITAL: 2}


@dataclass(frozen=True)
class Channel:
    id: int
    key: str
    name: str
    kind: str  # "analog" | "digital"
    unit: str
    color: str


def channel_table(gpi_labels: tuple[str, ...]) -> list[dict]:
    chans = [
        Channel(CH_CURRENT, "i", "Current", "analog", "A", "#f5a524"),
        Channel(CH_VOLTAGE, "v", "Voltage", "analog", "V", "#38bdf8"),
        Channel(CH_POWER, "p", "Power", "analog", "W", "#a78bfa"),
    ]
    colors = ("#4ade80", "#f472b6", "#facc15", "#94a3b8")
    for n, color in enumerate(colors):
        label = gpi_labels[n] if n < len(gpi_labels) else ""
        name = f"GPI{n} · {label}" if label else f"GPI{n}"
        chans.append(Channel(CH_GPI0 + n, f"gpi{n}", name, "digital", "", color))
    return [asdict(c) for c in chans]


@dataclass
class ChannelPlanes:
    channel_id: int
    kind: int
    planes: list[np.ndarray]  # float32, each n_bins long


@dataclass
class View:
    """Per-bin envelopes for [t0, t1).

    Normally bin k covers [t0 + k*dt, t0 + (k+1)*dt) with dt = (t1 - t0) / n_bins.
    When `raw` is set, bin k is the single sample at t0 + k*dt.
    Bins with no captured data are NaN.
    """

    t0: float
    t1: float
    n_bins: int
    raw: bool
    channels: list[ChannelPlanes]


def pack_view(req: int, view: View) -> bytes:
    parts = [
        _HEADER.pack(MAGIC, req, view.t0, view.t1, view.n_bins, len(view.channels), FLAG_RAW if view.raw else 0)
    ]
    parts += [_ENTRY.pack(c.channel_id, c.kind, 0) for c in view.channels]
    for c in view.channels:
        parts += [np.ascontiguousarray(p, dtype="<f4").tobytes() for p in c.planes]
    return b"".join(parts)


def unpack_view(buf: bytes) -> tuple[int, View]:
    magic, req, t0, t1, n_bins, n_ch, flags = _HEADER.unpack_from(buf, 0)
    if magic != MAGIC:
        raise ValueError("not a view frame")
    offset = _HEADER.size
    entries = []
    for _ in range(n_ch):
        channel_id, kind, _reserved = _ENTRY.unpack_from(buf, offset)
        entries.append((channel_id, kind))
        offset += _ENTRY.size
    channels = []
    for channel_id, kind in entries:
        planes = []
        for _ in range(_PLANES[kind]):
            planes.append(np.frombuffer(buf, dtype="<f4", count=n_bins, offset=offset))
            offset += 4 * n_bins
        channels.append(ChannelPlanes(channel_id, kind, planes))
    if offset != len(buf):
        raise ValueError("view frame length mismatch")
    return req, View(t0, t1, n_bins, bool(flags & FLAG_RAW), channels)
