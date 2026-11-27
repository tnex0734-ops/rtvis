"""QueryService: filtered search over sightings/events, person timelines and dashboard stats."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session, joinedload

from ..models import AuditLog, Camera, DetectionEvent, Person, Sighting
from ..schemas import TimelineCameraStep
from .serializers import event_out, sighting_out

TRACK_SCOPE_NOTICE = (
    "Track IDs are scoped to one camera and one processing session. Movement across cameras is "
    "assembled only from separate AI face matches to the same enrolled identity on each camera; "
    "it is not visual re-identification and every step requires human verification."
)


def day_bounds(day: date) -> tuple[datetime, datetime]:
    start = datetime.combine(day, time.min, tzinfo=timezone.utc)
    return start, start + timedelta(days=1)


def _person_filter(query: Select, model, *, person_id, roll_number, name):
    if person_id or roll_number or name:
        query = query.join(Person, Person.id == model.person_id)
        if person_id:
            query = query.where(model.person_id == person_id)
        if roll_number:
            query = query.where(func.upper(Person.roll_number) == roll_number.strip().upper())
        if name:
            query = query.where(Person.full_name.ilike(f"%{name.strip()}%"))
    return query


def _camera_filter(query: Select, model, camera_ids: list[str] | None):
    if camera_ids:
        query = query.join(Camera, Camera.id == model.camera_id).where(
            or_(Camera.id.in_(camera_ids), Camera.camera_code.in_([c.upper() for c in camera_ids]))
        )
    return query


def search_sightings(
    db: Session,
    *,
    q: str | None = None,
    person_id: str | None = None,
    roll_number: str | None = None,
    name: str | None = None,
    camera_ids: list[str] | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    identity: str | None = None,
    source_mode: str | None = None,
    review_status: str | None = None,
    order: str = "asc",
    page: int = 1,
    page_size: int = 50,
) -> tuple[list[Sighting], int]:
    query = select(Sighting)
    query = _person_filter(query, Sighting, person_id=person_id, roll_number=roll_number, name=name)
    if q:
        term = q.strip()
        query = query.outerjoin(Person, Person.id == Sighting.person_id) if not (person_id or roll_number or name) else query
        query = query.where(
            or_(
                Person.full_name.ilike(f"%{term}%"),
                func.upper(Person.roll_number) == term.upper(),
                Person.roll_number.ilike(f"%{term}%"),
                Sighting.track_key.ilike(f"%{term}%"),
            )
        )
    query = _camera_filter(query, Sighting, camera_ids)
    if start:
        query = query.where(Sighting.first_seen_at >= start)
    if end:
        query = query.where(Sighting.first_seen_at < end)
    if identity == "known":
        query = query.where(Sighting.person_id.is_not(None))
    elif identity == "unknown":
        query = query.where(Sighting.person_id.is_(None))
    if source_mode in {"live", "demo"}:
        query = query.where(Sighting.source_mode == source_mode)
    if review_status:
        query = query.where(Sighting.human_review_status == review_status)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    ordering = Sighting.first_seen_at.asc() if order == "asc" else Sighting.first_seen_at.desc()
    rows = (
        db.execute(
            query.options(joinedload(Sighting.person), joinedload(Sighting.camera))
            .order_by(ordering, Sighting.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .unique()
        .scalars()
        .all()
    )
    return list(rows), int(total)


def search_events(
    db: Session,
    *,
    person_id: str | None = None,
    roll_number: str | None = None,
    name: str | None = None,
    camera_ids: list[str] | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    event_types: list[str] | None = None,
    detection_class: str | None = None,
    identity: str | None = None,
    source_mode: str | None = None,
    review_status: str | None = None,
    track_id: str | None = None,
    order: str = "desc",
    page: int = 1,
    page_size: int = 50,
) -> tuple[list[DetectionEvent], int]:
    query = select(DetectionEvent)
    query = _person_filter(query, DetectionEvent, person_id=person_id, roll_number=roll_number, name=name)
    query = _camera_filter(query, DetectionEvent, camera_ids)
    if start:
        query = query.where(DetectionEvent.event_time >= start)
    if end:
        query = query.where(DetectionEvent.event_time < end)
    if event_types:
        query = query.where(DetectionEvent.event_type.in_(event_types))
    if detection_class:
        query = query.where(DetectionEvent.detection_class == detection_class)
    if identity == "known":
        query = query.where(DetectionEvent.person_id.is_not(None))
    elif identity == "unknown":
        query = query.where(DetectionEvent.event_type == "face_unknown")
    if source_mode in {"live", "demo"}:
        query = query.where(DetectionEvent.source_mode == source_mode)
    if review_status:
        query = query.where(DetectionEvent.human_review_status == review_status)
    if track_id:
        query = query.where(DetectionEvent.track_id == track_id)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    ordering = DetectionEvent.event_time.asc() if order == "asc" else DetectionEvent.event_time.desc()
    rows = (
        db.execute(
            query.options(joinedload(DetectionEvent.person), joinedload(DetectionEvent.camera))
            .order_by(ordering, DetectionEvent.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .unique()
        .scalars()
        .all()
    )
    return list(rows), int(total)


def person_timeline(
    db: Session, person: Person, start: datetime | None, end: datetime | None, camera_ids: list[str] | None
) -> dict[str, Any]:
    sightings, total = search_sightings(
        db, person_id=person.id, start=start, end=end, camera_ids=camera_ids, order="asc", page=1, page_size=2000
    )
    sequence: list[TimelineCameraStep] = []
    for sighting in sightings:
        camera = sighting.camera
        last = sequence[-1] if sequence else None
        if last and last.camera_id == sighting.camera_id:
            last.last_seen_at = max(last.last_seen_at, sighting.last_seen_at)
            last.sightings += 1
        else:
            sequence.append(
                TimelineCameraStep(
                    camera_id=sighting.camera_id,
                    camera_code=camera.camera_code if camera else "?",
                    camera_name=camera.name if camera else "Deleted camera",
                    location_label=camera.location_label if camera else None,
                    first_seen_at=sighting.first_seen_at,
                    last_seen_at=sighting.last_seen_at,
                    sightings=1,
                )
            )
    per_camera = Counter((s.camera.camera_code if s.camera else "?") for s in sightings)
    per_day = Counter(s.first_seen_at.date().isoformat() for s in sightings)
    return {
        "sightings": [sighting_out(s) for s in sightings],
        "camera_sequence": sequence,
        "per_camera": [{"camera_code": k, "count": v} for k, v in per_camera.most_common()],
        "per_day": [{"date": k, "count": per_day[k]} for k in sorted(per_day)],
        "total": total,
        "notice": TRACK_SCOPE_NOTICE,
    }


def dashboard_stats(db: Session, hours: int = 24) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    since = now - timedelta(hours=hours)
    people_total = db.scalar(select(func.count(Person.id))) or 0
    people_authorized = db.scalar(
        select(func.count(Person.id)).where(Person.authorization_status == "authorized", Person.is_active.is_(True))
    ) or 0
    cameras_total = db.scalar(select(func.count(Camera.id))) or 0
    cameras_enabled = db.scalar(select(func.count(Camera.id)).where(Camera.enabled.is_(True))) or 0
    events_total = db.scalar(select(func.count(DetectionEvent.id))) or 0

    def count_by(mode: str | None) -> dict[str, int]:
        query = (
            select(DetectionEvent.event_type, func.count(DetectionEvent.id))
            .where(DetectionEvent.event_time >= since)
            .group_by(DetectionEvent.event_type)
        )
        if mode:
            query = query.where(DetectionEvent.source_mode == mode)
        return {k: int(v) for k, v in db.execute(query).all()}

    window_counts = {"all": count_by(None), "live": count_by("live"), "demo": count_by("demo")}
    sightings_window = db.scalar(select(func.count(Sighting.id)).where(Sighting.first_seen_at >= since)) or 0
    distinct_people = db.scalar(
        select(func.count(func.distinct(Sighting.person_id))).where(
            Sighting.first_seen_at >= since, Sighting.person_id.is_not(None)
        )
    ) or 0
    object_classes = {
        k: int(v)
        for k, v in db.execute(
            select(DetectionEvent.detection_class, func.count(DetectionEvent.id))
            .where(DetectionEvent.event_type == "object_detected", DetectionEvent.event_time >= since)
            .group_by(DetectionEvent.detection_class)
        ).all()
    }
    weapon_classes = {
        k: int(v)
        for k, v in db.execute(
            select(DetectionEvent.detection_class, func.count(DetectionEvent.id))
            .where(DetectionEvent.event_type == "weapon_detected", DetectionEvent.event_time >= since)
            .group_by(DetectionEvent.detection_class)
        ).all()
    }
    weapon_review = {
        k: int(v)
        for k, v in db.execute(
            select(DetectionEvent.human_review_status, func.count(DetectionEvent.id))
            .where(DetectionEvent.event_type == "weapon_detected", DetectionEvent.event_time >= since)
            .group_by(DetectionEvent.human_review_status)
        ).all()
    }
    weapon_unreviewed_all = db.scalar(
        select(func.count(DetectionEvent.id)).where(
            DetectionEvent.event_type == "weapon_detected", DetectionEvent.human_review_status == "unreviewed"
        )
    ) or 0
    recent_weapon_alerts = (
        db.execute(
            select(DetectionEvent)
            .options(joinedload(DetectionEvent.camera))
            .where(DetectionEvent.event_type == "weapon_detected")
            .order_by(DetectionEvent.event_time.desc())
            .limit(6)
        )
        .unique()
        .scalars()
        .all()
    )
    # Hourly activity series.
    empty_bucket = {"persons": 0, "recognized": 0, "unknown": 0, "objects": 0, "weapons": 0}
    buckets: dict[str, dict[str, int]] = defaultdict(lambda: dict(empty_bucket))
    rows = db.execute(
        select(DetectionEvent.event_time, DetectionEvent.event_type).where(DetectionEvent.event_time >= since)
    ).all()
    for event_time, event_type in rows:
        key = event_time.replace(minute=0, second=0, microsecond=0).isoformat()
        bucket = buckets[key]
        if event_type == "track_entered":
            bucket["persons"] += 1
        elif event_type == "face_recognized":
            bucket["recognized"] += 1
        elif event_type == "face_unknown":
            bucket["unknown"] += 1
        elif event_type == "object_detected":
            bucket["objects"] += 1
        elif event_type == "weapon_detected":
            bucket["weapons"] += 1
    series = []
    cursor = since.replace(minute=0, second=0, microsecond=0)
    while cursor <= now:
        key = cursor.isoformat()
        series.append({"hour": key, **buckets.get(key, empty_bucket)})
        cursor += timedelta(hours=1)
    per_camera = [
        {"camera_id": cid, "camera_code": code, "count": int(count)}
        for cid, code, count in db.execute(
            select(Camera.id, Camera.camera_code, func.count(DetectionEvent.id))
            .join(DetectionEvent, DetectionEvent.camera_id == Camera.id)
            .where(DetectionEvent.event_time >= since)
            .group_by(Camera.id, Camera.camera_code)
            .order_by(func.count(DetectionEvent.id).desc())
        ).all()
    ]
    recent_sightings = (
        db.execute(
            select(Sighting)
            .options(joinedload(Sighting.person), joinedload(Sighting.camera))
            .order_by(Sighting.first_seen_at.desc())
            .limit(8)
        )
        .unique()
        .scalars()
        .all()
    )
    recent_audit = db.execute(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(8)).scalars().all()
    return {
        "generated_at": now.isoformat(),
        "window_hours": hours,
        "people": {"total": int(people_total), "authorized": int(people_authorized)},
        "cameras": {"total": int(cameras_total), "enabled": int(cameras_enabled)},
        "events_total": int(events_total),
        "window": {
            "sightings": int(sightings_window),
            "distinct_people": int(distinct_people),
            "counts": window_counts,
            "object_classes": object_classes,
            "weapon_classes": weapon_classes,
            "weapon_review": weapon_review,
        },
        "weapon_alerts": {
            "window": int(sum(weapon_classes.values())),
            "unreviewed": int(weapon_review.get("unreviewed", 0)),
            "unreviewed_all_time": int(weapon_unreviewed_all),
            "recent": [event_out(e) for e in recent_weapon_alerts],
        },
        "series": series,
        "per_camera": per_camera,
        "recent_sightings": [sighting_out(s) for s in recent_sightings],
        "recent_audit": [
            {
                "id": a.id,
                "action": a.action,
                "actor_username": a.actor_username,
                "target_type": a.target_type,
                "target_id": a.target_id,
                "created_at": a.created_at.isoformat(),
            }
            for a in recent_audit
        ],
    }
