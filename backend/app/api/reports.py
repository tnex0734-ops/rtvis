"""Incident report generation, listing, download and deletion."""

from __future__ import annotations

import json
from datetime import timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import Response
from sqlalchemy.orm import Session, joinedload

from ..audit import record_audit
from ..database import get_db
from ..deps import require_admin, require_operator, require_viewer
from ..models import AdminUser, Camera, IncidentReport, Person
from ..schemas import Page, ReportCreate, ReportOut
from ..services.report_service import delete_report_file, generate_report, load_report_file

router = APIRouter(prefix="/api/reports", tags=["reports"])


def report_out(report: IncidentReport) -> ReportOut:
    return ReportOut(
        id=report.id,
        title=report.title,
        created_at=report.created_at,
        created_by_username=report.creator.username if report.creator else None,
        record_count=report.record_count,
        status=report.status,
        filters=json.loads(report.filter_json),
        summary=json.loads(report.summary_json) if report.summary_json else None,
    )


@router.get("", response_model=Page[ReportOut])
def list_reports(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    _: AdminUser = Depends(require_viewer),
) -> Page[ReportOut]:
    query = db.query(IncidentReport).options(joinedload(IncidentReport.creator))
    total = query.count()
    rows = query.order_by(IncidentReport.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return Page(items=[report_out(r) for r in rows], total=total, page=page, page_size=page_size)


@router.post("", response_model=ReportOut, status_code=201)
def create_report(
    payload: ReportCreate, request: Request, db: Session = Depends(get_db), user: AdminUser = Depends(require_operator)
) -> ReportOut:
    start = payload.start if payload.start.tzinfo else payload.start.replace(tzinfo=timezone.utc)
    end = payload.end if payload.end.tzinfo else payload.end.replace(tzinfo=timezone.utc)
    if end <= start:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Report end time must be after the start time.")
    if (end - start).days > 366:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Report window cannot exceed 366 days.")
    person = None
    if payload.person_id:
        person = db.get(Person, payload.person_id)
    elif payload.roll_number:
        person = db.query(Person).filter(Person.roll_number == payload.roll_number.strip().upper()).one_or_none()
    if (payload.person_id or payload.roll_number) and person is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="No registered person matches the selected person/roll number.")
    camera_ids: list[str] = []
    for value in payload.camera_ids:
        camera = db.get(Camera, value) or db.query(Camera).filter(Camera.camera_code == value.upper()).one_or_none()
        if camera is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"Camera {value} not found.")
        camera_ids.append(camera.id)
    filters = {
        "start": start.astimezone(timezone.utc).isoformat(),
        "end": end.astimezone(timezone.utc).isoformat(),
        "person_id": person.id if person else None,
        "person_label": f"{person.full_name} ({person.roll_number})" if person else None,
        "camera_ids": camera_ids,
        "include_objects": payload.include_objects,
        "include_unknown": payload.include_unknown,
        "include_weapons": payload.include_weapons,
        "source_mode": payload.source_mode,
    }
    title = payload.title or (
        f"Sighting report - {person.full_name} ({person.roll_number})" if person else "Sighting and detection report"
    )
    report = IncidentReport(title=title[:200], created_by=user.id, filter_json=json.dumps(filters), status="generating")
    db.add(report)
    db.commit()
    try:
        generate_report(db, report, user.username)
    except Exception as exc:  # pragma: no cover - defensive
        report.status = "failed"
        db.commit()
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Report generation failed: {exc}") from exc
    record_audit(
        db,
        "report.generated",
        user=user,
        request=request,
        target_type="report",
        target_id=report.id,
        metadata={"filters": filters, "records": report.record_count},
    )
    db.refresh(report)
    return report_out(report)


@router.get("/{report_id}", response_model=ReportOut)
def get_report(report_id: str, db: Session = Depends(get_db), _: AdminUser = Depends(require_viewer)) -> ReportOut:
    report = db.get(IncidentReport, report_id)
    if report is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Report not found.")
    return report_out(report)


@router.get("/{report_id}/download")
def download_report(
    report_id: str,
    request: Request,
    format: str = Query(default="pdf", pattern="^(pdf|csv)$"),
    db: Session = Depends(get_db),
    user: AdminUser = Depends(require_operator),
) -> Response:
    report = db.get(IncidentReport, report_id)
    if report is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Report not found.")
    name = report.pdf_path if format == "pdf" else report.csv_path
    content = load_report_file(name, db)
    if content is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Report file is no longer available (it may have been removed by retention).")
    record_audit(db, "export.report_download", user=user, request=request, target_type="report", target_id=report.id, metadata={"format": format})
    stamp = report.created_at.strftime("%Y%m%d-%H%M")
    filename = f"rtvis-report-{stamp}-{report.id[:8]}.{format}"
    return Response(
        content=content,
        media_type="application/pdf" if format == "pdf" else "text/csv; charset=utf-8",
        headers={"Cache-Control": "no-store", "Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.delete("/{report_id}")
def delete_report(report_id: str, request: Request, db: Session = Depends(get_db), user: AdminUser = Depends(require_admin)) -> dict:
    report = db.get(IncidentReport, report_id)
    if report is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Report not found.")
    for name in (report.csv_path, report.pdf_path):
        delete_report_file(name, db)
    db.delete(report)
    db.commit()
    record_audit(db, "report.deleted", user=user, request=request, target_type="report", target_id=report_id)
    return {"deleted": True}
