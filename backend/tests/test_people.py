"""People registry: CRUD, validation, consent rules, enrollment gating and privacy of templates."""

from __future__ import annotations

import io

import numpy as np

from app.database import SessionLocal
from app.models import AuditLog, FaceEnrollment
from app.security import encrypt_embedding

from .conftest import make_person


def test_create_list_get_update_delete(client, admin, viewer, unique):
    roll = f"T{unique}"
    person = make_person(client, admin, roll.lower(), name="  Asha   Verma ")
    assert person["roll_number"] == roll  # normalised to upper case
    assert person["full_name"] == "Asha Verma"  # whitespace collapsed
    assert person["enrollment_status"] == "not_enrolled"
    assert person["consent_recorded_at"] is not None

    listing = client.get("/api/people", params={"q": roll}, headers=viewer).json()
    assert listing["total"] == 1 and listing["items"][0]["id"] == person["id"]

    fetched = client.get(f"/api/people/{person['id']}", headers=viewer)
    assert fetched.status_code == 200

    updated = client.patch(f"/api/people/{person['id']}", json={"department": "Physics"}, headers=admin)
    assert updated.status_code == 200 and updated.json()["department"] == "Physics"

    deleted = client.delete(f"/api/people/{person['id']}", headers=admin)
    assert deleted.status_code == 200 and deleted.json()["deleted"] is True
    assert client.get(f"/api/people/{person['id']}", headers=viewer).status_code == 404

    with SessionLocal() as db:
        actions = {a for (a,) in db.query(AuditLog.action).filter(AuditLog.target_id == person["id"])}
    assert {"person.created", "person.updated", "person.deleted"} <= actions


def test_duplicate_roll_number_rejected(client, admin, unique):
    roll = f"D{unique}"
    make_person(client, admin, roll)
    duplicate = client.post(
        "/api/people", json={"full_name": "Someone Else", "roll_number": roll.lower()}, headers=admin
    )
    assert duplicate.status_code == 409
    assert roll in duplicate.json()["detail"]
    other = make_person(client, admin, f"E{unique}")
    rename = client.patch(f"/api/people/{other['id']}", json={"roll_number": roll}, headers=admin)
    assert rename.status_code == 409


def test_validation_messages(client, admin):
    response = client.post("/api/people", json={"full_name": "x", "roll_number": "!!bad"}, headers=admin)
    assert response.status_code == 422
    body = response.json()
    fields = {e["field"] for e in body["errors"]}
    assert {"full_name", "roll_number"} <= fields
    assert "Roll number may contain" in body["detail"]
    email = client.post("/api/people", json={"full_name": "Valid Name", "roll_number": "OK1", "email": "nope"}, headers=admin)
    assert email.status_code == 422 and "valid email" in email.json()["detail"]


def test_authorized_requires_notice_and_consent(client, admin, unique):
    response = client.post(
        "/api/people",
        json={"full_name": "No Consent", "roll_number": f"C{unique}", "authorization_status": "authorized"},
        headers=admin,
    )
    assert response.status_code == 422
    assert "consent" in response.json()["detail"].lower()
    pending = make_person(client, admin, f"P{unique}", authorized=False)
    promote = client.patch(f"/api/people/{pending['id']}", json={"authorization_status": "authorized"}, headers=admin)
    assert promote.status_code == 422


def test_enrollment_blocked_until_authorized(client, admin, unique):
    pending = make_person(client, admin, f"B{unique}", authorized=False)
    files = [("files", ("face.jpg", io.BytesIO(b"not really an image"), "image/jpeg"))]
    response = client.post(f"/api/people/{pending['id']}/enroll", files=files, headers=admin)
    assert response.status_code == 403
    assert "authorized" in response.json()["detail"].lower()
    with SessionLocal() as db:
        assert db.query(AuditLog).filter(AuditLog.action == "enrollment.blocked", AuditLog.target_id == pending["id"]).count() == 1


def test_enrollment_requires_files(client, admin, unique):
    person = make_person(client, admin, f"F{unique}")
    response = client.post(f"/api/people/{person['id']}/enroll", headers=admin)
    assert response.status_code == 422


def test_revoking_authorization_revokes_templates(client, admin, viewer, unique):
    from app.vision.registry import VISION

    person = make_person(client, admin, f"R{unique}")
    vector = np.random.default_rng(1).normal(size=512).astype(np.float32)
    with SessionLocal() as db:
        db.add(
            FaceEnrollment(
                person_id=person["id"],
                model_name="insightface/buffalo_l",
                embedding_ciphertext=encrypt_embedding(vector),
                quality_score=0.9,
            )
        )
        db.commit()
    # The matcher used by camera workers recognizes the authorized person's template...
    VISION.bump_templates()
    before = VISION.get_matcher().match(vector, 0.45, "insightface/buffalo_l")
    assert before.matched and before.person_id == person["id"]

    enrollments = client.get(f"/api/people/{person['id']}/enrollments", headers=viewer).json()
    assert len(enrollments) == 1
    # Templates are never serialised.
    assert all("embedding" not in key for key in enrollments[0])
    profile = client.get(f"/api/people/{person['id']}", headers=viewer).json()
    assert profile["enrollment_status"] == "enrolled"

    revoke = client.patch(f"/api/people/{person['id']}", json={"authorization_status": "revoked"}, headers=admin)
    assert revoke.status_code == 200
    enrollments = client.get(f"/api/people/{person['id']}/enrollments", headers=viewer).json()
    assert enrollments[0]["revoked_at"] is not None
    # ...and after revocation the same face can no longer be matched to them: it falls back to Unknown.
    after = VISION.get_matcher().match(vector, 0.45, "insightface/buffalo_l")
    assert after.person_id != person["id"]
    assert after.result in {"unknown", "no_templates"}

    removed = client.delete(f"/api/people/{person['id']}/enrollments", headers=admin)
    assert removed.status_code == 200 and removed.json()["deleted"] == 1


def test_embeddings_encrypted_at_rest(client, admin, unique):
    person = make_person(client, admin, f"X{unique}")
    vector = np.arange(512, dtype=np.float32)
    with SessionLocal() as db:
        enrollment = FaceEnrollment(
            person_id=person["id"], model_name="insightface/buffalo_l", embedding_ciphertext=encrypt_embedding(vector)
        )
        db.add(enrollment)
        db.commit()
        stored = enrollment.embedding_ciphertext
    assert isinstance(stored, str)
    assert vector.tobytes() not in stored.encode()
    assert not stored.startswith("[")  # not a plaintext JSON vector


def test_departments_and_filters(client, admin, viewer, unique):
    make_person(client, admin, f"G{unique}")
    departments = client.get("/api/people/departments", headers=viewer).json()
    assert "QA" in departments
    pending_only = client.get("/api/people", params={"authorization_status": "pending"}, headers=viewer).json()
    assert all(p["authorization_status"] == "pending" for p in pending_only["items"])
    bad = client.get("/api/people", params={"authorization_status": "unknown"}, headers=viewer)
    assert bad.status_code == 422


def test_registry_changes_are_audited(client, admin, unique):
    person = make_person(client, admin, f"AU{unique}")
    assert client.patch(f"/api/people/{person['id']}", json={"department": "Audit dept"}, headers=admin).status_code == 200
    assert client.post(f"/api/people/{person['id']}/enrollments/revoke", headers=admin).status_code == 200
    assert client.delete(f"/api/people/{person['id']}", headers=admin).status_code == 200
    with SessionLocal() as db:
        rows = db.query(AuditLog).filter(AuditLog.target_id == person["id"]).all()
    actions = {row.action for row in rows}
    assert {"person.created", "person.updated", "enrollment.revoked", "person.deleted"} <= actions
    assert all(row.actor_username == "test-admin" for row in rows)
    updated = next(row for row in rows if row.action == "person.updated")
    assert "Audit dept" in (updated.metadata_json or "")
