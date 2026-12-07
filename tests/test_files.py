"""JLS save and load, and CSV export."""

import io
import json

import numpy as np
import pytest
from fastapi.testclient import TestClient
from pyjls import DataType, Reader, SignalType, Writer

from backend import files
from backend.app import create_app
from backend.session import Session
from backend.sim import SimDevice

FS = 100_000


@pytest.fixture
def session():
    sim = SimDevice(sample_rate=FS)
    s = Session(sim, capacity_s=1.0)
    s.prefill(sim, 0.5003)  # not a multiple of 8 samples, so the GPI bytes need padding
    yield s
    s.stop_capture()


def raw(store):
    analog, gpi = store.raw(store.start, len(store))
    return analog[0], analog[1], analog[2], gpi


def test_jls_round_trip_is_exact(session, tmp_path):
    path = str(tmp_path / "a.jls")
    n = len(session.store)
    assert n % 8 != 0
    assert session.save_jls(path) == n
    loaded = files.load_jls(path)
    assert len(loaded.store) == n and loaded.store.fs == FS
    assert not loaded.truncated and loaded.missing == [] and loaded.trigger_s is None
    for a, b in zip(raw(session.store), raw(loaded.store)):
        assert np.array_equal(a, b)
    assert loaded.store.stats(0, 1) == session.store.stats(0, 1)


def test_saved_file_has_the_official_layout(session, tmp_path):
    path = str(tmp_path / "a.jls")
    session.save_jls(path)
    with Reader(path) as rd:
        assert [s.name for s in rd.sources.values() if s.source_id] == ["JS220-SIM00001"]
        signals = {s.name: s for s in rd.signals.values() if s.signal_id}
        assert list(signals) == ["current", "voltage", "power", "gpi[0]", "gpi[1]", "gpi[2]", "gpi[3]"]
        assert signals["current"].units == "A" and signals["power"].units == "W"
        assert signals["current"].data_type == DataType.F32 and signals["gpi[0]"].data_type == DataType.U1
        assert all(int(s.sample_rate) == FS for s in signals.values())
        i, v, p, _ = raw(session.store)
        assert np.array_equal(rd.fsr(signals["power"].signal_id, 0, len(p)), p)


def test_trigger_position_survives_a_save(session, tmp_path):
    path = str(tmp_path / "t.jls")
    files.save_jls(session.store, path, session.device.info, 0.02)
    assert files.load_jls(path).trigger_s == pytest.approx(0.02)


def test_a_file_with_only_current_loads_with_zeros_for_the_rest(tmp_path):
    path = str(tmp_path / "i.jls")
    data = np.linspace(0, 1e-3, 2000, dtype=np.float32)
    data[100:110] = np.nan  # skipped samples
    with Writer(path) as wr:
        wr.source_def(source_id=1, name="other", vendor="", model="", version="", serial_number="")
        wr.signal_def(1, source_id=1, signal_type=SignalType.FSR, data_type=DataType.F32, sample_rate=2000, name="current", units="A")
        wr.fsr_f32(1, 0, data)
    loaded = files.load_jls(path)
    assert loaded.store.fs == 2000 and len(loaded.store) == 2000
    assert loaded.missing == ["voltage", "gpi[0]", "gpi[1]", "gpi[2]", "gpi[3]"]
    i, v, p, gpi = raw(loaded.store)
    assert np.array_equal(i[:100], data[:100]) and not i[100:110].any()
    assert not v.any() and not gpi.any()


def test_bad_files_are_refused(tmp_path):
    junk = tmp_path / "junk.jls"
    junk.write_bytes(b"not a jls file at all")
    with pytest.raises(files.FileError):
        files.load_jls(str(junk))
    empty = Session(SimDevice(sample_rate=FS), capacity_s=1.0)
    with pytest.raises(files.FileError, match="no capture"):
        empty.save_jls(str(tmp_path / "x.jls"))


def test_csv_matches_the_samples(session):
    a, b = files.csv_range(session.store, 0.2, 0.2005)
    assert (a, b) == (20000, 20050)
    text = b"".join(files.csv_rows(session.store, a, b)).decode()
    assert text.splitlines()[0] == "time_s,current_A,voltage_V,power_W,gpi0,gpi1,gpi2,gpi3"
    table = np.loadtxt(io.StringIO(text), delimiter=",", skiprows=1)
    assert table.shape == (50, 8)
    i, v, p, gpi = (x[a:b] for x in raw(session.store))
    assert np.allclose(table[:, 0], np.arange(a, b) / FS, atol=1e-9)
    assert np.array_equal(table[:, 1].astype(np.float32), i)
    assert np.array_equal(table[:, 2].astype(np.float32), v)
    assert np.array_equal(table[:, 3].astype(np.float32), p)
    assert np.array_equal(table[:, 4], gpi & 1) and np.array_equal(table[:, 6], (gpi >> 2) & 1)


def test_csv_limits(session, monkeypatch):
    with pytest.raises(files.FileError, match="no samples"):
        files.csv_range(session.store, 5.0, 6.0)
    monkeypatch.setattr(files, "MAX_CSV_ROWS", 1000)
    with pytest.raises(files.FileError, match="limited"):
        files.csv_range(session.store, 0.0, 0.5)


def test_http_download_upload_and_export(session):
    client = TestClient(create_app(session))
    before = raw(session.store)
    r = client.get("/api/capture.jls")
    assert r.status_code == 200 and "joulescope-" in r.headers["content-disposition"]
    blob = r.content

    session.prefill(session.device, 0.1)  # something else on show
    id_before = session.state()["capture_id"]
    r = client.post("/api/capture?name=my run.jls", content=blob)
    assert r.status_code == 200 and r.json()["samples"] == len(before[0]) and not r.json()["truncated"]
    st = session.state()
    assert st["source"] == "my run.jls" and st["capture_id"] != id_before and st["sample_rate"] == FS
    for a, b in zip(before, raw(session.store)):
        assert np.array_equal(a, b)

    assert client.post("/api/capture", content=b"junk").status_code == 400

    r = client.get("/api/export.csv", params={"t0": 0.2, "t1": 0.201})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert len(r.text.splitlines()) == 101
    assert client.get("/api/export.csv", params={"t0": 3, "t1": 4}).status_code == 400
    assert client.get("/api/export.csv", params={"t0": 1, "t1": 0}).status_code == 400


def test_files_are_refused_while_capturing(session, tmp_path):
    session.start_capture(None)
    try:
        with pytest.raises(files.FileError):
            session.save_jls(str(tmp_path / "x.jls"))
        with pytest.raises(files.FileError):
            session.load_jls(str(tmp_path / "x.jls"), "x.jls")
    finally:
        session.stop_capture()
