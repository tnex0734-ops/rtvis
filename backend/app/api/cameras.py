"""Camera configuration, uploaded video sources, connection tests and worker lifecycle."""

from __future__ import annotations

import re
import secrets
import shutil
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..audit import record_audit
from ..config import get_settings
from ..database import get_db
from ..deps import require_admin, require_operator, require_viewer
from ..models import AdminUser, Camera, DetectionEvent
from ..schemas import CameraCreate, CameraOut, CameraRuntime, CameraTestResult, CameraUpdate
from ..security import decrypt_text, encrypt_text, mask_source_uri
from ..services.camera_manager import CAMERAS, load_spec
from ..services.camera_sources import VIDEO_EXTENSIONS, probe_video_file, test_source
from ..settings_store import get_runtime_settings, update_settings

router = APIRouter(prefix="/api/cameras", tags=["cameras"])

ALLOWED_STREAM_SCHEMES = {"rtsp", "rtsps", "http", "https", "rtmp"}


def _uploads_dir() -> Path:
    return get_settings().subdir("uploads")


def _get_camera(db: Session, camera_id: str) -> Camera:
    camera = db.get(Camera, camera_id)
    if camera is None:
        camera = db.query(Camera).filter(Camera.camera_code == camera_id.upper()).one_or_none()
    if camera is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Camera not found.")
    return camera


def camera_out(camera: Camera) -> CameraOut:
    out = CameraOut.model_validate(camera)
    runtime = CAMERAS.runtime(camera.id)
    out.runtime = CameraRuntime(**{k: v for k, v in runtime.items() if k in CameraRuntime.model_fields})
    if camera.source_type == "upload" and camera.source_uri_encrypted:
        try:
            out.has_video = Path(decrypt_text(camera.source_uri_encrypted)).exists()
        except Exception:
            out.has_video = False
    return out


def _validate_source(source_type: str, source_uri: str | None, webcam_index: int | None) -> tuple[str | None, str | None]:
    """Returns (plaintext target to encrypt, display-safe description)."""
    if source_type == "webcam":
        index = webcam_index if webcam_index is not None else (int(source_uri) if source_uri and source_uri.isdigit() else 0)
        return str(index), f"Server webcam index {index}"
    if source_type == "rtsp":
        if not source_uri:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="A stream URL is required for RTSP/IP cameras.")
        uri = source_uri.strip()
        try:
            parts = urlsplit(uri)
        except ValueError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Stream URL is not valid.") from exc
        if parts.scheme.lower() not in ALLOWED_STREAM_SCHEMES or not parts.hostname:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Stream URL must start with rtsp://, rtsps://, rtmp://, http:// or https:// and include a host.",
            )
        if re.search(r"\s", uri):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Stream URL must not contain spaces.")
        return uri, mask_source_uri(uri)
    if source_type == "browser":
        return None, "Operator browser camera (getUserMedia relay)"
    if source_type == "demo":
        return "demo://synthetic", "Synthetic footage generator (DEMO DATA)"
    if source_type == "upload":
        return None, "No video uploaded yet"
    raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Unsupported source type.")


@router.get("", response_model=list[CameraOut])
def list_cameras(db: Session = Depends(get_db), _: AdminUser = Depends(require_viewer)) -> list[CameraOut]:
    cameras = db.query(Camera).order_by(Camera.is_demo.asc(), Camera.camera_code.asc()).all()
    return [camera_out(c) for c in cameras]


@router.post("", response_model=CameraOut, status_code=201)
def create_camera(
    payload: CameraCreate, request: Request, db: Session = Depends(get_db), user: AdminUser = Depends(require_admin)
) -> CameraOut:
    if db.query(Camera).filter(Camera.camera_code == payload.camera_code).first():
        raise HTTPException(status.HTTP_409_CONFLICT, detail=f"Camera ID {payload.camera_code} already exists.")
    target, display = _validate_source(payload.source_type, payload.source_uri, payload.webcam_index)
    camera = Camera(
        camera_code=payload.camera_code,
        name=payload.name,
        location_label=payload.location_label,
        source_type=payload.source_type,
        source_uri_encrypted=encrypt_text(target) if target else None,
        source_display=display,
        enabled=payload.enabled,
        loop_video=payload.loop_video,
        is_demo=payload.source_type == "demo",
    )
    db.add(camera)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Camera ID already exists.") from exc
    record_audit(
        db,
        "camera.created",
        user=user,
        request=request,
        target_type="camera",
        target_id=camera.id,
        metadata={"camera_code": camera.camera_code, "source_type": camera.source_type, "source": display},
    )
    return camera_out(camera)


@router.post("/stop-all")
def stop_all(
    request: Request,
    disable_processing: bool = True,
    db: Session = Depends(get_db),
    user: AdminUser = Depends(require_operator),
) -> dict:
    """Global kill switch: stop every worker and (by default) block new starts."""
    if disable_processing:
        update_settings(db, {"processing_enabled": False}, user.id)
    stopped = CAMERAS.stop_all()
    for camera in db.query(Camera).all():
        camera.status = "offline"
    db.commit()
    record_audit(
        db, "camera.kill_switch", user=user, request=request, metadata={"stopped": stopped, "processing_disabled": disable_processing}
    )
    return {"stopped": stopped, "processing_enabled": get_runtime_settings().get("processing_enabled")}


@router.post("/resume-processing")
def resume_processing(request: Request, db: Session = Depends(get_db), user: AdminUser = Depends(require_operator)) -> dict:
    update_settings(db, {"processing_enabled": True}, user.id)
    record_audit(db, "camera.processing_resumed", user=user, request=request)
    return {"processing_enabled": True}


def personal_camera_code(user: AdminUser) -> str:
    """Stable camera ID for a user's own browser camera, e.g. ``MYCAM-3F9A1C``."""
    import hashlib

    return f"MYCAM-{hashlib.sha256(user.id.encode()).hexdigest()[:6].upper()}"


@router.post("/personal", response_model=CameraOut)
def personal_camera(request: Request, db: Session = Depends(get_db), user: AdminUser = Depends(require_operator)) -> CameraOut:
    """Return the signed-in user's own browser camera, creating it on first use.

    Used by the "Use my camera" page: the device camera (getUserMedia) is relayed to this
    ``browser`` source, which runs the same detection, tracking and face recognition as any
    other camera. No administrator set-up is needed.
    """
    code = personal_camera_code(user)
    camera = db.query(Camera).filter(Camera.camera_code == code).one_or_none()
    if camera is not None:
        if camera.source_type != "browser":
            raise HTTPException(status.HTTP_409_CONFLICT, detail=f"Camera ID {code} is in use by another kind of camera.")
        if not camera.enabled:
            camera.enabled = True
            db.commit()
        return camera_out(camera)
    owner = (user.display_name or user.username).strip()[:80]
    camera = Camera(
        camera_code=code,
        name=f"{owner}'s camera (browser)",
        location_label="Browser camera of " + user.username,
        source_type="browser",
        source_display="Operator browser camera (getUserMedia relay)",
        enabled=True,
        loop_video=False,
        is_demo=False,
    )
    db.add(camera)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()  # created by a parallel request
        camera = db.query(Camera).filter(Camera.camera_code == code).one()
        return camera_out(camera)
    record_audit(
        db,
        "camera.created",
        user=user,
        request=request,
        target_type="camera",
        target_id=camera.id,
        metadata={"camera_code": code, "source_type": "browser", "via": "personal camera"},
    )
    return camera_out(camera)


@router.get("/{camera_id}", response_model=CameraOut)
def get_camera(camera_id: str, db: Session = Depends(get_db), _: AdminUser = Depends(require_viewer)) -> CameraOut:
    return camera_out(_get_camera(db, camera_id))


@router.patch("/{camera_id}", response_model=CameraOut)
def update_camera(
    camera_id: str,
    payload: CameraUpdate,
    request: Request,
    db: Session = Depends(get_db),
    user: AdminUser = Depends(require_admin),
) -> CameraOut:
    camera = _get_camera(db, camera_id)
    changes = payload.model_dump(exclude_unset=True)
    audit_changes: dict[str, object] = {}
    if "source_uri" in changes or "webcam_index" in changes:
        if camera.source_type in {"webcam", "rtsp"}:
            target, display = _validate_source(camera.source_type, changes.get("source_uri"), changes.get("webcam_index"))
            camera.source_uri_encrypted = encrypt_text(target) if target else None
            camera.source_display = display
            audit_changes["source"] = display  # masked
        changes.pop("source_uri", None)
        changes.pop("webcam_index", None)
    for key, value in changes.items():
        audit_changes[key] = value
        setattr(camera, key, value)
    db.commit()
    if camera.enabled is False:
        CAMERAS.stop(camera.id)
    record_audit(db, "camera.updated", user=user, request=request, target_type="camera", target_id=camera.id, metadata={"changes": audit_changes})
    return camera_out(camera)


@router.delete("/{camera_id}")
def delete_camera(
    camera_id: str, request: Request, db: Session = Depends(get_db), user: AdminUser = Depends(require_admin)
) -> dict:
    camera = _get_camera(db, camera_id)
    CAMERAS.stop(camera.id)
    events = db.query(DetectionEvent).filter(DetectionEvent.camera_id == camera.id).count()
    if camera.source_type == "upload" and camera.source_uri_encrypted:
        try:
            Path(decrypt_text(camera.source_uri_encrypted)).unlink(missing_ok=True)
        except Exception:
            pass
    code = camera.camera_code
    db.delete(camera)
    db.commit()
    record_audit(
        db, "camera.deleted", user=user, request=request, target_type="camera", target_id=camera_id, metadata={"camera_code": code, "events_deleted": events}
    )
    return {"deleted": True, "events_deleted": events}


def uploads_dir() -> Path:
    return _uploads_dir()


def check_video_name(filename: str | None) -> str:
    """Return the lower-case extension, or raise 415 for unsupported video types."""
    suffix = Path(filename or "").suffix.lower()
    if suffix not in VIDEO_EXTENSIONS:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail=f"Unsupported video type. Use one of: {', '.join(sorted(VIDEO_EXTENSIONS))}.")
    return suffix


def upload_limit_bytes() -> int:
    return get_settings().max_upload_mb * 1024 * 1024


async def store_video(db: Session, camera: Camera, file: UploadFile, user: AdminUser, request: Request) -> dict:
    """Validate, save and probe an uploaded video (single request), then attach it to ``camera``."""
    suffix = check_video_name(file.filename)
    limit = upload_limit_bytes()
    destination = _uploads_dir() / f"{camera.id}-{secrets.token_hex(4)}{suffix}"
    size = 0
    with destination.open("wb") as handle:
        while chunk := await file.read(1024 * 1024):
            size += len(chunk)
            if size > limit:
                handle.close()
                destination.unlink(missing_ok=True)
                raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, detail=f"Video exceeds {get_settings().max_upload_mb} MB.")
            handle.write(chunk)
    return await attach_uploaded_file(db, camera, destination, file.filename, user, request)


async def attach_uploaded_file(
    db: Session, camera: Camera, path: Path, filename: str | None, user: AdminUser, request: Request
) -> dict:
    """Probe a fully received video file and make it the source of ``camera``.

    Shared by the single-request upload and the chunked upload. The file is deleted when it
    is empty or cannot be decoded; a previous upload of the same camera is replaced.
    """
    size = path.stat().st_size if path.exists() else 0
    if size == 0:
        path.unlink(missing_ok=True)
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="The uploaded file is empty.")
    probe = await run_in_threadpool(probe_video_file, path)
    if probe is None:
        path.unlink(missing_ok=True)
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="The file could not be decoded as video. Re-export it as H.264 MP4 (or another listed format) and upload it again.",
        )
    CAMERAS.stop(camera.id)
    if camera.source_uri_encrypted:
        try:
            old = Path(decrypt_text(camera.source_uri_encrypted))
            if old.parent == _uploads_dir() and old != path:
                old.unlink(missing_ok=True)
        except Exception:
            pass
    camera.source_uri_encrypted = encrypt_text(str(path))
    camera.source_display = f"Uploaded video: {(filename or 'video')[:120]} ({size / 1_048_576:.1f} MB, {probe['width']}x{probe['height']})"
    db.commit()
    metadata = {"filename": filename, "bytes": size, "width": probe["width"], "height": probe["height"]}
    record_audit(db, "camera.video_uploaded", user=user, request=request, target_type="camera", target_id=camera.id, metadata=metadata)
    return metadata


@router.post("/{camera_id}/video", response_model=CameraOut)
async def upload_video(
    camera_id: str,
    request: Request,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: AdminUser = Depends(require_admin),
) -> CameraOut:
    camera = _get_camera(db, camera_id)
    if camera.source_type != "upload":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Videos can only be uploaded to 'upload' cameras.")
    await store_video(db, camera, file, user, request)
    return camera_out(camera)


def attach_local_video(db: Session, camera: Camera, source: Path) -> None:
    """Used by the CLI to attach a sample video without an HTTP upload."""
    destination = _uploads_dir() / f"{camera.id}-{secrets.token_hex(4)}{source.suffix.lower()}"
    shutil.copyfile(source, destination)
    camera.source_uri_encrypted = encrypt_text(str(destination))
    camera.source_display = f"Uploaded video: {source.name} ({destination.stat().st_size / 1_048_576:.1f} MB)"
    db.commit()


@router.post("/{camera_id}/test", response_model=CameraTestResult)
async def test_camera(
    camera_id: str, request: Request, db: Session = Depends(get_db), user: AdminUser = Depends(require_operator)
) -> CameraTestResult:
    import time

    camera = _get_camera(db, camera_id)
    spec = load_spec(camera)
    started = time.perf_counter()
    if CAMERAS.get(camera.id) and CAMERAS.get(camera.id).is_alive() and camera.source_type == "webcam":  # type: ignore[union-attr]
        result = {"ok": True, "message": "Camera is currently streaming; the device is in use by its worker."}
    else:
        result = await run_in_threadpool(test_source, spec)
    elapsed = (time.perf_counter() - started) * 1000
    record_audit(
        db, "camera.tested", user=user, request=request, target_type="camera", target_id=camera.id, metadata={"ok": result.get("ok"), "message": result.get("message")}
    )
    return CameraTestResult(elapsed_ms=round(elapsed, 1), **result)


@router.post("/{camera_id}/start", response_model=CameraOut)
def start_camera(
    camera_id: str, request: Request, db: Session = Depends(get_db), user: AdminUser = Depends(require_operator)
) -> CameraOut:
    camera = _get_camera(db, camera_id)
    if camera.source_type == "upload" and not camera.source_uri_encrypted:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Upload a video file for this camera first.")
    if camera.source_type == "upload" and not camera_out(camera).has_video:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail=(
                "The video file is no longer on the server (hosted servers discard uploaded files when they "
                "restart). Results found so far are kept. Upload the video again to analyse it again."
            ),
        )
    try:
        CAMERAS.start(camera)
    except RuntimeError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    record_audit(db, "camera.started", user=user, request=request, target_type="camera", target_id=camera.id, metadata={"camera_code": camera.camera_code})
    return camera_out(camera)


@router.post("/{camera_id}/stop", response_model=CameraOut)
def stop_camera(
    camera_id: str, request: Request, db: Session = Depends(get_db), user: AdminUser = Depends(require_operator)
) -> CameraOut:
    camera = _get_camera(db, camera_id)
    CAMERAS.stop(camera.id)
    db.refresh(camera)
    camera.status = "offline"
    db.commit()
    record_audit(db, "camera.stopped", user=user, request=request, target_type="camera", target_id=camera.id, metadata={"camera_code": camera.camera_code})
    return camera_out(camera)


@router.post("/{camera_id}/reconnect", response_model=CameraOut)
def reconnect_camera(
    camera_id: str, request: Request, db: Session = Depends(get_db), user: AdminUser = Depends(require_operator)
) -> CameraOut:
    camera = _get_camera(db, camera_id)
    CAMERAS.stop(camera.id)
    try:
        CAMERAS.start(camera)
    except RuntimeError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    record_audit(db, "camera.reconnected", user=user, request=request, target_type="camera", target_id=camera.id)
    return camera_out(camera)


@router.get("/{camera_id}/status")
def camera_status(camera_id: str, db: Session = Depends(get_db), _: AdminUser = Depends(require_viewer)) -> dict:
    camera = _get_camera(db, camera_id)
    return {
        "camera_id": camera.id,
        "camera_code": camera.camera_code,
        "status": camera.status,
        "last_error": camera.last_error,
        "last_seen_at": camera.last_seen_at.isoformat() if camera.last_seen_at else None,
        "runtime": CAMERAS.runtime(camera.id),
    }
