"""The desktop app: the backend and the built frontend in one native window.

Run from a checkout with `uv run --group desktop python -m backend.desktop`
(after `npm run build` in frontend/), or as the packaged macOS app built by
`packaging/build-mac.sh`.
"""

from __future__ import annotations

import argparse
import html
import socket
import sys
import threading
from pathlib import Path

import uvicorn
import webview

from .app import create_app
from .session import Session
from .settings import default_path
from .sim import SimDevice

TITLE = "Joulescope Studio"
CAPTURE_S = 10.0

_ERROR_PAGE = """<!doctype html>
<meta charset="utf-8">
<style>
  body {{ margin: 0; height: 100vh; display: flex; align-items: center; justify-content: center;
         background: #17191c; color: #e7e9ec; font: 14px -apple-system, system-ui, sans-serif; }}
  main {{ max-width: 520px; padding: 24px; }}
  h1 {{ font-size: 18px; margin: 0 0 10px; }}
  p {{ color: #9aa1aa; line-height: 1.5; margin: 0 0 20px; }}
  button {{ height: 36px; padding: 0 16px; margin-right: 8px; border-radius: 8px; border: 1px solid #343940;
            background: #262a2f; color: #e7e9ec; font: inherit; font-weight: 600; }}
  button.go {{ background: #2f7d4f; border-color: #2f7d4f; }}
  button:disabled {{ opacity: 0.5; }}
</style>
<main>
  <h1>Could not open the Joulescope</h1>
  <p id="msg" role="alert">{message}</p>
  <button class="go" onclick="go('retry')">Try again</button>
  <button onclick="go('simulate')">Use the simulator</button>
</main>
<script>
  async function go(what) {{
    const buttons = document.querySelectorAll('button');
    buttons.forEach((b) => (b.disabled = true));
    const error = await window.pywebview.api[what]();
    if (error) document.getElementById('msg').textContent = error;
    buttons.forEach((b) => (b.disabled = false));
  }}
</script>
"""


def frontend_dir() -> Path:
    """The built frontend: inside the app bundle when packaged, else frontend/dist."""
    bundled = getattr(sys, "_MEIPASS", None)
    if bundled:
        return Path(bundled) / "frontend_dist"
    return Path(__file__).resolve().parent.parent / "frontend" / "dist"


class Launcher:
    """Opens the device, runs the server on a background thread, and is the
    object the error page calls to try again."""

    def __init__(self, device_path: str | None, port: int):
        self._device_path = device_path
        self._port = port
        self._window = None
        self._device = None
        self._session: Session | None = None
        self._server: uvicorn.Server | None = None
        self._thread: threading.Thread | None = None
        self._url: str | None = None

    # Called from the error page (and so named without an underscore).
    def retry(self) -> str | None:
        return self._start_and_show(sim=False)

    def simulate(self) -> str | None:
        return self._start_and_show(sim=True)

    def _start_and_show(self, sim: bool) -> str | None:
        error = self._start(sim)
        if error is None and self._window is not None:
            self._window.load_url(self._url)
        return error

    def _start(self, sim: bool) -> str | None:
        """Open the device and start serving. Returns an error message, or None."""
        if sim:
            device = SimDevice()
        else:
            from .js220 import JS220Device

            device = JS220Device(path=self._device_path)
        try:
            device.open()
        except RuntimeError as e:
            return str(e)
        self._device = device
        self._session = Session(device, capacity_s=CAPTURE_S, settings_path=default_path())

        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", self._port))  # port 0: any free port
        self._url = f"http://127.0.0.1:{sock.getsockname()[1]}/"
        config = uvicorn.Config(create_app(self._session, str(frontend_dir())), log_level="warning")
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(target=self._server.run, kwargs={"sockets": [sock]}, name="server", daemon=True)
        self._thread.start()
        return None

    def _shutdown(self) -> None:
        if self._server is not None:
            self._server.should_exit = True
            self._thread.join(timeout=5)
        if self._session is not None:
            self._session.stop_capture()
            self._session.meter_stop()
        if self._device is not None:
            self._device.close()


def main() -> int:
    parser = argparse.ArgumentParser(prog="joulescope-studio", description=TITLE)
    parser.add_argument("--sim", action="store_true", help="use the simulated JS220 instead of hardware")
    parser.add_argument("--device", help="driver path of the JS220 to use, such as u/js220/000123")
    parser.add_argument("--port", type=int, default=0, help="local port to serve on (default: any free port)")
    args, _ = parser.parse_known_args()  # macOS may add its own arguments when launching an app

    if not (frontend_dir() / "index.html").is_file():
        print(f"error: no built frontend at {frontend_dir()}; run `npm run build` in frontend/", file=sys.stderr)
        return 1

    launcher = Launcher(args.device, args.port)
    error = launcher._start(args.sim)
    webview.settings["ALLOW_DOWNLOADS"] = True  # Save and Export CSV are downloads
    page = {"url": launcher._url} if error is None else {"html": _ERROR_PAGE.format(message=html.escape(error))}
    launcher._window = webview.create_window(
        TITLE, js_api=launcher, width=1440, height=900, min_size=(1100, 700), background_color="#17191c", **page
    )
    try:
        webview.start(private_mode=False)  # so view preferences are remembered
    finally:
        launcher._shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
