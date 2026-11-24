"""Camera management: validation, secret masking, uploads, lifecycle and the kill switch."""

from __future__ import annotations

import io
import time

from app.database import SessionLocal
from app.models import AuditLog, Camera, DetectionEvent

from .conftest import SAMPLES


def _create(client, headers, code, source_type, **extra):
    payload = {"camera_code": code, "name": f"Camera {code}", "source_type": source_type, **extra}
    return client.post("/api/cameras", json=payload, headers=headers)


def test_rtsp_credentials_are_masked_and_encrypted(client, admin, viewer, unique):
    secret_url = "rtsp://operator:SuperSecret99@10.0.0.5:554/stream1"
    response = _create(client, admin, f"RT{unique}", "rtsp", source_uri=secret_url)
    assert response.status_code == 201, response.text
    body = response.json()
    assert "SuperSecret99" not in response.text
    assert body["source_display"] == "rtsp://operator:***@10.0.0.5:554/stream1"
    assert "10.0.0.5" in body["source_display"]
    listing = client.get("/api/cameras", headers=viewer).text
    assert "SuperSecret99" not in listing
    with SessionLocal() as db:
        camera = db.get(Camera, body["id"])
        assert camera is not None
        assert "SuperSecret99" not in (camera.source_uri_encrypted or "")
        audit = db.query(AuditLog).filter(AuditLog.target_id == body["id"]).all()
        assert audit and all("SuperSecret99" not in (a.metadata_json or "") for a in audit)


def test_invalid_stream_url_and_duplicates(client, admin, unique):
    bad = _create(client, admin, f"BD{unique}", "rtsp", source_uri="file:///etc/passwd")
    assert bad.status_code == 422
    missing = _create(client, admin, f"BM{unique}", "rtsp")
    assert missing.status_code == 422
    code = f"DU{unique}"
    assert _create(client, admin, code, "browser").status_code == 201
    duplicate = _create(client, admin, code.lower(), "browser")
    assert duplicate.status_code == 409
    invalid_code = _create(client, admin, "bad code!", "browser")
    assert invalid_code.status_code == 422


def test_upload_validation(client, admin, unique):
    camera = _create(client, admin, f"UP{unique}", "upload").json()
    assert camera["has_video"] is False
    start = client.post(f"/api/cameras/{camera['id']}/start", headers=admin)
    assert start.status_code == 400
    wrong_type = client.post(
        f"/api/cameras/{camera['id']}/video", files={"file": ("notes.txt", io.BytesIO(b"hello"), "text/plain")}, headers=admin
    )
    assert wrong_type.status_code == 415
    browser = _create(client, admin, f"BR{unique}", "browser").json()
    not_upload = client.post(
        f"/api/cameras/{browser['id']}/video", files={"file": ("clip.mp4", io.BytesIO(b"x"), "video/mp4")}, headers=admin
    )
    assert not_upload.status_code == 400
    # A correctly named file that is not decodable video is rejected and leaves the camera without a video.
    garbage = client.post(
        f"/api/cameras/{camera['id']}/video", files={"file": ("clip.mp4", io.BytesIO(b"not a video" * 512), "video/mp4")}, headers=admin
    )
    assert garbage.status_code == 422
    assert "could not be decoded" in garbage.json()["detail"]
    assert client.get(f"/api/cameras/{camera['id']}", headers=admin).json()["has_video"] is False


def test_upload_real_video_and_connection_test(client, admin, operator, unique):
    camera = _create(client, admin, f"UV{unique}", "upload", loop_video=False).json()
    video = SAMPLES / "video" / "vtest.avi"
    with video.open("rb") as handle:
        uploaded = client.post(f"/api/cameras/{camera['id']}/video", files={"file": ("vtest.avi", handle, "video/x-msvideo")}, headers=admin)
    assert uploaded.status_code == 200, uploaded.text
    assert uploaded.json()["has_video"] is True
    assert "vtest.avi" in uploaded.json()["source_display"]
    result = client.post(f"/api/cameras/{camera['id']}/test", headers=operator).json()
    assert result["ok"] is True
    assert (result["width"], result["height"]) == (768, 576)
    corrupt = _create(client, admin, f"UC{unique}", "upload").json()
    client.post(f"/api/cameras/{corrupt['id']}/video", files={"file": ("broken.mp4", io.BytesIO(b"\x00" * 2048), "video/mp4")}, headers=admin)
    failed = client.post(f"/api/cameras/{corrupt['id']}/test", headers=operator).json()
    assert failed["ok"] is False and failed["message"]


def test_unreachable_stream_test_fails_cleanly(client, admin, operator, unique):
    camera = _create(client, admin, f"UN{unique}", "rtsp", source_uri="rtsp://user:pw@127.0.0.1:1/none").json()
    result = client.post(f"/api/cameras/{camera['id']}/test", headers=operator)
    assert result.status_code == 200
    body = result.json()
    assert body["ok"] is False
    assert "pw@" not in body["message"]


def _wait(predicate, timeout=20.0, interval=0.25):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(interval)
    return predicate()


def test_demo_camera_pipeline_records_labelled_events(client, admin, operator, viewer, demo_seeded):
    cameras = client.get("/api/cameras", headers=viewer).json()
    demo = next(c for c in cameras if c["is_demo"])
    with SessionLocal() as db:
        before = db.query(DetectionEvent).filter(DetectionEvent.camera_id == demo["id"]).count()
    started = client.post(f"/api/cameras/{demo['id']}/start", headers=operator)
    assert started.status_code == 200, started.text
    try:
        running = _wait(lambda: client.get(f"/api/cameras/{demo['id']}/status", headers=viewer).json()["runtime"]["frames_processed"] > 20)
        assert running
        ticket = client.post("/api/auth/ws-ticket", headers=viewer).json()["ticket"]
        with client.websocket_connect(f"/ws/cameras/{demo['id']}/stream?ticket={ticket}") as ws:
            meta = None
            for _ in range(20):
                message = ws.receive()
                if message.get("text"):
                    import json

                    meta = json.loads(message["text"])
                    if meta.get("type") == "frame":
                        break
            assert meta and meta["type"] == "frame"
            assert meta["mode"] == "demo"
            binary = ws.receive()
            assert binary.get("bytes", b"")[:2] == b"\xff\xd8"  # JPEG
        created = _wait(
            lambda: _count_new(demo["id"], before) > 0,
            timeout=30,
        )
        assert created, "demo worker did not record any events"
        with SessionLocal() as db:
            modes = {m for (m,) in db.query(DetectionEvent.source_mode).filter(DetectionEvent.camera_id == demo["id"]).distinct()}
        assert modes == {"demo"}
    finally:
        stopped = client.post(f"/api/cameras/{demo['id']}/stop", headers=operator)
        assert stopped.status_code == 200
    assert client.get(f"/api/cameras/{demo['id']}/status", headers=viewer).json()["runtime"]["running"] is False


def _count_new(camera_id, before):
    with SessionLocal() as db:
        return db.query(DetectionEvent).filter(DetectionEvent.camera_id == camera_id).count() - before


def test_kill_switch_blocks_starts(client, admin, operator, viewer, demo_seeded):
    demo = next(c for c in client.get("/api/cameras", headers=viewer).json() if c["is_demo"])
    assert client.post(f"/api/cameras/{demo['id']}/start", headers=operator).status_code == 200
    killed = client.post("/api/cameras/stop-all", headers=operator)
    assert killed.status_code == 200
    assert killed.json()["processing_enabled"] is False
    assert killed.json()["stopped"] >= 1
    blocked = client.post(f"/api/cameras/{demo['id']}/start", headers=operator)
    assert blocked.status_code == 409
    assert client.post("/api/cameras/resume-processing", headers=operator).json()["processing_enabled"] is True
    settings = client.get("/api/settings", headers=viewer).json()["values"]
    assert settings["processing_enabled"] is True
    with SessionLocal() as db:
        assert db.query(AuditLog).filter(AuditLog.action == "camera.kill_switch").count() >= 1


def test_delete_camera(client, admin, viewer, unique):
    camera = _create(client, admin, f"DL{unique}", "browser").json()
    assert client.delete(f"/api/cameras/{camera['id']}", headers=admin).status_code == 200
    assert client.get(f"/api/cameras/{camera['id']}", headers=viewer).status_code == 404


def test_stream_failure_and_reconnect_keep_api_responsive(client, admin, operator, viewer, unique, demo_seeded):
    """A dead stream must degrade to reconnecting/error (credentials masked) and never take the API down;
    an explicit reconnect of a healthy worker must resume processing."""
    dead = _create(client, admin, f"DC{unique}", "rtsp", source_uri="rtsp://user:pw@127.0.0.1:1/none").json()
    assert client.post(f"/api/cameras/{dead['id']}/start", headers=operator).status_code == 200
    try:
        state = _wait(
            lambda: (s := client.get(f"/api/cameras/{dead['id']}/status", headers=viewer).json())["runtime"].get("state")
            in {"reconnecting", "error"} and s,
            timeout=30,
        )
        assert state, "worker never reported reconnecting/error for an unreachable stream"
        assert "pw@" not in (state["runtime"].get("message") or "")
        assert "pw@" not in (state.get("last_error") or "")
        # The API keeps serving other requests while the worker retries.
        assert client.get("/api/health").json()["status"] == "ok"
        assert client.get("/api/cameras", headers=viewer).status_code == 200
        again = client.post(f"/api/cameras/{dead['id']}/reconnect", headers=operator)
        assert again.status_code == 200, again.text
    finally:
        assert client.post(f"/api/cameras/{dead['id']}/stop", headers=operator).status_code == 200
    stopped = _wait(lambda: not client.get(f"/api/cameras/{dead['id']}/status", headers=viewer).json()["runtime"].get("running"))
    assert stopped

    demo = next(c for c in client.get("/api/cameras", headers=viewer).json() if c["is_demo"])
    assert client.post(f"/api/cameras/{demo['id']}/start", headers=operator).status_code == 200
    try:
        assert _wait(lambda: client.get(f"/api/cameras/{demo['id']}/status", headers=viewer).json()["runtime"]["frames_processed"] > 5)
        reconnected = client.post(f"/api/cameras/{demo['id']}/reconnect", headers=operator)
        assert reconnected.status_code == 200, reconnected.text
        # The new worker starts from zero and processes frames again.
        assert _wait(lambda: client.get(f"/api/cameras/{demo['id']}/status", headers=viewer).json()["runtime"]["frames_processed"] > 5)
        with SessionLocal() as db:
            assert db.query(AuditLog).filter(AuditLog.action == "camera.reconnected", AuditLog.target_id == demo["id"]).count() >= 1
    finally:
        client.post(f"/api/cameras/{demo['id']}/stop", headers=operator)
