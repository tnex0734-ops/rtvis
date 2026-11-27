"""Pydantic request/response schemas. Face embeddings and camera secrets never appear here."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, field_validator

T = TypeVar("T")

Role = Literal["admin", "operator", "viewer"]
AuthorizationStatus = Literal["pending", "authorized", "revoked"]
SourceType = Literal["webcam", "rtsp", "upload", "browser", "demo"]
ReviewStatus = Literal["unreviewed", "verified", "rejected"]


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int


# ---------------------------------------------------------------- auth


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class DemoLoginRequest(BaseModel):
    role: Role


class UserOut(ORMModel):
    id: str
    username: str
    display_name: str | None
    role: Role
    is_active: bool
    created_at: datetime
    last_login_at: datetime | None
    is_demo: bool = False


class LoginResponse(BaseModel):
    token: str
    expires_at: datetime
    user: UserOut


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=10, max_length=256)


class AdminCreate(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    display_name: str | None = Field(default=None, max_length=120)
    password: str = Field(min_length=10, max_length=256)
    role: Role = "viewer"

    @field_validator("username")
    @classmethod
    def _username(cls, value: str) -> str:
        value = value.strip().lower()
        if not re.fullmatch(r"[a-z0-9._-]{3,64}", value):
            raise ValueError("Username may contain lowercase letters, digits, dot, dash and underscore.")
        return value


class AdminUpdate(BaseModel):
    display_name: str | None = Field(default=None, max_length=120)
    role: Role | None = None
    is_active: bool | None = None
    password: str | None = Field(default=None, min_length=10, max_length=256)


# ---------------------------------------------------------------- people


class PersonBase(BaseModel):
    full_name: str = Field(min_length=2, max_length=160)
    roll_number: str = Field(min_length=1, max_length=64)
    department: str | None = Field(default=None, max_length=120)
    email: str | None = Field(default=None, max_length=160)
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("roll_number")
    @classmethod
    def _roll(cls, value: str) -> str:
        value = value.strip().upper()
        if not re.fullmatch(r"[A-Z0-9][A-Z0-9/_.-]{0,63}", value):
            raise ValueError("Roll number may contain letters, digits, '/', '_', '.' and '-'.")
        return value

    @field_validator("full_name")
    @classmethod
    def _name(cls, value: str) -> str:
        value = " ".join(value.split())
        if len(value) < 2:
            raise ValueError("Name is required.")
        return value

    @field_validator("email")
    @classmethod
    def _email(cls, value: str | None) -> str | None:
        if value in (None, ""):
            return None
        value = value.strip()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            raise ValueError("Enter a valid email address.")
        return value


class PersonCreate(PersonBase):
    authorization_status: AuthorizationStatus = "pending"
    notice_provided: bool = False
    consent_reference: str | None = Field(default=None, max_length=255)


class PersonUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=160)
    roll_number: str | None = Field(default=None, min_length=1, max_length=64)
    department: str | None = Field(default=None, max_length=120)
    email: str | None = Field(default=None, max_length=160)
    notes: str | None = Field(default=None, max_length=2000)
    authorization_status: AuthorizationStatus | None = None
    notice_provided: bool | None = None
    consent_reference: str | None = Field(default=None, max_length=255)
    is_active: bool | None = None

    @field_validator("roll_number")
    @classmethod
    def _roll(cls, value: str | None) -> str | None:
        return PersonBase._roll(value) if value is not None else None  # type: ignore[arg-type]


class PersonOut(ORMModel):
    id: str
    full_name: str
    roll_number: str
    department: str | None
    email: str | None
    notes: str | None
    authorization_status: AuthorizationStatus
    notice_provided: bool
    consent_reference: str | None
    consent_recorded_at: datetime | None
    is_active: bool
    is_synthetic: bool
    created_at: datetime
    updated_at: datetime
    enrollment_count: int = 0
    enrollment_status: str = "not_enrolled"
    sighting_count: int = 0
    last_seen_at: datetime | None = None
    last_seen_camera: str | None = None


class EnrollmentOut(ORMModel):
    id: str
    model_name: str
    quality_score: float | None
    det_score: float | None
    face_width: int | None
    brightness: float | None
    sharpness: float | None
    enrolled_at: datetime
    revoked_at: datetime | None


class EnrollmentImageResult(BaseModel):
    filename: str
    accepted: bool
    reason: str | None = None
    quality_score: float | None = None
    det_score: float | None = None
    face_width: int | None = None
    brightness: float | None = None
    sharpness: float | None = None
    enrollment_id: str | None = None


class EnrollmentResponse(BaseModel):
    person_id: str
    accepted: int
    rejected: int
    results: list[EnrollmentImageResult]


# ---------------------------------------------------------------- cameras


class CameraBase(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    location_label: str | None = Field(default=None, max_length=160)
    loop_video: bool = True


class CameraCreate(CameraBase):
    camera_code: str = Field(min_length=2, max_length=32)
    source_type: SourceType
    source_uri: str | None = Field(default=None, max_length=1024)
    webcam_index: int | None = Field(default=None, ge=0, le=32)
    enabled: bool = True

    @field_validator("camera_code")
    @classmethod
    def _code(cls, value: str) -> str:
        value = value.strip().upper()
        if not re.fullmatch(r"[A-Z0-9][A-Z0-9_-]{1,31}", value):
            raise ValueError("Camera ID may contain letters, digits, '-' and '_'.")
        return value


class CameraUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    location_label: str | None = Field(default=None, max_length=160)
    loop_video: bool | None = None
    enabled: bool | None = None
    source_uri: str | None = Field(default=None, max_length=1024)
    webcam_index: int | None = Field(default=None, ge=0, le=32)


class CameraRuntime(BaseModel):
    running: bool = False
    state: str = "stopped"
    fps: float | None = None
    latency_ms: float | None = None
    frames_processed: int = 0
    active_tracks: int = 0
    mode: str | None = None
    started_at: datetime | None = None
    message: str | None = None
    counts: dict[str, int] = Field(default_factory=dict)
    progress: dict[str, Any] | None = None
    weapon: dict[str, Any] | None = None


class CameraOut(ORMModel):
    id: str
    camera_code: str
    name: str
    location_label: str | None
    source_type: SourceType
    source_display: str | None
    enabled: bool
    loop_video: bool
    status: str
    last_error: str | None
    is_demo: bool
    created_at: datetime
    updated_at: datetime
    last_seen_at: datetime | None
    has_video: bool = False
    runtime: CameraRuntime = CameraRuntime()


class CameraTestResult(BaseModel):
    ok: bool
    message: str
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    elapsed_ms: float


# ---------------------------------------------------------------- events & sightings


class PersonRef(ORMModel):
    id: str
    full_name: str
    roll_number: str
    department: str | None
    is_synthetic: bool


class CameraRef(ORMModel):
    id: str
    camera_code: str
    name: str
    location_label: str | None
    is_demo: bool


class EventOut(ORMModel):
    id: str
    camera_id: str
    camera: CameraRef | None
    event_time: datetime
    event_type: str
    track_id: str | None
    tracking_session_id: str | None
    sighting_id: str | None
    detection_class: str | None
    detection_confidence: float | None
    person_id: str | None
    person: PersonRef | None
    face_match_confidence: float | None
    bbox: list[float] | None = None
    source_mode: str
    has_evidence: bool = False
    metadata: dict[str, Any] | None = None
    human_review_status: ReviewStatus
    reviewed_at: datetime | None
    review_note: str | None
    created_at: datetime


class SightingOut(ORMModel):
    id: str
    person_id: str | None
    person: PersonRef | None
    camera_id: str
    camera: CameraRef | None
    track_key: str
    identity_status: str
    first_seen_at: datetime
    last_seen_at: datetime
    exited_at: datetime | None
    duration_seconds: float | None = None
    detection_confidence: float | None
    face_match_confidence: float | None
    matched_at: datetime | None
    source_mode: str
    has_evidence: bool = False
    human_review_status: ReviewStatus
    reviewed_at: datetime | None
    review_note: str | None


class FaceRecordOut(ORMModel):
    id: str
    result: str
    similarity: float | None
    threshold: float
    model_name: str
    face_det_score: float | None
    face_width: int | None
    brightness: float | None
    enhanced: bool
    created_at: datetime


class EventDetail(EventOut):
    related_events: list[EventOut] = []
    face_records: list[FaceRecordOut] = []
    tracking_session: dict[str, Any] | None = None


class ReviewRequest(BaseModel):
    status: ReviewStatus
    note: str | None = Field(default=None, max_length=500)


class TimelineCameraStep(BaseModel):
    camera_id: str
    camera_code: str
    camera_name: str
    location_label: str | None
    first_seen_at: datetime
    last_seen_at: datetime
    sightings: int


class TimelineOut(BaseModel):
    person: PersonOut
    sightings: list[SightingOut]
    camera_sequence: list[TimelineCameraStep]
    per_camera: list[dict[str, Any]]
    per_day: list[dict[str, Any]]
    total: int
    notice: str


# ---------------------------------------------------------------- reports


class ReportCreate(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    start: datetime
    end: datetime
    person_id: str | None = None
    roll_number: str | None = Field(default=None, max_length=64)
    camera_ids: list[str] = Field(default_factory=list)
    include_objects: bool = True
    include_unknown: bool = True
    include_weapons: bool = True
    source_mode: Literal["all", "live", "demo"] = "all"


class ReportOut(ORMModel):
    id: str
    title: str
    created_at: datetime
    created_by_username: str | None = None
    record_count: int
    status: str
    filters: dict[str, Any]
    summary: dict[str, Any] | None


# ---------------------------------------------------------------- admin


class SettingsPatch(BaseModel):
    values: dict[str, Any]


class AuditOut(ORMModel):
    id: str
    actor_username: str | None
    action: str
    target_type: str | None
    target_id: str | None
    metadata: dict[str, Any] | None = None
    ip_address: str | None
    created_at: datetime
