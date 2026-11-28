"""Heartbeats (last-seen updates for active tracks) are written off the camera thread."""

from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app.database import SessionLocal
from app.models import Camera, Sighting, TrackingSession
from app.services.event_service import TraceLogger


def _camera(client, admin, unique) -> str:
    created = client.post(
        "/api/cameras", json={"camera_code": f"HB-{unique}", "name": "Heartbeat test", "source_type": "browser"}, headers=admin
    )
    assert created.status_code == 201, created.text
    return created.json()["id"]


def _rows(camera_id: str, start: datetime) -> tuple[str, str]:
    with SessionLocal() as db:
        track = TrackingSession(
            camera_id=camera_id, run_id="hb", track_key="hb:1", tracker_track_id=1, object_class="person",
            source_mode="live", first_seen_at=start, last_seen_at=start, frames_seen=1, max_confidence=0.5,
        )
        db.add(track)
        db.flush()
        sighting = Sighting(
            camera_id=camera_id, tracking_session_id=track.id, track_key="hb:1", first_seen_at=start,
            last_seen_at=start, detection_confidence=0.5, source_mode="live",
        )
        db.add(sighting)
        db.commit()
        return track.id, sighting.id


def _state(track_id: str, sighting_id: str, seen: datetime, frames: int, confidence: float):
    return SimpleNamespace(
        confirmed=True, session_db_id=track_id, sighting_db_id=sighting_id, last_seen=seen, frames=frames, max_confidence=confidence
    )


def test_heartbeat_is_written_in_the_background_and_never_moves_back(client, admin, unique):
    camera_id = _camera(client, admin, unique)
    start = datetime.now(timezone.utc).replace(microsecond=0)
    track_id, sighting_id = _rows(camera_id, start)
    logger = TraceLogger(camera_id, f"HB-{unique}", "live")

    later = start + timedelta(seconds=30)
    logger.heartbeat([_state(track_id, sighting_id, later, 40, 0.91)], force=True)
    assert logger.flush(5.0)
    with SessionLocal() as db:
        track = db.get(TrackingSession, track_id)
        sighting = db.get(Sighting, sighting_id)
        assert (track.last_seen_at, track.frames_seen, track.max_confidence) == (later, 40, 0.91)
        assert (sighting.last_seen_at, sighting.detection_confidence) == (later, 0.91)
        assert db.get(Camera, camera_id).last_seen_at is not None

    # A heartbeat that arrives after newer values were written (for example the final values
    # written when the track ended) must not overwrite them.
    logger.heartbeat([_state(track_id, sighting_id, start + timedelta(seconds=10), 12, 0.6)], force=True)
    assert logger.flush(5.0)
    with SessionLocal() as db:
        assert db.get(TrackingSession, track_id).last_seen_at == later
        assert db.get(Sighting, sighting_id).last_seen_at == later
    assert client.delete(f"/api/cameras/{camera_id}", headers=admin).status_code == 200


def test_a_slow_database_does_not_block_the_camera_thread(monkeypatch):
    logger = TraceLogger("cam-x", "SLOW", "live")
    written: list[int] = []
    release = threading.Event()

    def slow_write(snapshot):
        release.wait(5.0)  # a distant database: the write takes a long time
        written.append(len(snapshot.sessions))

    monkeypatch.setattr(logger, "_write_heartbeat", slow_write)
    now = datetime.now(timezone.utc)
    started = time.perf_counter()
    logger.heartbeat([_state("t0", "s0", now, 1, 0.5)], force=True)
    while logger._hb_pending is not None:  # the writer has picked up the first snapshot
        time.sleep(0.001)
    for count in range(2, 6):
        states = [_state(f"t{i}", f"s{i}", now, 1, 0.5) for i in range(count)]
        logger.heartbeat(states, force=True)
    assert time.perf_counter() - started < 0.5, "heartbeat() waited for the database"
    release.set()
    assert logger.flush(5.0)
    # The first snapshot was already being written; the four that queued behind it were merged
    # into the newest one, so only two writes happened and the last one has the latest values.
    assert written == [1, 5]
