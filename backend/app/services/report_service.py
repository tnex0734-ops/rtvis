"""ReportService: compile filtered incident summaries and export CSV/PDF."""

from __future__ import annotations

import csv
import io
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Camera, DetectionEvent, IncidentReport, Person, Sighting
from ..security import decrypt_bytes, encrypt_bytes
from . import blobstore
from .query_service import TRACK_SCOPE_NOTICE, search_events, search_sightings

HUMAN_REVIEW_NOTICE = (
    "AI detections and face matches are advisory. Similarity scores are not probabilities of identity. "
    "Every record in this report must be verified by an authorized human before any decision or action. "
    "This report makes no determination of intent, guilt or wrongdoing."
)

SIGHTING_COLUMNS = [
    "sighting_id",
    "first_seen_utc",
    "last_seen_utc",
    "exited_utc",
    "camera_code",
    "camera_name",
    "track_id",
    "identity_status",
    "person_name",
    "roll_number",
    "detection_confidence",
    "face_match_similarity",
    "source_mode",
    "human_review_status",
]

EVENT_COLUMNS = [
    "event_id",
    "event_time_utc",
    "event_type",
    "camera_code",
    "track_id",
    "detection_class",
    "detection_confidence",
    "person_name",
    "roll_number",
    "face_match_similarity",
    "source_mode",
    "human_review_status",
]


def _iso(value: datetime | None) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S") if value else ""


def _fmt(value: float | None) -> str:
    return f"{value:.3f}" if value is not None else ""


def sighting_row(s: Sighting) -> dict[str, Any]:
    return {
        "sighting_id": s.id,
        "first_seen_utc": _iso(s.first_seen_at),
        "last_seen_utc": _iso(s.last_seen_at),
        "exited_utc": _iso(s.exited_at),
        "camera_code": s.camera.camera_code if s.camera else "",
        "camera_name": s.camera.name if s.camera else "",
        "track_id": s.track_key,
        "identity_status": "AI match" if s.person_id else "Unknown",
        "person_name": s.person.full_name if s.person else "Unknown",
        "roll_number": s.person.roll_number if s.person else "",
        "detection_confidence": _fmt(s.detection_confidence),
        "face_match_similarity": _fmt(s.face_match_confidence),
        "source_mode": "DEMO DATA" if s.source_mode == "demo" else "live",
        "human_review_status": s.human_review_status,
    }


def event_row(e: DetectionEvent) -> dict[str, Any]:
    return {
        "event_id": e.id,
        "event_time_utc": _iso(e.event_time),
        "event_type": e.event_type,
        "camera_code": e.camera.camera_code if e.camera else "",
        "track_id": e.track_id or "",
        "detection_class": e.detection_class or "",
        "detection_confidence": _fmt(e.detection_confidence),
        "person_name": e.person.full_name if e.person else "",
        "roll_number": e.person.roll_number if e.person else "",
        "face_match_similarity": _fmt(e.face_match_confidence),
        "source_mode": "DEMO DATA" if e.source_mode == "demo" else "live",
        "human_review_status": e.human_review_status,
    }


def rows_to_csv(columns: list[str], rows: list[dict[str, Any]], preamble: list[list[str]] | None = None) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    for line in preamble or []:
        writer.writerow(line)
    if preamble:
        writer.writerow([])
    writer.writerow(columns)
    for row in rows:
        writer.writerow([row.get(c, "") for c in columns])
    return buffer.getvalue().encode("utf-8-sig")


def compile_report(db: Session, filters: dict[str, Any]) -> dict[str, Any]:
    start = datetime.fromisoformat(filters["start"])
    end = datetime.fromisoformat(filters["end"])
    camera_ids = filters.get("camera_ids") or None
    person_id = filters.get("person_id")
    mode = filters.get("source_mode")
    source_mode = mode if mode in {"live", "demo"} else None
    sightings, _ = search_sightings(
        db,
        person_id=person_id,
        camera_ids=camera_ids,
        start=start,
        end=end,
        identity=None if filters.get("include_unknown", True) else "known",
        source_mode=source_mode,
        order="asc",
        page=1,
        page_size=20000,
    )
    event_types = ["face_recognized", "face_unknown", "track_entered", "track_exited"]
    if filters.get("include_objects", True) and not person_id:
        event_types.append("object_detected")
    if filters.get("include_weapons", True) and not person_id:
        # Weapon-class alerts describe objects, never a person, so they are excluded from
        # person-specific reports by design.
        event_types.append("weapon_detected")
    events, _ = search_events(
        db,
        person_id=person_id,
        camera_ids=camera_ids,
        start=start,
        end=end,
        event_types=event_types,
        source_mode=source_mode,
        order="asc",
        page=1,
        page_size=50000,
    )
    if not filters.get("include_unknown", True):
        events = [e for e in events if e.event_type != "face_unknown"]
    recognized = [s for s in sightings if s.person_id]
    unknown = [s for s in sightings if not s.person_id]
    objects = Counter(e.detection_class for e in events if e.event_type == "object_detected")
    weapon_events = [e for e in events if e.event_type == "weapon_detected"]
    weapons = Counter(e.detection_class for e in weapon_events)
    weapon_review = Counter(e.human_review_status for e in weapon_events)
    per_camera = Counter(s.camera.camera_code if s.camera else "?" for s in sightings)
    per_person = Counter((s.person.full_name, s.person.roll_number) for s in recognized if s.person)
    similarities = [s.face_match_confidence for s in recognized if s.face_match_confidence is not None]
    modes = Counter(s.source_mode for s in sightings) + Counter(e.source_mode for e in events)
    summary = {
        "sightings": len(sightings),
        "recognized_sightings": len(recognized),
        "unknown_sightings": len(unknown),
        "events": len(events),
        "object_detections": dict(objects.most_common()),
        "weapon_alerts": {
            "total": len(weapon_events),
            "by_class": dict(weapons.most_common()),
            "confirmed": weapon_review.get("verified", 0),
            "false_alarm": weapon_review.get("rejected", 0),
            "unreviewed": weapon_review.get("unreviewed", 0),
        },
        "per_camera": dict(per_camera.most_common()),
        "per_person": [{"name": n, "roll_number": r, "sightings": c} for (n, r), c in per_person.most_common(25)],
        "similarity": {
            "min": round(min(similarities), 3) if similarities else None,
            "max": round(max(similarities), 3) if similarities else None,
            "mean": round(sum(similarities) / len(similarities), 3) if similarities else None,
        },
        "verified": sum(1 for s in sightings if s.human_review_status == "verified"),
        "rejected": sum(1 for s in sightings if s.human_review_status == "rejected"),
        "contains_demo_data": modes.get("demo", 0) > 0,
        "contains_live_data": modes.get("live", 0) > 0,
        "first_record": _iso(sightings[0].first_seen_at) if sightings else None,
        "last_record": _iso(sightings[-1].first_seen_at) if sightings else None,
    }
    return {"sightings": sightings, "events": events, "summary": summary}


def describe_filters(db: Session, filters: dict[str, Any]) -> list[tuple[str, str]]:
    items = [
        ("Time window (UTC)", f"{_iso(datetime.fromisoformat(filters['start']))}  to  {_iso(datetime.fromisoformat(filters['end']))}"),
    ]
    if filters.get("person_id"):
        person = db.get(Person, filters["person_id"])
        items.append(("Person", f"{person.full_name} ({person.roll_number})" if person else filters["person_id"]))
    else:
        items.append(("Person", "All (recognized and Unknown)" if filters.get("include_unknown", True) else "Recognized only"))
    if filters.get("camera_ids"):
        cameras = db.query(Camera).filter(Camera.id.in_(filters["camera_ids"])).all()
        items.append(("Cameras", ", ".join(c.camera_code for c in cameras) or "-"))
    else:
        items.append(("Cameras", "All cameras"))
    items.append(("Source mode", {"all": "Live and demo", "live": "Live only", "demo": "Demo only"}.get(filters.get("source_mode", "all"), "all")))
    items.append(("Object detections", "Included" if filters.get("include_objects", True) and not filters.get("person_id") else "Excluded"))
    items.append(
        (
            "Weapon-class alerts",
            "Included" if filters.get("include_weapons", True) and not filters.get("person_id") else "Excluded",
        )
    )
    return items


def build_pdf(
    title: str, generated_by: str, generated_at: datetime, criteria: list[tuple[str, str]], data: dict[str, Any]
) -> bytes:
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title=title,
        author="RTVIS",
    )
    styles = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=styles["Heading1"], fontSize=17, spaceAfter=4, textColor=colors.HexColor("#111827"))
    h2 = ParagraphStyle("h2", parent=styles["Heading2"], fontSize=12, spaceBefore=10, spaceAfter=4, textColor=colors.HexColor("#111827"))
    body = ParagraphStyle("body", parent=styles["BodyText"], fontSize=8.5, leading=11)
    small = ParagraphStyle("small", parent=body, fontSize=7.5, leading=9.5, textColor=colors.HexColor("#374151"))
    notice = ParagraphStyle("notice", parent=body, fontSize=8.5, leading=11, textColor=colors.HexColor("#7c2d12"))
    summary = data["summary"]
    story: list[Any] = [
        Paragraph("RTVIS - Real Time Visual Intelligence System", small),
        Paragraph(title, h1),
        Paragraph(
            f"Generated {generated_at.astimezone(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')} UTC by {generated_by}", small
        ),
        Spacer(1, 6),
        Table(
            [[Paragraph("<b>Human verification required.</b> " + HUMAN_REVIEW_NOTICE, notice)]],
            colWidths=[doc.width],
            style=TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#fff7ed")),
                    ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#fdba74")),
                    ("LEFTPADDING", (0, 0), (-1, -1), 8),
                    ("TOPPADDING", (0, 0), (-1, -1), 6),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ]
            ),
        ),
    ]
    if summary.get("contains_demo_data"):
        story += [
            Spacer(1, 4),
            Table(
                [[Paragraph("<b>DEMO DATA.</b> This report contains synthetic demo records that are not real camera detections.", notice)]],
                colWidths=[doc.width],
                style=TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#fef3c7")),
                        ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#f59e0b")),
                        ("LEFTPADDING", (0, 0), (-1, -1), 8),
                    ]
                ),
            ),
        ]
    story.append(Paragraph("Filter criteria", h2))
    story.append(
        Table(
            [[Paragraph(f"<b>{k}</b>", body), Paragraph(v, body)] for k, v in criteria],
            colWidths=[45 * mm, doc.width - 45 * mm],
            style=TableStyle([("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#d1d5db")), ("VALIGN", (0, 0), (-1, -1), "TOP")]),
        )
    )
    story.append(Paragraph("Summary", h2))
    sim = summary["similarity"]
    summary_rows = [
        ["Sightings", str(summary["sightings"]), "Recognized (AI match)", str(summary["recognized_sightings"])],
        ["Unknown", str(summary["unknown_sightings"]), "Events", str(summary["events"])],
        [
            "Face similarity (min / mean / max)",
            " / ".join("-" if sim[k] is None else f"{sim[k]:.3f}" for k in ("min", "mean", "max")),
            "Human verified / rejected",
            f"{summary['verified']} / {summary['rejected']}",
        ],
        [
            "Objects",
            ", ".join(f"{k}: {v}" for k, v in summary["object_detections"].items()) or "-",
            "Per camera",
            ", ".join(f"{k}: {v}" for k, v in summary["per_camera"].items()) or "-",
        ],
        [
            "Weapon-class alerts",
            ", ".join(f"{k}: {v}" for k, v in summary.get("weapon_alerts", {}).get("by_class", {}).items()) or "-",
            "Alerts confirmed / false alarm",
            f"{summary.get('weapon_alerts', {}).get('confirmed', 0)} / {summary.get('weapon_alerts', {}).get('false_alarm', 0)}",
        ],
    ]
    story.append(
        Table(
            [[Paragraph(str(c), body) for c in row] for row in summary_rows],
            colWidths=[50 * mm, doc.width / 2 - 50 * mm, 50 * mm, doc.width / 2 - 50 * mm],
            style=TableStyle(
                [
                    ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#d1d5db")),
                    ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#f3f4f6")),
                    ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#f3f4f6")),
                ]
            ),
        )
    )
    if summary["per_person"]:
        story.append(Paragraph("Identities with AI matches", h2))
        rows = [["Name", "Roll number", "Sightings"]] + [[p["name"], p["roll_number"], str(p["sightings"])] for p in summary["per_person"]]
        story.append(_grid(rows, [90 * mm, 50 * mm, 30 * mm], body))
    story.append(Paragraph("Sighting timeline (chronological, UTC)", h2))
    sightings = data["sightings"]
    rows = [["First seen", "Last seen", "Camera", "Track ID", "Identity", "Roll no.", "Det. conf.", "Face sim.", "Mode", "Review"]]
    for s in sightings[:1500]:
        r = sighting_row(s)
        rows.append(
            [
                r["first_seen_utc"],
                r["last_seen_utc"],
                r["camera_code"],
                r["track_id"],
                r["person_name"],
                r["roll_number"],
                r["detection_confidence"],
                r["face_match_similarity"],
                r["source_mode"],
                r["human_review_status"],
            ]
        )
    if len(rows) == 1:
        story.append(Paragraph("No sightings match these criteria.", body))
    else:
        story.append(_grid(rows, [30 * mm, 30 * mm, 22 * mm, 42 * mm, 38 * mm, 22 * mm, 17 * mm, 17 * mm, 20 * mm, 22 * mm], small, repeat=True))
        if len(sightings) > 1500:
            story.append(Paragraph(f"Showing first 1500 of {len(sightings)} sightings; see CSV export for the complete list.", small))
    weapon_events = [e for e in data["events"] if e.event_type == "weapon_detected"]
    if weapon_events:
        story.append(Paragraph("Weapon-class alerts", h2))
        info = summary.get("weapon_alerts", {})
        story.append(
            Paragraph(
                "Possible weapon-class objects reported by an AI model. These are advisory: they describe an object "
                "in a frame, make no determination about any person, and must be verified by a human. "
                f"Review status: {info.get('confirmed', 0)} confirmed, {info.get('false_alarm', 0)} false alarm, "
                f"{info.get('unreviewed', 0)} not yet reviewed.",
                small,
            )
        )
        rows = [["Time", "Camera", "Class", "Confidence", "Review", "Mode"]]
        for e in weapon_events[:500]:
            r = event_row(e)
            review = {"verified": "Confirmed", "rejected": "False alarm"}.get(r["human_review_status"], "Not reviewed")
            rows.append([r["event_time_utc"], r["camera_code"], r["detection_class"], r["detection_confidence"], review, r["source_mode"]])
        story.append(_grid(rows, [34 * mm, 24 * mm, 40 * mm, 22 * mm, 28 * mm, 22 * mm], small, repeat=True))
    objects = [e for e in data["events"] if e.event_type == "object_detected"]
    if objects:
        story.append(Paragraph("Object detections", h2))
        story.append(Paragraph("Object detections are listed independently; no ownership or association with a person is inferred.", small))
        rows = [["Time", "Camera", "Track ID", "Class", "Confidence", "Mode"]]
        for e in objects[:800]:
            r = event_row(e)
            rows.append([r["event_time_utc"], r["camera_code"], r["track_id"], r["detection_class"], r["detection_confidence"], r["source_mode"]])
        story.append(_grid(rows, [34 * mm, 24 * mm, 50 * mm, 30 * mm, 22 * mm, 22 * mm], small, repeat=True))
    story.append(Spacer(1, 8))
    story.append(Paragraph(TRACK_SCOPE_NOTICE, small))

    def _footer(canvas, document):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor("#6b7280"))
        canvas.drawString(14 * mm, 8 * mm, "RTVIS incident report - AI output requires human verification - Confidential")
        canvas.drawRightString(document.pagesize[0] - 14 * mm, 8 * mm, f"Page {document.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return buffer.getvalue()


def _grid(rows: list[list[str]], widths, style: ParagraphStyle, repeat: bool = False) -> Table:
    table = Table([[Paragraph(str(c), style) for c in row] for row in rows], colWidths=widths, repeatRows=1 if repeat else 0)
    table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#d1d5db")),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#111827")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f9fafb")]),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    return table


def reports_dir() -> Path:
    """Folder used by earlier versions for plaintext exports (read for compatibility)."""
    return get_settings().subdir("reports")


def store_report_file(name: str, data: bytes, db: Session) -> None:
    """Encrypt an export and store it in the database (survives container restarts)."""
    blobstore.put("report", name, encrypt_bytes(data), db=db)


def load_report_file(name: str | None, db: Session) -> bytes | None:
    """Return the decrypted export, falling back to a legacy plaintext file on disk."""
    if not blobstore.valid_name(name):
        return None
    token = blobstore.get("report", name, db=db)
    if token is not None:
        return decrypt_bytes(token)
    legacy = reports_dir() / name
    return legacy.read_bytes() if legacy.is_file() else None


def delete_report_file(name: str | None, db: Session) -> bool:
    if not blobstore.valid_name(name):
        return False
    removed = blobstore.remove("report", name, db=db)
    try:
        (reports_dir() / name).unlink()
        removed = True
    except FileNotFoundError:
        pass
    return removed


def generate_report(db: Session, report: IncidentReport, generated_by: str) -> IncidentReport:
    filters = json.loads(report.filter_json)
    data = compile_report(db, filters)
    criteria = describe_filters(db, filters)
    generated_at = report.created_at or datetime.now(timezone.utc)
    preamble = [
        ["RTVIS incident report", report.title],
        ["Generated (UTC)", _iso(generated_at)],
        ["Generated by", generated_by],
        *[[k, v] for k, v in criteria],
        ["Notice", HUMAN_REVIEW_NOTICE],
    ]
    if data["summary"]["contains_demo_data"]:
        preamble.append(["DEMO DATA", "Contains synthetic demo records that are not real camera detections."])
    sightings_csv = rows_to_csv(SIGHTING_COLUMNS, [sighting_row(s) for s in data["sightings"]], preamble)
    events_csv = rows_to_csv(EVENT_COLUMNS, [event_row(e) for e in data["events"]])
    csv_bytes = sightings_csv + b"\r\n" + "Events".encode() + b"\r\n" + events_csv.replace(b"\xef\xbb\xbf", b"")
    pdf_bytes = build_pdf(report.title, generated_by, generated_at, criteria, data)
    csv_name, pdf_name = f"{report.id}.csv", f"{report.id}.pdf"
    store_report_file(csv_name, csv_bytes, db)
    store_report_file(pdf_name, pdf_bytes, db)
    report.csv_path = csv_name
    report.pdf_path = pdf_name
    report.record_count = data["summary"]["sightings"] + data["summary"]["events"]
    report.summary_json = json.dumps(data["summary"])
    report.status = "ready"
    db.commit()
    return report
