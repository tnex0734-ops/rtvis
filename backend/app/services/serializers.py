"""Convert ORM rows to API dictionaries (shared by REST, WebSocket and reports)."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from ..models import Camera, DetectionEvent, FaceEnrollment, Person, Sighting
from ..schemas import CameraRef, EventOut, PersonOut, PersonRef, SightingOut


def person_ref(person: Person | None) -> PersonRef | None:
    return PersonRef.model_validate(person) if person else None


def camera_ref(camera: Camera | None) -> CameraRef | None:
    return CameraRef.model_validate(camera) if camera else None


def event_out(event: DetectionEvent) -> EventOut:
    bbox = None
    if event.bbox_json:
        try:
            bbox = json.loads(event.bbox_json)
        except json.JSONDecodeError:
            bbox = None
    metadata = None
    if event.metadata_json:
        try:
            metadata = json.loads(event.metadata_json)
        except json.JSONDecodeError:
            metadata = None
    return EventOut(
        id=event.id,
        camera_id=event.camera_id,
        camera=camera_ref(event.camera),
        event_time=event.event_time,
        event_type=event.event_type,
        track_id=event.track_id,
        tracking_session_id=event.tracking_session_id,
        sighting_id=event.sighting_id,
        detection_class=event.detection_class,
        detection_confidence=event.detection_confidence,
        person_id=event.person_id,
        person=person_ref(event.person),
        face_match_confidence=event.face_match_confidence,
        bbox=bbox,
        source_mode=event.source_mode,
        has_evidence=bool(event.thumbnail_path),
        metadata=metadata,
        human_review_status=event.human_review_status,  # type: ignore[arg-type]
        reviewed_at=event.reviewed_at,
        review_note=event.review_note,
        created_at=event.created_at,
    )


def sighting_out(sighting: Sighting) -> SightingOut:
    end = sighting.exited_at or sighting.last_seen_at
    duration = (end - sighting.first_seen_at).total_seconds() if end else None
    return SightingOut(
        id=sighting.id,
        person_id=sighting.person_id,
        person=person_ref(sighting.person),
        camera_id=sighting.camera_id,
        camera=camera_ref(sighting.camera),
        track_key=sighting.track_key,
        identity_status=sighting.identity_status,
        first_seen_at=sighting.first_seen_at,
        last_seen_at=sighting.last_seen_at,
        exited_at=sighting.exited_at,
        duration_seconds=round(duration, 1) if duration is not None else None,
        detection_confidence=sighting.detection_confidence,
        face_match_confidence=sighting.face_match_confidence,
        matched_at=sighting.matched_at,
        source_mode=sighting.source_mode,
        has_evidence=bool(sighting.evidence_path),
        human_review_status=sighting.human_review_status,  # type: ignore[arg-type]
        reviewed_at=sighting.reviewed_at,
        review_note=sighting.review_note,
    )


def people_out(db: Session, people: list[Person]) -> list[PersonOut]:
    if not people:
        return []
    ids = [p.id for p in people]
    enrollment_counts = dict(
        db.query(FaceEnrollment.person_id, func.count(FaceEnrollment.id))
        .filter(FaceEnrollment.person_id.in_(ids), FaceEnrollment.revoked_at.is_(None))
        .group_by(FaceEnrollment.person_id)
        .all()
    )
    sighting_stats = {
        row[0]: (row[1], row[2])
        for row in db.query(Sighting.person_id, func.count(Sighting.id), func.max(Sighting.first_seen_at))
        .filter(Sighting.person_id.in_(ids))
        .group_by(Sighting.person_id)
        .all()
    }
    last_camera: dict[str, str] = {}
    for person_id, (_, last_seen) in sighting_stats.items():
        row = (
            db.query(Camera.camera_code)
            .join(Sighting, Sighting.camera_id == Camera.id)
            .filter(Sighting.person_id == person_id, Sighting.first_seen_at == last_seen)
            .first()
        )
        if row:
            last_camera[person_id] = row[0]
    result: list[PersonOut] = []
    for person in people:
        count = int(enrollment_counts.get(person.id, 0))
        stats = sighting_stats.get(person.id, (0, None))
        out = PersonOut.model_validate(person)
        out.enrollment_count = count
        if person.authorization_status != "authorized":
            out.enrollment_status = "blocked" if count == 0 else "inactive"
        else:
            out.enrollment_status = "enrolled" if count else "not_enrolled"
        out.sighting_count = int(stats[0])
        out.last_seen_at = stats[1]
        out.last_seen_camera = last_camera.get(person.id)
        result.append(out)
    return result


def json_dump(model: Any) -> dict[str, Any]:
    return json.loads(model.model_dump_json())
