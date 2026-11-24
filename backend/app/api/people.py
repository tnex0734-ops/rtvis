"""People registry, consent records, face enrollment and movement timeline."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..audit import record_audit
from ..database import get_db, utcnow
from ..deps import require_admin, require_viewer
from ..models import AdminUser, FaceEnrollment, Person
from ..schemas import (
    EnrollmentOut,
    EnrollmentResponse,
    Page,
    PersonCreate,
    PersonOut,
    PersonUpdate,
    TimelineOut,
)
from ..services.query_service import person_timeline
from ..services.retention import (
    EnrollmentBlocked,
    delete_person_data,
    delete_templates,
    enroll_images,
    revoke_templates,
)
from ..services.serializers import people_out
from ..vision.detector import VisionUnavailable
from ..vision.registry import VISION

router = APIRouter(prefix="/api/people", tags=["people"])


def _get_person(db: Session, person_id: str) -> Person:
    person = db.get(Person, person_id)
    if person is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Person not found.")
    return person


@router.get("", response_model=Page[PersonOut])
def list_people(
    q: str | None = Query(default=None, max_length=120),
    authorization_status: str | None = Query(default=None, pattern="^(pending|authorized|revoked)$"),
    department: str | None = Query(default=None, max_length=120),
    active: bool | None = None,
    synthetic: bool | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
    db: Session = Depends(get_db),
    _: AdminUser = Depends(require_viewer),
) -> Page[PersonOut]:
    query = db.query(Person)
    if q:
        term = f"%{q.strip()}%"
        query = query.filter(or_(Person.full_name.ilike(term), Person.roll_number.ilike(term), Person.department.ilike(term)))
    if authorization_status:
        query = query.filter(Person.authorization_status == authorization_status)
    if department:
        query = query.filter(Person.department == department)
    if active is not None:
        query = query.filter(Person.is_active.is_(active))
    if synthetic is not None:
        query = query.filter(Person.is_synthetic.is_(synthetic))
    total = query.count()
    rows = query.order_by(Person.full_name.asc()).offset((page - 1) * page_size).limit(page_size).all()
    return Page(items=people_out(db, rows), total=total, page=page, page_size=page_size)


@router.get("/departments")
def departments(db: Session = Depends(get_db), _: AdminUser = Depends(require_viewer)) -> list[str]:
    return [d for (d,) in db.query(Person.department).filter(Person.department.is_not(None)).distinct().order_by(Person.department)]


@router.post("", response_model=PersonOut, status_code=201)
def create_person(
    payload: PersonCreate, request: Request, db: Session = Depends(get_db), user: AdminUser = Depends(require_admin)
) -> PersonOut:
    if db.query(Person).filter(func.upper(Person.roll_number) == payload.roll_number).first():
        raise HTTPException(status.HTTP_409_CONFLICT, detail=f"Roll number {payload.roll_number} is already registered.")
    if payload.authorization_status == "authorized" and (not payload.notice_provided or not payload.consent_reference):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Authorized status requires that notice was provided and a consent/authorization reference is recorded.",
        )
    person = Person(**payload.model_dump(), created_by=user.id)
    if payload.consent_reference:
        person.consent_recorded_at = utcnow()
        person.consent_recorded_by = user.id
    db.add(person)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Roll number is already registered.") from exc
    record_audit(
        db,
        "person.created",
        user=user,
        request=request,
        target_type="person",
        target_id=person.id,
        metadata={"roll_number": person.roll_number, "authorization_status": person.authorization_status},
    )
    return people_out(db, [person])[0]


@router.get("/{person_id}", response_model=PersonOut)
def get_person(person_id: str, db: Session = Depends(get_db), _: AdminUser = Depends(require_viewer)) -> PersonOut:
    return people_out(db, [_get_person(db, person_id)])[0]


@router.patch("/{person_id}", response_model=PersonOut)
def update_person(
    person_id: str,
    payload: PersonUpdate,
    request: Request,
    db: Session = Depends(get_db),
    user: AdminUser = Depends(require_admin),
) -> PersonOut:
    person = _get_person(db, person_id)
    changes = payload.model_dump(exclude_unset=True)
    if "roll_number" in changes and changes["roll_number"] != person.roll_number:
        clash = db.query(Person).filter(func.upper(Person.roll_number) == changes["roll_number"], Person.id != person.id).first()
        if clash:
            raise HTTPException(status.HTTP_409_CONFLICT, detail=f"Roll number {changes['roll_number']} is already registered.")
    before = {k: getattr(person, k) for k in changes}
    for key, value in changes.items():
        setattr(person, key, value)
    if "consent_reference" in changes and changes["consent_reference"]:
        person.consent_recorded_at = utcnow()
        person.consent_recorded_by = user.id
    if person.authorization_status == "authorized" and (not person.notice_provided or not person.consent_reference):
        db.rollback()
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Authorized status requires that notice was provided and a consent/authorization reference is recorded.",
        )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Roll number is already registered.") from exc
    revoked = 0
    if person.authorization_status == "revoked":
        # Revoking authorization immediately removes the person from matching.
        revoked = revoke_templates(db, person.id)
    if any(k in changes for k in ("authorization_status", "is_active", "full_name", "roll_number")):
        VISION.bump_templates()
    record_audit(
        db,
        "person.updated",
        user=user,
        request=request,
        target_type="person",
        target_id=person.id,
        metadata={"changes": {k: [str(before[k]), str(v)] for k, v in changes.items() if before[k] != v}, "templates_revoked": revoked},
    )
    return people_out(db, [person])[0]


@router.delete("/{person_id}")
def delete_person(
    person_id: str,
    request: Request,
    delete_history: bool = Query(default=True, description="Also delete sightings, events and evidence for this person."),
    db: Session = Depends(get_db),
    user: AdminUser = Depends(require_admin),
) -> dict:
    person = _get_person(db, person_id)
    roll = person.roll_number
    stats = delete_person_data(db, person, delete_history=delete_history)
    record_audit(
        db,
        "person.deleted",
        user=user,
        request=request,
        target_type="person",
        target_id=person_id,
        metadata={"roll_number": roll, "delete_history": delete_history, **stats},
    )
    return {"deleted": True, **stats}


@router.get("/{person_id}/enrollments", response_model=list[EnrollmentOut])
def list_enrollments(person_id: str, db: Session = Depends(get_db), _: AdminUser = Depends(require_viewer)) -> list[EnrollmentOut]:
    _get_person(db, person_id)
    rows = db.query(FaceEnrollment).filter(FaceEnrollment.person_id == person_id).order_by(FaceEnrollment.enrolled_at.desc()).all()
    return [EnrollmentOut.model_validate(r) for r in rows]


@router.post("/{person_id}/enroll", response_model=EnrollmentResponse)
async def enroll(
    person_id: str,
    request: Request,
    files: list[UploadFile] = File(..., description="One or more face images of this authorized person."),
    db: Session = Depends(get_db),
    user: AdminUser = Depends(require_admin),
) -> EnrollmentResponse:
    person = _get_person(db, person_id)
    if not files or len(files) > 10:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Upload between 1 and 10 images.")
    payload = []
    for item in files:
        payload.append((item.filename or "image", await item.read()))
    try:
        # Face inference is CPU-bound; keep it off the event loop so live streams stay responsive.
        results = await run_in_threadpool(enroll_images, db, person, payload, user)
    except EnrollmentBlocked as exc:
        record_audit(db, "enrollment.blocked", user=user, request=request, target_type="person", target_id=person.id, metadata={"reason": str(exc)})
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except VisionUnavailable as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=f"Face model unavailable: {exc}") from exc
    accepted = sum(1 for r in results if r.accepted)
    record_audit(
        db,
        "enrollment.created",
        user=user,
        request=request,
        target_type="person",
        target_id=person.id,
        metadata={
            "roll_number": person.roll_number,
            "accepted": accepted,
            "rejected": len(results) - accepted,
            "reasons": [r.reason for r in results if not r.accepted],
        },
    )
    return EnrollmentResponse(person_id=person.id, accepted=accepted, rejected=len(results) - accepted, results=results)


@router.post("/{person_id}/enrollments/revoke")
def revoke_enrollments(
    person_id: str, request: Request, db: Session = Depends(get_db), user: AdminUser = Depends(require_admin)
) -> dict:
    _get_person(db, person_id)
    count = revoke_templates(db, person_id)
    record_audit(db, "enrollment.revoked", user=user, request=request, target_type="person", target_id=person_id, metadata={"templates": count})
    return {"revoked": count}


@router.delete("/{person_id}/enrollments")
def delete_enrollments(
    person_id: str, request: Request, db: Session = Depends(get_db), user: AdminUser = Depends(require_admin)
) -> dict:
    _get_person(db, person_id)
    count = delete_templates(db, person_id)
    record_audit(db, "enrollment.deleted", user=user, request=request, target_type="person", target_id=person_id, metadata={"templates": count})
    return {"deleted": count}


@router.get("/{person_id}/timeline", response_model=TimelineOut)
def timeline(
    person_id: str,
    start: datetime | None = None,
    end: datetime | None = None,
    camera_id: list[str] | None = Query(default=None),
    db: Session = Depends(get_db),
    _: AdminUser = Depends(require_viewer),
) -> TimelineOut:
    person = _get_person(db, person_id)
    data = person_timeline(db, person, start, end, camera_id)
    return TimelineOut(person=people_out(db, [person])[0], **data)
