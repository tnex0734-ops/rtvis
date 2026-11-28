"""EventBuilder + TraceLogger: persist tracker/recognition outputs as normalized records."""

from __future__ import annotations

import copy
import json
import logging
import random
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import TypeVar

import numpy as np
from sqlalchemy import or_, update
from sqlalchemy.orm import Session, joinedload

from ..database import SessionLocal, is_retryable_error, utcnow
from ..models import Camera, DetectionEvent, FaceRecognitionRecord, Sighting, TrackingSession, new_id
from ..vision.tracker import TrackEvent, TrackState
from ..vision.weapons import ADVISORY, WeaponAlert, family_of, label_of
from .evidence import BUS, save_context_evidence, save_evidence
from .serializers import event_out, json_dump

log = logging.getLogger("rtvis.events")

HEARTBEAT_SECONDS = 2.0
# Attempts for one transaction that loses a race (deadlock, lock wait timeout, write conflict).
WRITE_ATTEMPTS = 3
RETRY_BASE_SECONDS = 0.05
# Event batches waiting for the camera's background writer. When the database cannot keep up
# the camera thread waits (back-pressure) instead of holding an unbounded number of frames.
MAX_PENDING_BATCHES = 32
WRITER_IDLE_SECONDS = 2.0
_CREATES_ROWS = frozenset({"track_entered", "object_detected"})

T = TypeVar("T")


def _bbox_json(bbox: tuple[float, float, float, float] | None) -> str | None:
    if bbox is None:
        return None
    return json.dumps([round(float(v), 1) for v in bbox])


@dataclass
class HeartbeatSnapshot:
    """Values copied from the tracker on the camera thread, written later by the heartbeat writer."""

    camera_seen_at: datetime
    sessions: list[tuple[str, datetime, int, float]] = field(default_factory=list)
    sightings: list[tuple[str, datetime, float]] = field(default_factory=list)


class TraceLogger:
    """One instance per camera worker. Uses its own short-lived DB sessions.

    The camera thread calls :meth:`submit`, which returns at once; an ordered background writer
    saves the batches. :meth:`handle` is the synchronous write used by that writer (and tests).
    """

    def __init__(self, camera_id: str, camera_code: str, source_mode: str) -> None:
        self.camera_id = camera_id
        self.camera_code = camera_code
        self.source_mode = source_mode
        self._last_recognition: dict[str, datetime] = {}
        self._last_heartbeat = 0.0
        self._hb_lock = threading.Lock()
        self._hb_pending: HeartbeatSnapshot | None = None
        self._hb_thread: threading.Thread | None = None
        # One writer at a time per camera. Event batches, weapon alerts and heartbeats touch the
        # same tracking-session and sighting rows; on MySQL/TiDB, concurrent transactions taking
        # those row locks (and foreign-key parent locks) in different orders deadlock.
        self._write_lock = threading.Lock()
        # Ordered event writer.
        self._ev_cond = threading.Condition()
        self._ev_queue: deque[tuple[list[TrackEvent], np.ndarray | None, dict]] = deque()
        self._ev_busy = False
        self._ev_thread: threading.Thread | None = None
        # IDs pre-assigned to rows that could not be written; later events must not reference them.
        self._lost_ids: set[str] = set()

    # ------------------------------------------------------------ public

    def submit(self, events: list[TrackEvent], frame: np.ndarray | None, settings: dict) -> None:
        """Queue a batch for the background writer without waiting for the database.

        The IDs of new tracking-session and sighting rows are assigned here, on the camera thread,
        and each track is copied as it is now. Later events and heartbeats can therefore refer to
        rows that are still queued, and the record describes the track at this frame rather than
        whenever the database caught up. Batches are written strictly in order. Sources return a
        new array for every frame, so ``frame`` is kept by reference.
        """
        if not events:
            return
        prepared = [self._prepare(item) for item in events]
        with self._ev_cond:
            while len(self._ev_queue) >= MAX_PENDING_BATCHES:
                self._ev_cond.wait(1.0)
            self._ev_queue.append((prepared, frame, dict(settings)))
            if self._ev_thread is None:
                self._ev_thread = threading.Thread(target=self._drain_events, name=f"events-{self.camera_code}", daemon=True)
                self._ev_thread.start()
            self._ev_cond.notify_all()

    @property
    def pending_batches(self) -> int:
        with self._ev_cond:
            return len(self._ev_queue) + (1 if self._ev_busy else 0)

    def handle(
        self,
        events: list[TrackEvent],
        frame: np.ndarray | None,
        settings: dict,
    ) -> list[str]:
        """Save a batch now (one transaction, retried on transient errors) and publish it."""
        if not events:
            return []
        store_evidence = bool(settings.get("store_evidence", True))
        threshold = float(settings.get("recognition_threshold", 0.45))
        dedupe = float(settings.get("sighting_dedupe_seconds", 10.0))

        def apply_all(items: list[TrackEvent]) -> Callable[[Session], list[str]]:
            def work(db: Session) -> list[str]:
                ids: list[str] = []
                for item in items:
                    event = self._apply(db, item, frame, store_evidence, threshold, dedupe)
                    if event is not None:
                        ids.append(event.id)
                return ids

            return work

        # The whole batch is one transaction. If it cannot be saved even after retries, save the
        # items one by one so a single bad item does not lose the rest. Either way, a rolled-back
        # attempt restores the track's database IDs, so later events never point at rows that
        # were never committed.
        try:
            created = self._transaction(apply_all(events), self._state_restorer(events))
        except Exception:
            log.warning("Camera %s: saving %d events together failed; saving them one by one", self.camera_code, len(events), exc_info=True)
            created = []
            for item in events:
                try:
                    created.extend(self._transaction(apply_all([item]), self._state_restorer([item])))
                except Exception:
                    log.exception("Failed to persist %s for %s", item.kind, item.track.key)
                    if item.kind in _CREATES_ROWS:
                        self._lost_ids.update(i for i in (item.track.session_db_id, item.track.sighting_db_id) if i)
        if created:
            with SessionLocal() as db:
                rows = (
                    db.query(DetectionEvent)
                    .options(joinedload(DetectionEvent.camera), joinedload(DetectionEvent.person))
                    .filter(DetectionEvent.id.in_(created))
                    .all()
                )
                payloads = [json_dump(event_out(row)) for row in sorted(rows, key=lambda r: r.event_time)]
            for payload in payloads:
                BUS.publish({"type": "event", "data": payload})
        return created

    def handle_weapons(
        self,
        alerts: list[WeaponAlert],
        frame: np.ndarray | None,
        settings: dict,
        *,
        model_name: str,
        model_source: str,
    ) -> list[str]:
        """Persist confirmed weapon-class alerts as ``weapon_detected`` events.

        The record describes an object in a frame. It carries no person, sighting or tracking
        session on purpose: the system does not infer who, if anyone, holds the object.
        """
        if not alerts:
            return []
        store_evidence = bool(settings.get("store_evidence", True))

        def work(db: Session) -> list[str]:
            ids: list[str] = []
            for alert in alerts:
                candidate = alert.candidate
                evidence, relative = (None, None)
                if store_evidence and frame is not None:
                    evidence, relative = save_context_evidence(frame, alert.bbox, db=db)
                height, width = frame.shape[:2] if frame is not None else (None, None)
                metadata = {
                    "label": label_of(candidate.class_name),
                    "family": family_of(candidate.class_name),
                    "model": model_name,
                    "model_source": model_source,
                    "confidence_threshold": float(settings.get("weapon_confidence", 0.25)),
                    "hits": alert.extra.get("hits"),
                    "min_hits": int(settings.get("weapon_min_hits", 2)),
                    "seconds_to_confirm": alert.extra.get("seconds_to_confirm"),
                    "first_seen": alert.extra.get("first_seen"),
                    "frame_size": [width, height] if width else None,
                    "evidence_box": relative,
                    "advisory": ADVISORY,
                }
                if self.source_mode == "demo":
                    metadata["synthetic"] = True
                    metadata["note"] = "DEMO DATA: scripted prop in synthetic footage, not model output."
                event = DetectionEvent(
                    camera_id=self.camera_id,
                    event_time=alert.time,
                    event_type="weapon_detected",
                    track_id=candidate.key,
                    detection_class=candidate.class_name,
                    detection_confidence=round(alert.confidence, 4),
                    bbox_json=_bbox_json(alert.bbox),
                    source_mode=self.source_mode,
                    thumbnail_path=evidence,
                    metadata_json=json.dumps(metadata),
                )
                db.add(event)
                db.flush()
                ids.append(event.id)
            return ids

        try:
            created = self._transaction(work)
        except Exception:
            log.exception("Failed to persist weapon alerts %s", ", ".join(a.candidate.key for a in alerts))
            return []
        if created:
            with SessionLocal() as db:
                rows = (
                    db.query(DetectionEvent)
                    .options(joinedload(DetectionEvent.camera))
                    .filter(DetectionEvent.id.in_(created))
                    .all()
                )
                payloads = [json_dump(event_out(row)) for row in sorted(rows, key=lambda r: r.event_time)]
            for payload in payloads:
                BUS.publish({"type": "event", "data": payload})
                BUS.publish({"type": "weapon_alert", "data": payload})
            log.warning(
                "Weapon-class alert on %s (%s): %s - needs human review",
                self.camera_code,
                self.source_mode,
                ", ".join(sorted({a.candidate.class_name for a in alerts})),
            )
        return created

    def heartbeat(self, tracks: list[TrackState], force: bool = False) -> None:
        """Periodically persist last-seen/confidence for active tracks and the camera.

        The camera thread only copies the values; a background writer does the database work.
        Against a distant database (hundreds of milliseconds per round trip) writing inline
        stalled frame processing for seconds at a time. If the writer falls behind, pending
        snapshots are merged and only the newest values are written.
        """
        now_mono = time.monotonic()
        if not force and now_mono - self._last_heartbeat < HEARTBEAT_SECONDS:
            return
        self._last_heartbeat = now_mono
        snapshot = HeartbeatSnapshot(camera_seen_at=utcnow())
        for state in tracks:
            if not state.confirmed or not state.session_db_id:
                continue
            confidence = round(state.max_confidence, 4)
            snapshot.sessions.append((state.session_db_id, state.last_seen, state.frames, confidence))
            if state.sighting_db_id:
                snapshot.sightings.append((state.sighting_db_id, state.last_seen, confidence))
        with self._hb_lock:
            self._hb_pending = snapshot
            if self._hb_thread is None:
                self._hb_thread = threading.Thread(target=self._drain_heartbeats, name=f"heartbeat-{self.camera_code}", daemon=True)
                self._hb_thread.start()

    def flush(self, timeout: float = 10.0) -> bool:
        """Wait until queued event batches and the last heartbeat are written. True when nothing is pending.

        Events are drained first because heartbeats may update rows that queued events create.
        """
        deadline = time.monotonic() + timeout
        with self._ev_cond:
            while self._ev_queue or self._ev_busy:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                self._ev_cond.wait(remaining)
            events_done = not self._ev_queue and not self._ev_busy
        with self._hb_lock:
            thread = self._hb_thread
        if thread is not None:
            thread.join(max(0.0, deadline - time.monotonic()))
        with self._hb_lock:
            heartbeat_done = self._hb_thread is None and self._hb_pending is None
        return events_done and heartbeat_done

    def _prepare(self, item: TrackEvent) -> TrackEvent:
        state = item.track
        if item.kind in _CREATES_ROWS and state.session_db_id is None:
            state.session_db_id = new_id()
            if item.kind == "track_entered":
                state.sighting_db_id = new_id()
        return replace(item, track=copy.copy(state), extra=dict(item.extra))

    def _drain_events(self) -> None:
        while True:
            with self._ev_cond:
                if not self._ev_queue:
                    self._ev_cond.wait(WRITER_IDLE_SECONDS)
                    if not self._ev_queue:
                        self._ev_thread = None
                        self._ev_cond.notify_all()
                        return
                events, frame, settings = self._ev_queue.popleft()
                self._ev_busy = True
                self._ev_cond.notify_all()  # room for a camera thread waiting in submit()
            try:
                self.handle(events, frame, settings)
            except Exception:  # pragma: no cover - handle() already isolates failures
                log.exception("Camera %s: could not save %d events", self.camera_code, len(events))
            finally:
                with self._ev_cond:
                    self._ev_busy = False
                    self._ev_cond.notify_all()

    def _ref(self, row_id: str | None) -> str | None:
        """A tracking-session or sighting ID that is safe to reference (None if it was never written)."""
        return None if row_id is None or row_id in self._lost_ids else row_id

    def _drain_heartbeats(self) -> None:
        while True:
            with self._hb_lock:
                snapshot, self._hb_pending = self._hb_pending, None
                if snapshot is None:
                    self._hb_thread = None
                    return
            try:
                self._write_heartbeat(snapshot)
            except Exception:  # pragma: no cover - transient database problems
                log.warning("Heartbeat for camera %s could not be saved", self.camera_code, exc_info=True)

    def _write_heartbeat(self, snapshot: HeartbeatSnapshot) -> None:
        # Primary-key UPDATEs without reading the rows first. last_seen_at only ever moves forward,
        # so a late heartbeat cannot overwrite the final values written when a track ends.
        def work(db: Session) -> None:
            for session_id, last_seen, frames, confidence in snapshot.sessions:
                db.execute(
                    update(TrackingSession)
                    .where(TrackingSession.id == session_id, TrackingSession.last_seen_at < last_seen)
                    .values(last_seen_at=last_seen, frames_seen=frames, max_confidence=confidence)
                )
            for sighting_id, last_seen, confidence in snapshot.sightings:
                db.execute(
                    update(Sighting)
                    .where(Sighting.id == sighting_id, Sighting.last_seen_at < last_seen)
                    .values(last_seen_at=last_seen, detection_confidence=confidence)
                )
            db.execute(
                update(Camera)
                .where(Camera.id == self.camera_id, or_(Camera.last_seen_at.is_(None), Camera.last_seen_at < snapshot.camera_seen_at))
                .values(last_seen_at=snapshot.camera_seen_at)
            )

        self._transaction(work)

    # ------------------------------------------------------------ transactions

    def _transaction(self, work: Callable[[Session], T], restore: Callable[[], None] | None = None) -> T:
        """Run ``work`` in one transaction under this camera's write lock.

        Transient failures (deadlock, lock wait timeout, write conflict, dropped connection) are
        retried with a short randomised back-off. ``restore`` undoes in-memory changes made by a
        rolled-back attempt; it runs after every failed attempt.
        """
        for attempt in range(1, WRITE_ATTEMPTS + 1):
            try:
                with self._write_lock, SessionLocal() as db:
                    result = work(db)
                    db.commit()
                    return result
            except Exception as exc:
                if restore is not None:
                    restore()
                if attempt < WRITE_ATTEMPTS and is_retryable_error(exc):
                    log.info("Camera %s: retrying a write after a transient database error (%s)", self.camera_code, type(exc).__name__)
                    time.sleep(RETRY_BASE_SECONDS * attempt * (1 + random.random()))
                    continue
                raise
        raise AssertionError("unreachable")  # pragma: no cover

    def _state_restorer(self, events: list[TrackEvent]) -> Callable[[], None]:
        """Snapshot what ``_apply`` changes in memory so a rolled-back attempt can be undone."""
        tracks = {id(item.track): item.track for item in events}
        saved = [(state, state.session_db_id, state.sighting_db_id) for state in tracks.values()]
        recognitions = dict(self._last_recognition)

        def restore() -> None:
            for state, session_id, sighting_id in saved:
                state.session_db_id = session_id
                state.sighting_db_id = sighting_id
            self._last_recognition = dict(recognitions)

        return restore

    # ------------------------------------------------------------ internals

    def _event(self, db: Session, item: TrackEvent, event_type: str, **fields) -> DetectionEvent:
        state = item.track
        event = DetectionEvent(
            camera_id=self.camera_id,
            event_time=item.time,
            event_type=event_type,
            track_id=state.key,
            tracking_session_id=self._ref(state.session_db_id),
            sighting_id=self._ref(state.sighting_db_id),
            detection_class=state.class_name,
            detection_confidence=round(item.confidence if item.confidence is not None else state.max_confidence, 4),
            bbox_json=_bbox_json(state.bbox),
            source_mode=self.source_mode,
            **fields,
        )
        db.add(event)
        db.flush()
        return event

    def _apply(
        self,
        db: Session,
        item: TrackEvent,
        frame: np.ndarray | None,
        store_evidence: bool,
        threshold: float,
        dedupe: float,
    ) -> DetectionEvent | None:
        state = item.track
        kind = item.kind

        if kind in {"track_entered", "object_detected"}:
            session = TrackingSession(
                id=state.session_db_id or new_id(),  # pre-assigned by submit()
                camera_id=self.camera_id,
                run_id=state.key.split(":")[1],
                track_key=state.key,
                tracker_track_id=state.track_id,
                object_class=state.class_name,
                source_mode=self.source_mode,
                first_seen_at=state.first_seen,
                last_seen_at=state.last_seen,
                frames_seen=state.frames,
                max_confidence=round(state.max_confidence, 4),
                status="active",
            )
            db.add(session)
            db.flush()
            state.session_db_id = session.id
            evidence = save_evidence(frame, state.bbox, db=db) if (store_evidence and frame is not None) else None
            if kind == "track_entered":
                sighting = Sighting(
                    id=state.sighting_db_id or new_id(),
                    camera_id=self.camera_id,
                    tracking_session_id=session.id,
                    track_key=state.key,
                    identity_status="unknown",
                    first_seen_at=state.first_seen,
                    last_seen_at=state.last_seen,
                    detection_confidence=round(state.max_confidence, 4),
                    source_mode=self.source_mode,
                    evidence_path=evidence,
                )
                db.add(sighting)
                db.flush()
                state.sighting_db_id = sighting.id
                return self._event(
                    db,
                    item,
                    "track_entered",
                    thumbnail_path=evidence,
                    metadata_json=json.dumps({"frames_to_confirm": state.frames}),
                )
            return self._event(
                db,
                item,
                "object_detected",
                thumbnail_path=evidence,
                metadata_json=json.dumps(
                    {"note": "Object detection only; no ownership or person association is inferred."}
                ),
            )

        if kind == "face_checked":
            observation, match = item.observation, item.match
            if match is None:
                return None
            db.add(
                FaceRecognitionRecord(
                    camera_id=self.camera_id,
                    tracking_session_id=self._ref(state.session_db_id),
                    person_id=match.person_id if match.matched else None,
                    result=match.result,
                    similarity=round(match.similarity, 4) if match.similarity is not None else None,
                    threshold=threshold,
                    model_name=match.model_name,
                    face_det_score=round(observation.det_score, 4) if observation and observation.det_score else None,
                    face_width=observation.face_width if observation else None,
                    brightness=round(observation.brightness, 1) if observation and observation.brightness is not None else None,
                    enhanced=bool(observation and observation.enhanced),
                    source_mode=self.source_mode,
                )
            )
            return None

        if kind == "face_recognized" and item.match is not None:
            match = item.match
            now = item.time
            session = db.get(TrackingSession, state.session_db_id) if state.session_db_id else None
            if session is not None:
                session.person_id = match.person_id
                session.identity_confidence = round(match.similarity or 0.0, 4)
                session.identity_matched_at = now
            sighting = db.get(Sighting, state.sighting_db_id) if state.sighting_db_id else None
            evidence = None
            if store_evidence and frame is not None:
                evidence = save_evidence(frame, item.observation.face_bbox if item.observation and item.observation.face_bbox else state.bbox, pad=0.35, db=db)
            if sighting is not None:
                sighting.person_id = match.person_id
                sighting.identity_status = "recognized"
                sighting.face_match_confidence = round(
                    max(match.similarity or 0.0, sighting.face_match_confidence or 0.0), 4
                )
                sighting.matched_at = sighting.matched_at or now
                if evidence:
                    sighting.evidence_path = evidence
            key = f"{match.person_id}"
            last = self._last_recognition.get(key)
            if last is not None and dedupe > 0 and now - last < timedelta(seconds=dedupe) and not item.extra.get("previous_person_id"):
                return None  # de-duplicated: the sighting was updated, no extra event
            self._last_recognition[key] = now
            metadata = {
                "threshold": threshold,
                "model": match.model_name,
                "face_det_score": round(item.observation.det_score, 4) if item.observation and item.observation.det_score else None,
                "face_width": item.observation.face_width if item.observation else None,
                "low_light_enhanced": bool(item.observation and item.observation.enhanced),
                "brightness": round(item.observation.brightness, 1) if item.observation and item.observation.brightness is not None else None,
                "advisory": "AI match - requires human verification before any action.",
            }
            if item.extra.get("previous_person_id"):
                metadata["identity_changed_from"] = item.extra["previous_person_id"]
            return self._event(
                db,
                item,
                "face_recognized",
                person_id=match.person_id,
                face_match_confidence=round(match.similarity or 0.0, 4),
                thumbnail_path=evidence,
                metadata_json=json.dumps(metadata),
            )

        if kind == "face_unknown":
            evidence = None
            if store_evidence and frame is not None:
                evidence = save_evidence(frame, item.observation.face_bbox if item.observation and item.observation.face_bbox else state.bbox, pad=0.35, db=db)
            best = item.extra.get("best_similarity")
            reason = "no_templates" if item.match is not None and item.match.result == "no_templates" else "below_threshold"
            return self._event(
                db,
                item,
                "face_unknown",
                thumbnail_path=evidence,
                metadata_json=json.dumps(
                    {
                        "reason": reason,
                        "best_similarity": round(best, 4) if isinstance(best, float) else None,
                        "threshold": threshold,
                        "face_checks": state.face_checks,
                        "model": item.match.model_name if item.match else None,
                        "low_light_enhanced": bool(item.observation and item.observation.enhanced),
                        "brightness": round(item.observation.brightness, 1) if item.observation and item.observation.brightness is not None else None,
                    }
                ),
            )

        if kind == "track_exited":
            session = db.get(TrackingSession, state.session_db_id) if state.session_db_id else None
            if session is not None:
                session.status = "ended"
                session.ended_at = state.last_seen
                session.last_seen_at = state.last_seen
                session.frames_seen = state.frames
                session.max_confidence = round(state.max_confidence, 4)
            if state.class_name != "person":
                return None  # object exits are recorded on the tracking session only
            sighting = db.get(Sighting, state.sighting_db_id) if state.sighting_db_id else None
            if sighting is not None:
                sighting.exited_at = state.last_seen
                sighting.last_seen_at = state.last_seen
            person_id = sighting.person_id if sighting is not None else None
            return self._event(
                db,
                item,
                "track_exited",
                person_id=person_id,
                face_match_confidence=sighting.face_match_confidence if sighting is not None else None,
                metadata_json=json.dumps(item.extra),
            )
        return None
