"""The desktop app serves the built frontend from the backend."""

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.session import Session
from backend.sim import SimDevice


def test_frontend_is_served_without_hiding_the_api(tmp_path):
    (tmp_path / "index.html").write_text("<title>ui</title>")
    device = SimDevice()
    device.open()
    try:
        client = TestClient(create_app(Session(device, capacity_s=1.0), str(tmp_path)))
        page = client.get("/")
        assert page.text == "<title>ui</title>" and page.headers["cache-control"] == "no-cache"
        assert client.get("/api/health").json() == {"ok": True, "sim": True}
        assert client.get("/missing.js").status_code == 404
    finally:
        device.close()


def test_no_frontend_by_default():
    device = SimDevice()
    device.open()
    try:
        assert TestClient(create_app(Session(device, capacity_s=1.0))).get("/").status_code == 404
    finally:
        device.close()
