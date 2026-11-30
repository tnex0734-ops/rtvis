"""Weapon-class detection: alert confirmation logic, settings, persistence, review, RBAC,
dashboard, reports and the labelled DEMO pipeline."""
from __future__ import annotations

import io
import json
import time
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest
from pypdf import PdfReader

from app.database import SessionLocal
from app.models import DetectionEvent
from app.services.event_service import TraceLogger
from app.vision.types import Detection
from app.vision.weapons import ADVISORY, DEFAULT_WEAPON_CLASSES, WeaponTracker, family_of, iou

from .conftest import BACKEND_DIR


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _det(name: str, conf: float = 0.6, box=(100.0, 100.0, 180.0, 140.0)) -> Detection:
    return Detection(name, conf, box)


def _t(seconds: float = 0.0) -> datetime:
    return datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=seconds)


# ------------------------------------------------------------------ alert logic (pure)


def test_catalogue_defaults_exclude_everyday_tools():
    assert {"knife", "kitchen knife", "handgun", "rifle", "shotgun", "sword", "dagger", "axe", "weapon"} <= set(DEFAULT_WEAPON_CLASSES)
    for tool in ("scissors", "baseball bat", "hammer", "chainsaw", "bow and arrow"):
        assert tool not in DEFAULT_WEAPON_CLASSES
    assert family_of("Kitchen_Knife") == "bladed" and family_of("handgun") == "firearm"
    assert iou((0, 0, 10, 10), (0, 0, 10, 10)) == 1.0 and iou((0, 0, 1, 1), (5, 5, 6, 6)) == 0.0


def test_single_frame_detection_never_alerts():
    clock = FakeClock()
    tracker = WeaponTracker("CAM", "run", clock=clock)
    assert tracker.update([_det("knife")], _t(), min_hits=2) == []
    clock.advance(1)
    # Two empty analysed frames in a row exceed max_gap=1: the candidate is dropped.
    tracker.update([], _t(1), min_hits=2, max_gap=1)
    tracker.update([], _t(2), min_hits=2, max_gap=1)
    assert tracker.candidates == {}
    assert tracker.update([_det("knife")], _t(3), min_hits=2) == []
    assert tracker.alerts_raised == 0


def test_alert_after_min_hits_with_gap_and_metadata():
    clock = FakeClock()
    tracker = WeaponTracker("CAM-1", "r1", clock=clock)
    assert tracker.update([_det("knife", 0.4)], _t(0)) == []
    clock.advance(0.3)
    assert tracker.update([], _t(0.3)) == []  # one missed frame is tolerated (max_gap=2)
    clock.advance(0.3)
    alerts = tracker.update([_det("knife", 0.7, (104, 102, 184, 142))], _t(0.6))
    assert len(alerts) == 1
    alert = alerts[0]
    assert alert.candidate.key == "CAM-1:r1:w1"
    assert alert.confidence == pytest.approx(0.7)  # max confidence of the candidate
    assert alert.extra["hits"] == 2 and alert.extra["seconds_to_confirm"] == pytest.approx(0.6)
    clock.advance(0.3)
    assert tracker.update([_det("knife", 0.8, (104, 102, 184, 142))], _t(0.9)) == []  # one alert per candidate
    overlay = tracker.overlay(640, 480)
    assert overlay[0]["kind"] == "weapon" and overlay[0]["alerted"] is True and overlay[0]["label"] == "Knife"


def test_cooldown_is_per_family_and_expires():
    clock = FakeClock()
    tracker = WeaponTracker("CAM", "r", clock=clock)
    far = (400.0, 300.0, 470.0, 340.0)
    tracker.update([_det("knife")], _t(0), cooldown_seconds=30)
    assert len(tracker.update([_det("knife")], _t(0.3), cooldown_seconds=30)) == 1
    # A second bladed object elsewhere within the cooldown is drawn but not alerted again.
    clock.advance(5)
    tracker.update([_det("dagger", box=far)], _t(5), cooldown_seconds=30)
    assert tracker.update([_det("dagger", box=far)], _t(5.3), cooldown_seconds=30) == []
    assert tracker.suppressed == 1
    suppressed = [o for o in tracker.overlay(640, 480) if o["class"] == "dagger"][0]
    assert suppressed["confirmed"] is True and suppressed["alerted"] is False
    # A different family is independent of the bladed cooldown.
    gun = (10.0, 10.0, 60.0, 40.0)
    tracker.update([_det("handgun", box=gun)], _t(5.6), cooldown_seconds=30)
    assert len(tracker.update([_det("handgun", box=gun)], _t(5.9), cooldown_seconds=30)) == 1
    # After the cooldown a new bladed candidate alerts again.
    clock.advance(40)
    tracker.reset()
    tracker.update([_det("knife")], _t(46), cooldown_seconds=30)
    assert len(tracker.update([_det("knife")], _t(46.3), cooldown_seconds=30)) == 1
    assert tracker.alerts_raised == 3


def test_generic_label_matches_and_specific_label_wins():
    clock = FakeClock()
    tracker = WeaponTracker("CAM", "r", clock=clock)
    tracker.update([_det("weapon", 0.5)], _t(0))
    alerts = tracker.update([_det("handgun", 0.45)], _t(0.3))
    assert len(alerts) == 1 and alerts[0].candidate.class_name == "handgun"
    # Incompatible families never merge even when the boxes overlap.
    tracker2 = WeaponTracker("CAM", "r2", clock=FakeClock())
    tracker2.update([_det("knife")], _t(0))
    assert tracker2.update([_det("rifle")], _t(0.3)) == []
    assert len(tracker2.candidates) == 2


def test_candidate_expires_after_ttl():
    clock = FakeClock()
    tracker = WeaponTracker("CAM", "r", clock=clock)
    tracker.update([_det("knife")], _t(0))
    clock.advance(10)
    tracker.update([], _t(10), ttl_seconds=4)
    assert tracker.candidates == {}
    assert tracker.update([_det("knife")], _t(10.3)) == []  # a fresh candidate needs its own hits


# ------------------------------------------------------------------ settings


def test_weapon_settings_validation(client, admin, viewer):
    schema = client.get("/api/settings", headers=admin).json()["schema"]
    spec = next(item for item in schema if item["key"] == "weapon_classes")
    assert {o["key"] for o in spec["options"]} >= {"knife", "handgun", "scissors"}
    bad = client.patch("/api/settings", json={"values": {"weapon_classes": ["knife", "banana"]}}, headers=admin)
    assert bad.status_code == 422 and "banana" in bad.text
    empty = client.patch("/api/settings", json={"values": {"weapon_classes": []}}, headers=admin)
    assert empty.status_code == 422
    assert client.patch("/api/settings", json={"values": {"weapon_confidence": 0.01}}, headers=admin).status_code == 422
    assert client.patch("/api/settings", json={"values": {"weapon_classes": ["knife"]}}, headers=viewer).status_code == 403
    ok = client.patch("/api/settings", json={"values": {"weapon_classes": ["Handgun", "knife", "knife"]}}, headers=admin)
    assert ok.status_code == 200 and ok.json()["values"]["weapon_classes"] == ["knife", "handgun"]
    restore = client.patch("/api/settings", json={"values": {"weapon_classes": DEFAULT_WEAPON_CLASSES}}, headers=admin)
    assert restore.status_code == 200


# ------------------------------------------------------------------ persistence + API


@pytest.fixture(scope="module")
def weapon_event(client, admin, viewer, demo_seeded) -> dict:
    # A dedicated non-demo camera: a "live" event must never be attributed to the DEMO camera
    # (test_cameras asserts the demo camera only ever records source_mode="demo").
    code = f"WPN{int(time.time() * 1000) % 10_000_000}"
    created = client.post(
        "/api/cameras",
        json={"camera_code": code, "name": f"Weapon fixture {code}", "source_type": "rtsp", "source_uri": "rtsp://10.0.0.9/stream"},
        headers=admin,
    )
    assert created.status_code == 201, created.text
    camera = created.json()
    clock = FakeClock()
    tracker = WeaponTracker(camera["camera_code"], "pytest", clock=clock)
    now = datetime.now(timezone.utc)
    tracker.update([_det("kitchen knife", 0.55, (300, 200, 380, 240))], now)
    alerts = tracker.update([_det("kitchen knife", 0.61, (302, 201, 382, 241))], now + timedelta(milliseconds=300))
    assert len(alerts) == 1
    frame = np.full((480, 640, 3), 90, np.uint8)
    logger = TraceLogger(camera["id"], camera["camera_code"], "live")
    ids = logger.handle_weapons(alerts, frame, {"store_evidence": True}, model_name="yolov8s-oiv7.pt", model_source="oiv7")
    assert len(ids) == 1
    return {"id": ids[0], "camera": camera}


def test_weapon_event_is_object_only_with_evidence(client, viewer, weapon_event):
    with SessionLocal() as db:
        event = db.get(DetectionEvent, weapon_event["id"])
        assert event is not None
        assert event.event_type == "weapon_detected" and event.detection_class == "kitchen knife"
        assert event.person_id is None and event.sighting_id is None and event.tracking_session_id is None
        assert event.detection_confidence == pytest.approx(0.61)
        meta = json.loads(event.metadata_json or "{}")
    assert meta["label"] == "Kitchen knife" and meta["family"] == "bladed" and meta["advisory"] == ADVISORY
    assert meta["model"] == "yolov8s-oiv7.pt" and meta["hits"] == 2 and "synthetic" not in meta
    detail = client.get(f"/api/events/{weapon_event['id']}", headers=viewer)
    assert detail.status_code == 200 and detail.json()["event_type"] == "weapon_detected"
    evidence = client.get(f"/api/events/{weapon_event['id']}/evidence", headers=viewer)
    assert evidence.status_code == 200 and evidence.headers["content-type"] == "image/jpeg"


def test_weapon_filters_summary_and_review(client, viewer, operator, weapon_event):
    listed = client.get("/api/events", params={"event_type": "weapon_detected", "page_size": 200}, headers=viewer).json()
    assert any(item["id"] == weapon_event["id"] for item in listed["items"])
    assert all(item["event_type"] == "weapon_detected" for item in listed["items"])
    classes = client.get("/api/events/classes", params={"event_type": "weapon_detected"}, headers=viewer).json()
    assert "kitchen knife" in {item["class"] for item in classes}
    summary = client.get("/api/events/weapon-summary", headers=viewer).json()
    assert summary["enabled"] is True and summary["unreviewed"] >= 1
    assert any(item["id"] == weapon_event["id"] for item in summary["latest"])
    assert "model" in summary and "state" in summary["model"]
    before = summary["unreviewed"]
    assert client.post(f"/api/events/{weapon_event['id']}/review", json={"status": "verified"}, headers=viewer).status_code == 403
    reviewed = client.post(
        f"/api/events/{weapon_event['id']}/review", json={"status": "rejected", "note": "Kitchen utensil"}, headers=operator
    )
    assert reviewed.status_code == 200 and reviewed.json()["human_review_status"] == "rejected"
    assert client.get("/api/events/weapon-summary", headers=viewer).json()["unreviewed"] == before - 1


def test_dashboard_reports_weapon_alerts(client, viewer, weapon_event):
    data = client.get("/api/dashboard", params={"hours": 24 * 8}, headers=viewer).json()
    alerts = data["weapon_alerts"]
    assert alerts["window"] >= 1 and isinstance(alerts["recent"], list)
    assert all("weapons" in bucket for bucket in data["series"])


def test_report_includes_weapon_section(client, operator, weapon_event):
    now = datetime.now(timezone.utc)
    payload = {"start": (now - timedelta(days=8)).isoformat(), "end": (now + timedelta(minutes=1)).isoformat()}
    report = client.post("/api/reports", json=payload, headers=operator)
    assert report.status_code == 201, report.text
    summary = report.json()["summary"]["weapon_alerts"]
    assert summary["total"] >= 1 and summary["false_alarm"] >= 1 and "kitchen knife" in summary["by_class"]
    pdf = client.get(f"/api/reports/{report.json()['id']}/download", params={"format": "pdf"}, headers=operator)
    text = " ".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(pdf.content)).pages)
    assert "Weapon-class alerts" in text and "must be verified by a human" in text
    without = client.post("/api/reports", json={**payload, "include_weapons": False}, headers=operator)
    assert without.status_code == 201
    assert without.json()["summary"].get("weapon_alerts", {}).get("total", 0) == 0


def test_seeded_demo_weapon_alerts_are_labelled(client, viewer, demo_seeded):
    with SessionLocal() as db:
        rows = db.query(DetectionEvent).filter(DetectionEvent.event_type == "weapon_detected", DetectionEvent.source_mode == "demo").all()
        assert rows, "seed should create DEMO weapon-class alerts"
        for row in rows:
            assert row.person_id is None
            meta = json.loads(row.metadata_json or "{}")
            assert meta.get("synthetic") is True and meta.get("model_source") == "demo-script"


# ------------------------------------------------------------------ DEMO pipeline


def _wait(predicate, timeout=40.0, interval=0.5):
    deadline = time.time() + timeout
    while time.time() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(interval)
    return None


def test_demo_camera_raises_labelled_demo_weapon_alert(client, operator, viewer, demo_seeded):
    camera = next(c for c in client.get("/api/cameras", headers=viewer).json() if c["is_demo"])
    started_at = datetime.now(timezone.utc)
    assert client.post(f"/api/cameras/{camera['id']}/start", headers=operator).status_code == 200
    try:
        def new_alert():
            with SessionLocal() as db:
                return (
                    db.query(DetectionEvent)
                    .filter(
                        DetectionEvent.camera_id == camera["id"],
                        DetectionEvent.event_type == "weapon_detected",
                        DetectionEvent.event_time >= started_at,
                    )
                    .first()
                )

        event = _wait(new_alert)  # the DEMO prop is on screen from 6 s to 15 s of each cycle
        assert event is not None, "demo prop did not raise a weapon-class alert"
        meta = json.loads(event.metadata_json or "{}")
        assert event.source_mode == "demo" and event.person_id is None
        assert meta["synthetic"] is True and meta["model_source"] == "demo-script"
        assert event.detection_class in {"knife", "handgun"}
        runtime = client.get(f"/api/cameras/{camera['id']}/status", headers=viewer).json()["runtime"]
        assert runtime["weapon"]["state"] == "demo" and runtime["counts"].get("weapon_detected", 0) >= 1
    finally:
        client.post(f"/api/cameras/{camera['id']}/stop", headers=operator)


def test_weapon_weights_checksum_constant_matches_installed_file():
    from app.vision.weapons import OIV7_WEIGHTS

    path = BACKEND_DIR / "models" / "yolov8s-oiv7.pt"
    if not path.exists():
        pytest.skip("weapon weights not installed")
    import hashlib

    assert hashlib.sha256(path.read_bytes()).hexdigest() == OIV7_WEIGHTS["yolov8s-oiv7.pt"]["sha256"]


def test_weapon_stage_overlay_expires_when_stale_and_clears_on_disable():
    from app.services.weapon_stage import WeaponStage

    logger = TraceLogger("cam-id", "CAM-W", "demo")
    stage = WeaponStage("CAM-W", "r1", logger, "demo")
    frame = np.zeros((240, 320, 3), dtype=np.uint8)
    settings = {"weapon_detection_enabled": True, "weapon_confidence": 0.25, "weapon_frame_interval": 3, "weapon_min_hits": 2}
    # Frame 1 runs immediately (not skipped until frame 3) and exposes a provisional overlay before alert confirmation.
    stage.submit(frame, _t(0), settings, 1, scripted=[_det("knife", 0.85, (40.0, 50.0, 120.0, 90.0))])
    provisional = stage.current_overlay(max_age_seconds=1.0)
    assert len(provisional) == 1
    assert provisional[0]["class"] == "knife" and provisional[0]["confirmed"] is False and stage.alerts == 0
    assert stage.current_overlay(max_age_seconds=0.0) == []  # expired stale overlays return empty
    # Re-populate and verify disabling clears overlay.
    stage.submit(frame, _t(1), settings, 4, scripted=[_det("knife", 0.85, (40.0, 50.0, 120.0, 90.0))])
    assert len(stage.current_overlay(max_age_seconds=5.0)) == 1
    stage.submit(frame, _t(2), {**settings, "weapon_detection_enabled": False}, 5)
    assert stage.current_overlay(max_age_seconds=5.0) == []


def test_merge_knife_detections_dedupes_and_preserves_specific_oiv7_labels():
    from app.vision.weapons import _merge_knife_detections

    merged = _merge_knife_detections(
        [_det("kitchen knife", 0.55, (10.0, 10.0, 110.0, 110.0)), _det("knife", 0.40, (200.0, 10.0, 260.0, 120.0))],
        [_det("knife", 0.85, (12.0, 12.0, 112.0, 112.0)), _det("knife", 0.78, (202.0, 12.0, 262.0, 122.0)), _det("knife", 0.82, (320.0, 40.0, 390.0, 210.0))],
    )
    assert [(d.class_name, round(d.confidence, 2)) for d in merged] == [
        ("kitchen knife", 0.55),
        ("knife", 0.78),
        ("knife", 0.82),
    ]


def test_weapon_detector_with_supplement_handles_knife_handgun_and_negative_samples():
    import cv2
    from app.vision.registry import VISION
    from .conftest import SAMPLES

    oiv7_path = BACKEND_DIR / "models" / "yolov8s-oiv7.pt"
    sup_path = BACKEND_DIR / "models" / "yolov8s.pt"
    if not oiv7_path.exists() or not sup_path.exists():
        pytest.skip("weapon weights not installed")

    detector = VISION.weapon_detector()
    assert detector.model_name == "yolov8s-oiv7.pt" and detector.supplement_model_name == "yolov8s.pt"

    knife_img = cv2.imread(str(SAMPLES / "weapons" / "openimages_knife_4b00a3af.jpg"))
    handgun_img = cv2.imread(str(SAMPLES / "weapons" / "openimages_handgun_c7c3b5fc.jpg"))
    neg_img = cv2.imread(str(SAMPLES / "weapons" / "openimages_negative_car_00d9efcc.jpg"))
    assert knife_img is not None and handgun_img is not None and neg_img is not None

    knife_dets, _ = detector.detect(knife_img, 0.25, DEFAULT_WEAPON_CLASSES)
    assert len(knife_dets) == 1 and knife_dets[0].class_name in {"knife", "kitchen knife"} and knife_dets[0].confidence >= 0.7

    # Disabling knife classes must also bypass the supplemental knife detector.
    assert detector.detect(knife_img, 0.25, ["handgun"])[0] == []

    gun_dets, _ = detector.detect(handgun_img, 0.25, DEFAULT_WEAPON_CLASSES)
    assert any(d.class_name == "handgun" and d.confidence >= 0.7 for d in gun_dets)

    neg_dets, _ = detector.detect(neg_img, 0.25, DEFAULT_WEAPON_CLASSES)
    assert neg_dets == []


