"""Event writes: off the camera thread, ordered, all-or-nothing per batch, retried, serialised per camera.

Found against TiDB: the background heartbeat writer and the camera thread's event batch
deadlocked (MySQL error 1213). Evidence storage swallowed the database error, the batch
rolled back and carried on, and later events referenced the rolled-back tracking session
and sighting (foreign-key error 1452 on every following event of that track). With the
database about 220 ms away, writing each batch on the camera thread also cut processing
to a few frames per second whenever someone entered or was recognised.
"""
from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest
from sqlalchemy.exc import IntegrityError, OperationalError

from app.database import SessionLocal, is_retryable_error
from app.models import DetectionEvent, Sighting, TrackingSession
from app.services import evidence as evidence_module
from app.services import event_service
from app.services.event_service import TraceLogger
from app.vision.tracker import TrackEvent, TrackState


def _camera(client, admin, unique, tag: str) -> tuple[str, str]:
    code = f"EW{tag}-{unique}"[:32]
    created = client.post("/api/cameras", json={"camera_code": code, "name": "Event write test", "source_type": "browser"}, headers=admin)
    assert created.status_code == 201, created.text
    return created.json()["id"], code


def _track(code: str, number: int, now: datetime) -> TrackState:
    return TrackState(
        track_id=number, key=f"{code}:run{number}:{number}", class_name="person", first_seen=now, last_seen=now,
        last_seen_mono=0.0, bbox=(10.0, 10.0, 60.0, 120.0), confidence=0.8, max_confidence=0.8, frames=5, confirmed=True,
    )


def _deadlock() -> OperationalError:
    return OperationalError("INSERT INTO face_recognition_records ...", {}, Exception(1213, "Deadlock found when trying to get lock"))


def _rows_for(track_key: str) -> tuple[int, int, list[str]]:
    with SessionLocal() as db:
        sessions = db.query(TrackingSession).filter(TrackingSession.track_key == track_key).count()
        sightings = db.query(Sighting).filter(Sighting.track_key == track_key).count()
        kinds = [e.event_type for e in db.query(DetectionEvent).filter(DetectionEvent.track_id == track_key).order_by(DetectionEvent.event_time)]
    return sessions, sightings, kinds


def test_deadlock_in_the_middle_of_a_batch_is_retried_without_orphans_or_duplicates(client, admin, unique, monkeypatch):
    camera_id, code = _camera(client, admin, unique, "R")
    logger = TraceLogger(camera_id, code, "live")
    now = datetime.now(timezone.utc)
    state = _track(code, 1, now)
    original = logger._apply
    failures = {"left": 1}

    def flaky(db, item, *args):
        if item.kind == "track_exited" and failures["left"]:
            failures["left"] -= 1
            db.flush()  # the earlier rows of this batch reached the database before the failure
            raise _deadlock()
        return original(db, item, *args)

    monkeypatch.setattr(logger, "_apply", flaky)
    state.last_seen = now + timedelta(seconds=4)
    created = logger.handle(
        [TrackEvent("track_entered", state, now), TrackEvent("track_exited", state, now + timedelta(seconds=4))], None, {}
    )
    assert failures["left"] == 0
    assert len(created) == 2
    sessions, sightings, kinds = _rows_for(state.key)
    assert (sessions, sightings, kinds) == (1, 1, ["track_entered", "track_exited"])
    with SessionLocal() as db:
        assert db.get(TrackingSession, state.session_db_id).status == "ended"
        assert db.get(Sighting, state.sighting_db_id).exited_at is not None
    assert client.delete(f"/api/cameras/{camera_id}", headers=admin).status_code == 200


def test_a_permanent_failure_keeps_the_other_events_and_never_links_to_rolled_back_rows(client, admin, unique, monkeypatch):
    camera_id, code = _camera(client, admin, unique, "P")
    logger = TraceLogger(camera_id, code, "live")
    now = datetime.now(timezone.utc)
    bad, good = _track(code, 1, now), _track(code, 2, now)
    original = logger._apply

    def broken_for_bad(db, item, *args):
        result = original(db, item, *args)
        if item.track is bad and item.kind == "track_entered":
            db.flush()
            raise IntegrityError("INSERT ...", {}, Exception(1062, "Duplicate entry"))  # not retryable
        return result

    monkeypatch.setattr(logger, "_apply", broken_for_bad)
    created = logger.handle([TrackEvent("track_entered", bad, now), TrackEvent("track_entered", good, now)], None, {})
    assert len(created) == 1
    # the failed track keeps no IDs of rows that were rolled back
    assert bad.session_db_id is None and bad.sighting_db_id is None
    assert _rows_for(bad.key) == (0, 0, [])
    assert _rows_for(good.key) == (1, 1, ["track_entered"])

    # later events of the failed track are still stored, without dangling references
    monkeypatch.setattr(logger, "_apply", original)
    bad.last_seen = now + timedelta(seconds=3)
    assert len(logger.handle([TrackEvent("track_exited", bad, bad.last_seen)], None, {})) == 1
    with SessionLocal() as db:
        exited = db.query(DetectionEvent).filter(DetectionEvent.track_id == bad.key).one()
        assert exited.sighting_id is None and exited.tracking_session_id is None
    assert client.delete(f"/api/cameras/{camera_id}", headers=admin).status_code == 200


def test_heartbeat_waits_for_the_cameras_event_writes(client, admin, unique):
    camera_id, code = _camera(client, admin, unique, "L")
    logger = TraceLogger(camera_id, code, "live")
    from app.services.event_service import HeartbeatSnapshot

    finished = threading.Event()

    def write() -> None:
        logger._write_heartbeat(HeartbeatSnapshot(camera_seen_at=datetime.now(timezone.utc)))
        finished.set()

    with logger._write_lock:  # an event batch is being written
        worker = threading.Thread(target=write, daemon=True)
        worker.start()
        time.sleep(0.3)
        assert not finished.is_set(), "the heartbeat wrote while an event batch held the camera's rows"
    assert finished.wait(5.0)
    assert client.delete(f"/api/cameras/{camera_id}", headers=admin).status_code == 200


def test_submit_never_waits_for_a_slow_database_and_keeps_order(monkeypatch):
    logger = TraceLogger("cam-async", "ASYNC", "live")
    release = threading.Event()
    written: list[list[str]] = []

    def slow_handle(events, frame, settings):
        release.wait(5.0)
        written.append([e.kind for e in events])
        return []

    monkeypatch.setattr(logger, "handle", slow_handle)
    now = datetime.now(timezone.utc)
    state = _track("ASYNC", 1, now)
    started = time.perf_counter()
    logger.submit([TrackEvent("track_entered", state, now)], None, {})
    logger.submit([TrackEvent("face_unknown", state, now)], None, {})
    logger.submit([TrackEvent("track_exited", state, now)], None, {})
    assert time.perf_counter() - started < 0.2, "submit() waited for the database"
    assert logger.pending_batches == 3
    assert not logger.flush(0.2)  # still writing
    release.set()
    assert logger.flush(5.0)
    assert written == [["track_entered"], ["face_unknown"], ["track_exited"]]
    assert logger.pending_batches == 0


def test_queued_batches_link_to_rows_that_are_written_later(client, admin, unique):
    camera_id, code = _camera(client, admin, unique, "Q")
    logger = TraceLogger(camera_id, code, "live")
    now = datetime.now(timezone.utc)
    state = _track(code, 1, now)
    logger.submit([TrackEvent("track_entered", state, now)], None, {})
    # IDs are assigned on the camera thread at once, before anything is written
    session_id, sighting_id = state.session_db_id, state.sighting_db_id
    assert session_id and sighting_id
    entered_bbox = state.bbox
    state.bbox = (200.0, 200.0, 260.0, 330.0)  # the track keeps moving while the batch waits
    state.last_seen = now + timedelta(seconds=6)
    logger.submit([TrackEvent("track_exited", state, state.last_seen)], None, {})
    assert logger.flush(30.0)
    with SessionLocal() as db:
        session = db.get(TrackingSession, session_id)
        sighting = db.get(Sighting, sighting_id)
        assert session is not None and sighting is not None
        assert session.status == "ended" and sighting.exited_at is not None
        events = db.query(DetectionEvent).filter(DetectionEvent.track_id == state.key).order_by(DetectionEvent.event_time).all()
        assert [e.event_type for e in events] == ["track_entered", "track_exited"]
        assert all(e.sighting_id == sighting_id and e.tracking_session_id == session_id for e in events)
        # each record describes the track at the frame it was queued, not when it was written
        assert events[0].bbox_json == "[" + ", ".join(f"{v:.1f}" for v in entered_bbox) + "]"
    assert client.delete(f"/api/cameras/{camera_id}", headers=admin).status_code == 200


def test_queued_events_never_reference_a_row_that_could_not_be_written(client, admin, unique, monkeypatch):
    camera_id, code = _camera(client, admin, unique, "X")
    logger = TraceLogger(camera_id, code, "live")
    now = datetime.now(timezone.utc)
    state = _track(code, 1, now)
    original = logger._apply

    def reject_entry(db, item, *args):
        if item.kind == "track_entered":
            raise IntegrityError("INSERT ...", {}, Exception(1406, "Data too long"))
        return original(db, item, *args)

    monkeypatch.setattr(logger, "_apply", reject_entry)
    logger.submit([TrackEvent("track_entered", state, now)], None, {})
    state.last_seen = now + timedelta(seconds=2)
    logger.submit([TrackEvent("track_exited", state, state.last_seen)], None, {})
    assert logger.flush(30.0)
    with SessionLocal() as db:
        assert db.get(TrackingSession, state.session_db_id) is None
        exited = db.query(DetectionEvent).filter(DetectionEvent.track_id == state.key).one()
        assert exited.event_type == "track_exited"
        assert exited.tracking_session_id is None and exited.sighting_id is None
    assert client.delete(f"/api/cameras/{camera_id}", headers=admin).status_code == 200


def test_a_full_queue_applies_back_pressure(monkeypatch):
    monkeypatch.setattr(event_service, "MAX_PENDING_BATCHES", 2)
    logger = TraceLogger("cam-bp", "BP", "live")
    release = threading.Event()
    monkeypatch.setattr(logger, "handle", lambda *a: release.wait(5.0) and [])
    now = datetime.now(timezone.utc)
    for n in range(3):  # one being written + two waiting
        logger.submit([TrackEvent("track_entered", _track("BP", n, now), now)], None, {})
        if n == 0:
            while logger._ev_queue:  # the writer picked up the first batch
                time.sleep(0.001)
    blocked = threading.Thread(target=lambda: logger.submit([TrackEvent("track_entered", _track("BP", 9, now), now)], None, {}), daemon=True)
    blocked.start()
    blocked.join(0.3)
    assert blocked.is_alive(), "submit() should wait while the queue is full"
    release.set()
    blocked.join(5.0)
    assert not blocked.is_alive()
    assert logger.flush(5.0)


def test_evidence_storage_passes_database_errors_to_the_caller(monkeypatch):
    frame = np.zeros((120, 160, 3), dtype=np.uint8)

    def failing_put(*_args, **_kwargs):
        raise _deadlock()

    monkeypatch.setattr(evidence_module.blobstore, "put", failing_put)
    with pytest.raises(OperationalError):
        evidence_module.save_evidence(frame, (10, 10, 80, 100))
    with pytest.raises(OperationalError):
        evidence_module.save_context_evidence(frame, (10, 10, 80, 100))

    def broken_image(*_args, **_kwargs):
        raise ValueError("cannot encode")

    monkeypatch.setattr(evidence_module, "encode_jpeg", broken_image)
    assert evidence_module.save_evidence(frame, (10, 10, 80, 100)) is None  # image problems stay optional


class _PgError(Exception):
    def __init__(self, pgcode: str) -> None:
        super().__init__("pg")
        self.pgcode = pgcode


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (OperationalError("x", {}, Exception(1213, "Deadlock found")), True),
        (OperationalError("x", {}, Exception(1205, "Lock wait timeout exceeded")), True),
        (OperationalError("x", {}, Exception(9007, "Write conflict")), True),
        (IntegrityError("x", {}, Exception(1062, "Duplicate entry")), False),
        (IntegrityError("x", {}, Exception(1452, "Cannot add or update a child row")), False),
        (OperationalError("x", {}, _PgError("40P01")), True),
        (OperationalError("x", {}, Exception("database is locked")), True),
        (ValueError("not a database error"), False),
    ],
)
def test_retryable_error_classification(error, expected):
    assert is_retryable_error(error) is expected
