"""Search by roll number/name/date/camera, movement history, review, reports and exports."""

from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta, timezone

from pypdf import PdfReader

from app.database import SessionLocal
from app.models import AuditLog, Sighting


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _person(client, headers, roll):
    items = client.get("/api/people", params={"q": roll}, headers=headers).json()["items"]
    return next(p for p in items if p["roll_number"] == roll)


def test_seed_creates_labelled_demo_data(client, viewer, demo_seeded):
    assert demo_seeded["people"] >= 2 and demo_seeded["cameras"] == 3 and demo_seeded["sightings"] > 0
    people = client.get("/api/people", params={"synthetic": True, "page_size": 50}, headers=viewer).json()
    rolls = {p["roll_number"] for p in people["items"]}
    assert {"DEMO0001", "DEMO0002"} <= rolls  # from data/samples/people_template.csv
    assert all(p["is_synthetic"] for p in people["items"])
    with SessionLocal() as db:
        modes = {m for (m,) in db.query(Sighting.source_mode).distinct()}
    assert modes <= {"demo", "live"} and "demo" in modes


def test_trace_by_roll_number_is_chronological(client, viewer, demo_seeded):
    response = client.get("/api/trace/search", params={"roll_number": "demo0001", "page_size": 200}, headers=viewer)
    assert response.status_code == 200
    body = response.json()
    assert body["total"] > 0
    items = body["items"]
    assert all(item["person"]["roll_number"] == "DEMO0001" for item in items)
    times = [item["first_seen_at"] for item in items]
    assert times == sorted(times)
    for item in items:
        assert item["camera"]["camera_code"] and item["track_key"]
        assert item["source_mode"] == "demo"
    descending = client.get("/api/trace/search", params={"roll_number": "DEMO0001", "order": "desc"}, headers=viewer).json()["items"]
    assert [i["first_seen_at"] for i in descending] == sorted([i["first_seen_at"] for i in descending], reverse=True)


def test_trace_filters_by_name_date_and_camera(client, viewer, demo_seeded):
    all_items = client.get("/api/trace/search", params={"roll_number": "DEMO0002", "page_size": 200}, headers=viewer).json()["items"]
    assert all_items
    target = all_items[len(all_items) // 2]
    camera_id = target["camera_id"]
    day = datetime.fromisoformat(target["first_seen_at"].replace("Z", "+00:00"))
    start, end = day.replace(hour=0, minute=0, second=0), day.replace(hour=23, minute=59, second=59)
    filtered = client.get(
        "/api/trace/search",
        params={"q": target["person"]["full_name"], "camera_id": camera_id, "start": _iso(start), "end": _iso(end), "page_size": 200},
        headers=viewer,
    ).json()
    assert filtered["total"] >= 1
    for item in filtered["items"]:
        assert item["camera_id"] == camera_id
        seen = datetime.fromisoformat(item["first_seen_at"].replace("Z", "+00:00"))
        assert start <= seen <= end
    assert target["id"] in {i["id"] for i in filtered["items"]}
    none = client.get("/api/trace/search", params={"roll_number": "NOPE-0000"}, headers=viewer).json()
    assert none["total"] == 0 and none["items"] == []
    unknown = client.get("/api/trace/search", params={"identity": "unknown", "page_size": 20}, headers=viewer).json()
    assert all(item["person_id"] is None for item in unknown["items"])
    bad = client.get("/api/trace/search", params={"start": "not-a-date"}, headers=viewer)
    assert bad.status_code == 422


def test_movement_history_timeline(client, viewer, demo_seeded):
    person = _person(client, viewer, "DEMO0001")
    timeline = client.get(f"/api/people/{person['id']}/timeline", headers=viewer).json()
    assert timeline["total"] == len(timeline["sightings"]) > 0
    assert "not visual re-identification" in timeline["notice"]
    steps = timeline["camera_sequence"]
    assert steps and all(s["camera_code"] for s in steps)
    assert [s["first_seen_at"] for s in steps] == sorted(s["first_seen_at"] for s in steps)
    assert sum(c["count"] for c in timeline["per_day"]) == timeline["total"]
    sighting = timeline["sightings"][0]
    events = client.get(f"/api/sightings/{sighting['id']}/events", headers=viewer)
    assert events.status_code == 200


def test_events_filters_and_detail(client, viewer, demo_seeded):
    objects = client.get("/api/events", params={"event_type": "object_detected", "page_size": 50}, headers=viewer).json()
    assert objects["total"] > 0
    assert all(e["event_type"] == "object_detected" and e["detection_class"] != "person" for e in objects["items"])
    classes = {c["class"] for c in client.get("/api/events/classes", headers=viewer).json()}
    assert classes & {"backpack", "laptop", "cell phone"}
    event = objects["items"][0]
    detail = client.get(f"/api/events/{event['id']}", headers=viewer).json()
    assert detail["id"] == event["id"] and "related_events" in detail
    assert client.get("/api/events/does-not-exist", headers=viewer).status_code == 404


def test_human_review_is_audited(client, operator, viewer, demo_seeded):
    sighting = client.get("/api/trace/search", params={"roll_number": "DEMO0002", "page_size": 1}, headers=viewer).json()["items"][0]
    denied = client.post(f"/api/sightings/{sighting['id']}/review", json={"status": "verified"}, headers=viewer)
    assert denied.status_code == 403
    reviewed = client.post(
        f"/api/sightings/{sighting['id']}/review", json={"status": "verified", "note": "Checked against gate log"}, headers=operator
    )
    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.json()["human_review_status"] == "verified"
    invalid = client.post(f"/api/sightings/{sighting['id']}/review", json={"status": "guilty"}, headers=operator)
    assert invalid.status_code == 422
    with SessionLocal() as db:
        assert db.query(AuditLog).filter(AuditLog.action == "sighting.reviewed", AuditLog.target_id == sighting["id"]).count() >= 1


def test_dashboard_counts(client, viewer, demo_seeded):
    dashboard = client.get("/api/dashboard", params={"hours": 168}, headers=viewer).json()
    assert dashboard["people"]["total"] >= 8
    assert dashboard["cameras"]["total"] >= 3
    assert dashboard["events_total"] > 0
    assert dashboard["window"]["counts"]["demo"]  # demo data is reported separately from live
    assert isinstance(dashboard["series"], list) and dashboard["series"]
    assert dashboard["recent_audit"]


def test_report_generation_pdf_and_csv(client, operator, viewer, demo_seeded):
    person = _person(client, viewer, "DEMO0001")
    now = datetime.now(timezone.utc)
    payload = {"start": _iso(now - timedelta(days=8)), "end": _iso(now), "person_id": person["id"], "title": "Gate audit"}
    created = client.post("/api/reports", json=payload, headers=operator)
    assert created.status_code == 201, created.text
    report = created.json()
    assert report["status"] == "ready" and report["record_count"] > 0
    assert report["summary"]["contains_demo_data"] is True
    assert report["filters"]["person_label"].startswith("Demo Person 01")

    pdf = client.get(f"/api/reports/{report['id']}/download", params={"format": "pdf"}, headers=operator)
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf"
    text = " ".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(pdf.content)).pages)
    assert "Human verification required" in text
    assert "DEMO DATA" in text
    assert "Generated" in text and "DEMO0001" in text
    # Filter criteria are printed: title, time window, person and cameras.
    assert "Gate audit" in text and "Filter criteria" in text
    assert "Time window (UTC)" in text and "All cameras" in text

    csv_response = client.get(f"/api/reports/{report['id']}/download", params={"format": "csv"}, headers=operator)
    assert csv_response.status_code == 200 and "text/csv" in csv_response.headers["content-type"]
    rows = list(csv.reader(io.StringIO(csv_response.text)))
    flat = "\n".join(",".join(r) for r in rows)
    assert "human" in flat.lower() and "DEMO0001" in flat

    viewer_download = client.get(f"/api/reports/{report['id']}/download", params={"format": "pdf"}, headers=viewer)
    assert viewer_download.status_code == 403
    with SessionLocal() as db:
        actions = {a for (a,) in db.query(AuditLog.action).filter(AuditLog.target_id == report["id"])}
    assert {"report.generated", "export.report_download"} <= actions


def test_report_validation(client, operator):
    now = datetime.now(timezone.utc)
    reversed_range = client.post("/api/reports", json={"start": _iso(now), "end": _iso(now - timedelta(days=1))}, headers=operator)
    assert reversed_range.status_code in {400, 422}
    unknown_person = client.post(
        "/api/reports", json={"start": _iso(now - timedelta(days=1)), "end": _iso(now), "roll_number": "NOBODY-1"}, headers=operator
    )
    assert unknown_person.status_code in {404, 422}


def test_trace_csv_export(client, operator, demo_seeded):
    def export(params):
        response = client.get("/api/trace/export.csv", params=params, headers=operator)
        assert response.status_code == 200
        assert "attachment" in response.headers.get("content-disposition", "")
        rows = list(csv.reader(io.StringIO(response.text.lstrip("\ufeff"))))
        header_at = next(i for i, r in enumerate(rows) if r[:2] == ["sighting_id", "first_seen_utc"])
        assert any(r and r[0] == "Filters" for r in rows[:header_at])  # applied filters are recorded in the file
        header = rows[header_at]
        return [dict(zip(header, r)) for r in rows[header_at + 1 :] if r]

    # The export contains exactly the records the same search returns, and nothing else.
    records = export({"roll_number": "DEMO0002"})
    expected = client.get("/api/trace/search", params={"roll_number": "DEMO0002", "page_size": 200}, headers=operator).json()
    assert records and len(records) == expected["total"]
    assert {r["sighting_id"] for r in records} == {i["id"] for i in expected["items"]}
    assert all(r["roll_number"] == "DEMO0002" and r["source_mode"] == "DEMO DATA" for r in records)
    # A combined person + camera filter narrows the file accordingly.
    first = expected["items"][0]
    narrowed = export({"roll_number": "DEMO0002", "camera_id": first["camera_id"]})
    assert narrowed and len(narrowed) <= len(records)
    assert all(r["roll_number"] == "DEMO0002" and r["camera_code"] == first["camera"]["camera_code"] for r in narrowed)
    with SessionLocal() as db:
        assert db.query(AuditLog).filter(AuditLog.action == "export.trace_csv").count() >= 1


def test_audit_filters(client, operator, demo_seeded):
    page = client.get("/api/audit", params={"action": "auth.", "page_size": 50}, headers=operator).json()
    assert page["total"] > 0 and all(item["action"].startswith("auth.") for item in page["items"])
    actions = client.get("/api/audit/actions", headers=operator).json()
    assert "demo.seeded" in actions
