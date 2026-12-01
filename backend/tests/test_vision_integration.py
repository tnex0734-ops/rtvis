"""Integration tests with the real models (YOLOv8 + ByteTrack, InsightFace buffalo_l on ONNX Runtime).

Skipped automatically when model files are missing (run `python -m app.cli download-models`).
Test faces are AI-generated fictional people (see data/samples/README.md); the
`*_alt` images are different photos of the same fictional identities, so recognition is
measured on images that were never enrolled.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone

import cv2
import numpy as np
import pytest

from app.database import SessionLocal
from app.models import AuditLog, DetectionEvent, FaceRecognitionRecord, Sighting
from app.vision.face import cosine_similarity
from app.vision.registry import VISION

from .conftest import SAMPLES, make_person, models_available

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not models_available(), reason="Model weights not downloaded"),
]

SYN = SAMPLES / "synthetic"
THRESHOLD = 0.45


def _image(name: str) -> np.ndarray:
    for ext in (".jpg", ".png"):
        path = SYN / f"{name}{ext}"
        if path.exists():
            image = cv2.imread(str(path))
            assert image is not None, f"cannot read {path}"
            return image
    raise FileNotFoundError(name)


def _file(name: str):
    path = next(p for p in (SYN / f"{name}.jpg", SYN / f"{name}.png") if p.exists())
    return ("files", (path.name, path.read_bytes(), "image/jpeg" if path.suffix == ".jpg" else "image/png"))


def _embedding(image: np.ndarray) -> np.ndarray:
    report = VISION.face_analyzer().enrollment_quality(image)
    assert report.accepted, report.reason
    assert report.embedding is not None
    return report.embedding


def _darken(image: np.ndarray) -> np.ndarray:
    rng = np.random.default_rng(1)
    dark = ((image.astype(np.float32) / 255.0) ** 1.9) * 255 * 0.32
    return np.clip(dark + rng.normal(0, 5, image.shape), 0, 255).astype(np.uint8)


@pytest.fixture(scope="module")
def enrolled(client, admin):
    """Enroll fictional persons A and B through the real API (consent recorded)."""
    a = make_person(client, admin, "SYN-A001", name="Synthetic Person A")
    b = make_person(client, admin, "SYN-B001", name="Synthetic Person B")
    for person, image in ((a, "synthetic_person_a"), (b, "synthetic_person_b")):
        response = client.post(f"/api/people/{person['id']}/enroll", files=[_file(image)], headers=admin)
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["accepted"] == 1, body
        result = body["results"][0]
        assert result["det_score"] > 0.5 and result["face_width"] > 100
    with SessionLocal() as db:
        for person in (a, b):
            audit = db.query(AuditLog).filter(AuditLog.action == "enrollment.created", AuditLog.target_id == person["id"]).one()
            assert audit.admin_user_id is not None and audit.actor_username
            assert "embedding" not in (audit.metadata_json or "").lower()
    return {"a": a, "b": b}


def test_enrollment_quality_rejects_non_faces(client, admin, enrolled):
    blank = np.full((480, 640, 3), 128, np.uint8)
    ok, buffer = cv2.imencode(".jpg", blank)
    files = [("files", ("blank.jpg", buffer.tobytes(), "image/jpeg")), ("files", ("garbage.jpg", b"not an image", "image/jpeg"))]
    response = client.post(f"/api/people/{enrolled['a']['id']}/enroll", files=files, headers=admin)
    assert response.status_code == 200
    body = response.json()
    assert body["accepted"] == 0 and body["rejected"] == 2
    assert all(r["reason"] for r in body["results"])


def test_enrollment_refuses_face_of_another_person(client, admin, enrolled):
    # Person A's alternate photo must not become a template for person B.
    response = client.post(f"/api/people/{enrolled['b']['id']}/enroll", files=[_file("synthetic_person_a_alt")], headers=admin)
    assert response.status_code == 200
    result = response.json()["results"][0]
    assert result["accepted"] is False
    assert "SYN-A001" in result["reason"]


def test_recognition_on_unseen_photos(enrolled):
    matcher = VISION.get_matcher()
    a_alt = matcher.match(_embedding(_image("synthetic_person_a_alt")), THRESHOLD, "insightface/buffalo_l")
    b_alt = matcher.match(_embedding(_image("synthetic_person_b_alt")), THRESHOLD, "insightface/buffalo_l")
    unknown = matcher.match(_embedding(_image("synthetic_person_c")), THRESHOLD, "insightface/buffalo_l")
    assert a_alt.matched and a_alt.roll_number == "SYN-A001"
    assert b_alt.matched and b_alt.roll_number == "SYN-B001"
    assert not unknown.matched and unknown.result == "unknown" and (unknown.similarity or 0.0) < THRESHOLD
    print(f"\nA_alt->A {a_alt.similarity:.3f}  B_alt->B {b_alt.similarity:.3f}  C best {unknown.similarity:.3f}")


def test_low_light_recognition_with_enhancement(enrolled):
    analyzer = VISION.face_analyzer()
    dark = _darken(_image("synthetic_person_a_alt"))
    assert float(cv2.cvtColor(dark, cv2.COLOR_BGR2GRAY).mean()) < 40
    observation = analyzer.analyze_crop(dark, (0, 0), min_face=36, low_light=True, low_light_threshold=60)
    assert observation.found, observation.reason
    assert observation.enhanced is True
    assert observation.embedding is not None
    match = VISION.get_matcher().match(observation.embedding, THRESHOLD, analyzer.model_name)
    assert match.matched and match.roll_number == "SYN-A001"
    print(f"\nlow-light brightness {observation.brightness:.1f} similarity {match.similarity:.3f}")


def test_cross_identity_similarity_is_low(enrolled):
    a, b, c = (_embedding(_image(n)) for n in ("synthetic_person_a", "synthetic_person_b", "synthetic_person_c"))
    assert max(cosine_similarity(a, b), cosine_similarity(a, c), cosine_similarity(b, c)) < 0.3


def test_yolo_bytetrack_on_real_pedestrian_video():
    tracker = VISION.new_tracker()
    capture = cv2.VideoCapture(str(SAMPLES / "video" / "vtest.avi"))
    ids_per_frame = []
    for _ in range(40):
        ok, frame = capture.read()
        assert ok
        detections = tracker.track(frame, 0.35, ["person", "backpack", "handbag"])
        ids_per_frame.append({d.track_id for d in detections if d.class_name == "person" and d.track_id is not None})
    capture.release()
    persistent = set.intersection(*ids_per_frame[20:40])
    print(
        f"\nvtest.avi 40 frames: max persons/frame={max(len(ids) for ids in ids_per_frame)} "
        f"unique track IDs={len(set().union(*ids_per_frame))} persistent over frames 20-39={len(persistent)}"
    )
    assert max(len(ids) for ids in ids_per_frame) >= 3  # several pedestrians detected
    assert persistent, "no track ID persisted across 20 consecutive frames"


def _wait_finished(client, headers, camera_id, timeout=240):
    deadline = time.monotonic() + timeout
    status = {}
    while time.monotonic() < deadline:
        status = client.get(f"/api/cameras/{camera_id}/status", headers=headers).json()
        if not status["runtime"]["running"] and status["runtime"]["state"] in {"completed", "error", "stopped"}:
            return status
        time.sleep(1)
    return status


def _ticket(client, headers) -> str:
    response = client.post("/api/auth/ws-ticket", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()["ticket"]


def test_browser_camera_relay_over_websocket(client, admin, operator, viewer, enrolled):
    """Browser-webcam path: JPEG frames pushed over /ws/cameras/{id}/ingest are processed live.

    This is the transport the Live monitoring page uses for the operator's webcam
    (getUserMedia -> canvas JPEG -> WebSocket). Frames come from the synthetic walkthrough
    video so the outcome can be checked; every second frame is sent and the sender waits
    until the worker has processed it, which keeps the test deterministic on slow CPUs.
    """
    from starlette.websockets import WebSocketDisconnect

    from app.services.camera_manager import CAMERAS

    client.patch("/api/settings", json={"values": {"processing_enabled": True}}, headers=admin)
    camera = client.post(
        "/api/cameras",
        json={"camera_code": "SYN-BRW-1", "name": "Browser relay test", "source_type": "browser"},
        headers=admin,
    ).json()
    camera_id = camera["id"]

    # A viewer may watch but may not push frames.
    with client.websocket_connect(f"/ws/cameras/{camera_id}/ingest?ticket={_ticket(client, viewer)}") as ws:
        with pytest.raises(WebSocketDisconnect) as rejected:
            ws.receive_text()
    assert rejected.value.code == 4401

    started_at = datetime.now(timezone.utc)
    assert client.post(f"/api/cameras/{camera_id}/start", headers=operator).status_code == 200
    worker = CAMERAS.get(camera_id)
    assert worker is not None
    deadline = time.monotonic() + 120
    while worker.stats.state not in {"waiting_for_browser", "running"} and time.monotonic() < deadline:
        assert worker.stats.state not in {"error", "stopped"}, worker.stats.message
        time.sleep(0.2)
    assert worker.stats.state == "waiting_for_browser"

    capture = cv2.VideoCapture(str(SAMPLES / "video" / "synthetic_walkthrough.mp4"))
    sent = 0
    with client.websocket_connect(f"/ws/cameras/{camera_id}/ingest?ticket={_ticket(client, operator)}") as ingest:
        index = 0
        while True:
            ok, frame = capture.read()
            if not ok:
                break
            index += 1
            if index % 2:
                continue
            ok, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
            before = worker.stats.frames_processed
            ingest.send_bytes(jpeg.tobytes())
            sent += 1
            wait_until = time.monotonic() + 10
            while worker.stats.frames_processed == before and time.monotonic() < wait_until:
                time.sleep(0.01)
        capture.release()

        # The live view receives JSON overlay metadata followed by the binary JPEG.
        with client.websocket_connect(f"/ws/cameras/{camera_id}/stream?ticket={_ticket(client, viewer)}") as stream:
            meta = None
            for _ in range(10):
                message = json.loads(stream.receive_text())
                if message.get("type") == "frame":
                    meta = message
                    break
            assert meta is not None, "no frame metadata on the stream socket"
            # Overlay metadata names the camera and gives each detection its class and model confidence.
            assert meta["camera_code"] == "SYN-BRW-1"
            assert all(d["class"] and 0 < d["confidence"] <= 1 for d in meta["detections"])
            assert stream.receive_bytes()[:2] == b"\xff\xd8"
    processed = worker.stats.frames_processed
    assert client.post(f"/api/cameras/{camera_id}/stop", headers=operator).status_code == 200

    with SessionLocal() as db:
        events = db.query(DetectionEvent).filter(DetectionEvent.camera_id == camera_id).all()
    kinds = [e.event_type for e in events]
    recognized = {e.person_id for e in events if e.event_type == "face_recognized"}
    print(f"\nbrowser relay: sent={sent} processed={processed} events={ {k: kinds.count(k) for k in set(kinds)} }")
    assert processed >= sent * 0.9
    assert all(e.source_mode == "live" and e.event_time >= started_at for e in events)
    assert kinds.count("track_entered") >= 2
    assert recognized and recognized <= {enrolled["a"]["id"], enrolled["b"]["id"]}


def test_full_pipeline_on_uploaded_video(client, admin, operator, viewer, enrolled):
    """Upload the synthetic walkthrough video and process it with the real models end to end."""
    client.patch("/api/settings", json={"values": {"processing_enabled": True}}, headers=admin)
    camera = client.post(
        "/api/cameras",
        json={"camera_code": "SYN-VID-1", "name": "Synthetic walkthrough", "source_type": "upload", "loop_video": False},
        headers=admin,
    ).json()
    video = SAMPLES / "video" / "synthetic_walkthrough.mp4"
    assert video.exists(), "run scripts/make_sample_video.py"
    with video.open("rb") as handle:
        assert client.post(f"/api/cameras/{camera['id']}/video", files={"file": (video.name, handle, "video/mp4")}, headers=admin).status_code == 200
    started_at = datetime.now(timezone.utc)
    start = client.post(f"/api/cameras/{camera['id']}/start", headers=operator)
    assert start.status_code == 200, start.text
    status = _wait_finished(client, viewer, camera["id"])
    assert status["runtime"]["state"] == "completed", status
    assert status["runtime"]["frames_processed"] > 100

    with SessionLocal() as db:
        events = db.query(DetectionEvent).filter(DetectionEvent.camera_id == camera["id"]).all()
        sightings = db.query(Sighting).filter(Sighting.camera_id == camera["id"]).all()
        records = db.query(FaceRecognitionRecord).filter(FaceRecognitionRecord.camera_id == camera["id"]).all()
    kinds = [e.event_type for e in events]
    recognized = {e.person_id for e in events if e.event_type == "face_recognized"}
    print(
        f"\nevents={len(events)} kinds={ {k: kinds.count(k) for k in set(kinds)} } sightings={len(sightings)} "
        f"face_records={len(records)} enhanced={sum(r.enhanced for r in records)}"
    )
    assert all(e.source_mode == "live" for e in events)
    assert all(e.event_time >= started_at for e in events)
    assert kinds.count("track_entered") >= 3
    assert enrolled["a"]["id"] in recognized, "person A was not recognised in the video"
    assert enrolled["b"]["id"] in recognized, "person B was not recognised in the video"
    assert recognized <= {enrolled["a"]["id"], enrolled["b"]["id"]}, "an unexpected identity was matched"
    assert "face_unknown" in kinds, "the unenrolled person C was not reported as Unknown"
    for event in events:
        if event.event_type == "face_recognized":
            assert event.face_match_confidence is not None and event.face_match_confidence >= THRESHOLD
    assert all(r.model_name == "insightface/buffalo_l" for r in records)
    # Every stored detection carries the model's class and confidence, the box, and a track ID that is
    # namespaced by camera code and run ("SYN-VID-1:<run>:<n>"), as the API returns it to the UI.
    listed = client.get("/api/events", params={"camera_id": camera["id"], "page_size": 500}, headers=viewer).json()["items"]
    assert listed and all(item["camera"]["camera_code"] == "SYN-VID-1" for item in listed)
    entered = [item for item in listed if item["event_type"] == "track_entered"]
    assert entered and all(item["detection_class"] and 0 < (item["detection_confidence"] or 0) <= 1 and item["bbox"] for item in entered)
    assert all(item["track_id"].startswith("SYN-VID-1:") and len(item["track_id"].split(":")) == 3 for item in entered)
    assert len({item["track_id"] for item in entered}) == len(entered), "two entries share one track ID"
    # Recognised sightings are searchable by roll number with the real camera code.
    trace = client.get("/api/trace/search", params={"roll_number": "SYN-A001", "camera_id": camera["id"]}, headers=viewer).json()
    assert trace["total"] >= 1 and trace["items"][0]["camera"]["camera_code"] == "SYN-VID-1"
    assert trace["items"][0]["source_mode"] == "live"
    evidence = client.get(f"/api/sightings/{trace['items'][0]['id']}/evidence", headers=viewer)
    assert evidence.status_code in {200, 404}
    if evidence.status_code == 200:
        assert evidence.content[:2] == b"\xff\xd8"


def test_browser_camera_stream_emits_face_and_weapon_overlays(client, admin, operator, viewer, enrolled):
    """Browser-relayed frames must carry aligned face_bbox/identity AND weapon overlays to /stream."""
    from app.services.camera_manager import CAMERAS

    knife_path = SAMPLES / "weapons" / "openimages_knife_4b00a3af.jpg"
    assert knife_path.exists()
    face_a = _image("synthetic_person_a_alt")
    knife_img = cv2.imread(str(knife_path))
    assert knife_img is not None
    # Compose a 1280x720 scene containing enrolled Person A on the left and a knife on the right.
    scene = np.zeros((720, 1280, 3), dtype=np.uint8)
    face_resized = cv2.resize(face_a, (540, 720))
    knife_resized = cv2.resize(knife_img, (640, 720))
    scene[:, :540] = face_resized
    scene[:, 640:] = knife_resized
    ok, encoded = cv2.imencode(".jpg", scene, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
    assert ok
    frame_bytes = encoded.tobytes()

    client.patch("/api/settings", json={"values": {"processing_enabled": True, "weapon_detection_enabled": True}}, headers=admin)
    camera = client.post(
        "/api/cameras",
        json={"camera_code": "SYN-OVL-1", "name": "Overlay sync test", "source_type": "browser"},
        headers=admin,
    ).json()
    camera_id = camera["id"]
    assert client.post(f"/api/cameras/{camera_id}/start", headers=operator).status_code == 200
    worker = CAMERAS.get(camera_id)
    assert worker is not None
    try:
        deadline = time.monotonic() + 120
        while worker.stats.state not in {"waiting_for_browser", "running"} and time.monotonic() < deadline:
            time.sleep(0.2)

        with client.websocket_connect(f"/ws/cameras/{camera_id}/ingest?ticket={_ticket(client, operator)}") as ingest:
            with client.websocket_connect(f"/ws/cameras/{camera_id}/stream?ticket={_ticket(client, viewer)}") as stream:
                matched_seen = False
                weapon_seen = False
                for _ in range(8):
                    before = worker.stats.frames_processed
                    ingest.send_bytes(frame_bytes)
                    wait_until = time.monotonic() + 15
                    while worker.stats.frames_processed == before and time.monotonic() < wait_until:
                        time.sleep(0.02)
                    # Drain stream messages until we read the frame emitted after processing.
                    for _ in range(10):
                        raw = stream.receive_text()
                        msg = json.loads(raw)
                        if msg.get("type") == "frame":
                            stream.receive_bytes()
                            dets = msg.get("detections", [])
                            for d in dets:
                                assert "embedding" not in json.dumps(d).lower()
                                if d.get("class") == "person" and d.get("face_bbox"):
                                    if d.get("identity_status") == "matched" and d.get("identity", {}).get("person_id") == enrolled["a"]["id"]:
                                        matched_seen = True
                                if d.get("kind") == "weapon" and d.get("class") in {"knife", "kitchen knife", "dagger"}:
                                    weapon_seen = True
                            break
                    if matched_seen and weapon_seen:
                        break
                assert matched_seen, "expected matched face_bbox overlay for enrolled Person A on /stream"
                assert weapon_seen, "expected weapon overlay on /stream"
    finally:
        client.post(f"/api/cameras/{camera_id}/stop", headers=operator)


def test_browser_camera_weapon_ingest_streams_object_overlay_and_persists_advisory(client, admin, operator, viewer, request):
    """Knife JPEGs on the browser ingest socket yield an object-only live advisory alert; a car does not."""
    from app.services.camera_manager import CAMERAS
    from app.vision.weapons import ADVISORY

    def encoded(name: str) -> bytes:
        image = cv2.imread(str(SAMPLES / "weapons" / name))
        assert image is not None, name
        ok, buffer = cv2.imencode(".jpg", image, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
        assert ok
        return buffer.tobytes()

    knife_bytes = encoded("openimages_knife_4b00a3af.jpg")
    car_bytes = encoded("openimages_negative_car_00d9efcc.jpg")
    overrides = {"processing_enabled": True, "weapon_detection_enabled": True, "weapon_frame_interval": 1,
                 "weapon_min_hits": 2, "weapon_confidence": 0.25, "store_evidence": False}
    previous = client.get("/api/settings", headers=admin).json()["values"]
    def restore_settings():
        values = {key: previous[key] for key in overrides}
        assert client.patch("/api/settings", json={"values": values}, headers=admin).status_code == 200
    request.addfinalizer(restore_settings)
    assert client.patch("/api/settings", json={"values": overrides}, headers=admin).status_code == 200
    camera = client.post(
        "/api/cameras",
        json={"camera_code": "SYN-WPN-WS", "name": "Weapon websocket regression", "source_type": "browser"},
        headers=admin,
    ).json()
    camera_id = camera["id"]
    assert client.post(f"/api/cameras/{camera_id}/start", headers=operator).status_code == 200
    worker = CAMERAS.get(camera_id)
    assert worker is not None

    def next_frame(stream, ingest, frame_bytes: bytes) -> dict:
        before = worker.stats.frames_processed
        ingest.send_bytes(frame_bytes)
        deadline = time.monotonic() + 20
        while worker.stats.frames_processed <= before and time.monotonic() < deadline:
            time.sleep(0.02)
        assert worker.stats.frames_processed > before, worker.stats.message
        while time.monotonic() < deadline:
            message = json.loads(stream.receive_text())
            if message.get("type") == "frame":
                assert stream.receive_bytes()[:2] == b"\xff\xd8"
                return message
        raise AssertionError("no frame metadata on the stream socket")

    try:
        deadline = time.monotonic() + 120
        while worker.stats.state not in {"waiting_for_browser", "running"} and time.monotonic() < deadline:
            time.sleep(0.2)
        assert worker.stats.state == "waiting_for_browser"

        with client.websocket_connect(f"/ws/cameras/{camera_id}/ingest?ticket={_ticket(client, operator)}") as ingest:
            with client.websocket_connect(f"/ws/cameras/{camera_id}/stream?ticket={_ticket(client, viewer)}") as stream:
                for _ in range(3):
                    car_frame = next_frame(stream, ingest, car_bytes)
                    assert not [d for d in car_frame["detections"] if d.get("kind") == "weapon"]

                weapon_overlay = None
                for _ in range(8):
                    knife_frame = next_frame(stream, ingest, knife_bytes)
                    candidates = [d for d in knife_frame["detections"] if d.get("kind") == "weapon"]
                    confirmed = [d for d in candidates if d.get("confirmed") and d.get("alerted")]
                    if confirmed:
                        assert knife_frame["mode"] == "live" and knife_frame["weapon"]["state"] == "ready"
                        assert knife_frame["weapon"]["frames_analysed"] >= 2
                        weapon_overlay = confirmed[0]
                        break
                assert weapon_overlay is not None, "expected a streamed knife weapon overlay"
                assert weapon_overlay["class"] in {"knife", "kitchen knife"}
                assert weapon_overlay["confirmed"] is True and weapon_overlay["alerted"] is True
                assert "identity" not in weapon_overlay and "person_id" not in weapon_overlay

        event = None
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            with SessionLocal() as db:
                event = (
                    db.query(DetectionEvent)
                    .filter(DetectionEvent.camera_id == camera_id, DetectionEvent.event_type == "weapon_detected")
                    .first()
                )
            if event is not None:
                break
            time.sleep(0.05)
        assert event is not None, "knife overlay did not persist a live weapon alert"
        assert event.source_mode == "live"
        assert event.person_id is None and event.sighting_id is None and event.tracking_session_id is None
        assert event.detection_class in {"knife", "kitchen knife"}
        metadata = json.loads(event.metadata_json or "{}")
        assert metadata["advisory"] == ADVISORY
        assert metadata["model_source"] == "oiv7"
        assert metadata["hits"] >= 2 and metadata["min_hits"] == 2
        with SessionLocal() as db:
            assert db.query(DetectionEvent).filter(
                DetectionEvent.camera_id == camera_id, DetectionEvent.event_type == "weapon_detected"
            ).count() == 1
    finally:
        client.post(f"/api/cameras/{camera_id}/stop", headers=operator)
