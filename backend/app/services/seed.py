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

from sqlalchemy.orm import Session

from ..config import PROJECT_DIR
from ..models import Camera, DetectionEvent, Person, Sighting, TrackingSession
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
    rng = random.Random(seed)
    people: list[Person] = []
    template = load_people_template() + [(n, r, d, "authorized") for n, r, d in EXTRA_PEOPLE]
    for full_name, roll, department, status in template:
        if not roll.startswith("DEMO"):
            continue  # never seed non-synthetic identities
        person = db.query(Person).filter(Person.roll_number == roll).one_or_none()
        if person is None:
            person = Person(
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
        people.append(person)
    cameras: list[Camera] = []
    for code, name, location in DEMO_CAMERAS:
        camera = db.query(Camera).filter(Camera.camera_code == code).one_or_none()
        if camera is None:
            camera = Camera(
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
                session = TrackingSession(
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
                db.add(session)
                db.flush()
                sighting = Sighting(
                    person_id=person.id if person else None,
                    camera_id=camera.id,
                    tracking_session_id=session.id,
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
                db.add(sighting)
                db.flush()
                meta = json.dumps({"synthetic_seed": True, "model": "demo-script (not a model)"})
                common = dict(
                    camera_id=camera.id,
                    track_id=track_key,
                    tracking_session_id=session.id,
                    sighting_id=sighting.id,
                    detection_class="person",
                    detection_confidence=det_conf,
                    source_mode="demo",
                    metadata_json=meta,
                )
                db.add(DetectionEvent(event_time=cursor, event_type="track_entered", **common))
                if person:
                    db.add(
                        DetectionEvent(
                            event_time=cursor + timedelta(seconds=2),
                            event_type="face_recognized",
                            person_id=person.id,
                            face_match_confidence=similarity,
                            **common,
                        )
                    )
                else:
                    db.add(DetectionEvent(event_time=cursor + timedelta(seconds=3), event_type="face_unknown", **common))
                db.add(
                    DetectionEvent(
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
                    db.add(
                        DetectionEvent(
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
        created["weapon_alerts"] += _seed_weapon_alerts(db, camera, rng, window_start, now)
    db.commit()
    return created


DEMO_WEAPON_CLASSES = [("knife", "Knife", "bladed"), ("kitchen knife", "Kitchen knife", "bladed"), ("handgun", "Handgun", "firearm")]


def _seed_weapon_alerts(db: Session, camera: Camera, rng: random.Random, start: datetime, end: datetime) -> int:
    """A few synthetic weapon-class alerts per demo camera so the review workflow can be tried.

    Clearly labelled DEMO DATA (``synthetic_seed``); some are pre-reviewed as confirmed or false
    alarm to show both outcomes. They are object records only: no person is ever attached.
    """
    from ..vision.weapons import ADVISORY

    count = rng.randint(1, 2)
    for index in range(count):
        span = max(7200, int((end - start).total_seconds()) - 3600)
        when = start + timedelta(seconds=rng.randint(3600, span))
        key, label, family = rng.choice(DEMO_WEAPON_CLASSES)
        review = rng.choice(["unreviewed", "unreviewed", "verified", "rejected"])
        x1, y1 = rng.randint(80, 700), rng.randint(120, 380)
        db.add(
            DetectionEvent(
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
    return count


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
