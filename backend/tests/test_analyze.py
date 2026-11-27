"""Analyze uploaded media: RBAC, validation, bundled samples, photo check and video analysis
with the real models (skipped when the weights are not installed)."""
from __future__ import annotations

import time

import pytest

from app.config import get_settings
from app.database import SessionLocal
from app.models import AuditLog, Camera

from .conftest import SAMPLES, models_available

WEAPON_SAMPLE = SAMPLES / "video" / "weapon_photo_sample.mp4"
KNIFE = SAMPLES / "weapons" / "openimages_knife_4b00a3af.jpg"
HANDGUN = SAMPLES / "weapons" / "openimages_handgun_c7c3b5fc.jpg"
NEGATIVE = SAMPLES / "weapons" / "openimages_negative_car_00d9efcc.jpg"


def weapon_model_available() -> bool:
    return models_available() and get_settings().weapon_model_file.exists()


needs_models = pytest.mark.skipif(not weapon_model_available(), reason="model weights not installed")


def _wait(predicate, timeout=120.0, interval=0.5):
    deadline = time.time() + timeout
    while time.time() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(interval)
    return None


# ------------------------------------------------------------------ RBAC + validation


def test_video_analysis_requires_admin(client, operator, viewer):
    files = {"file": ("clip.mp4", b"0" * 100, "video/mp4")}
    assert client.post("/api/analyze/video", files=files, headers=viewer).status_code == 403
    assert client.post("/api/analyze/video", files=files, headers=operator).status_code == 403
    assert client.post("/api/analyze/sample", json={"key": "weapon-video"}, headers=operator).status_code == 403
    assert client.post("/api/analyze/video", files=files).status_code == 401


def test_video_analysis_rejects_bad_files_and_cleans_up(client, admin):
    with SessionLocal() as db:
        before = db.query(Camera).filter(Camera.source_type == "upload").count()
    wrong_type = client.post("/api/analyze/video", files={"file": ("notes.txt", b"hello", "text/plain")}, headers=admin)
    assert wrong_type.status_code == 415
    empty = client.post("/api/analyze/video", files={"file": ("empty.mp4", b"", "video/mp4")}, headers=admin)
    assert empty.status_code == 422
    garbage = client.post("/api/analyze/video", files={"file": ("bad.mp4", b"not a video" * 50, "video/mp4")}, headers=admin)
    assert garbage.status_code == 422 and "decoded" in garbage.json()["detail"]
    with SessionLocal() as db:  # a failed upload leaves no half-created video entry behind
        assert db.query(Camera).filter(Camera.source_type == "upload").count() == before


def test_photo_check_rbac_and_validation(client, admin, operator, viewer):
    png = ("x.png", b"\x89PNG\r\n\x1a\n" + b"0" * 64, "image/png")
    assert client.post("/api/analyze/photo", files={"file": png}, headers=viewer).status_code == 403
    assert client.post("/api/analyze/photo", files={"file": ("a.gif", b"GIF89a", "image/gif")}, headers=operator).status_code == 415
    assert client.post("/api/analyze/photo", files={"file": png}, headers=operator).status_code == 422
    too_big = ("big.jpg", b"0" * (15 * 1024 * 1024 + 10), "image/jpeg")
    assert client.post("/api/analyze/photo", files={"file": too_big}, headers=admin).status_code == 413


def test_unknown_video_results_404(client, viewer, demo_seeded):
    assert client.get("/api/analyze/videos/does-not-exist", headers=viewer).status_code == 404
    demo = next(c for c in client.get("/api/cameras", headers=viewer).json() if c["is_demo"])
    # Only uploaded videos have a results page; a demo camera is not one.
    assert client.get(f"/api/analyze/videos/{demo['id']}", headers=viewer).status_code == 404


# ------------------------------------------------------------------ bundled samples


def test_sample_catalogue_and_download(client, viewer):
    samples = client.get("/api/analyze/samples", headers=viewer).json()
    keys = {s["key"] for s in samples}
    assert {"weapon-video", "walkthrough-video", "person-a", "knife-photo", "negative-photo"} <= keys
    for item in samples:
        assert item["available"] is True, item["key"]
        assert item["credit"] and item["license"] and "path" not in item
    knife = client.get("/api/analyze/samples/knife-photo/file", headers=viewer)
    assert knife.status_code == 200 and knife.headers["content-type"] == "image/jpeg" and len(knife.content) > 10_000
    assert client.get("/api/analyze/samples/../../etc/passwd/file", headers=viewer).status_code == 404
    assert client.get("/api/analyze/samples/nope/file", headers=viewer).status_code == 404
    assert client.get("/api/analyze/samples").status_code == 401


def test_sample_run_rejects_photos(client, admin):
    assert client.post("/api/analyze/sample", json={"key": "knife-photo"}, headers=admin).status_code == 400
    assert client.post("/api/analyze/sample", json={"key": "unknown"}, headers=admin).status_code == 404


# ------------------------------------------------------------------ real models


@needs_models
def test_photo_check_finds_knife_and_handgun_not_car(client, operator):
    knife = client.post("/api/analyze/photo", files={"file": (KNIFE.name, KNIFE.read_bytes(), "image/jpeg")}, headers=operator)
    assert knife.status_code == 200, knife.text
    data = knife.json()
    assert data["summary"]["weapon_alerts"] >= 1
    best = max((w for w in data["weapons"] if not w["below_threshold"]), key=lambda w: w["confidence"])
    assert best["class"] in {"knife", "kitchen knife", "dagger"} and best["family"] == "bladed"
    assert all(0.0 <= v <= 1.0 for v in best["bbox"])
    assert "verified" in data["advisory"].lower() or "verify" in data["advisory"].lower()
    gun = client.post("/api/analyze/photo", files={"file": (HANDGUN.name, HANDGUN.read_bytes(), "image/jpeg")}, headers=operator).json()
    assert any(w["class"] == "handgun" and not w["below_threshold"] for w in gun["weapons"])
    car = client.post("/api/analyze/photo", files={"file": (NEGATIVE.name, NEGATIVE.read_bytes(), "image/jpeg")}, headers=operator).json()
    assert car["summary"]["weapon_alerts"] == 0
    with SessionLocal() as db:
        audit = db.query(AuditLog).filter(AuditLog.action == "analysis.photo_checked").order_by(AuditLog.created_at.desc()).first()
        assert audit is not None and "weapon_alerts" in (audit.metadata_json or "")


@needs_models
def test_photo_check_reports_unknown_face(client, operator):
    photo = SAMPLES / "synthetic" / "synthetic_person_c.jpg"
    data = client.post("/api/analyze/photo", files={"file": (photo.name, photo.read_bytes(), "image/jpeg")}, headers=operator).json()
    assert data["summary"]["faces"] >= 1 and data["summary"]["recognized"] == 0
    assert data["summary"]["weapon_alerts"] == 0


@needs_models
def test_uploaded_video_is_analysed_end_to_end(client, admin, viewer, monkeypatch):
    from app.services.evidence import BUS

    published: list[dict] = []
    original_publish = BUS.publish

    def recording_publish(message):
        published.append(message)
        original_publish(message)

    monkeypatch.setattr(BUS, "publish", recording_publish)
    response = client.post(
        "/api/analyze/video",
        files={"file": (WEAPON_SAMPLE.name, WEAPON_SAMPLE.read_bytes(), "video/mp4")},
        data={"name": "Pytest weapon clip"},
        headers=admin,
    )
    assert response.status_code == 201, response.text
    camera = response.json()
    assert camera["camera_code"].startswith("VID-") and camera["source_type"] == "upload"
    assert camera["name"] == "Pytest weapon clip" and camera["location_label"] == "Uploaded video"
    try:
        def finished():
            runtime = client.get(f"/api/cameras/{camera['id']}/status", headers=viewer).json()["runtime"]
            return runtime if runtime["state"] in {"completed", "error"} else None

        runtime = _wait(finished, timeout=150)
        assert runtime is not None, "video analysis did not finish"
        assert runtime["state"] == "completed", runtime
        assert runtime["progress"]["percent"] == 100.0
        assert runtime["running"] is False
        # The "completed" status is announced from inside the worker thread; it must already say
        # running=false or the UI keeps offering "Stop" for a finished video.
        finals = [m["data"] for m in published if m.get("type") == "camera_status" and m.get("camera_id") == camera["id"] and m["data"]["state"] == "completed"]
        assert finals and all(item["running"] is False for item in finals), finals
        results = client.get(f"/api/analyze/videos/{camera['id']}", headers=viewer).json()
        classes = {alert["detection_class"] for alert in results["weapon_alerts"]}
        assert classes & {"knife", "kitchen knife", "dagger"}, results["weapon_alerts"]
        assert "handgun" in classes, results["weapon_alerts"]
        for alert in results["weapon_alerts"]:
            assert alert["source_mode"] == "live" and alert["person_id"] is None
        listed = client.get("/api/analyze/videos", headers=viewer).json()
        entry = next(item for item in listed if item["id"] == camera["id"])
        assert entry["counts"].get("weapon_detected", 0) == len(results["weapon_alerts"])
    finally:
        client.post(f"/api/cameras/{camera['id']}/stop", headers=admin)
        client.delete(f"/api/cameras/{camera['id']}", headers=admin)


@needs_models
def test_sample_video_one_click_start(client, admin, viewer):
    response = client.post("/api/analyze/sample", json={"key": "weapon-video"}, headers=admin)
    assert response.status_code == 201, response.text
    camera = response.json()
    try:
        assert camera["camera_code"].startswith("VID-") and camera["name"].startswith("Sample:")
        state = _wait(
            lambda: client.get(f"/api/cameras/{camera['id']}/status", headers=viewer).json()["runtime"]["state"]
            in {"running", "completed"},
            timeout=60,
        )
        assert state
    finally:
        client.post(f"/api/cameras/{camera['id']}/stop", headers=admin)
        client.delete(f"/api/cameras/{camera['id']}", headers=admin)
