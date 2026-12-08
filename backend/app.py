"""FastAPI app: health check and the WebSocket API described in docs/protocol.md."""

from __future__ import annotations

import asyncio
import json
import math
import os
import re
import tempfile
import time

from fastapi import FastAPI, HTTPException, Request, WebSocket
from fastapi.responses import FileResponse, StreamingResponse
from starlette.background import BackgroundTask
from starlette.staticfiles import StaticFiles

from . import files
from .protocol import N_CHANNELS, pack_view
from .session import Session
from .settings import SettingsError
from .sim import SimDevice
from .trigger import TriggerError, parse_trigger

MAX_PX = 8192
MAX_DURATION_S = 86400.0  # the memory limit is what really bounds a capture
STATE_PUSH_S = 0.05  # 20 Hz while a capture is running


class _Frontend(StaticFiles):
    """The built frontend. Pages are always revalidated, so a rebuilt app never
    shows a page the web view kept from the previous build; the script and
    style files have a hash in their names and can be kept."""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        if response.headers.get("content-type", "").startswith("text/html"):
            response.headers["Cache-Control"] = "no-cache"
        return response


class BadRequest(Exception):
    pass


class Connection:
    """One client socket. The message handler and the state pusher both send on
    it, so sends go through a lock to keep frames whole and in order."""

    def __init__(self, sock: WebSocket):
        self.sock = sock
        self._lock = asyncio.Lock()

    async def send_json(self, msg: dict) -> None:
        async with self._lock:
            await self.sock.send_json(msg)

    async def send_bytes(self, data: bytes) -> None:
        async with self._lock:
            await self.sock.send_bytes(data)

    async def error(self, req, code: str, message: str) -> None:
        await self.send_json({"type": "error", "req": req, "code": code, "message": message})


def create_app(session: Session, static_dir: str | None = None) -> FastAPI:
    """`static_dir` is the built frontend, served at / by the desktop app."""
    app = FastAPI(title="Joulescope Studio")

    @app.get("/api/health")
    def health() -> dict:
        return {"ok": True, "sim": session.device.info.sim}

    # ---- Files. The browser saves and opens them, so they travel over HTTP. ----

    @app.get("/api/capture.jls")
    def download_jls() -> FileResponse:
        """The capture on show as a JLS file."""
        fd, path = tempfile.mkstemp(suffix=".jls")
        os.close(fd)
        try:
            session.save_jls(path)
        except files.FileError as e:
            os.unlink(path)
            raise HTTPException(409, str(e)) from e
        except Exception:
            os.unlink(path)
            raise
        name = time.strftime("joulescope-%Y%m%d-%H%M%S.jls")
        return FileResponse(path, media_type="application/octet-stream", filename=name, background=BackgroundTask(os.unlink, path))

    @app.post("/api/capture")
    async def upload_jls(request: Request, name: str = "capture.jls") -> dict:
        """Open a JLS file sent as the request body."""
        fd, path = tempfile.mkstemp(suffix=".jls")
        try:
            with os.fdopen(fd, "wb") as out:
                async for piece in request.stream():
                    await asyncio.to_thread(out.write, piece)
            loaded = await asyncio.to_thread(session.load_jls, path, re.sub(r"[^\w .()\-]", "_", name)[:120])
        except files.FileError as e:
            raise HTTPException(400, str(e)) from e
        finally:
            os.unlink(path)
        store = loaded.store
        return {
            "ok": True,
            "samples": len(store),
            "sample_rate": store.fs,
            "truncated": loaded.truncated,
            "missing": loaded.missing,
        }

    @app.get("/api/export.csv")
    def export_csv(t0: float, t1: float) -> StreamingResponse:
        """Raw samples of [t0, t1) as CSV, one row per sample."""
        if not (math.isfinite(t0) and math.isfinite(t1) and t1 > t0):
            raise HTTPException(400, "t0 and t1 must be finite with t1 > t0")
        store = session.store
        try:
            a, b = files.csv_range(store, t0, t1)
        except files.FileError as e:
            raise HTTPException(400, str(e)) from e
        name = f"joulescope-{a / store.fs:.6f}s-{b / store.fs:.6f}s.csv"
        return StreamingResponse(
            files.csv_rows(store, a, b),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{name}"'},
        )

    if isinstance(session.device, SimDevice):
        # The simulator has no load to overdraw, so this stands in for one.
        @app.post("/api/sim/fuse-trip")
        def sim_fuse_trip() -> dict:
            session.device.trip_fuse()
            return {"ok": True}

    @app.websocket("/ws")
    async def ws(sock: WebSocket) -> None:
        await sock.accept()
        conn = Connection(sock)
        seen = session.version  # read before hello so no change can be missed
        await conn.send_json(session.hello())
        pusher = asyncio.create_task(_push_state(conn, session, seen))
        try:
            while True:
                frame = await sock.receive()
                if frame["type"] == "websocket.disconnect":
                    return
                await _handle(conn, session, frame.get("text"))
        finally:
            pusher.cancel()

    if static_dir:
        # Last, so it only catches paths the API does not handle.
        app.mount("/", _Frontend(directory=static_dir, html=True), name="frontend")
    return app


async def _push_state(conn: Connection, session: Session, seen: int) -> None:
    """Send `state` at 20 Hz while capturing and once whenever anything else in
    it changes (a capture starting or ending, the fuse tripping, power being
    cut), and send each new multimeter reading."""
    status = session.device.status()
    meter_seq = 0
    try:
        while True:
            await asyncio.sleep(STATE_PUSH_S)
            version = session.version
            now = session.device.status()
            if session.running or version != seen or now != status:
                seen, status = version, now
                await conn.send_json({"type": "state", "state": session.state()})
            meter = session.meter
            if meter is not None and meter[0] != meter_seq:
                meter_seq, r = meter
                await conn.send_json(
                    {"type": "meter", "i": r.i, "v": r.v, "p": r.p, "charge": r.charge, "energy": r.energy}
                )
    except Exception:
        return  # the socket closed under us; the receive loop handles the disconnect


async def _handle(conn: Connection, session: Session, text: str | None) -> None:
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
            t0, t1, px, channels, live = _parse_view_request(msg)
            # The reduction is CPU-bound numpy; keep it off the event loop.
            view = await asyncio.to_thread(session.view, t0, t1, px, channels, live)
            await conn.send_bytes(pack_view(req, view))

        elif kind == "stats.request":
            t0, t1 = msg.get("t0"), msg.get("t1")
            if not _is_int(req) or not 0 <= req < 2**32:
                raise BadRequest("req must be an unsigned 32-bit integer")
            if not _is_number(t0) or not _is_number(t1) or t1 < t0:
                raise BadRequest("t0 and t1 must be finite numbers with t1 >= t0")
            stats = await asyncio.to_thread(session.stats, float(t0), float(t1))
            await conn.send_json({"type": "stats.result", "req": req, **stats})

        elif kind == "capture.start":
            duration = msg.get("duration_s")  # null means a looping capture
            if duration is not None:
                if not _is_number(duration) or not 0 < duration <= MAX_DURATION_S:
                    raise BadRequest(f"duration_s must be null or a number of seconds up to {MAX_DURATION_S:g}")
                duration = float(duration)
            # Starting and stopping join threads, so they run off the event loop too.
            try:
                started = await asyncio.to_thread(session.start_capture, duration)
            except ValueError as e:
                raise BadRequest(str(e)) from e
            if not started:
                await conn.error(req, "busy", "a capture is already running")

        elif kind == "trigger.set":
            try:
                session.set_trigger(parse_trigger(msg))
            except TriggerError as e:
                raise BadRequest(str(e)) from e

        elif kind == "settings.set":
            changes = msg.get("settings")
            if not isinstance(changes, dict):
                raise BadRequest("settings must be an object")
            try:
                await asyncio.to_thread(session.update_settings, changes)
            except SettingsError as e:
                raise BadRequest(str(e)) from e

        elif kind == "capture.stop":
            await asyncio.to_thread(session.stop_capture)

        elif kind == "meter.start":
            await _device_call(conn, req, session.meter_start)

        elif kind == "meter.stop":
            await _device_call(conn, req, session.meter_stop)

        # The next two change what the target sees. The client sends them only
        # from a button's click handler; nothing in the backend calls them.
        elif kind == "power.set":
            on = msg.get("on")
            if not isinstance(on, bool):
                raise BadRequest("on must be a boolean")
            await _device_call(conn, req, session.set_power, on)

        elif kind == "fuse.reset":
            await _device_call(conn, req, session.fuse_reset)

        else:
            await conn.error(req, "unknown_type", f"unknown message type: {kind!r}")
    except BadRequest as e:
        await conn.error(req, "bad_request", str(e))


async def _device_call(conn: Connection, req, fn, *args) -> None:
    """Run a device command off the event loop; a failure becomes an `error` reply."""
    try:
        await asyncio.to_thread(fn, *args)
    except Exception as e:
        await conn.error(req, "device_error", str(e))


def _parse_view_request(msg: dict) -> tuple[float, float, int, list[int], bool]:
    req, t0, t1, px, channels = (msg.get(k) for k in ("req", "t0", "t1", "px", "channels"))
    live = msg.get("live", False)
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
    if not isinstance(live, bool):
        raise BadRequest("live must be a boolean")
    return float(t0), float(t1), px, channels, live


# JSON true/false arrive as Python bools, which are ints; reject them as numbers.
def _is_int(x) -> bool:
    return isinstance(x, int) and not isinstance(x, bool)


def _is_number(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)
