"""Settings that outlive the process: the capture memory limit, the sample rate
and the battery capacity used for the life estimate.

They live in one small JSON file in the user's configuration folder. A missing
or damaged file just means the defaults.
"""

from __future__ import annotations

import json
import logging
import math
import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)

MEMORY_MIN_MB = 100
MEMORY_MAX_MB = 256_000
BATTERY_MAX_MAH = 1_000_000.0
UI_MAX_KEYS = 32


class SettingsError(ValueError):
    """A setting that cannot be applied, worded for the user."""


@dataclass
class Settings:
    memory_limit_mb: int = 2000  # the most one capture's buffer may take, in decimal megabytes
    sample_rate: int | None = None  # None: whatever the device starts at
    battery_mah: float = 220.0  # a CR2032 coin cell, roughly
    # View preferences the frontend keeps here (grid, min/max mode, pins,
    # duration ...). The backend stores them without interpreting them.
    ui: dict = field(default_factory=dict)
    # The last trigger, as `TriggerConfig.to_json()` gives it; None for none.
    trigger: dict | None = None
    meter: bool = False  # whether the multimeter was running
    # The app window's place on screen: {"x", "y", "width", "height"} in pixels.
    window: dict | None = None


def default_path() -> Path:
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / "Joulescope Studio"
    elif sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home()) / "Joulescope Studio"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "joulescope-studio"
    return base / "settings.json"


def physical_memory() -> int | None:
    """Bytes of RAM in this computer, or None if it cannot be told."""
    try:
        return os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
    except (AttributeError, ValueError, OSError):
        return None


def _number(x, name: str, lo: float, hi: float) -> float:
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) or not lo <= x <= hi:
        raise SettingsError(f"{name} must be a number from {lo:g} to {hi:g}")
    return float(x)


def _checked_ui(value) -> dict:
    """View preferences: a small flat table of simple values."""
    if not isinstance(value, dict) or len(value) > UI_MAX_KEYS:
        raise SettingsError(f"ui must be an object with at most {UI_MAX_KEYS} keys")
    for k, v in value.items():
        ok = isinstance(v, (bool, str)) or (isinstance(v, (int, float)) and math.isfinite(v))
        if not isinstance(k, str) or len(k) > 40 or not ok or (isinstance(v, str) and len(v) > 100):
            raise SettingsError(f"ui.{k} must be a boolean, a number or a short string")
    return dict(value)


def checked(changes: dict) -> dict:
    """The recognised settings in `changes`, validated. Unknown keys are an error."""
    out: dict = {}
    for key, value in changes.items():
        if key == "memory_limit_mb":
            out[key] = round(_number(value, key, MEMORY_MIN_MB, MEMORY_MAX_MB))
        elif key == "sample_rate":
            out[key] = round(_number(value, key, 1, 2_000_000))
        elif key == "battery_mah":
            out[key] = _number(value, key, 0.001, BATTERY_MAX_MAH)
        elif key == "ui":
            out[key] = _checked_ui(value)
        elif key == "meter":
            if not isinstance(value, bool):
                raise SettingsError("meter must be a boolean")
            out[key] = value
        elif key == "window":
            if not isinstance(value, dict):
                raise SettingsError("window must be an object")
            out[key] = {
                "x": round(_number(value.get("x"), "window.x", -100_000, 100_000)),
                "y": round(_number(value.get("y"), "window.y", -100_000, 100_000)),
                "width": round(_number(value.get("width"), "window.width", 200, 20_000)),
                "height": round(_number(value.get("height"), "window.height", 200, 20_000)),
            }
        elif key == "trigger":
            if value is not None and not isinstance(value, dict):
                raise SettingsError("trigger must be an object")
            out[key] = value
        else:
            raise SettingsError(f"unknown setting: {key!r}")
    return out


def load(path: Path | None) -> Settings:
    settings = Settings()
    if path is None:
        return settings
    try:
        raw = json.loads(path.read_text())
    except FileNotFoundError:
        return settings
    except (OSError, ValueError) as e:
        log.warning("ignoring %s: %s", path, e)
        return settings
    if isinstance(raw, dict):
        for key in asdict(settings):
            if key in raw:
                try:
                    setattr(settings, key, checked({key: raw[key]})[key])
                except SettingsError as e:
                    log.warning("ignoring %s in %s: %s", key, path, e)
    return settings


def save(settings: Settings, path: Path | None) -> None:
    if path is None:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(settings), indent=2) + "\n")
        tmp.replace(path)
    except OSError as e:
        log.warning("could not save %s: %s", path, e)
