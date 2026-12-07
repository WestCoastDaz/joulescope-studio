"""Lining up per-signal driver messages into joint chunks."""

import numpy as np

from backend.align import DIGITAL, SIGNALS, StreamAligner, unpack_bits


def feed(aligner, name, sample_id, data):
    return aligner.push(name, sample_id, np.asarray(data))


def bits(n, value=0):
    return np.full(n, value, dtype=np.uint8)


def test_unpack_bits_puts_the_first_sample_in_bit_zero():
    assert unpack_bits(np.array([0b00000101, 0x80], dtype=np.uint8)).tolist() == [1, 0, 1, 0, 0, 0, 0, 0] + [0] * 7 + [1]


def test_chunks_start_where_the_last_signal_begins_and_are_numbered_from_zero():
    a = StreamAligner()
    ramp = np.arange(1000, 1100, dtype=np.float32)
    assert feed(a, "i", 1000, ramp) is None
    assert feed(a, "v", 1010, ramp[10:] * 2) is None
    for g in DIGITAL[:-1]:
        assert feed(a, g, 1000, bits(100)) is None
    chunk = feed(a, "gpi3", 1020, bits(80, 1))
    # All six overlap from 1020; the digital streams hold back 7 possible padding samples.
    assert chunk.sample_id == 0
    assert len(chunk) == 73
    assert chunk.i[0] == 1020 and chunk.v[0] == 2040
    assert set(chunk.gpi.tolist()) == {0b1000}


def test_chunks_are_contiguous_with_uneven_block_sizes():
    a = StreamAligner()
    n = 5000
    truth = np.arange(n, dtype=np.float32)
    sizes = {"i": 700, "v": 333, "gpi0": 512, "gpi1": 64, "gpi2": 1000, "gpi3": 8}
    pos = dict.fromkeys(SIGNALS, 0)
    out = []
    while any(p < n for p in pos.values()):
        name = min(pos, key=pos.get)
        lo, hi = pos[name], min(n, pos[name] + sizes[name])
        data = truth[lo:hi] if name in ("i", "v") else (np.arange(lo, hi) % 2).astype(np.uint8)
        chunk = feed(a, name, lo, data)
        pos[name] = hi
        if chunk is not None:
            out.append(chunk)
    assert out[0].sample_id == 0
    for prev, cur in zip(out, out[1:]):
        assert cur.sample_id == prev.sample_id + len(prev)
    i = np.concatenate([c.i for c in out])
    gpi = np.concatenate([c.gpi for c in out])
    assert np.array_equal(i, truth[: len(i)])
    assert len(i) == n - 7
    assert np.array_equal(gpi, (np.arange(len(gpi)) % 2) * 0b1111)
    assert a.filled == 0


def test_byte_padding_is_overwritten_by_the_next_message():
    a = StreamAligner()
    for name in ("i", "v"):
        feed(a, name, 0, np.zeros(40, dtype=np.float32))
    for g in DIGITAL[1:]:
        feed(a, g, 0, bits(40))
    # 12 real samples arrive as 16 (two bytes); the last four are padding.
    first = feed(a, "gpi0", 0, bits(16, 1))
    second = feed(a, "gpi0", 12, bits(16, 0))
    gpi0 = np.concatenate([first.gpi, second.gpi]) & 1
    assert gpi0.tolist() == [1] * 12 + [0] * 9
    assert a.filled == 0


def test_a_gap_is_filled_by_holding_the_last_value():
    a = StreamAligner()
    for g in DIGITAL:
        feed(a, g, 0, bits(64))
    feed(a, "v", 0, np.ones(50, dtype=np.float32))
    first = feed(a, "i", 0, np.full(10, 2.0, dtype=np.float32))
    second = feed(a, "i", 30, np.full(20, 5.0, dtype=np.float32))  # samples 10..29 were lost
    i = np.concatenate([first.i, second.i])
    assert i.tolist() == [2.0] * 30 + [5.0] * 20
    assert second.sample_id == 10
    assert a.filled == 20
