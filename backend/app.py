"""FastAPI app: health check and the WebSocket API described in docs/protocol.md."""

from __future__ import annotations

import asyncio
import json
import math

from fastapi import FastAPI, WebSocket

from .protocol import N_CHANNELS, pack_view
from .session import Session

MAX_PX = 8192


class BadRequest(Exception):
    pass


def create_app(session: Session) -> FastAPI:
    app = FastAPI(title="Joulescope Studio")

    @app.get("/api/health")
    def health() -> dict:
        return {"ok": True, "sim": session.device.info.sim}

    @app.websocket("/ws")
    async def ws(sock: WebSocket) -> None:
        await sock.accept()
        await sock.send_json(session.hello())
        while True:
            frame = await sock.receive()
            if frame["type"] == "websocket.disconnect":
                return
            await _handle(sock, session, frame.get("text"))

    return app


async def _handle(sock: WebSocket, session: Session, text: str | None) -> None:
    """Dispatch one client message. A bad message gets an `error` reply and the
    socket stays open; `text` is None when the client sent a binary frame."""
    req = None
    try:
        try:
            msg = json.loads(text) if text is not None else None
        except ValueError:
            msg = None
        if not isinstance(msg, dict):
            raise BadRequest("expected a JSON object")
        req = msg.get("req")
        kind = msg.get("type")
        if kind == "view.request":
            t0, t1, px, channels = _parse_view_request(msg)
            # The reduction is CPU-bound numpy; keep it off the event loop.
            view = await asyncio.to_thread(session.view, t0, t1, px, channels)
            await sock.send_bytes(pack_view(req, view))
        else:
            await _error(sock, req, "unknown_type", f"unknown message type: {kind!r}")
    except BadRequest as e:
        await _error(sock, req, "bad_request", str(e))


def _parse_view_request(msg: dict) -> tuple[float, float, int, list[int]]:
    req, t0, t1, px, channels = (msg.get(k) for k in ("req", "t0", "t1", "px", "channels"))
    if not _is_int(req) or not 0 <= req < 2**32:
        raise BadRequest("req must be an unsigned 32-bit integer")
    if not _is_number(t0) or not _is_number(t1) or not t1 > t0:
        raise BadRequest("t0 and t1 must be finite numbers with t1 > t0")
    if not _is_int(px) or not 1 <= px <= MAX_PX:
        raise BadRequest(f"px must be an integer from 1 to {MAX_PX}")
    if (
        not isinstance(channels, list)
        or not channels
        or not all(_is_int(c) and 0 <= c < N_CHANNELS for c in channels)
        or len(set(channels)) != len(channels)
    ):
        raise BadRequest("channels must be a non-empty list of distinct channel ids")
    return float(t0), float(t1), px, channels


# JSON true/false arrive as Python bools, which are ints; reject them as numbers.
def _is_int(x) -> bool:
    return isinstance(x, int) and not isinstance(x, bool)


def _is_number(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


async def _error(sock: WebSocket, req, code: str, message: str) -> None:
    await sock.send_json({"type": "error", "req": req, "code": code, "message": message})
