"""EventBuilder + TraceLogger: persist tracker/recognition outputs as normalized records."""

from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timedelta

import numpy as np
from sqlalchemy.orm import Session, joinedload

from ..database import SessionLocal, utcnow
from ..models import Camera, DetectionEvent, FaceRecognitionRecord, Sighting, TrackingSession
from ..vision.tracker import TrackEvent, TrackState
from ..vision.weapons import ADVISORY, WeaponAlert, family_of, label_of
from .evidence import BUS, save_context_evidence, save_evidence
from .serializers import event_out, json_dump

log = logging.getLogger("rtvis.events")


def _bbox_json(bbox: tuple[float, float, float, float] | None) -> str | None:
    if bbox is None:
        return None
    return json.dumps([round(float(v), 1) for v in bbox])


class TraceLogger:
    """One instance per camera worker. Uses its own short-lived DB sessions."""

    def __init__(self, camera_id: str, camera_code: str, source_mode: str) -> None:
        self.camera_id = camera_id
        self.camera_code = camera_code
        self.source_mode = source_mode
        self._last_recognition: dict[str, datetime] = {}
        self._last_heartbeat = 0.0

    # ------------------------------------------------------------ public

    def handle(
        self,
        events: list[TrackEvent],
        frame: np.ndarray | None,
        settings: dict,
    ) -> list[str]:
        if not events:
            return []
        created: list[str] = []
        store_evidence = bool(settings.get("store_evidence", True))
        threshold = float(settings.get("recognition_threshold", 0.45))
        dedupe = float(settings.get("sighting_dedupe_seconds", 10.0))
        with SessionLocal() as db:
            for item in events:
                try:
                    event = self._apply(db, item, frame, store_evidence, threshold, dedupe)
                    if event is not None:
                        created.append(event.id)
                except Exception:
                    db.rollback()
                    log.exception("Failed to persist %s for %s", item.kind, item.track.key)
            db.commit()
            if created:
                rows = (
                    db.query(DetectionEvent)
                    .options(joinedload(DetectionEvent.camera), joinedload(DetectionEvent.person))
                    .filter(DetectionEvent.id.in_(created))
                    .all()
                )
                for row in sorted(rows, key=lambda r: r.event_time):
                    BUS.publish({"type": "event", "data": json_dump(event_out(row))})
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
        created: list[str] = []
        with SessionLocal() as db:
            for alert in alerts:
                candidate = alert.candidate
                try:
                    evidence, relative = (None, None)
                    if store_evidence and frame is not None:
                        evidence, relative = save_context_evidence(frame, alert.bbox)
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
                    created.append(event.id)
                except Exception:
                    db.rollback()
                    log.exception("Failed to persist weapon alert %s", candidate.key)
            db.commit()
            if created:
                rows = (
                    db.query(DetectionEvent)
                    .options(joinedload(DetectionEvent.camera))
                    .filter(DetectionEvent.id.in_(created))
                    .all()
                )
                for row in sorted(rows, key=lambda r: r.event_time):
                    payload = json_dump(event_out(row))
                    BUS.publish({"type": "event", "data": payload})
                    BUS.publish({"type": "weapon_alert", "data": payload})
        if created:
            log.warning(
                "Weapon-class alert on %s (%s): %s - needs human review",
                self.camera_code,
                self.source_mode,
                ", ".join(sorted({a.candidate.class_name for a in alerts})),
            )
        return created

    def heartbeat(self, tracks: list[TrackState], force: bool = False) -> None:
        """Periodically persist last-seen/confidence for active tracks and the camera."""
        now_mono = time.monotonic()
        if not force and now_mono - self._last_heartbeat < 2.0:
            return
        self._last_heartbeat = now_mono
        with SessionLocal() as db:
            for state in tracks:
                if not state.confirmed or not state.session_db_id:
                    continue
                session = db.get(TrackingSession, state.session_db_id)
                if session is not None:
                    session.last_seen_at = state.last_seen
                    session.frames_seen = state.frames
                    session.max_confidence = round(state.max_confidence, 4)
                if state.sighting_db_id:
                    sighting = db.get(Sighting, state.sighting_db_id)
                    if sighting is not None:
                        sighting.last_seen_at = state.last_seen
                        sighting.detection_confidence = round(state.max_confidence, 4)
            camera = db.get(Camera, self.camera_id)
            if camera is not None:
                camera.last_seen_at = utcnow()
            db.commit()

    # ------------------------------------------------------------ internals

    def _event(self, db: Session, item: TrackEvent, event_type: str, **fields) -> DetectionEvent:
        state = item.track
        event = DetectionEvent(
            camera_id=self.camera_id,
            event_time=item.time,
            event_type=event_type,
            track_id=state.key,
            tracking_session_id=state.session_db_id,
            sighting_id=state.sighting_db_id,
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
            evidence = save_evidence(frame, state.bbox) if (store_evidence and frame is not None) else None
            if kind == "track_entered":
                sighting = Sighting(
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
                    tracking_session_id=state.session_db_id,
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
                evidence = save_evidence(frame, item.observation.face_bbox if item.observation and item.observation.face_bbox else state.bbox, pad=0.35)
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
                evidence = save_evidence(frame, item.observation.face_bbox if item.observation and item.observation.face_bbox else state.bbox, pad=0.35)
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
