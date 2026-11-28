"""Seed clearly labelled synthetic demo data (identities, cameras and historical events).

All seeded people use the DEMO roll-number prefix and ``is_synthetic=True``; all seeded
events use ``source_mode='demo'`` and ``metadata.synthetic_seed=true``. No face images or
embeddings are created for synthetic people.
"""

from __future__ import annotations

import csv
import json
import random
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import cast

from sqlalchemy import Table, insert
from sqlalchemy.orm import Session

from ..config import PROJECT_DIR
from ..models import Camera, DetectionEvent, Person, Sighting, TrackingSession, new_id
from ..security import encrypt_text

SAMPLE_CSV = PROJECT_DIR / "data" / "samples" / "people_template.csv"

EXTRA_PEOPLE = [
    ("Demo Person 03", "DEMO0003", "ECE"),
    ("Demo Person 04", "DEMO0004", "ME"),
    ("Demo Person 05", "DEMO0005", "CSE"),
    ("Demo Person 06", "DEMO0006", "Civil"),
    ("Demo Person 07", "DEMO0007", "IT"),
    ("Demo Person 08", "DEMO0008", "ECE"),
]

DEMO_CAMERAS = [
    ("DEMO-CAM-01", "Main entrance (demo)", "Block A - Gate"),
    ("DEMO-CAM-02", "Library corridor (demo)", "Block B - Level 1"),
    ("DEMO-CAM-03", "Lab wing (demo)", "Block C - Level 2"),
]


def load_people_template(path: Path = SAMPLE_CSV) -> list[tuple[str, str, str, str]]:
    rows: list[tuple[str, str, str, str]] = []
    if path.exists():
        with path.open(newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                rows.append(
                    (
                        row["full_name"].strip(),
                        row["roll_number"].strip().upper(),
                        (row.get("department") or "").strip(),
                        (row.get("authorization_status") or "pending").strip(),
                    )
                )
    return rows


def seed_demo(db: Session, *, days: int = 7, seed: int = 7, with_history: bool = True) -> dict[str, int]:
    """Create the demo identities, cameras and (optionally) a week of history.

    History rows are written with three batched INSERTs (tracking sessions, sightings, events,
    in foreign-key order) using pre-assigned IDs, instead of one round trip per row. On a hosted
    database a round trip can cost hundreds of milliseconds, which made a row-by-row seed take
    minutes; the batched seed issues a small, constant number of statements.
    """
    rng = random.Random(seed)
    template = load_people_template() + [(n, r, d, "authorized") for n, r, d in EXTRA_PEOPLE]
    wanted = [row for row in template if row[1].startswith("DEMO")]  # never seed non-synthetic identities
    existing_people = {
        p.roll_number: p for p in db.query(Person).filter(Person.roll_number.in_([row[1] for row in wanted])).all()
    }
    people: list[Person] = []
    for full_name, roll, department, status in wanted:
        person = existing_people.get(roll)
        if person is None:
            person = Person(
                id=new_id(),
                full_name=full_name,
                roll_number=roll,
                department=department or None,
                authorization_status=status if status in {"pending", "authorized", "revoked"} else "pending",
                notice_provided=True,
                consent_reference="SYNTHETIC-DEMO-RECORD",
                consent_recorded_at=datetime.now(timezone.utc),
                is_synthetic=True,
                notes="Synthetic demo identity. No face images or templates exist for this record.",
            )
            db.add(person)
            existing_people[roll] = person
        people.append(person)
    existing_cameras = {
        c.camera_code: c
        for c in db.query(Camera).filter(Camera.camera_code.in_([code for code, _, _ in DEMO_CAMERAS])).all()
    }
    cameras: list[Camera] = []
    for code, name, location in DEMO_CAMERAS:
        camera = existing_cameras.get(code)
        if camera is None:
            camera = Camera(
                id=new_id(),
                camera_code=code,
                name=name,
                location_label=location,
                source_type="demo",
                source_uri_encrypted=encrypt_text("demo://synthetic"),
                source_display="Synthetic footage generator",
                enabled=True,
                is_demo=True,
                status="offline",
            )
            db.add(camera)
        cameras.append(camera)
    db.flush()
    created = {"people": len(people), "cameras": len(cameras), "sightings": 0, "events": 0}
    if not with_history:
        db.commit()
        return created
    if db.query(Sighting).filter(Sighting.source_mode == "demo").count() > 0:
        db.commit()
        return created
    now = datetime.now(timezone.utc)
    objects = ["laptop", "backpack", "cell phone", "laptop", "backpack", "book"]
    authorized = [p for p in people if p.authorization_status == "authorized"]
    session_rows: list[dict] = []
    sighting_rows: list[dict] = []
    event_rows: list[dict] = []
    for day in range(days, -1, -1):
        base = (now - timedelta(days=day)).replace(hour=7, minute=30, second=0, microsecond=0)
        visits = rng.randint(14, 26)
        for _ in range(visits):
            start = base + timedelta(minutes=rng.randint(0, 11 * 60))
            if start > now - timedelta(minutes=5):
                continue
            known = rng.random() < 0.68 and authorized
            person = rng.choice(authorized) if known else None
            route = rng.sample(cameras, k=rng.randint(1, len(cameras))) if person else [rng.choice(cameras)]
            cursor = start
            for camera in route:
                run_id = "seed" + secrets.token_hex(1)
                track_number = rng.randint(1, 400)
                track_key = f"{camera.camera_code}:{run_id}:{track_number}"
                duration = rng.randint(6, 95)
                exit_time = cursor + timedelta(seconds=duration)
                det_conf = round(rng.uniform(0.62, 0.93), 3)
                similarity = round(rng.uniform(0.52, 0.81), 3) if person else None
                session_id = new_id()
                sighting_id = new_id()
                session_rows.append(
                    dict(
                        id=session_id,
                        camera_id=camera.id,
                        run_id=run_id,
                        track_key=track_key,
                        tracker_track_id=track_number,
                        object_class="person",
                        source_mode="demo",
                        first_seen_at=cursor,
                        last_seen_at=exit_time,
                        ended_at=exit_time,
                        frames_seen=duration * 8,
                        max_confidence=det_conf,
                        person_id=person.id if person else None,
                        identity_confidence=similarity,
                        identity_matched_at=cursor + timedelta(seconds=2) if person else None,
                        status="ended",
                    )
                )
                sighting_rows.append(
                    dict(
                        id=sighting_id,
                        person_id=person.id if person else None,
                        camera_id=camera.id,
                        tracking_session_id=session_id,
                        track_key=track_key,
                        identity_status="recognized" if person else "unknown",
                        first_seen_at=cursor,
                        last_seen_at=exit_time,
                        exited_at=exit_time,
                        detection_confidence=det_conf,
                        face_match_confidence=similarity,
                        matched_at=cursor + timedelta(seconds=2) if person else None,
                        source_mode="demo",
                    )
                )
                meta = json.dumps({"synthetic_seed": True, "model": "demo-script (not a model)"})
                common = dict(
                    camera_id=camera.id,
                    track_id=track_key,
                    tracking_session_id=session_id,
                    sighting_id=sighting_id,
                    detection_class="person",
                    detection_confidence=det_conf,
                    source_mode="demo",
                    metadata_json=meta,
                )
                event_rows.append(_event_row(event_time=cursor, event_type="track_entered", **common))
                if person:
                    event_rows.append(
                        _event_row(
                            event_time=cursor + timedelta(seconds=2),
                            event_type="face_recognized",
                            person_id=person.id,
                            face_match_confidence=similarity,
                            **common,
                        )
                    )
                else:
                    event_rows.append(
                        _event_row(event_time=cursor + timedelta(seconds=3), event_type="face_unknown", **common)
                    )
                event_rows.append(
                    _event_row(
                        event_time=exit_time,
                        event_type="track_exited",
                        person_id=person.id if person else None,
                        face_match_confidence=similarity,
                        **common,
                    )
                )
                created["events"] += 3
                created["sightings"] += 1
                if rng.random() < 0.45:
                    obj = rng.choice(objects)
                    obj_track = f"{camera.camera_code}:{run_id}:{track_number + 1000}"
                    event_rows.append(
                        _event_row(
                            camera_id=camera.id,
                            event_time=cursor + timedelta(seconds=1),
                            event_type="object_detected",
                            track_id=obj_track,
                            detection_class=obj,
                            detection_confidence=round(rng.uniform(0.45, 0.88), 3),
                            source_mode="demo",
                            metadata_json=meta,
                        )
                    )
                    created["events"] += 1
                cursor = exit_time + timedelta(seconds=rng.randint(40, 600))
    created["weapon_alerts"] = 0
    window_start = now - timedelta(days=days)
    for camera in cameras:
        alerts = _weapon_alert_rows(camera, rng, window_start, now)
        event_rows.extend(alerts)
        created["weapon_alerts"] += len(alerts)
    # Foreign-key order: sessions, then the sightings that reference them, then events.
    # Core INSERTs on the tables (not ORM bulk inserts, which omit None values and split the
    # rows into many small batches) so each table is written with one executemany.
    for model, rows in ((TrackingSession, session_rows), (Sighting, sighting_rows), (DetectionEvent, event_rows)):
        if rows:
            db.execute(insert(cast(Table, model.__table__)), rows)
    db.commit()
    return created


_EVENT_COLUMNS = (
    "camera_id",
    "event_time",
    "event_type",
    "track_id",
    "tracking_session_id",
    "sighting_id",
    "detection_class",
    "detection_confidence",
    "person_id",
    "face_match_confidence",
    "bbox_json",
    "source_mode",
    "metadata_json",
    "reviewed_at",
    "review_note",
)


def _event_row(**values) -> dict:
    """One ``detection_events`` row with a uniform set of keys, so the rows batch into one INSERT."""
    unknown = set(values) - set(_EVENT_COLUMNS) - {"human_review_status"}
    if unknown:
        raise ValueError(f"unexpected event columns: {sorted(unknown)}")
    row: dict[str, object] = {column: None for column in _EVENT_COLUMNS}
    row.update(values)
    row["id"] = new_id()
    row["human_review_status"] = values.get("human_review_status") or "unreviewed"
    return row


DEMO_WEAPON_CLASSES = [("knife", "Knife", "bladed"), ("kitchen knife", "Kitchen knife", "bladed"), ("handgun", "Handgun", "firearm")]


def _weapon_alert_rows(camera: Camera, rng: random.Random, start: datetime, end: datetime) -> list[dict]:
    """A few synthetic weapon-class alerts per demo camera so the review workflow can be tried.

    Clearly labelled DEMO DATA (``synthetic_seed``); some are pre-reviewed as confirmed or false
    alarm to show both outcomes. They are object records only: no person is ever attached.
    """
    from ..vision.weapons import ADVISORY

    rows: list[dict] = []
    count = rng.randint(1, 2)
    for index in range(count):
        span = max(7200, int((end - start).total_seconds()) - 3600)
        when = start + timedelta(seconds=rng.randint(3600, span))
        key, label, family = rng.choice(DEMO_WEAPON_CLASSES)
        review = rng.choice(["unreviewed", "unreviewed", "verified", "rejected"])
        x1, y1 = rng.randint(80, 700), rng.randint(120, 380)
        rows.append(
            _event_row(
                camera_id=camera.id,
                event_time=when,
                event_type="weapon_detected",
                track_id=f"{camera.camera_code}:seed:w{index + 1}",
                detection_class=key,
                detection_confidence=round(rng.uniform(0.42, 0.83), 3),
                bbox_json=json.dumps([x1, y1, x1 + rng.randint(60, 140), y1 + rng.randint(18, 60)]),
                source_mode="demo",
                human_review_status=review,
                reviewed_at=when + timedelta(minutes=rng.randint(2, 40)) if review != "unreviewed" else None,
                review_note=(
                    "DEMO: example review - object confirmed on footage." if review == "verified"
                    else "DEMO: example review - false alarm (everyday object)." if review == "rejected"
                    else None
                ),
                metadata_json=json.dumps(
                    {
                        "synthetic_seed": True,
                        "synthetic": True,
                        "model": "demo-script (not a model)",
                        "model_source": "demo-script",
                        "label": label,
                        "family": family,
                        "hits": 2,
                        "advisory": ADVISORY,
                        "note": "DEMO DATA: seeded example alert, not model output.",
                    }
                ),
            )
        )
    return rows


def clear_demo(db: Session) -> dict[str, int]:
    from .retention import delete_person_data

    stats = {"events": 0, "sightings": 0, "people": 0, "cameras": 0}
    stats["events"] = db.query(DetectionEvent).filter(DetectionEvent.source_mode == "demo").delete(synchronize_session=False)
    stats["sightings"] = db.query(Sighting).filter(Sighting.source_mode == "demo").delete(synchronize_session=False)
    db.query(TrackingSession).filter(TrackingSession.source_mode == "demo").delete(synchronize_session=False)
    db.commit()
    for person in db.query(Person).filter(Person.is_synthetic.is_(True)).all():
        delete_person_data(db, person, delete_history=True)
        stats["people"] += 1
    for camera in db.query(Camera).filter(Camera.is_demo.is_(True)).all():
        db.delete(camera)
        stats["cameras"] += 1
    db.commit()
    return stats
