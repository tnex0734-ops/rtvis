"""The demo seed must not issue one database round trip per row.

On a hosted MySQL/TiDB database a round trip measured about 220 ms from the validation
sandbox, and the previous row-by-row seed (two flushes per sighting plus one INSERT per
event) took several minutes. These tests run the seed against a fresh in-memory SQLite
database with foreign keys enforced, count the SQL statements, and check that every
row is still linked correctly.
"""
from __future__ import annotations

import json

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models import Camera, DetectionEvent, Person, Sighting, TrackingSession
from app.services.seed import _event_row, clear_demo, seed_demo


def _engine_with_counter():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_connection, _record):  # pragma: no cover - driver hook
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    statements: list[str] = []

    @event.listens_for(engine, "before_cursor_execute")
    def _count(_conn, _cursor, statement, _params, _context, _executemany):
        statements.append(statement)

    return engine, statements


def test_demo_seed_uses_a_constant_number_of_statements():
    engine, statements = _engine_with_counter()
    with Session(engine) as db:
        stats = seed_demo(db)
        seeded_with = len(statements)
        assert stats["sightings"] > 100 and stats["events"] > 3 * stats["sightings"] - 1
        # people, cameras and every history row: a handful of batched statements, not one per row
        assert seeded_with < 30, f"{seeded_with} statements for {stats['sightings']} sightings"

        assert db.query(Sighting).count() == stats["sightings"]
        assert db.query(TrackingSession).count() == stats["sightings"]
        person_events = db.query(DetectionEvent).filter(DetectionEvent.event_type != "weapon_detected").count()
        assert person_events == stats["events"]
        assert db.query(DetectionEvent).filter(DetectionEvent.event_type == "weapon_detected").count() == stats["weapon_alerts"]

        # links survive the batched write
        for sighting in db.query(Sighting).all():
            assert db.get(TrackingSession, sighting.tracking_session_id).track_key == sighting.track_key
        linked = db.query(DetectionEvent).filter(DetectionEvent.sighting_id.isnot(None)).all()
        assert linked and all(db.get(Sighting, e.sighting_id).camera_id == e.camera_id for e in linked)

        # every row stays labelled as synthetic demo data; weapon alerts never name a person
        for row in db.query(DetectionEvent).all():
            assert row.source_mode == "demo"
            assert json.loads(row.metadata_json)["synthetic_seed"] is True
            assert row.human_review_status in {"unreviewed", "verified", "rejected"}
            assert row.created_at is not None
            if row.event_type == "weapon_detected":
                assert row.person_id is None and row.sighting_id is None
        assert all(p.is_synthetic and p.roll_number.startswith("DEMO") for p in db.query(Person).all())
        assert db.query(Camera).filter(Camera.is_demo.is_(True)).count() == 3

        # seeding again adds no duplicate people, cameras or history
        again = seed_demo(db)
        assert again["sightings"] == 0
        assert db.query(Person).count() == stats["people"]
        assert db.query(Sighting).count() == stats["sightings"]

        cleared = clear_demo(db)
        assert cleared["sightings"] == stats["sightings"]
        assert db.query(DetectionEvent).count() == 0
    engine.dispose()


def test_event_rows_have_uniform_keys_and_reject_unknown_columns():
    a = _event_row(camera_id="c", event_time=None, event_type="track_entered", source_mode="demo")
    b = _event_row(camera_id="c", event_type="weapon_detected", source_mode="demo", human_review_status="verified")
    assert set(a) == set(b)
    assert a["human_review_status"] == "unreviewed" and b["human_review_status"] == "verified"
    assert a["id"] != b["id"]
    try:
        _event_row(camera_id="c", thumbnail="x")
    except ValueError as exc:
        assert "thumbnail" in str(exc)
    else:  # pragma: no cover - the guard must fire
        raise AssertionError("unknown column accepted")
