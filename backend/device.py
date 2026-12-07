"""The device interface shared by the simulator and the real JS220."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Protocol

import numpy as np


@dataclass(frozen=True)
class DeviceInfo:
    model: str
    serial: str
    sample_rate: int
    sim: bool
    gpi_labels: tuple[str, str, str, str] = ("", "", "", "")


@dataclass
class SampleChunk:
    """A contiguous block of samples.

    `sample_id` is the index of the first sample since the start of the capture.
    `gpi` packs GPI0-3 into bits 0-3 of each byte.
    """

    sample_id: int
    i: np.ndarray  # float32, amperes
    v: np.ndarray  # float32, volts
    gpi: np.ndarray  # uint8

    def __len__(self) -> int:
        return len(self.i)


ChunkCallback = Callable[[SampleChunk], None]


@dataclass(frozen=True)
class MeterReading:
    """One multimeter update: averages over the last interval, and charge and
    energy accumulated since the multimeter started."""

    i: float  # amperes
    v: float  # volts
    p: float  # watts
    charge: float  # coulombs
    energy: float  # joules


MeterCallback = Callable[[MeterReading], None]

METER_HZ = 2  # multimeter update rate


class Device(Protocol):
    info: DeviceInfo

    def open(self) -> None: ...

    def close(self) -> None: ...

    def start(self, on_chunk: ChunkCallback) -> None:
        """Begin streaming. `on_chunk` is called from a device thread, so it must
        only hand the chunk to a thread-safe queue."""

    def stop(self) -> None: ...

    def status(self) -> dict:
        """Target power, fuse and current-range state, as sent in the `state` message."""

    def meter_start(self, on_reading: MeterCallback) -> None:
        """Begin multimeter updates at METER_HZ. `on_reading` is called from a
        device thread and must return quickly."""

    def meter_stop(self) -> None: ...

    # The two methods below change what the target sees. They must only run in
    # response to an explicit user click, never automatically.

    def set_power(self, on: bool) -> None:
        """Connect or disconnect the target (the JS220's current path)."""

    def fuse_reset(self) -> None:
        """Clear a tripped fuse, which reconnects the target."""
