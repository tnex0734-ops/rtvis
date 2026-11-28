"""SQLAlchemy ORM models for RTVIS.

All timestamps are stored in UTC. Identifiers are UUID strings so the same schema works
on SQLite (local/demo), PostgreSQL and MySQL/TiDB (hosted).
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
)
from sqlalchemy import false as sa_false
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base, UTCDateTime, utcnow


def new_id() -> str:
    return str(uuid.uuid4())


ROLES = ("admin", "operator", "viewer")
AUTH_STATUSES = ("pending", "authorized", "revoked")
SOURCE_TYPES = ("webcam", "rtsp", "upload", "browser", "demo")
SOURCE_MODES = ("live", "demo")
REVIEW_STATUSES = ("unreviewed", "verified", "rejected")
EVENT_TYPES = (
    "track_entered",
    "track_exited",
    "object_detected",
    "face_recognized",
    "face_unknown",
    "weapon_detected",
)


class AdminUser(Base):
    __tablename__ = "admin_users"
    __table_args__ = (CheckConstraint("role IN ('admin','operator','viewer')", name="ck_admin_role"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    display_name: Mapped[str | None] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False, default="viewer")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # Built-in "explore without signing in" accounts (demo-admin/-operator/-viewer). They have an
    # unusable password, never count as a real administrator and cannot manage accounts.
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=sa_false())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    password_changed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    sessions: Mapped[list[AdminSession]] = relationship(back_populates="user", cascade="all, delete-orphan")


class AdminSession(Base):
    __tablename__ = "admin_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("admin_users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    ip_address: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(255))

    user: Mapped[AdminUser] = relationship(back_populates="sessions")


class Person(Base):
    __tablename__ = "people"
    __table_args__ = (
        CheckConstraint(
            "authorization_status IN ('pending','authorized','revoked')", name="ck_people_auth_status"
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    full_name: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    roll_number: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    department: Mapped[str | None] = mapped_column(String(120))
    email: Mapped[str | None] = mapped_column(String(160))
    notes: Mapped[str | None] = mapped_column(Text)
    authorization_status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    notice_provided: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    consent_reference: Mapped[str | None] = mapped_column(String(255))
    consent_recorded_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    consent_recorded_by: Mapped[str | None] = mapped_column(ForeignKey("admin_users.id", ondelete="SET NULL"))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("admin_users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow, onupdate=utcnow)

    enrollments: Mapped[list[FaceEnrollment]] = relationship(
        back_populates="person", cascade="all, delete-orphan", passive_deletes=True
    )


class FaceEnrollment(Base):
    """Protected face template. The embedding is encrypted and never leaves the server."""

    __tablename__ = "face_enrollments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    person_id: Mapped[str] = mapped_column(ForeignKey("people.id", ondelete="CASCADE"), nullable=False, index=True)
    embedding_ciphertext: Mapped[str] = mapped_column(Text, nullable=False)
    embedding_dim: Mapped[int] = mapped_column(Integer, nullable=False, default=512)
    model_name: Mapped[str] = mapped_column(String(64), nullable=False)
    quality_score: Mapped[float | None] = mapped_column(Float)
    det_score: Mapped[float | None] = mapped_column(Float)
    face_width: Mapped[int | None] = mapped_column(Integer)
    brightness: Mapped[float | None] = mapped_column(Float)
    sharpness: Mapped[float | None] = mapped_column(Float)
    image_sha256: Mapped[str | None] = mapped_column(String(64))
    enrolled_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)
    enrolled_by: Mapped[str | None] = mapped_column(ForeignKey("admin_users.id", ondelete="SET NULL"))
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    person: Mapped[Person] = relationship(back_populates="enrollments")


class Camera(Base):
    __tablename__ = "cameras"
    __table_args__ = (
        CheckConstraint(
            "source_type IN ('webcam','rtsp','upload','browser','demo')", name="ck_camera_source_type"
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    camera_code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    location_label: Mapped[str | None] = mapped_column(String(160))
    source_type: Mapped[str] = mapped_column(String(16), nullable=False)
    source_uri_encrypted: Mapped[str | None] = mapped_column(Text)
    source_display: Mapped[str | None] = mapped_column(String(255))
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    loop_video: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="offline")
    last_error: Mapped[str | None] = mapped_column(String(500))
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow, onupdate=utcnow)
    last_seen_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class TrackingSession(Base):
    """A single tracker ID's lifetime inside one camera worker run."""

    __tablename__ = "tracking_sessions"
    __table_args__ = (
        Index("idx_tracks_camera_time", "camera_id", "first_seen_at"),
        Index("idx_tracks_person_time", "person_id", "first_seen_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    camera_id: Mapped[str] = mapped_column(ForeignKey("cameras.id", ondelete="CASCADE"), nullable=False)
    run_id: Mapped[str] = mapped_column(String(16), nullable=False)
    track_key: Mapped[str] = mapped_column(String(96), nullable=False, index=True)
    tracker_track_id: Mapped[int] = mapped_column(Integer, nullable=False)
    object_class: Mapped[str] = mapped_column(String(48), nullable=False)
    source_mode: Mapped[str] = mapped_column(String(8), nullable=False)
    first_seen_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    frames_seen: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_confidence: Mapped[float | None] = mapped_column(Float)
    person_id: Mapped[str | None] = mapped_column(ForeignKey("people.id", ondelete="SET NULL"))
    identity_confidence: Mapped[float | None] = mapped_column(Float)
    identity_matched_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="active")

    camera: Mapped[Camera] = relationship()
    person: Mapped[Person | None] = relationship()


class Sighting(Base):
    """A person's presence in one camera view, recognized or Unknown."""

    __tablename__ = "sightings"
    __table_args__ = (
        Index("idx_sightings_person_time", "person_id", "first_seen_at"),
        Index("idx_sightings_camera_time", "camera_id", "first_seen_at"),
        CheckConstraint("source_mode IN ('live','demo')", name="ck_sightings_mode"),
        CheckConstraint(
            "human_review_status IN ('unreviewed','verified','rejected')", name="ck_sightings_review"
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    person_id: Mapped[str | None] = mapped_column(ForeignKey("people.id", ondelete="SET NULL"))
    camera_id: Mapped[str] = mapped_column(ForeignKey("cameras.id", ondelete="CASCADE"), nullable=False)
    tracking_session_id: Mapped[str | None] = mapped_column(
        ForeignKey("tracking_sessions.id", ondelete="SET NULL")
    )
    track_key: Mapped[str] = mapped_column(String(96), nullable=False, index=True)
    identity_status: Mapped[str] = mapped_column(String(12), nullable=False, default="unknown")
    first_seen_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, index=True)
    last_seen_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    exited_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    detection_confidence: Mapped[float | None] = mapped_column(Float)
    face_match_confidence: Mapped[float | None] = mapped_column(Float)
    matched_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    source_mode: Mapped[str] = mapped_column(String(8), nullable=False)
    evidence_path: Mapped[str | None] = mapped_column(String(255))
    human_review_status: Mapped[str] = mapped_column(String(12), nullable=False, default="unreviewed")
    reviewed_by: Mapped[str | None] = mapped_column(ForeignKey("admin_users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    review_note: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)

    camera: Mapped[Camera] = relationship()
    person: Mapped[Person | None] = relationship()


class DetectionEvent(Base):
    __tablename__ = "detection_events"
    __table_args__ = (
        Index("idx_events_person_time", "person_id", "event_time"),
        Index("idx_events_camera_time", "camera_id", "event_time"),
        Index("idx_events_type_time", "event_type", "event_time"),
        CheckConstraint("source_mode IN ('live','demo')", name="ck_events_mode"),
        CheckConstraint(
            "human_review_status IN ('unreviewed','verified','rejected')", name="ck_events_review"
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    camera_id: Mapped[str] = mapped_column(ForeignKey("cameras.id", ondelete="CASCADE"), nullable=False)
    event_time: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    track_id: Mapped[str | None] = mapped_column(String(96), index=True)
    tracking_session_id: Mapped[str | None] = mapped_column(
        ForeignKey("tracking_sessions.id", ondelete="SET NULL")
    )
    sighting_id: Mapped[str | None] = mapped_column(ForeignKey("sightings.id", ondelete="SET NULL"))
    detection_class: Mapped[str | None] = mapped_column(String(48), index=True)
    detection_confidence: Mapped[float | None] = mapped_column(Float)
    person_id: Mapped[str | None] = mapped_column(ForeignKey("people.id", ondelete="SET NULL"))
    face_match_confidence: Mapped[float | None] = mapped_column(Float)
    bbox_json: Mapped[str | None] = mapped_column(String(120))
    source_mode: Mapped[str] = mapped_column(String(8), nullable=False)
    thumbnail_path: Mapped[str | None] = mapped_column(String(255))
    metadata_json: Mapped[str | None] = mapped_column(Text)
    human_review_status: Mapped[str] = mapped_column(String(12), nullable=False, default="unreviewed")
    reviewed_by: Mapped[str | None] = mapped_column(ForeignKey("admin_users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    review_note: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)

    camera: Mapped[Camera] = relationship()
    person: Mapped[Person | None] = relationship()


class FaceRecognitionRecord(Base):
    """Every face comparison that was actually computed (matched or Unknown)."""

    __tablename__ = "face_recognition_records"
    __table_args__ = (Index("idx_face_records_camera_time", "camera_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    camera_id: Mapped[str] = mapped_column(ForeignKey("cameras.id", ondelete="CASCADE"), nullable=False)
    tracking_session_id: Mapped[str | None] = mapped_column(
        ForeignKey("tracking_sessions.id", ondelete="SET NULL"), index=True
    )
    event_id: Mapped[str | None] = mapped_column(ForeignKey("detection_events.id", ondelete="SET NULL"))
    person_id: Mapped[str | None] = mapped_column(ForeignKey("people.id", ondelete="SET NULL"), index=True)
    result: Mapped[str] = mapped_column(String(16), nullable=False)
    similarity: Mapped[float | None] = mapped_column(Float)
    threshold: Mapped[float] = mapped_column(Float, nullable=False)
    model_name: Mapped[str] = mapped_column(String(64), nullable=False)
    face_det_score: Mapped[float | None] = mapped_column(Float)
    face_width: Mapped[int | None] = mapped_column(Integer)
    brightness: Mapped[float | None] = mapped_column(Float)
    enhanced: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    source_mode: Mapped[str] = mapped_column(String(8), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)


class IncidentReport(Base):
    __tablename__ = "incident_reports"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("admin_users.id", ondelete="SET NULL"))
    filter_json: Mapped[str] = mapped_column(Text, nullable=False)
    summary_json: Mapped[str | None] = mapped_column(Text)
    csv_path: Mapped[str | None] = mapped_column(String(255))
    pdf_path: Mapped[str | None] = mapped_column(String(255))
    record_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="ready")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow, index=True)

    creator: Mapped[AdminUser | None] = relationship()


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    admin_user_id: Mapped[str | None] = mapped_column(ForeignKey("admin_users.id", ondelete="SET NULL"))
    actor_username: Mapped[str | None] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    target_type: Mapped[str | None] = mapped_column(String(48))
    target_id: Mapped[str | None] = mapped_column(String(64))
    metadata_json: Mapped[str | None] = mapped_column(Text)
    ip_address: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow, index=True)


class SystemSetting(Base):
    __tablename__ = "system_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value_json: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow, onupdate=utcnow)
    updated_by: Mapped[str | None] = mapped_column(ForeignKey("admin_users.id", ondelete="SET NULL"))


class StoredFile(Base):
    """Binary artefacts kept in the database instead of the container file system.

    Hosted containers have an ephemeral disk, so evidence thumbnails (encrypted JPEG), report
    exports (encrypted CSV/PDF) and small system markers live here. Content is split into
    chunks of at most ``blobstore.CHUNK_BYTES`` so a single row stays well below the per-row
    and per-packet limits of MySQL/TiDB.
    """

    __tablename__ = "stored_files"

    kind: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str] = mapped_column(String(128), primary_key=True)
    chunk: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    content: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    size: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)
