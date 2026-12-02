"""Settings, administrator accounts, audit trail, system logs, retention and demo data."""

from __future__ import annotations

import json
import time
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import or_, text
from sqlalchemy.orm import Session

from ..audit import LOG_BUFFER, record_audit
from ..config import get_settings
from ..database import get_db, utcnow
from ..deps import AuthContext, forbid_demo_session, get_auth, require_admin, require_operator, require_viewer
from ..models import AdminSession, AdminUser, AuditLog
from ..schemas import AdminCreate, AdminUpdate, AuditOut, Page, SettingsPatch, UserOut
from ..security import hash_password, validate_password_strength
from ..services.camera_manager import CAMERAS
from ..services.evidence import BUS
from ..services.retention import run_retention
from ..services.seed import clear_demo, seed_demo
from ..settings_store import describe, get_runtime_settings, update_settings
from ..vision.registry import VISION

router = APIRouter(prefix="/api", tags=["administration"])


# ---------------------------------------------------------------- settings


@router.get("/settings")
def get_settings_route(db: Session = Depends(get_db), _: AdminUser = Depends(require_viewer)) -> dict:
    values = get_runtime_settings(db)
    return {"values": values, "schema": describe(values)}


@router.patch("/settings")
def patch_settings(
    payload: SettingsPatch, request: Request, db: Session = Depends(get_db), user: AdminUser = Depends(require_admin)
) -> dict:
    try:
        diff = update_settings(db, payload.values, user.id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
    if diff.get("processing_enabled") and diff["processing_enabled"][1] is False:
        CAMERAS.stop_all()
    if diff:
        record_audit(
            db,
            "settings.updated",
            user=user,
            request=request,
            target_type="settings",
            metadata={"changes": {k: {"from": old, "to": new} for k, (old, new) in diff.items()}},
        )
    values = get_runtime_settings(db)
    BUS.publish({"type": "settings", "data": values})
    return {"values": values, "schema": describe(values), "changed": list(diff)}


# ---------------------------------------------------------------- system


def _database_info(db: Session, dialect: str) -> tuple[str | None, float | None]:
    """Server version and the fastest of three ``SELECT 1`` round trips, in milliseconds.

    Every database write made while analysing video waits for at least one round trip, so a
    distant database (tens to hundreds of milliseconds) shows up here before it shows up as
    slow processing.
    """
    version: str | None = None
    try:
        if dialect == "sqlite":
            version = "SQLite " + str(db.execute(text("SELECT sqlite_version()")).scalar())
        else:
            version = str(db.execute(text("SELECT VERSION()")).scalar())
        timings = []
        for _ in range(3):
            started = time.perf_counter()
            db.execute(text("SELECT 1")).scalar()
            timings.append((time.perf_counter() - started) * 1000)
        return version, round(min(timings), 1)
    except Exception:  # pragma: no cover - reported as unknown rather than failing the page
        return version, None


@router.get("/system/status")
def system_status(_: AdminUser = Depends(require_viewer), db: Session = Depends(get_db)) -> dict:
    settings = get_settings()
    runtime = get_runtime_settings(db)
    workers = CAMERAS.running()
    dialect = settings.database_dialect
    version, latency = _database_info(db, dialect)
    return {
        "app": settings.app_name,
        "environment": settings.environment_label,
        "demo_mode_available": settings.demo_mode,
        "database": dialect,
        "database_version": version,
        "database_latency_ms": latency,
        "processing_enabled": runtime.get("processing_enabled", True),
        "running_cameras": [
            {"camera_id": w.spec.id, "camera_code": w.spec.camera_code, "mode": w.mode, **w.snapshot()} for w in workers
        ],
        "live_workers": sum(1 for w in workers if w.mode == "live"),
        "demo_workers": sum(1 for w in workers if w.mode == "demo"),
        "websocket_clients": BUS.subscriber_count,
        "vision": VISION.status(),
        "time": utcnow().isoformat(),
    }


@router.post("/system/models/load")
def load_models(request: Request, db: Session = Depends(get_db), user: AdminUser = Depends(require_admin)) -> dict:
    """Load and validate the real inference models (YOLOv8, InsightFace, weapon-class model)."""
    from ..vision.detector import VisionUnavailable

    errors = {}
    try:
        VISION.new_tracker()
    except VisionUnavailable as exc:
        errors["detector"] = str(exc)
    try:
        VISION.face_analyzer()
        VISION.reload_templates()
    except VisionUnavailable as exc:
        errors["face"] = str(exc)
    if get_settings().enable_weapon_detection:
        try:
            VISION.weapon_detector()
        except VisionUnavailable as exc:
            errors["weapon"] = str(exc)
    record_audit(db, "system.models_loaded", user=user, request=request, metadata={"errors": errors})
    return {"ok": not errors, "errors": errors, "vision": VISION.status()}


@router.get("/system/logs")
def system_logs(
    level: str | None = Query(default=None, pattern="^(DEBUG|INFO|WARNING|ERROR|CRITICAL)$"),
    q: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=300, ge=1, le=1500),
    _: AdminUser = Depends(require_admin),
) -> list[dict]:
    return LOG_BUFFER.snapshot(level, limit, q)


@router.post("/system/retention/run")
def retention_run(request: Request, db: Session = Depends(get_db), user: AdminUser = Depends(require_admin)) -> dict:
    stats = run_retention(db)
    record_audit(db, "retention.purged", user=user, request=request, metadata=stats)
    return stats


@router.post("/system/demo/seed")
def demo_seed(request: Request, db: Session = Depends(get_db), user: AdminUser = Depends(require_admin)) -> dict:
    if not get_settings().demo_mode:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Demo mode is disabled (DEMO_MODE=false).")
    stats = seed_demo(db)
    record_audit(db, "demo.seeded", user=user, request=request, metadata=stats)
    return stats


@router.post("/system/demo/clear")
def demo_clear(request: Request, db: Session = Depends(get_db), user: AdminUser = Depends(require_admin)) -> dict:
    for worker in CAMERAS.running():
        if worker.mode == "demo":
            CAMERAS.stop(worker.spec.id)
    stats = clear_demo(db)
    record_audit(db, "demo.cleared", user=user, request=request, metadata=stats)
    return stats


# ---------------------------------------------------------------- administrators


@router.get("/admins", response_model=list[UserOut])
def list_admins(db: Session = Depends(get_db), _: AdminUser = Depends(require_admin)) -> list[UserOut]:
    return [UserOut.model_validate(u) for u in db.query(AdminUser).order_by(AdminUser.created_at.asc()).all()]


@router.post("/admins", response_model=UserOut, status_code=201)
def create_admin(payload: AdminCreate, request: Request, db: Session = Depends(get_db), user: AdminUser = Depends(require_admin)) -> UserOut:
    forbid_demo_session(user, "Managing user accounts")
    if db.query(AdminUser).filter(AdminUser.username == payload.username).first():
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Username already exists.")
    try:
        validate_password_strength(payload.password)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
    account = AdminUser(
        username=payload.username,
        display_name=payload.display_name,
        password_hash=hash_password(payload.password),
        role=payload.role,
        password_changed_at=utcnow(),
    )
    db.add(account)
    db.commit()
    record_audit(db, "admin.created", user=user, request=request, target_type="admin_user", target_id=account.id, metadata={"username": account.username, "role": account.role})
    return UserOut.model_validate(account)


@router.patch("/admins/{user_id}", response_model=UserOut)
def update_admin(
    user_id: str,
    payload: AdminUpdate,
    request: Request,
    db: Session = Depends(get_db),
    context: AuthContext = Depends(get_auth),
    _: AdminUser = Depends(require_admin),
) -> UserOut:
    forbid_demo_session(context.user, "Managing user accounts")
    account = db.get(AdminUser, user_id)
    if account is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Administrator not found.")
    changes = payload.model_dump(exclude_unset=True)
    if account.id == context.user.id and (changes.get("role", "admin") != "admin" or changes.get("is_active") is False):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="You cannot demote or deactivate your own account.")
    if (changes.get("role") not in (None, "admin") or changes.get("is_active") is False) and account.role == "admin":
        remaining = db.query(AdminUser).filter(AdminUser.role == "admin", AdminUser.is_active.is_(True), AdminUser.is_demo.is_(False), AdminUser.id != account.id).count()
        if remaining == 0:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="At least one active administrator is required.")
    audit_changes = {}
    if "password" in changes and changes["password"]:
        try:
            validate_password_strength(changes["password"])
        except ValueError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
        account.password_hash = hash_password(changes.pop("password"))
        account.password_changed_at = utcnow()
        audit_changes["password"] = "reset"
        from ..bootstrap import discard_initial_password

        discard_initial_password(account.username)
    else:
        changes.pop("password", None)
    for key, value in changes.items():
        audit_changes[key] = value
        setattr(account, key, value)
    if audit_changes.get("password") or changes.get("is_active") is False or "role" in changes:
        db.query(AdminSession).filter(AdminSession.user_id == account.id, AdminSession.revoked_at.is_(None)).update(
            {AdminSession.revoked_at: utcnow()}, synchronize_session=False
        )
    db.commit()
    record_audit(db, "admin.updated", user=context.user, request=request, target_type="admin_user", target_id=account.id, metadata={"username": account.username, "changes": audit_changes})
    return UserOut.model_validate(account)


@router.delete("/admins/{user_id}")
def delete_admin(user_id: str, request: Request, db: Session = Depends(get_db), user: AdminUser = Depends(require_admin)) -> dict:
    forbid_demo_session(user, "Managing user accounts")
    account = db.get(AdminUser, user_id)
    if account is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Administrator not found.")
    if account.id == user.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="You cannot delete your own account.")
    if account.role == "admin" and db.query(AdminUser).filter(AdminUser.role == "admin", AdminUser.is_active.is_(True), AdminUser.is_demo.is_(False), AdminUser.id != account.id).count() == 0:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="At least one active administrator is required.")
    username = account.username
    db.delete(account)
    db.commit()
    record_audit(db, "admin.deleted", user=user, request=request, target_type="admin_user", target_id=user_id, metadata={"username": username})
    return {"deleted": True}


# ---------------------------------------------------------------- audit


@router.get("/audit", response_model=Page[AuditOut])
def audit_log(
    action: str | None = Query(default=None, max_length=64),
    actor: str | None = Query(default=None, max_length=64),
    q: str | None = Query(default=None, max_length=120),
    start: datetime | None = None,
    end: datetime | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=500),
    db: Session = Depends(get_db),
    _: AdminUser = Depends(require_operator),
) -> Page[AuditOut]:
    query = db.query(AuditLog)
    if action:
        query = query.filter(AuditLog.action.like(f"{action}%"))
    if actor:
        query = query.filter(AuditLog.actor_username == actor)
    if q:
        term = f"%{q}%"
        query = query.filter(or_(AuditLog.action.ilike(term), AuditLog.metadata_json.ilike(term), AuditLog.target_id.ilike(term)))
    if start:
        query = query.filter(AuditLog.created_at >= start)
    if end:
        query = query.filter(AuditLog.created_at < end)
    total = query.count()
    rows = query.order_by(AuditLog.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    items = []
    for row in rows:
        # Built explicitly: ORM models expose SQLAlchemy's ``metadata`` attribute.
        items.append(
            AuditOut(
                id=row.id,
                actor_username=row.actor_username,
                action=row.action,
                target_type=row.target_type,
                target_id=row.target_id,
                metadata=json.loads(row.metadata_json) if row.metadata_json else None,
                ip_address=row.ip_address,
                created_at=row.created_at,
            )
        )
    return Page(items=items, total=total, page=page, page_size=page_size)


@router.get("/audit/actions")
def audit_actions(db: Session = Depends(get_db), _: AdminUser = Depends(require_operator)) -> list[str]:
    return [a for (a,) in db.query(AuditLog.action).distinct().order_by(AuditLog.action).all()]
