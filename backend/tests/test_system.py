"""Settings validation, retention purge, error handling, persistence and migrations."""

from __future__ import annotations

import subprocess
import sys
from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine, inspect

from app.config import BACKEND_DIR
from app.database import SessionLocal
from app.models import AuditLog, Camera, DetectionEvent, Sighting


def test_settings_patch_validation_and_audit(client, admin, operator, viewer):
    current = client.get("/api/settings", headers=viewer).json()
    assert 0.1 <= current["values"]["recognition_threshold"] <= 0.95
    assert any(item["key"] == "recognition_threshold" for item in current["schema"])
    too_high = client.patch("/api/settings", json={"values": {"recognition_threshold": 1.5}}, headers=admin)
    assert too_high.status_code == 422
    unknown_key = client.patch("/api/settings", json={"values": {"nope": 1}}, headers=admin)
    assert unknown_key.status_code == 422
    changed = client.patch("/api/settings", json={"values": {"recognition_threshold": 0.5, "retention_days": 45}}, headers=admin)
    assert changed.status_code == 200, changed.text
    assert set(changed.json()["changed"]) == {"recognition_threshold", "retention_days"}
    assert client.get("/api/settings", headers=viewer).json()["values"]["recognition_threshold"] == 0.5
    with SessionLocal() as db:
        assert db.query(AuditLog).filter(AuditLog.action == "settings.updated").count() >= 1
    restore = client.patch("/api/settings", json={"values": {"recognition_threshold": current["values"]["recognition_threshold"], "retention_days": current["values"]["retention_days"]}}, headers=admin)
    assert restore.status_code == 200


def test_retention_purges_only_old_records(client, admin, viewer, demo_seeded):
    camera_id = next(c["id"] for c in client.get("/api/cameras", headers=viewer).json() if c["is_demo"])
    old_time = datetime.now(timezone.utc) - timedelta(days=400)
    with SessionLocal() as db:
        old = Sighting(camera_id=camera_id, track_key="OLD:1:1", identity_status="unknown", first_seen_at=old_time, last_seen_at=old_time, source_mode="demo")
        db.add(old)
        db.add(DetectionEvent(camera_id=camera_id, event_time=old_time, event_type="track_entered", detection_class="person", source_mode="demo"))
        db.commit()
        old_id = old.id
        recent_before = db.query(Sighting).filter(Sighting.first_seen_at > datetime.now(timezone.utc) - timedelta(days=7)).count()
    result = client.post("/api/system/retention/run", headers=admin)
    assert result.status_code == 200, result.text
    stats = result.json()
    assert stats["sightings"] >= 1 and stats["events"] >= 1
    with SessionLocal() as db:
        assert db.get(Sighting, old_id) is None
        recent_after = db.query(Sighting).filter(Sighting.first_seen_at > datetime.now(timezone.utc) - timedelta(days=7)).count()
    assert recent_after == recent_before


def test_error_responses_are_json(client, viewer, admin):
    missing = client.get("/api/people/00000000-0000-0000-0000-000000000000", headers=viewer)
    assert missing.status_code == 404 and missing.json() == {"detail": "Person not found."}
    unknown_api = client.get("/api/does-not-exist", headers=viewer)
    assert unknown_api.status_code == 404 and "detail" in unknown_api.json()
    malformed = client.post("/api/people", content=b"{not json", headers={**admin, "Content-Type": "application/json"})
    assert malformed.status_code == 422 and "detail" in malformed.json()
    method = client.put("/api/people", json={}, headers=admin)
    assert method.status_code == 405
    pagination = client.get("/api/events", params={"page": 0}, headers=viewer)
    assert pagination.status_code == 422


def test_security_headers(client):
    response = client.get("/api/health")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "no-store"
    assert "x-frame-options" not in response.headers  # must stay embeddable in the preview iframe


def test_system_status_and_logs(client, admin, viewer):
    status = client.get("/api/system/status", headers=viewer).json()
    assert status["vision"]["detector"]["tracker"].startswith("ByteTrack")
    assert status["vision"]["face"]["model"] == "insightface/buffalo_l"
    assert "processing_enabled" in status
    from app.config import get_settings

    assert status["database"] == get_settings().database_dialect in {"sqlite", "postgresql", "mysql"}
    assert status["database_version"] and isinstance(status["database_latency_ms"], float) and status["database_latency_ms"] >= 0
    logs = client.get("/api/system/logs", params={"limit": 20}, headers=admin)
    assert logs.status_code == 200 and isinstance(logs.json(), list)


def test_logs_redact_stream_credentials(client, admin):
    import logging

    logging.getLogger("rtvis.camera").warning("Opening rtsp://cam:LeakCheck77@192.0.2.10:554/live failed")
    logs = client.get("/api/system/logs", params={"limit": 500}, headers=admin)
    assert logs.status_code == 200
    assert "LeakCheck77" not in logs.text
    assert "rtsp://cam:***@192.0.2.10:554/live" in logs.text


def test_data_persists_across_sessions(client, admin, unique):
    code = f"PS{unique}"
    created = client.post("/api/cameras", json={"camera_code": code, "name": "Persistence", "source_type": "browser"}, headers=admin)
    assert created.status_code == 201
    with SessionLocal() as db:  # a brand-new DB session reads the committed row
        assert db.query(Camera).filter(Camera.camera_code == code).one().name == "Persistence"


def test_migrations_upgrade_and_downgrade(tmp_path):
    url = f"sqlite:///{tmp_path}/migrate.db"
    env = {"RTVIS_ENV": "testing", "DATABASE_URL": url, "DATA_DIR": str(tmp_path / "data"), "PATH": "/usr/bin:/bin"}
    alembic = [sys.executable, "-m", "alembic"]
    for args in (["upgrade", "head"], ["check"], ["downgrade", "base"], ["upgrade", "head"]):
        result = subprocess.run(alembic + args, cwd=BACKEND_DIR, env=env, capture_output=True, text=True, timeout=120)
        assert result.returncode == 0, f"alembic {' '.join(args)} failed: {result.stdout}\n{result.stderr}"
    tables = set(inspect(create_engine(url)).get_table_names())
    expected = {
        "admin_users", "admin_sessions", "people", "face_enrollments", "cameras", "tracking_sessions",
        "sightings", "detection_events", "face_recognition_records", "incident_reports", "audit_logs", "system_settings",
    }
    assert expected <= tables
