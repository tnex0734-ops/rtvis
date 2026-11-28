"""Analyze uploaded media: a video (processed like a camera) or a single photo (not stored)."""

from __future__ import annotations

import secrets
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from ..audit import record_audit
from ..config import PROJECT_DIR
from ..database import get_db
from ..deps import require_admin, require_operator, require_viewer
from ..models import AdminUser, Camera, DetectionEvent, Person, Sighting
from ..schemas import CameraOut
from ..services.camera_manager import CAMERAS
from ..services.photo_analysis import analyze_photo
from ..services.serializers import event_out
from ..settings_store import get_runtime_settings
from ..vision.types import decode_image
from ..services.upload_sessions import UPLOADS, UploadError, write_chunk
from .cameras import (
    attach_local_video,
    attach_uploaded_file,
    camera_out,
    check_video_name,
    store_video,
    upload_limit_bytes,
    uploads_dir,
)

router = APIRouter(prefix="/api/analyze", tags=["analyze"])

PHOTO_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
MAX_PHOTO_BYTES = 15 * 1024 * 1024


def _new_video_code(db: Session) -> str:
    for _ in range(20):
        code = f"VID-{secrets.token_hex(2).upper()}"
        if not db.query(Camera.id).filter(Camera.camera_code == code).first():
            return code
    raise HTTPException(status.HTTP_409_CONFLICT, detail="Could not allocate a video ID; try again.")


def _video_camera(db: Session, camera_id: str) -> Camera:
    camera = db.get(Camera, camera_id)
    if camera is None or camera.source_type != "upload":
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Video analysis not found.")
    return camera


def _counts(db: Session, camera_id: str) -> dict[str, int]:
    rows = (
        db.query(DetectionEvent.event_type, func.count(DetectionEvent.id))
        .filter(DetectionEvent.camera_id == camera_id)
        .group_by(DetectionEvent.event_type)
        .all()
    )
    return {kind: int(count) for kind, count in rows}


def _new_video_camera(db: Session, filename: str | None, name: str | None, loop_video: bool) -> Camera:
    stem = Path(filename or "video").stem[:80] or "video"
    camera = Camera(
        camera_code=_new_video_code(db),
        name=(name.strip() if name and name.strip() else f"Video: {stem}")[:120],
        location_label="Uploaded video",
        source_type="upload",
        source_display="Uploading...",
        enabled=True,
        loop_video=loop_video,
        is_demo=False,
    )
    db.add(camera)
    db.commit()
    return camera


def _require_processing_enabled() -> None:
    if not get_runtime_settings().get("processing_enabled", True):
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Camera processing is disabled by the global kill switch (Settings).")


def _launch(db: Session, camera: Camera, *, start: bool, info: dict, user: AdminUser, request: Request) -> CameraOut:
    record_audit(
        db,
        "analysis.video_started",
        user=user,
        request=request,
        target_type="camera",
        target_id=camera.id,
        metadata={"camera_code": camera.camera_code, **info, "start": start},
    )
    if start:
        try:
            CAMERAS.start(camera)
        except RuntimeError as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    db.refresh(camera)
    return camera_out(camera)


@router.post("/video", response_model=CameraOut, status_code=201)
async def analyze_video(
    request: Request,
    file: UploadFile = File(...),
    name: str | None = Form(default=None, max_length=120),
    loop_video: bool = Form(default=False),
    start: bool = Form(default=True),
    db: Session = Depends(get_db),
    user: AdminUser = Depends(require_admin),
) -> CameraOut:
    """Upload a video and start analysing it straight away (one request).

    The video becomes an ``upload`` source with an automatic ID (``VID-xxxx``). It is processed by
    the real models exactly like a camera: people, recognised faces, objects and weapon-class alerts.
    Hosted deployments limit a single request to about 32 MiB; the interface therefore uses the
    chunked upload (``POST /api/analyze/uploads``), which has no such limit.
    """
    if start:
        _require_processing_enabled()
    camera = _new_video_camera(db, file.filename, name, loop_video)
    try:
        info = await store_video(db, camera, file, user, request)
    except HTTPException:
        db.delete(camera)
        db.commit()
        raise
    return _launch(db, camera, start=start, info=info, user=user, request=request)


# ---------------------------------------------------------------- chunked upload


class UploadCreate(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    size: int = Field(gt=0, description="Total file size in bytes")
    name: str | None = Field(default=None, max_length=120)
    loop_video: bool = False
    camera_id: str | None = Field(default=None, description="Replace the video of this existing upload camera instead of creating one")


class UploadFinish(BaseModel):
    start: bool = True


def _upload_error(exc: UploadError) -> HTTPException:
    return HTTPException(exc.status_code, detail=exc.detail)


@router.post("/uploads", status_code=201)
def create_upload(payload: UploadCreate, db: Session = Depends(get_db), user: AdminUser = Depends(require_admin)) -> dict:
    """Start a chunked video upload. Send the file in ``chunk_size`` pieces, in order, then finish."""
    suffix = check_video_name(payload.filename)
    limit = upload_limit_bytes()
    if payload.size > limit:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, detail=f"Video exceeds {limit // 1_048_576} MB.")
    if payload.camera_id:
        camera = _video_camera(db, payload.camera_id)
        payload.camera_id = camera.id
    session = UPLOADS.create(
        user_id=user.id,
        filename=Path(payload.filename).name[:255],
        size=payload.size,
        suffix=suffix,
        options={"name": payload.name, "loop_video": payload.loop_video, "camera_id": payload.camera_id},
    )
    return {**session.state(), "max_bytes": limit}


@router.put("/uploads/{upload_id}/chunks/{index}")
async def upload_chunk(upload_id: str, index: int, request: Request, user: AdminUser = Depends(require_admin)) -> dict:
    """Store one chunk (raw bytes, ``application/octet-stream``). Retrying a stored chunk is harmless."""
    try:
        session = UPLOADS.get(upload_id, user.id)
        length = request.headers.get("content-length")
        return await write_chunk(session, index, request.stream(), int(length) if length and length.isdigit() else None)
    except UploadError as exc:
        raise _upload_error(exc) from None


@router.get("/uploads/{upload_id}")
def upload_status(upload_id: str, user: AdminUser = Depends(require_admin)) -> dict:
    """Progress of a chunked upload (lets a client resume after a dropped connection)."""
    try:
        return UPLOADS.get(upload_id, user.id).state()
    except UploadError as exc:
        raise _upload_error(exc) from None


@router.delete("/uploads/{upload_id}")
def cancel_upload(upload_id: str, user: AdminUser = Depends(require_admin)) -> dict:
    try:
        UPLOADS.get(upload_id, user.id)
    except UploadError as exc:
        raise _upload_error(exc) from None
    UPLOADS.discard(upload_id)
    return {"cancelled": True}


@router.post("/uploads/{upload_id}/finish", response_model=CameraOut, status_code=201)
async def finish_upload(
    upload_id: str,
    request: Request,
    payload: UploadFinish | None = None,
    db: Session = Depends(get_db),
    user: AdminUser = Depends(require_admin),
) -> CameraOut:
    """Check the received file, attach it to a (new or existing) upload camera and start analysis."""
    start = payload.start if payload is not None else True
    try:
        session = UPLOADS.get(upload_id, user.id)
    except UploadError as exc:
        raise _upload_error(exc) from None
    async with session.lock:
        if not session.complete:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                detail=f"Upload incomplete: {session.received} of {session.size} bytes received (next chunk {session.next_index}).",
            )
        if start:
            _require_processing_enabled()
        options = session.options
        created = False
        if options.get("camera_id"):
            camera = _video_camera(db, options["camera_id"])
        else:
            camera = _new_video_camera(db, session.filename, options.get("name"), bool(options.get("loop_video")))
            created = True
        destination = uploads_dir() / f"{camera.id}-{secrets.token_hex(4)}{session.suffix}"
        session.path.replace(destination)
        UPLOADS.discard(upload_id, delete_file=False)
        try:
            info = await attach_uploaded_file(db, camera, destination, session.filename, user, request)
        except HTTPException:
            if created:
                db.delete(camera)
                db.commit()
            raise
    info["chunked"] = True
    return _launch(db, camera, start=start, info=info, user=user, request=request)


@router.get("/videos")
def list_videos(db: Session = Depends(get_db), _: AdminUser = Depends(require_viewer)) -> list[dict]:
    cameras = db.query(Camera).filter(Camera.source_type == "upload").order_by(Camera.created_at.desc()).all()
    out = []
    for camera in cameras:
        item = camera_out(camera).model_dump(mode="json")
        item["counts"] = _counts(db, camera.id)
        out.append(item)
    return out


@router.get("/videos/{camera_id}")
def video_results(camera_id: str, db: Session = Depends(get_db), _: AdminUser = Depends(require_viewer)) -> dict:
    """Everything found in one analysed video, for the results screen."""
    camera = _video_camera(db, camera_id)
    people = (
        db.query(Person, func.count(Sighting.id), func.min(Sighting.first_seen_at), func.max(Sighting.face_match_confidence))
        .join(Sighting, Sighting.person_id == Person.id)
        .filter(Sighting.camera_id == camera.id)
        .group_by(Person.id)
        .order_by(func.min(Sighting.first_seen_at))
        .all()
    )
    objects = (
        db.query(DetectionEvent.detection_class, func.count(DetectionEvent.id))
        .filter(DetectionEvent.camera_id == camera.id, DetectionEvent.event_type == "object_detected")
        .group_by(DetectionEvent.detection_class)
        .order_by(func.count(DetectionEvent.id).desc())
        .all()
    )
    weapons = (
        db.query(DetectionEvent)
        .options(joinedload(DetectionEvent.camera))
        .filter(DetectionEvent.camera_id == camera.id, DetectionEvent.event_type == "weapon_detected")
        .order_by(DetectionEvent.event_time.asc())
        .limit(100)
        .all()
    )
    sightings_total = db.query(func.count(Sighting.id)).filter(Sighting.camera_id == camera.id).scalar() or 0
    unknown = (
        db.query(func.count(Sighting.id))
        .filter(Sighting.camera_id == camera.id, Sighting.person_id.is_(None))
        .scalar()
        or 0
    )
    return {
        "camera": camera_out(camera).model_dump(mode="json"),
        "counts": _counts(db, camera.id),
        "people_tracked": int(sightings_total),
        "unidentified_people": int(unknown),
        "recognized_people": [
            {
                "person_id": person.id,
                "full_name": person.full_name,
                "roll_number": person.roll_number,
                "is_synthetic": person.is_synthetic,
                "sightings": int(count),
                "first_seen_at": first.isoformat() if first else None,
                "best_match": round(float(best), 3) if best is not None else None,
            }
            for person, count, first, best in people
        ],
        "objects": [{"class": c, "count": int(n)} for c, n in objects if c],
        "weapon_alerts": [event_out(e).model_dump(mode="json") for e in weapons],
    }


@router.post("/photo")
async def analyze_photo_upload(
    request: Request,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: AdminUser = Depends(require_operator),
) -> dict:
    """Check one photo for weapon-class objects, people/objects and enrolled faces. Not stored."""
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in PHOTO_EXTENSIONS:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail=f"Unsupported image type. Use one of: {', '.join(sorted(PHOTO_EXTENSIONS))}.")
    data = await file.read(MAX_PHOTO_BYTES + 1)
    if len(data) > MAX_PHOTO_BYTES:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, detail="Image exceeds 15 MB.")
    image = decode_image(data)
    if image is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="The file could not be decoded as an image.")
    result = await run_in_threadpool(analyze_photo, image, get_runtime_settings())
    record_audit(
        db,
        "analysis.photo_checked",
        user=user,
        request=request,
        target_type="photo",
        metadata={"filename": (file.filename or "")[:120], **result["summary"]},
    )
    return result



# ---------------------------------------------------------------- bundled samples

SAMPLES_DIR = PROJECT_DIR / "data" / "samples"

# Everything here ships with the repository so the product can be tried without own data.
SAMPLE_CATALOGUE: dict[str, dict] = {
    "weapon-video": {
        "kind": "video",
        "path": "video/weapon_photo_sample.mp4",
        "title": "Weapon-class test clip (15 s)",
        "description": "Slow pan over three real photos: a folding knife, a handgun and a car with no weapon. "
        "The real weapon model should raise a knife alert and a handgun alert, and nothing for the car.",
        "expected": "1 knife alert, 1 handgun alert, no alert on the car",
        "credit": "Photos by James Case, rico ang and Micheal Evans via Open Images V7 (CC BY 2.0), resized.",
        "license": "CC BY 2.0 (photos)",
    },
    "walkthrough-video": {
        "kind": "video",
        "path": "video/synthetic_walkthrough.mp4",
        "title": "Synthetic walkthrough (48 s)",
        "description": "AI-generated, fictional people walk through a corridor. Register the sample faces "
        "Person A and Person B first and the video will recognise them; Person C stays Unknown.",
        "expected": "people tracked; A and B recognised if registered; objects such as a backpack",
        "credit": "Generated for RTVIS (fictional people, no real biometric data).",
        "license": "Project sample",
    },
    "pedestrians-video": {
        "kind": "video",
        "path": "video/vtest.avi",
        "title": "Pedestrian street scene (80 s)",
        "description": "OpenCV's public pedestrian sample filmed from above. Good for people tracking and counts; "
        "faces are too small to recognise.",
        "expected": "many people tracked, nobody recognised",
        "credit": "OpenCV samples (Apache-2.0).",
        "license": "Apache-2.0",
    },
    "person-a": {
        "kind": "face",
        "path": "synthetic/synthetic_person_a.jpg",
        "title": "Sample face: Person A",
        "description": "AI-generated, fictional person. Use it to try face registration (suggested ID SYN-A001).",
        "credit": "Generated for RTVIS (fictional person).",
        "license": "Project sample",
    },
    "person-b": {
        "kind": "face",
        "path": "synthetic/synthetic_person_b.jpg",
        "title": "Sample face: Person B",
        "description": "AI-generated, fictional person (suggested ID SYN-B001).",
        "credit": "Generated for RTVIS (fictional person).",
        "license": "Project sample",
    },
    "person-a-alt": {
        "kind": "face",
        "path": "synthetic/synthetic_person_a_alt.jpg",
        "title": "Different photo of Person A",
        "description": "Check this photo after registering Person A: the system should recognise them.",
        "credit": "Generated for RTVIS (fictional person).",
        "license": "Project sample",
    },
    "person-c": {
        "kind": "face",
        "path": "synthetic/synthetic_person_c.jpg",
        "title": "Unregistered person C",
        "description": "Never register this one: checking it should report an unknown face.",
        "credit": "Generated for RTVIS (fictional person).",
        "license": "Project sample",
    },
    "knife-photo": {
        "kind": "weapon",
        "path": "weapons/openimages_knife_4b00a3af.jpg",
        "title": "Photo: folding knife",
        "description": "Real photo for the photo check. Expected: a knife alert.",
        "credit": '"Kershaw Crown" by James Case (CC BY 2.0), via Open Images V7, resized.',
        "license": "CC BY 2.0",
    },
    "handgun-photo": {
        "kind": "weapon",
        "path": "weapons/openimages_handgun_c7c3b5fc.jpg",
        "title": "Photo: handgun",
        "description": "Real photo for the photo check. Expected: a handgun alert.",
        "credit": '"pt809 with tlr4" by rico ang (CC BY 2.0), via Open Images V7, resized.',
        "license": "CC BY 2.0",
    },
    "negative-photo": {
        "kind": "weapon",
        "path": "weapons/openimages_negative_car_00d9efcc.jpg",
        "title": "Photo: car (no weapon)",
        "description": "Negative example. Expected: no weapon-class alert.",
        "credit": '"Edd and Gimp" by Micheal Evans (CC BY 2.0), via Open Images V7, resized.',
        "license": "CC BY 2.0",
    },
}


def _sample(key: str) -> tuple[dict, Path]:
    item = SAMPLE_CATALOGUE.get(key)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Unknown sample.")
    path = (SAMPLES_DIR / item["path"]).resolve()
    if SAMPLES_DIR.resolve() not in path.parents or not path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="This sample file is not installed on the server.")
    return item, path


@router.get("/samples")
def list_samples(_: AdminUser = Depends(require_viewer)) -> list[dict]:
    """Bundled sample videos and photos (with credits) for trying the product without own data."""
    out = []
    for key, item in SAMPLE_CATALOGUE.items():
        path = SAMPLES_DIR / item["path"]
        out.append(
            {
                "key": key,
                **{k: v for k, v in item.items() if k != "path"},
                "filename": Path(item["path"]).name,
                "available": path.is_file(),
                "bytes": path.stat().st_size if path.is_file() else None,
            }
        )
    return out


@router.get("/samples/{key}/file")
def sample_file(key: str, _: AdminUser = Depends(require_viewer)) -> FileResponse:
    item, path = _sample(key)
    media = {".mp4": "video/mp4", ".avi": "video/x-msvideo", ".jpg": "image/jpeg"}.get(path.suffix.lower(), "application/octet-stream")
    return FileResponse(path, media_type=media, filename=path.name)


class SampleRun(BaseModel):
    key: str = Field(min_length=1, max_length=40)


@router.post("/sample", response_model=CameraOut, status_code=201)
def analyze_sample(
    payload: SampleRun, request: Request, db: Session = Depends(get_db), user: AdminUser = Depends(require_admin)
) -> CameraOut:
    """Analyse one of the bundled sample videos exactly like an uploaded video (one click)."""
    item, path = _sample(payload.key)
    if item["kind"] != "video":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Only sample videos can be analysed this way.")
    if not get_runtime_settings().get("processing_enabled", True):
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Camera processing is disabled by the global kill switch (Settings).")
    camera = Camera(
        camera_code=_new_video_code(db),
        name=f"Sample: {item['title']}"[:120],
        location_label="Uploaded video",
        source_type="upload",
        source_display="Preparing sample...",
        enabled=True,
        loop_video=False,
        is_demo=False,
    )
    db.add(camera)
    db.commit()
    attach_local_video(db, camera, path)
    record_audit(
        db,
        "analysis.video_started",
        user=user,
        request=request,
        target_type="camera",
        target_id=camera.id,
        metadata={"camera_code": camera.camera_code, "sample": payload.key, "filename": path.name, "start": True},
    )
    try:
        CAMERAS.start(camera)
    except RuntimeError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    db.refresh(camera)
    return camera_out(camera)
