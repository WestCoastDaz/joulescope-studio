"""Run the backend: `uv run python -m backend --sim`."""

from __future__ import annotations

import argparse
import sys

import uvicorn

from .app import create_app
from .session import Session
from .sim import SimDevice

SIM_CAPTURE_S = 10.0


def main() -> int:
    parser = argparse.ArgumentParser(prog="backend", description="Joulescope Studio backend")
    parser.add_argument("--sim", action="store_true", help="use the simulated JS220 instead of hardware")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument(
        "--prefill", action="store_true", help="with --sim, start with a finished 10 s capture already loaded"
    )
    args = parser.parse_args()

    if not args.sim:
        print("Hardware support arrives in Milestone 5. Run with --sim for now.", file=sys.stderr)
        return 2

    device = SimDevice()
    device.open()
    session = Session(device, capacity_s=SIM_CAPTURE_S)
    if args.prefill:
        session.prefill(device, SIM_CAPTURE_S)

    try:
        uvicorn.run(create_app(session), host=args.host, port=args.port)
    finally:
        session.stop_capture()
        device.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
