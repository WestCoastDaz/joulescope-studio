import struct

import numpy as np
import pytest

from backend.protocol import (
    KIND_ANALOG,
    KIND_DIGITAL,
    ChannelPlanes,
    View,
    channel_table,
    pack_view,
    unpack_view,
)


def test_view_frame_round_trip():
    n = 5
    a = [np.arange(n, dtype=np.float32) + k for k in range(4)]
    a[2][1] = np.nan
    d = [np.zeros(n, dtype=np.float32), np.ones(n, dtype=np.float32)]
    view = View(1.25, 2.5, n, False, [ChannelPlanes(0, KIND_ANALOG, a), ChannelPlanes(4, KIND_DIGITAL, d)])

    buf = pack_view(77, view)
    assert len(buf) == 32 + 2 * 4 + 6 * n * 4
    assert buf[:4] == b"JSV1"
    assert struct.unpack_from("<I", buf, 4) == (77,)

    req, out = unpack_view(buf)
    assert req == 77
    assert (out.t0, out.t1, out.n_bins, out.raw) == (1.25, 2.5, n, False)
    assert [(c.channel_id, c.kind) for c in out.channels] == [(0, KIND_ANALOG), (4, KIND_DIGITAL)]
    for got, want in zip(out.channels[0].planes + out.channels[1].planes, a + d):
        assert np.array_equal(got, want, equal_nan=True)


def test_raw_flag_and_bad_frames():
    view = View(0.0, 1.0, 1, True, [ChannelPlanes(3, KIND_DIGITAL, [np.zeros(1, np.float32)] * 2)])
    buf = pack_view(1, view)
    assert unpack_view(buf)[1].raw
    with pytest.raises(ValueError):
        unpack_view(b"XXXX" + buf[4:])
    with pytest.raises(ValueError):
        unpack_view(buf + b"\0\0\0\0")


def test_channel_table():
    table = channel_table(("TX_EN", "SENSOR", "UART", ""))
    assert [c["id"] for c in table] == list(range(7))
    assert [c["key"] for c in table] == ["i", "v", "p", "gpi0", "gpi1", "gpi2", "gpi3"]
    assert table[3]["name"] == "GPI0 · TX_EN"
    assert table[6]["name"] == "GPI3"
    assert [c["kind"] for c in table] == ["analog"] * 3 + ["digital"] * 4
