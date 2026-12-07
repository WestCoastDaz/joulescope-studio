"""Trigger configuration and detection.

A trigger is a list of conditions combined with "any" or "all":

  GPI edge       a rising or falling edge on GPI0-3. True for the one sample
                 after the change.
  Current level  current above or below a level for at least a minimum time.
                 True from the sample that completes the minimum time until
                 the current crosses back.

"any" fires at the first sample where an edge occurs or a level condition
becomes true. "all" fires at the first sample where every condition is true at
once: with only level conditions, when they first all hold together; with an
edge among them, on an edge that occurs while the level conditions hold. (Two
different edges only coincide if they change on the same sample.)

Detection runs chunk by chunk and carries its state across chunk boundaries, so
the result does not depend on how the samples are split up.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

MAX_CONDITIONS = 8
MAX_MIN_S = 10.0


class TriggerError(ValueError):
    pass


@dataclass(frozen=True)
class GpiEdge:
    gpi: int  # 0-3
    rising: bool

    def to_json(self) -> dict:
        return {"kind": "gpi_edge", "gpi": self.gpi, "edge": "rising" if self.rising else "falling"}


@dataclass(frozen=True)
class CurrentLevel:
    above: bool
    level_a: float
    min_s: float

    def to_json(self) -> dict:
        return {
            "kind": "current_level",
            "direction": "above" if self.above else "below",
            "level_a": self.level_a,
            "min_s": self.min_s,
        }


@dataclass(frozen=True)
class TriggerConfig:
    conditions: tuple = ()
    combine: str = "any"  # "any" | "all"
    pre_s: float = 0.02
    mode: str = "single"  # "single" | "repeat"

    @property
    def enabled(self) -> bool:
        return bool(self.conditions)

    def to_json(self) -> dict:
        return {
            "conditions": [c.to_json() for c in self.conditions],
            "combine": self.combine,
            "pre_s": self.pre_s,
            "mode": self.mode,
        }


def _number(x, name: str, lo: float, hi: float) -> float:
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) or not lo <= x <= hi:
        raise TriggerError(f"{name} must be a number from {lo:g} to {hi:g}")
    return float(x)


def parse_trigger(msg: dict) -> TriggerConfig:
    """Validate a `trigger.set` message. Raises TriggerError with a message for the client."""
    raw = msg.get("conditions")
    if not isinstance(raw, list) or len(raw) > MAX_CONDITIONS:
        raise TriggerError(f"conditions must be a list of at most {MAX_CONDITIONS}")
    conditions = []
    for c in raw:
        if not isinstance(c, dict):
            raise TriggerError("each condition must be an object")
        kind = c.get("kind")
        if kind == "gpi_edge":
            gpi, edge = c.get("gpi"), c.get("edge")
            if isinstance(gpi, bool) or not isinstance(gpi, int) or not 0 <= gpi <= 3:
                raise TriggerError("gpi must be 0, 1, 2 or 3")
            if edge not in ("rising", "falling"):
                raise TriggerError("edge must be 'rising' or 'falling'")
            conditions.append(GpiEdge(gpi, edge == "rising"))
        elif kind == "current_level":
            direction = c.get("direction")
            if direction not in ("above", "below"):
                raise TriggerError("direction must be 'above' or 'below'")
            conditions.append(
                CurrentLevel(
                    direction == "above",
                    _number(c.get("level_a"), "level_a", -20.0, 20.0),
                    _number(c.get("min_s"), "min_s", 0.0, MAX_MIN_S),
                )
            )
        else:
            raise TriggerError(f"unknown condition kind: {kind!r}")
    combine, mode = msg.get("combine", "any"), msg.get("mode", "single")
    if combine not in ("any", "all"):
        raise TriggerError("combine must be 'any' or 'all'")
    if mode not in ("single", "repeat"):
        raise TriggerError("mode must be 'single' or 'repeat'")
    return TriggerConfig(tuple(conditions), combine, _number(msg.get("pre_s", 0.0), "pre_s", 0.0, 600.0), mode)


@dataclass
class _EdgeState:
    last: int | None = None  # the bit on the previous sample; None before the first


@dataclass
class _LevelState:
    run: int = 0  # how many samples the comparison has held, up to now
    was: bool = False  # whether the condition was true on the previous sample


@dataclass
class TriggerDetector:
    """Finds where a trigger fires in a stream of chunks."""

    config: TriggerConfig
    fs: int
    _state: list = field(default_factory=list)
    _was: bool = False  # "all" mode: whether everything held on the previous sample

    def __post_init__(self) -> None:
        self._state = [_EdgeState() if isinstance(c, GpiEdge) else _LevelState() for c in self.config.conditions]

    def feed(self, i: np.ndarray, gpi: np.ndarray) -> int | None:
        """Examine the next samples. Returns the index within them of the
        sample that fires the trigger, or None. After it fires, make a new
        detector to look for the next one."""
        n = len(i)
        if n == 0 or not self.config.conditions:
            return None
        true_now = []  # per condition: bool per sample
        became = []  # per condition: True on the sample it turned true
        for cond, st in zip(self.config.conditions, self._state):
            if isinstance(cond, GpiEdge):
                bit = (gpi >> cond.gpi) & 1
                prev = np.empty(n, dtype=bit.dtype)
                prev[0] = bit[0] if st.last is None else st.last
                prev[1:] = bit[:-1]
                st.last = int(bit[-1])
                edge = (bit > prev) if cond.rising else (bit < prev)
                true_now.append(edge)
                became.append(edge)
            else:
                met = (i > cond.level_a) if cond.above else (i < cond.level_a)
                # Length of the run of True ending at each sample, continuing
                # the run carried in from the previous chunk.
                idx = np.arange(1, n + 1)
                last_false = np.maximum.accumulate(np.where(met, 0, idx))
                run = np.where(last_false == 0, idx + st.run, idx - last_false)
                need = max(1, round(cond.min_s * self.fs))
                held = met & (run >= need)
                prev = np.empty(n, dtype=bool)
                prev[0] = st.was
                prev[1:] = held[:-1]
                st.run = int(run[-1]) if met[-1] else 0
                st.was = bool(held[-1])
                true_now.append(held)
                became.append(held & ~prev)

        if self.config.combine == "any":
            fire = np.logical_or.reduce(became)
        else:
            together = np.logical_and.reduce(true_now)
            prev = np.empty(n, dtype=bool)
            prev[0] = self._was
            prev[1:] = together[:-1]
            self._was = bool(together[-1])
            fire = together & ~prev
        hits = np.flatnonzero(fire)
        return int(hits[0]) if len(hits) else None
