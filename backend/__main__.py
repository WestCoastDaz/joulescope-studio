"""Run the backend: `uv run python -m backend --sim`."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import uvicorn

from .app import create_app
from .session import Session
from .settings import default_path
from .sim import SimDevice

SIM_CAPTURE_S = 10.0


def main() -> int:
    parser = argparse.ArgumentParser(prog="backend", description="Joulescope Studio backend")
    parser.add_argument("--sim", action="store_true", help="use the simulated JS220 instead of hardware")
    parser.add_argument("--device", help="driver path of the JS220 to use, such as u/js220/000123, if several are connected")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument(
        "--prefill", action="store_true", help="with --sim, start with a finished 10 s capture already loaded"
    )
    parser.add_argument("--settings", type=Path, default=default_path(), help="where settings are kept (default: %(default)s)")
    args = parser.parse_args()

    if args.prefill and not args.sim:
        parser.error("--prefill needs --sim")
    if args.sim:
        device = SimDevice()
    else:
        from .js220 import JS220Device

        device = JS220Device(path=args.device)
    try:
        device.open()
    except RuntimeError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    session = Session(device, capacity_s=SIM_CAPTURE_S, settings_path=args.settings)
    if args.prefill:
        session.prefill(device, SIM_CAPTURE_S)

    try:
        uvicorn.run(create_app(session), host=args.host, port=args.port)
    finally:
        session.stop_capture()
        session.meter_stop(remember=False)
        device.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
