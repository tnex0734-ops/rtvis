"""Detection events, sightings, trace search, CSV export, evidence and dashboard stats."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session, joinedload

from ..audit import record_audit
from ..database import get_db, utcnow
from ..deps import require_operator, require_viewer
from ..models import AdminUser, DetectionEvent, FaceRecognitionRecord, Sighting, TrackingSession
from ..schemas import EventDetail, EventOut, FaceRecordOut, Page, ReviewRequest, SightingOut
from ..services.evidence import load_evidence
from ..services.query_service import dashboard_stats, search_events, search_sightings
from ..services.report_service import EVENT_COLUMNS, SIGHTING_COLUMNS, event_row, rows_to_csv, sighting_row
from ..services.serializers import event_out, sighting_out

router = APIRouter(prefix="/api", tags=["events"])


def _range(start: datetime | None, end: datetime | None) -> tuple[datetime | None, datetime | None]:
    def norm(value: datetime | None) -> datetime | None:
        if value is None:
            return None
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)

    start, end = norm(start), norm(end)
    if start and end and end <= start:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="End time must be after start time.")
    return start, end


@router.get("/dashboard")
def dashboard(hours: int = Query(default=24, ge=1, le=24 * 31), db: Session = Depends(get_db), _: AdminUser = Depends(require_viewer)) -> dict:
    return dashboard_stats(db, hours)


# ---------------------------------------------------------------- events


@router.get("/events", response_model=Page[EventOut])
def list_events(
    roll_number: str | None = Query(default=None, max_length=64),
    name: str | None = Query(default=None, max_length=160),
    person_id: str | None = None,
    camera_id: list[str] | None = Query(default=None),
    start: datetime | None = None,
    end: datetime | None = None,
    event_type: list[str] | None = Query(default=None),
    detection_class: str | None = Query(default=None, max_length=48),
    identity: str | None = Query(default=None, pattern="^(known|unknown)$"),
    source_mode: str | None = Query(default=None, pattern="^(live|demo)$"),
    review_status: str | None = Query(default=None, pattern="^(unreviewed|verified|rejected)$"),
    track_id: str | None = Query(default=None, max_length=96),
    order: str = Query(default="desc", pattern="^(asc|desc)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=500),
    db: Session = Depends(get_db),
    _: AdminUser = Depends(require_viewer),
) -> Page[EventOut]:
    start, end = _range(start, end)
    rows, total = search_events(
        db,
        person_id=person_id,
        roll_number=roll_number,
        name=name,
        camera_ids=camera_id,
        start=start,
        end=end,
        event_types=event_type,
        detection_class=detection_class,
        identity=identity,
        source_mode=source_mode,
        review_status=review_status,
        track_id=track_id,
        order=order,
        page=page,
        page_size=page_size,
    )
    return Page(items=[event_out(r) for r in rows], total=total, page=page, page_size=page_size)


@router.get("/events/classes")
def event_classes(
    event_type: str = Query(default="object_detected", pattern="^(object_detected|weapon_detected)$"),
    db: Session = Depends(get_db),
    _: AdminUser = Depends(require_viewer),
) -> list[dict]:
    """Classes seen so far for object events (default) or weapon-class alerts."""
    from sqlalchemy import func

    rows = (
        db.query(DetectionEvent.detection_class, func.count(DetectionEvent.id))
        .filter(DetectionEvent.event_type == event_type)
        .group_by(DetectionEvent.detection_class)
        .order_by(func.count(DetectionEvent.id).desc())
        .all()
    )
    return [{"class": c, "count": int(n)} for c, n in rows if c]


@router.get("/events/weapon-summary")
def weapon_summary(db: Session = Depends(get_db), _: AdminUser = Depends(require_viewer)) -> dict:
    """Unreviewed weapon-class alerts for the global alert bar, plus detector status."""
    from ..settings_store import get_runtime_settings
    from ..vision.registry import VISION

    unreviewed = (
        db.query(DetectionEvent)
        .options(joinedload(DetectionEvent.camera))
        .filter(DetectionEvent.event_type == "weapon_detected", DetectionEvent.human_review_status == "unreviewed")
        .order_by(DetectionEvent.event_time.desc())
    )
    status_info = VISION.weapon_status()
    return {
        "enabled": bool(get_runtime_settings().get("weapon_detection_enabled", True)),
        "unreviewed": unreviewed.count(),
        "latest": [event_out(e) for e in unreviewed.limit(5).all()],
        "model": {
            k: status_info.get(k)
            for k in ("model", "source", "state", "reduced_coverage", "coverage", "not_covered", "primary_weights_present")
        },
    }


@router.get("/events/{event_id}", response_model=EventDetail)
def get_event(event_id: str, db: Session = Depends(get_db), _: AdminUser = Depends(require_viewer)) -> EventDetail:
    event = (
        db.query(DetectionEvent)
        .options(joinedload(DetectionEvent.camera), joinedload(DetectionEvent.person))
        .filter(DetectionEvent.id == event_id)
        .one_or_none()
    )
    if event is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Event not found.")
    detail = EventDetail(**event_out(event).model_dump())
    if event.track_id:
        related = (
            db.query(DetectionEvent)
            .options(joinedload(DetectionEvent.camera), joinedload(DetectionEvent.person))
            .filter(DetectionEvent.track_id == event.track_id)
            .order_by(DetectionEvent.event_time.asc())
            .limit(200)
            .all()
        )
        detail.related_events = [event_out(r) for r in related]
    if event.tracking_session_id:
        session = db.get(TrackingSession, event.tracking_session_id)
        if session is not None:
            detail.tracking_session = {
                "id": session.id,
                "track_key": session.track_key,
                "object_class": session.object_class,
                "first_seen_at": session.first_seen_at.isoformat(),
                "last_seen_at": session.last_seen_at.isoformat(),
                "ended_at": session.ended_at.isoformat() if session.ended_at else None,
                "frames_seen": session.frames_seen,
                "max_confidence": session.max_confidence,
                "identity_confidence": session.identity_confidence,
                "identity_matched_at": session.identity_matched_at.isoformat() if session.identity_matched_at else None,
                "status": session.status,
            }
        records = (
            db.query(FaceRecognitionRecord)
            .filter(FaceRecognitionRecord.tracking_session_id == event.tracking_session_id)
            .order_by(FaceRecognitionRecord.created_at.asc())
            .limit(100)
            .all()
        )
        detail.face_records = [FaceRecordOut.model_validate(r) for r in records]
    return detail


@router.post("/events/{event_id}/review", response_model=EventOut)
def review_event(
    event_id: str,
    payload: ReviewRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: AdminUser = Depends(require_operator),
) -> EventOut:
    event = db.get(DetectionEvent, event_id)
    if event is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Event not found.")
    event.human_review_status = payload.status
    event.review_note = payload.note
    event.reviewed_by = user.id
    event.reviewed_at = utcnow()
    if event.sighting_id and event.event_type == "face_recognized":
        sighting = db.get(Sighting, event.sighting_id)
        if sighting is not None:
            sighting.human_review_status = payload.status
            sighting.review_note = payload.note
            sighting.reviewed_by = user.id
            sighting.reviewed_at = event.reviewed_at
    db.commit()
    record_audit(
        db, "event.reviewed", user=user, request=request, target_type="event", target_id=event.id, metadata={"status": payload.status, "note": payload.note}
    )
    db.refresh(event)
    return event_out(event)


@router.get("/events/{event_id}/evidence")
def event_evidence(event_id: str, db: Session = Depends(get_db), _: AdminUser = Depends(require_viewer)) -> Response:
    event = db.get(DetectionEvent, event_id)
    if event is None or not event.thumbnail_path:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="No visual evidence stored for this event.")
    data = load_evidence(event.thumbnail_path, db=db)
    if data is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Evidence file is no longer available.")
    return Response(content=data, media_type="image/jpeg", headers={"Cache-Control": "private, no-store"})


# ---------------------------------------------------------------- sightings / trace


def _sighting_query_params(
    q: str | None = Query(default=None, max_length=160, description="Free text: name, roll number or track ID"),
    roll_number: str | None = Query(default=None, max_length=64),
    name: str | None = Query(default=None, max_length=160),
    person_id: str | None = None,
    camera_id: list[str] | None = Query(default=None),
    start: datetime | None = None,
    end: datetime | None = None,
    identity: str | None = Query(default=None, pattern="^(known|unknown)$"),
    source_mode: str | None = Query(default=None, pattern="^(live|demo)$"),
    review_status: str | None = Query(default=None, pattern="^(unreviewed|verified|rejected)$"),
    order: str = Query(default="asc", pattern="^(asc|desc)$"),
) -> dict:
    start, end = _range(start, end)
    return {
        "q": q,
        "roll_number": roll_number,
        "name": name,
        "person_id": person_id,
        "camera_ids": camera_id,
        "start": start,
        "end": end,
        "identity": identity,
        "source_mode": source_mode,
        "review_status": review_status,
        "order": order,
    }


@router.get("/sightings", response_model=Page[SightingOut])
def list_sightings(
    params: dict = Depends(_sighting_query_params),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=500),
    db: Session = Depends(get_db),
    _: AdminUser = Depends(require_viewer),
) -> Page[SightingOut]:
    rows, total = search_sightings(db, page=page, page_size=page_size, **params)
    return Page(items=[sighting_out(r) for r in rows], total=total, page=page, page_size=page_size)


@router.get("/trace/search", response_model=Page[SightingOut])
def trace_search(
    params: dict = Depends(_sighting_query_params),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=500),
    db: Session = Depends(get_db),
    _: AdminUser = Depends(require_viewer),
) -> Page[SightingOut]:
    """Search sightings by name, roll number, date range, camera and known/unknown status.

    Results are chronological (ascending) by default.
    """
    rows, total = search_sightings(db, page=page, page_size=page_size, **params)
    return Page(items=[sighting_out(r) for r in rows], total=total, page=page, page_size=page_size)


@router.get("/trace/export.csv")
def trace_export(
    request: Request,
    params: dict = Depends(_sighting_query_params),
    db: Session = Depends(get_db),
    user: AdminUser = Depends(require_operator),
) -> Response:
    rows, total = search_sightings(db, page=1, page_size=50000, **params)
    filters = {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in params.items() if v}
    preamble = [
        ["RTVIS trace export"],
        ["Generated (UTC)", datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")],
        ["Generated by", user.username],
        ["Filters", json.dumps(filters)],
        ["Notice", "AI matches are advisory and require human verification. Track IDs are camera/session scoped."],
    ]
    content = rows_to_csv(SIGHTING_COLUMNS, [sighting_row(r) for r in rows], preamble)
    record_audit(db, "export.trace_csv", user=user, request=request, metadata={"filters": filters, "rows": total})
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="rtvis-trace-{stamp}.csv"', "Cache-Control": "no-store"},
    )


@router.get("/events-export.csv")
def events_export(
    request: Request,
    camera_id: list[str] | None = Query(default=None),
    start: datetime | None = None,
    end: datetime | None = None,
    event_type: list[str] | None = Query(default=None),
    detection_class: str | None = None,
    source_mode: str | None = Query(default=None, pattern="^(live|demo)$"),
    db: Session = Depends(get_db),
    user: AdminUser = Depends(require_operator),
) -> Response:
    start, end = _range(start, end)
    rows, total = search_events(
        db, camera_ids=camera_id, start=start, end=end, event_types=event_type, detection_class=detection_class, source_mode=source_mode, order="asc", page=1, page_size=50000
    )
    content = rows_to_csv(EVENT_COLUMNS, [event_row(r) for r in rows])
    record_audit(db, "export.events_csv", user=user, request=request, metadata={"rows": total, "detection_class": detection_class})
    return Response(content=content, media_type="text/csv; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="rtvis-events.csv"'})


@router.get("/sightings/{sighting_id}", response_model=SightingOut)
def get_sighting(sighting_id: str, db: Session = Depends(get_db), _: AdminUser = Depends(require_viewer)) -> SightingOut:
    sighting = db.get(Sighting, sighting_id)
    if sighting is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Sighting not found.")
    return sighting_out(sighting)


@router.get("/sightings/{sighting_id}/events", response_model=list[EventOut])
def sighting_events(sighting_id: str, db: Session = Depends(get_db), _: AdminUser = Depends(require_viewer)) -> list[EventOut]:
    rows = (
        db.query(DetectionEvent)
        .options(joinedload(DetectionEvent.camera), joinedload(DetectionEvent.person))
        .filter(DetectionEvent.sighting_id == sighting_id)
        .order_by(DetectionEvent.event_time.asc())
        .all()
    )
    return [event_out(r) for r in rows]


@router.post("/sightings/{sighting_id}/review", response_model=SightingOut)
def review_sighting(
    sighting_id: str,
    payload: ReviewRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: AdminUser = Depends(require_operator),
) -> SightingOut:
    sighting = db.get(Sighting, sighting_id)
    if sighting is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Sighting not found.")
    sighting.human_review_status = payload.status
    sighting.review_note = payload.note
    sighting.reviewed_by = user.id
    sighting.reviewed_at = utcnow()
    db.query(DetectionEvent).filter(
        DetectionEvent.sighting_id == sighting.id, DetectionEvent.event_type == "face_recognized"
    ).update(
        {
            DetectionEvent.human_review_status: payload.status,
            DetectionEvent.review_note: payload.note,
            DetectionEvent.reviewed_by: user.id,
            DetectionEvent.reviewed_at: sighting.reviewed_at,
        },
        synchronize_session=False,
    )
    db.commit()
    record_audit(
        db, "sighting.reviewed", user=user, request=request, target_type="sighting", target_id=sighting.id, metadata={"status": payload.status, "note": payload.note}
    )
    return sighting_out(sighting)


@router.get("/sightings/{sighting_id}/evidence")
def sighting_evidence(sighting_id: str, db: Session = Depends(get_db), _: AdminUser = Depends(require_viewer)) -> Response:
    sighting = db.get(Sighting, sighting_id)
    if sighting is None or not sighting.evidence_path:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="No visual evidence stored for this sighting.")
    data = load_evidence(sighting.evidence_path, db=db)
    if data is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Evidence file is no longer available.")
    return Response(content=data, media_type="image/jpeg", headers={"Cache-Control": "private, no-store"})
