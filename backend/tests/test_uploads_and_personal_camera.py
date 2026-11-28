"""Chunked video upload (for hosting gateways that cap request bodies at ~32 MiB), the
personal "Use my camera" browser camera, and missing-video handling after a restart."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from app.database import SessionLocal
from app.models import Camera
from app.security import decrypt_text
from app.services import upload_sessions
from app.services.upload_sessions import UPLOADS

from .conftest import SAMPLES

VIDEO = SAMPLES / "video" / "weapon_photo_sample.mp4"
CHUNK = 256 * 1024


@pytest.fixture
def small_chunks(monkeypatch):
    monkeypatch.setattr(upload_sessions, "CHUNK_BYTES", CHUNK)


def _create(client, headers, data: bytes, filename: str = "clip.mp4", **extra) -> dict:
    response = client.post("/api/analyze/uploads", json={"filename": filename, "size": len(data), **extra}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def _put(client, headers, upload_id: str, index: int, body: bytes):
    return client.put(
        f"/api/analyze/uploads/{upload_id}/chunks/{index}",
        content=body,
        headers={**headers, "Content-Type": "application/octet-stream"},
    )


def test_chunked_upload_reassembles_the_exact_file(client, admin, small_chunks):
    data = VIDEO.read_bytes()
    session = _create(client, admin, data, filename="My clip.mp4", name="Chunked clip")
    assert session["chunk_size"] == CHUNK and session["total_chunks"] == -(-len(data) // CHUNK)
    upload_id = session["upload_id"]

    # Chunks must arrive in order.
    assert _put(client, admin, upload_id, 1, data[CHUNK : 2 * CHUNK]).status_code == 409
    for index in range(session["total_chunks"]):
        body = data[index * CHUNK : (index + 1) * CHUNK]
        response = _put(client, admin, upload_id, index, body)
        assert response.status_code == 200, response.text
        if index == 0:
            # A retried chunk (lost response) is acknowledged without being stored twice.
            again = _put(client, admin, upload_id, 0, body)
            assert again.status_code == 200 and again.json()["received_bytes"] == len(body)
    status_now = client.get(f"/api/analyze/uploads/{upload_id}", headers=admin).json()
    assert status_now["complete"] and status_now["received_bytes"] == len(data)

    finished = client.post(f"/api/analyze/uploads/{upload_id}/finish", json={"start": False}, headers=admin)
    assert finished.status_code == 201, finished.text
    camera = finished.json()
    assert camera["source_type"] == "upload" and camera["camera_code"].startswith("VID-")
    assert camera["name"] == "Chunked clip" and camera["has_video"] is True
    with SessionLocal() as db:
        stored = Path(decrypt_text(db.get(Camera, camera["id"]).source_uri_encrypted))
    assert hashlib.sha256(stored.read_bytes()).hexdigest() == hashlib.sha256(data).hexdigest()
    # The session is consumed by finish.
    assert client.post(f"/api/analyze/uploads/{upload_id}/finish", json={"start": False}, headers=admin).status_code == 404
    assert client.delete(f"/api/cameras/{camera['id']}", headers=admin).status_code == 200


def test_chunked_upload_validation(client, admin, operator, small_chunks):
    data = VIDEO.read_bytes()
    bad_type = client.post("/api/analyze/uploads", json={"filename": "notes.txt", "size": 10}, headers=admin)
    assert bad_type.status_code == 415
    too_big = client.post("/api/analyze/uploads", json={"filename": "big.mp4", "size": 10 * 1024**4}, headers=admin)
    assert too_big.status_code == 413
    assert client.post("/api/analyze/uploads", json={"filename": "a.mp4", "size": 5}, headers=operator).status_code == 403

    session = _create(client, admin, data)
    upload_id = session["upload_id"]
    oversize = _put(client, admin, upload_id, 0, b"x" * (CHUNK + 1))
    assert oversize.status_code == 413
    short = _put(client, admin, upload_id, 0, b"x" * 10)
    assert short.status_code == 400 and "incomplete" in short.json()["detail"]
    assert _put(client, admin, upload_id, 99, b"x").status_code == 422
    early = client.post(f"/api/analyze/uploads/{upload_id}/finish", json={"start": False}, headers=admin)
    assert early.status_code == 409 and "incomplete" in early.json()["detail"].lower()
    assert client.delete(f"/api/analyze/uploads/{upload_id}", headers=admin).json() == {"cancelled": True}
    lost = _put(client, admin, upload_id, 0, data[:CHUNK])
    assert lost.status_code == 404 and "start the upload again" in lost.json()["detail"].lower()


def test_undecodable_upload_is_rejected_and_cleaned_up(client, admin, small_chunks):
    data = b"\x00" * 1000
    session = _create(client, admin, data, filename="broken.mp4")
    assert _put(client, admin, session["upload_id"], 0, data).status_code == 200
    with SessionLocal() as db:
        before = db.query(Camera).filter(Camera.source_type == "upload").count()
    finished = client.post(f"/api/analyze/uploads/{session['upload_id']}/finish", json={"start": False}, headers=admin)
    assert finished.status_code == 422 and "decoded" in finished.json()["detail"]
    with SessionLocal() as db:
        assert db.query(Camera).filter(Camera.source_type == "upload").count() == before
    assert len(list(upload_sessions.incoming_dir().glob(f"{session['upload_id']}*"))) == 0
    assert session["upload_id"] not in UPLOADS._items


def test_chunked_upload_can_replace_a_cameras_video(client, admin, small_chunks):
    data = VIDEO.read_bytes()
    first = _create(client, admin, data)
    for index in range(first["total_chunks"]):
        _put(client, admin, first["upload_id"], index, data[index * CHUNK : (index + 1) * CHUNK])
    camera = client.post(f"/api/analyze/uploads/{first['upload_id']}/finish", json={"start": False}, headers=admin).json()
    with SessionLocal() as db:
        old_path = Path(decrypt_text(db.get(Camera, camera["id"]).source_uri_encrypted))

    second = _create(client, admin, data, camera_id=camera["id"])
    for index in range(second["total_chunks"]):
        _put(client, admin, second["upload_id"], index, data[index * CHUNK : (index + 1) * CHUNK])
    replaced = client.post(f"/api/analyze/uploads/{second['upload_id']}/finish", json={"start": False}, headers=admin)
    assert replaced.status_code == 201 and replaced.json()["id"] == camera["id"]
    with SessionLocal() as db:
        new_path = Path(decrypt_text(db.get(Camera, camera["id"]).source_uri_encrypted))
    assert new_path != old_path and new_path.exists() and not old_path.exists()

    # After a restart a hosted server no longer has the file: starting explains what to do.
    new_path.unlink()
    listed = client.get(f"/api/cameras/{camera['id']}", headers=admin).json()
    assert listed["has_video"] is False
    start = client.post(f"/api/cameras/{camera['id']}/start", headers=admin)
    assert start.status_code == 409 and "upload the video again" in start.json()["detail"].lower()
    assert client.delete(f"/api/cameras/{camera['id']}", headers=admin).status_code == 200


def test_personal_browser_camera_is_created_once_per_user(client, operator, admin, viewer):
    first = client.post("/api/cameras/personal", headers=operator)
    assert first.status_code == 200, first.text
    camera = first.json()
    assert camera["source_type"] == "browser" and camera["camera_code"].startswith("MYCAM-") and camera["enabled"]
    again = client.post("/api/cameras/personal", headers=operator).json()
    assert again["id"] == camera["id"]
    other = client.post("/api/cameras/personal", headers=admin).json()
    assert other["id"] != camera["id"]
    assert client.post("/api/cameras/personal", headers=viewer).status_code == 403
    # A disabled personal camera is re-enabled when its owner opens "Use my camera" again.
    assert client.patch(f"/api/cameras/{camera['id']}", json={"enabled": False}, headers=admin).status_code == 200
    assert client.post("/api/cameras/personal", headers=operator).json()["enabled"] is True
    for item in (camera, other):
        assert client.delete(f"/api/cameras/{item['id']}", headers=admin).status_code == 200
