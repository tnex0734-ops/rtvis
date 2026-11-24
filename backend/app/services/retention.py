"""Retention/deletion workflows and the administrator-only face enrollment workflow."""

from __future__ import annotations

import hashlib
import logging
import threading
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..database import SessionLocal
from ..models import (
    AdminUser,
    DetectionEvent,
    FaceEnrollment,
    FaceRecognitionRecord,
    IncidentReport,
    Person,
    Sighting,
    TrackingSession,
)
from ..schemas import EnrollmentImageResult
from ..security import encrypt_embedding
from ..settings_store import get_runtime_settings
from ..vision.registry import VISION
from ..vision.types import decode_image
from .evidence import delete_evidence
from .report_service import reports_dir

log = logging.getLogger("rtvis.retention")

MAX_ENROLLMENT_IMAGE_BYTES = 8 * 1024 * 1024


class EnrollmentBlocked(Exception):
    pass


# ---------------------------------------------------------------- enrollment


def enroll_images(
    db: Session, person: Person, files: list[tuple[str, bytes]], user: AdminUser
) -> list[EnrollmentImageResult]:
    if person.authorization_status != "authorized":
        raise EnrollmentBlocked(
            "Enrollment is blocked: the person's authorization status must be 'authorized' "
            "with a recorded notice/consent reference before face templates can be created."
        )
    if not person.notice_provided or not person.consent_reference:
        raise EnrollmentBlocked("Record the privacy notice and the consent/authorization reference before enrolling.")
    if not person.is_active:
        raise EnrollmentBlocked("Person record is inactive.")
    analyzer = VISION.face_analyzer()
    existing_hashes = {
        h for (h,) in db.query(FaceEnrollment.image_sha256).filter(FaceEnrollment.person_id == person.id).all() if h
    }
    results: list[EnrollmentImageResult] = []
    for filename, data in files:
        name = (filename or "image")[:120]
        if len(data) > MAX_ENROLLMENT_IMAGE_BYTES:
            results.append(EnrollmentImageResult(filename=name, accepted=False, reason="Image exceeds 8 MB."))
            continue
        digest = hashlib.sha256(data).hexdigest()
        if digest in existing_hashes:
            results.append(EnrollmentImageResult(filename=name, accepted=False, reason="This image is already enrolled."))
            continue
        image = decode_image(data)
        if image is None:
            results.append(EnrollmentImageResult(filename=name, accepted=False, reason="File is not a readable image."))
            continue
        report = analyzer.enrollment_quality(image)
        result = EnrollmentImageResult(
            filename=name,
            accepted=report.accepted,
            reason=report.reason,
            quality_score=report.quality_score,
            det_score=round(report.det_score, 4) if report.det_score is not None else None,
            face_width=report.face_width,
            brightness=round(report.brightness, 1) if report.brightness is not None else None,
            sharpness=round(report.sharpness, 1) if report.sharpness is not None else None,
        )
        if report.accepted and report.embedding is not None:
            # Integrity check: refuse a face that already matches a *different* enrolled person.
            threshold = float(get_runtime_settings().get("recognition_threshold", 0.45))
            clash = VISION.get_matcher().match(report.embedding, max(threshold, 0.5), analyzer.model_name)
            if clash.matched and clash.person_id != person.id:
                report.accepted = False
                result.accepted = False
                result.reason = (
                    f"This face already matches another enrolled person ({clash.roll_number}, similarity "
                    f"{clash.similarity:.2f}). Verify the identity before enrolling."
                )
        if report.accepted and report.embedding is not None:
            enrollment = FaceEnrollment(
                person_id=person.id,
                embedding_ciphertext=encrypt_embedding(report.embedding),
                embedding_dim=int(report.embedding.shape[0]),
                model_name=analyzer.model_name,
                quality_score=report.quality_score,
                det_score=result.det_score,
                face_width=report.face_width,
                brightness=result.brightness,
                sharpness=result.sharpness,
                image_sha256=digest,
                enrolled_by=user.id,
            )
            db.add(enrollment)
            db.flush()
            result.enrollment_id = enrollment.id
            existing_hashes.add(digest)
        # The raw image bytes are discarded here; only the encrypted template is kept.
        results.append(result)
    db.commit()
    VISION.bump_templates()
    return results


def revoke_templates(db: Session, person_id: str) -> int:
    now = datetime.now(timezone.utc)
    rows = db.query(FaceEnrollment).filter(FaceEnrollment.person_id == person_id, FaceEnrollment.revoked_at.is_(None)).all()
    for row in rows:
        row.revoked_at = now
    db.commit()
    VISION.bump_templates()
    return len(rows)


def delete_templates(db: Session, person_id: str) -> int:
    count = db.query(FaceEnrollment).filter(FaceEnrollment.person_id == person_id).delete(synchronize_session=False)
    db.commit()
    VISION.bump_templates()
    return int(count)


# ---------------------------------------------------------------- deletion


def delete_person_data(db: Session, person: Person, *, delete_history: bool) -> dict[str, int]:
    """Delete a person, their face templates and (optionally) their sightings/events/evidence."""
    stats = {"templates": 0, "sightings": 0, "events": 0, "evidence_files": 0, "recognition_records": 0}
    stats["templates"] = db.query(FaceEnrollment).filter(FaceEnrollment.person_id == person.id).count()
    if delete_history:
        for (path,) in db.query(Sighting.evidence_path).filter(Sighting.person_id == person.id).all():
            stats["evidence_files"] += int(delete_evidence(path))
        for (path,) in db.query(DetectionEvent.thumbnail_path).filter(DetectionEvent.person_id == person.id).all():
            stats["evidence_files"] += int(delete_evidence(path))
        stats["events"] = db.query(DetectionEvent).filter(DetectionEvent.person_id == person.id).delete(synchronize_session=False)
        stats["sightings"] = db.query(Sighting).filter(Sighting.person_id == person.id).delete(synchronize_session=False)
        stats["recognition_records"] = (
            db.query(FaceRecognitionRecord).filter(FaceRecognitionRecord.person_id == person.id).delete(synchronize_session=False)
        )
    db.delete(person)  # templates cascade; remaining references are SET NULL (anonymised)
    db.commit()
    VISION.bump_templates()
    return stats


def purge_older_than(db: Session, cutoff: datetime) -> dict[str, Any]:
    stats: dict[str, Any] = {"cutoff": cutoff.isoformat()}
    files = 0
    for (path,) in db.execute(select(DetectionEvent.thumbnail_path).where(DetectionEvent.event_time < cutoff, DetectionEvent.thumbnail_path.is_not(None))).all():
        files += int(delete_evidence(path))
    for (path,) in db.execute(select(Sighting.evidence_path).where(Sighting.first_seen_at < cutoff, Sighting.evidence_path.is_not(None))).all():
        files += int(delete_evidence(path))
    stats["events"] = db.execute(delete(DetectionEvent).where(DetectionEvent.event_time < cutoff)).rowcount
    stats["recognition_records"] = db.execute(delete(FaceRecognitionRecord).where(FaceRecognitionRecord.created_at < cutoff)).rowcount
    stats["sightings"] = db.execute(delete(Sighting).where(Sighting.first_seen_at < cutoff)).rowcount
    stats["tracking_sessions"] = db.execute(
        delete(TrackingSession).where(TrackingSession.last_seen_at < cutoff, TrackingSession.status == "ended")
    ).rowcount
    report_files = 0
    old_reports = db.execute(select(IncidentReport).where(IncidentReport.created_at < cutoff)).scalars().all()
    for report in old_reports:
        for name in (report.csv_path, report.pdf_path):
            if name:
                try:
                    (reports_dir() / name).unlink()
                    report_files += 1
                except FileNotFoundError:
                    pass
        db.delete(report)
    stats["reports"] = len(old_reports)
    stats["evidence_files"] = files
    stats["report_files"] = report_files
    db.commit()
    return stats


def run_retention(db: Session | None = None) -> dict[str, Any]:
    days = int(get_runtime_settings().get("retention_days", 30))
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    if db is None:
        with SessionLocal() as session:
            stats = purge_older_than(session, cutoff)
    else:
        stats = purge_older_than(db, cutoff)
    stats["retention_days"] = days
    log.info("Retention purge completed: %s", {k: v for k, v in stats.items() if k != "cutoff"})
    return stats


class RetentionScheduler(threading.Thread):
    def __init__(self, interval_seconds: float = 6 * 3600) -> None:
        super().__init__(name="retention", daemon=True)
        self.interval = interval_seconds
        self.stop_event = threading.Event()

    def run(self) -> None:
        # Give the application a moment to finish starting before the first purge.
        if self.stop_event.wait(min(60.0, self.interval)):
            return
        while not self.stop_event.is_set():
            try:
                run_retention()
            except Exception:  # pragma: no cover
                log.exception("Retention run failed")
            self.stop_event.wait(self.interval)

    def stop(self) -> None:
        self.stop_event.set()
