"""FastAPI application: REST + WebSocket API and the compiled React single-page app."""

from __future__ import annotations

import asyncio
import logging
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import text
from starlette.exceptions import HTTPException as StarletteHTTPException

from .api import admin, analyze, auth, cameras, events, people, reports, ws
from .audit import configure_logging
from .config import PROJECT_DIR, get_settings
from .database import SessionLocal
from .models import Camera
from .security import redact_text
from .services.camera_manager import CAMERAS
from .services.evidence import BUS
from .services.retention import RetentionScheduler
from .settings_store import ensure_defaults

log = logging.getLogger("rtvis.app")

STATIC_DIR = Path(get_settings().static_dir) if get_settings().static_dir else PROJECT_DIR / "client" / "dist"


def _bootstrap() -> None:
    """Migrate, seed runtime defaults, bootstrap an admin from env and reset stale camera states."""
    from .bootstrap import bootstrap_admin_from_env, ensure_prototype_user, verify_encryption_key
    from .migrations import startup_lock, upgrade_database
    from .security import get_fernet, get_secret_key, key_source

    # Fail fast: production needs RTVIS_MASTER_KEY (or SECRET_KEY + DATA_ENCRYPTION_KEY).
    get_secret_key()
    get_fernet()
    settings = get_settings()
    upgrade_database()
    with startup_lock():
        with SessionLocal() as db:
            key_state = verify_encryption_key(db)
            ensure_defaults(db)
            if settings.require_auth or settings.bootstrap_admin_password:
                bootstrap_admin_from_env(db)
            if not settings.require_auth:
                ensure_prototype_user(db)
            if settings.uses_local_sqlite:
                # One container owns a SQLite file, so every camera is offline after a restart.
                # A shared database may have cameras running in other instances: leave those.
                db.query(Camera).filter(Camera.status != "offline").update({Camera.status: "offline"}, synchronize_session=False)
            db.commit()
    log.info("Database %s ready; encryption key %s (%s)", settings.database_dialect, key_state, key_source())


def _preload_models() -> None:
    from .vision.registry import VISION

    try:
        VISION.face_analyzer()
        VISION.reload_templates()
        VISION.new_tracker()
        log.info("Vision models preloaded")
    except Exception as exc:  # pragma: no cover - depends on local model files
        log.warning("Model preload failed: %s", exc)


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    try:
        _bootstrap()
    except Exception as exc:
        # One short line before uvicorn's (long, often truncated) lifespan traceback.
        log.critical("RTVIS cannot start: %s", redact_text(f"{type(exc).__name__}: {exc}"))
        raise
    BUS.bind_loop(asyncio.get_running_loop())
    scheduler = RetentionScheduler()
    scheduler.start()
    if settings.enable_vision and settings.preload_models:
        threading.Thread(target=_preload_models, name="model-preload", daemon=True).start()
    log.info(
        "RTVIS started (env=%s, demo_mode=%s, demo_access=%s, vision=%s)",
        settings.environment_label, settings.demo_mode, settings.demo_access_enabled, settings.enable_vision,
    )
    if settings.is_production and settings.demo_access_enabled:
        log.warning(
            "DEMO_ACCESS is enabled in production: anyone who can reach this server can open a demo "
            "Admin/Operator/Viewer session without a password. Set DEMO_ACCESS=false for real deployments."
        )
    try:
        yield
    finally:
        scheduler.stop()
        stopped = await asyncio.to_thread(CAMERAS.stop_all)
        log.info("RTVIS stopped; %d camera worker(s) shut down", stopped)


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="RTVIS API",
        description=(
            "Real-Time Visual Intelligence System. All routes except /api/health and /api/auth/login "
            "require a Bearer session token. AI matches are advisory and require human verification."
        ),
        version="1.0.0",
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url="/api/redoc",
        openapi_url="/api/openapi.json",
    )

    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_credentials=False,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type"],
        )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        try:
            response = await call_next(request)
        except Exception as exc:  # last-resort: never leak stack traces to clients
            log.error("Unhandled error on %s %s: %s", request.method, request.url.path, redact_text(repr(exc)), exc_info=exc)
            response = JSONResponse(
                status_code=500, content={"detail": "Internal server error. The error was logged for administrators."}
            )
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
        errors = []
        for err in exc.errors():
            location = ".".join(str(p) for p in err.get("loc", []) if p not in ("body", "query", "path"))
            message = str(err.get("msg", "Invalid value")).removeprefix("Value error, ")
            errors.append({"field": location or None, "message": message})
        summary = "; ".join(f"{e['field']}: {e['message']}" if e["field"] else e["message"] for e in errors[:4])
        return JSONResponse(status_code=422, content={"detail": summary or "Invalid request.", "errors": errors})

    @app.exception_handler(StarletteHTTPException)
    async def http_handler(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
        return JSONResponse(status_code=exc.status_code, content={"detail": detail}, headers=getattr(exc, "headers", None))

    @app.get("/api/health", tags=["system"])
    def health() -> dict:
        database = "ok"
        try:
            with SessionLocal() as db:
                db.execute(text("SELECT 1"))
        except Exception:  # pragma: no cover
            database = "error"
        return {"status": "ok" if database == "ok" else "degraded", "database": database}

    for module in (auth, people, cameras, analyze, events, reports, admin, ws):
        app.include_router(module.router)

    if settings.serve_frontend:
        _mount_frontend(app)
    return app


def _mount_frontend(app: FastAPI) -> None:
    index = STATIC_DIR / "index.html"

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        if full_path.startswith(("api/", "ws/")) or full_path in {"api", "ws"}:
            return JSONResponse(status_code=404, content={"detail": "Not found."})
        if full_path:
            candidate = (STATIC_DIR / full_path).resolve()
            if candidate.is_file() and STATIC_DIR.resolve() in candidate.parents:
                headers = {"Cache-Control": "public, max-age=31536000, immutable"} if full_path.startswith("assets/") else {"Cache-Control": "no-cache"}
                return FileResponse(candidate, headers=headers)
            if full_path.startswith("assets/") or "." in Path(full_path).name:
                return JSONResponse(status_code=404, content={"detail": "Not found."})
        if not index.exists():
            return JSONResponse(
                status_code=503,
                content={"detail": "Frontend build not found. Run `pnpm --dir client build` (see README)."},
            )
        return FileResponse(index, headers={"Cache-Control": "no-cache"})


app = create_app()
