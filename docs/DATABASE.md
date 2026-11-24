# Database

RTVIS uses SQLAlchemy 2 (typed ORM) with Alembic migrations. The same schema runs on **SQLite** (local, demo and single-container deployments) and **PostgreSQL 16** (production). Both are exercised by automated and container tests; see [TEST_RESULTS.md](TEST_RESULTS.md).

- Models: [`backend/app/models.py`](../backend/app/models.py)
- Migration: [`backend/alembic/versions/0001_initial.py`](../backend/alembic/versions/0001_initial.py)
- Connection setup: [`backend/app/database.py`](../backend/app/database.py)

## Tables

The schema has 12 tables, which cover the nine entity groups required by the specification: administrators, individuals, cameras, detection events, facial recognition records, tracking sessions, sightings, incident reports and audit logs.

| Table | Purpose | Key columns |
| --- | --- | --- |
| `admin_users` | Accounts (roles `admin`, `operator`, `viewer`) | `username` (unique, lower-case), `password_hash` (scrypt), `role`, `is_active`, `last_login_at`, `password_changed_at` |
| `admin_sessions` | Server-side sessions | `token_hash` (HMAC-SHA256, unique), `expires_at` (sliding), `last_seen_at`, `revoked_at`, `ip_address`, `user_agent` |
| `people` | Registered individuals | `full_name`, `roll_number` (unique), `department`, `email`, `notes`, `authorization_status` (`pending`/`authorized`/`revoked`), `notice_provided`, `consent_reference`, `consent_recorded_at/by`, `is_active`, `is_synthetic` |
| `face_enrollments` | Biometric templates | `embedding_ciphertext` (Fernet-encrypted 512-d float32 ArcFace vector), `embedding_dim`, `model_name`, quality metrics (`quality_score`, `det_score`, `face_width`, `brightness`, `sharpness`), `image_sha256` (duplicate detection; the image itself is **not** stored), `enrolled_by`, `revoked_at` |
| `cameras` | Video sources | `camera_code` (unique), `name`, `location_label`, `source_type`, `source_uri_encrypted` (Fernet), `source_display` (masked), `enabled`, `loop_video`, `status`, `last_error`, `last_seen_at`, `is_demo` |
| `tracking_sessions` | One row per confirmed ByteTrack track | `camera_id`, `run_id`, `track_key` (`<camera>:<run>:<tracker id>`), `tracker_track_id`, `object_class`, `first_seen_at`, `last_seen_at`, `ended_at`, `frames_seen`, `max_confidence`, `person_id`, `identity_confidence`, `identity_matched_at`, `status`, `source_mode` |
| `sightings` | One row per person track (a visit to a camera) | `person_id` (null = unknown), `camera_id`, `tracking_session_id`, `identity_status` (`unknown`/`recognized`), `first_seen_at`, `last_seen_at`, `exited_at`, `detection_confidence`, `face_match_confidence`, `matched_at`, `evidence_path`, `human_review_status`, `reviewed_by/at`, `review_note`, `source_mode` |
| `detection_events` | Timestamped event log | `event_type` (`track_entered`, `track_exited`, `face_recognized`, `face_unknown`, `object_detected`), `event_time`, `camera_id`, `track_id`, `tracking_session_id`, `sighting_id`, `detection_class`, `detection_confidence`, `person_id`, `face_match_confidence`, `bbox_json`, `thumbnail_path`, `metadata_json` (threshold, model, face size, brightness, low-light flag, advisory), review fields, `source_mode` |
| `face_recognition_records` | Every face comparison | `result` (`matched`/`unknown`/`no_templates`), `similarity`, `threshold`, `model_name`, `face_det_score`, `face_width`, `brightness`, `enhanced`, `person_id`, `event_id`, `tracking_session_id`, `source_mode` |
| `incident_reports` | Generated reports | `title`, `created_by`, `filter_json` (criteria), `summary_json`, `csv_path`, `pdf_path`, `record_count`, `status` |
| `audit_logs` | Append-only audit trail | `action` (e.g. `auth.login`, `enrollment.created`, `settings.updated`, `export.trace_csv`), `admin_user_id`, `actor_username`, `target_type`, `target_id`, `metadata_json`, `ip_address`, `created_at` |
| `system_settings` | Admin-tunable runtime settings | `key`, `value_json`, `updated_by`, `updated_at` |

Primary keys are UUID strings (portable across SQLite and PostgreSQL, and not guessable). Timestamps are timezone-aware UTC.

## Relationships

```mermaid
erDiagram
  admin_users ||--o{ admin_sessions : "has"
  admin_users ||--o{ audit_logs : "acts in"
  admin_users ||--o{ incident_reports : "creates"
  admin_users |o--o{ people : "records consent / creates"
  people ||--o{ face_enrollments : "templates"
  people |o--o{ tracking_sessions : "identified in"
  people |o--o{ sightings : "seen in"
  people |o--o{ detection_events : "subject of"
  people |o--o{ face_recognition_records : "matched in"
  cameras ||--o{ tracking_sessions : "produces"
  cameras ||--o{ sightings : "records"
  cameras ||--o{ detection_events : "emits"
  cameras ||--o{ face_recognition_records : "captures"
  tracking_sessions ||--o{ sightings : "summarised by"
  tracking_sessions ||--o{ detection_events : "logs"
  tracking_sessions ||--o{ face_recognition_records : "checks"
  sightings ||--o{ detection_events : "groups"
  detection_events |o--o{ face_recognition_records : "evidence for"
```

**Delete rules.**

- Deleting an account cascades to its sessions. Authorship columns (`created_by`, `enrolled_by`, `reviewed_by`, audit actor) are set to `NULL`, and audit rows keep `actor_username`.
- Deleting a person cascades to their face enrollments. With `delete_history=true` (the default in the API) their sightings, events, face records and evidence files are deleted too; otherwise those rows are kept with `person_id = NULL`.
- Deleting a camera cascades to its sessions, sightings, events and face records.

On SQLite, `PRAGMA foreign_keys=ON`, `journal_mode=WAL`, `busy_timeout=10000` and `synchronous=NORMAL` are set on every connection, so the rules behave the same as on PostgreSQL and camera workers can write while the API reads.

**Constraints and indexes.**

- Check constraints guard the enumerations: account role, authorization status, camera source type, and source mode and human-review status on sightings and events. Event types are validated in the application layer.
- Unique constraints cover `username`, `roll_number`, `camera_code` and `token_hash`.
- Composite indexes support the main queries: `(person_id, first_seen_at)` and `(camera_id, first_seen_at)` on sightings; `(camera_id, event_time)`, `(person_id, event_time)` and `(event_type, event_time)` on events; `(camera_id, created_at)` on face records; and `(person_id, first_seen_at)` and `(camera_id, first_seen_at)` on tracking sessions.

## Source mode

`tracking_sessions`, `sightings`, `detection_events` and `face_recognition_records` carry `source_mode`. Real pipeline output is `live`; the DEMO generator and seed data are `demo` (people seeded for demo use have `is_synthetic=true`, demo cameras `is_demo=true`). All list, search, dashboard and report queries can filter by mode, and the UI badges demo rows. `POST /api/system/demo/clear` deletes only demo rows.

## Migrations

```bash
cd backend
python -m app.cli migrate                       # alembic upgrade head (also run by the Docker entrypoint)
.venv/bin/alembic upgrade head                  # equivalent
.venv/bin/alembic check                         # verify models and migrations agree
.venv/bin/alembic downgrade base                # drop everything (development only)
.venv/bin/alembic revision --autogenerate -m "describe change"   # after editing models.py
```

`alembic/env.py` reads the URL from the application settings (`DATABASE_URL`). Batch mode is enabled for SQLite so future `ALTER TABLE` migrations work there too. The test suite runs `upgrade → check → downgrade → upgrade` on a fresh database (`test_migrations_upgrade_and_downgrade`).

## PostgreSQL

Set `DATABASE_URL=postgresql://user:password@host:5432/rtvis`. The `postgresql://` scheme is rewritten to `postgresql+psycopg://` (psycopg 3, included in `requirements.txt`). In production, `SECRET_KEY` and `DATA_ENCRYPTION_KEY` must be supplied explicitly: generated keys are refused for external databases, because losing the key would make every template, camera URL and evidence file unreadable.

Verified on PostgreSQL 16 (`postgres:16-alpine`): migration created all 12 tables plus `alembic_version`, and the full container smoke test passed with 20 live events. Templates were confirmed stored as Fernet ciphertext ([evidence/container_smoke_postgres.txt](evidence/container_smoke_postgres.txt)).

## Backups

Back up the database **and** `DATA_DIR` together; evidence files and reports live on disk, and `DATA_DIR/.secrets` holds generated keys if used. Keep the encryption key in your secret manager. Without it, the backup's templates, camera URLs and evidence cannot be decrypted.

```bash
# SQLite (online, consistent copy)
sqlite3 backend/data/rtvis.db ".backup 'rtvis-$(date +%F).db'"
# PostgreSQL
pg_dump -Fc -h localhost -U rtvis rtvis > rtvis-$(date +%F).dump
```
