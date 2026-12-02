"""RTVIS command-line tools.

Usage (from the ``backend`` directory, inside the virtualenv)::

    python -m app.cli check-config         # validate keys/database settings; exit 78 if RTVIS cannot start
    python -m app.cli migrate
    python -m app.cli create-admin --username admin [--role admin|operator|viewer] [--password ...]
    python -m app.cli bootstrap-admin      # first start only: creates 'admin' if no administrator exists
    python -m app.cli reset-password --username admin
    python -m app.cli seed-demo            # synthetic, clearly labelled DEMO records
    python -m app.cli clear-demo
    python -m app.cli download-models      # YOLOv8n + InsightFace buffalo_l + weapon model (YOLOv8s Open Images V7)
    python -m app.cli check-models
    python -m app.cli add-video-camera --code CAM-VIDEO-01 --name "Sample video" --file ../data/samples/video.mp4
    python -m app.cli retention
"""

from __future__ import annotations

import argparse
import getpass
import json
import sys
from pathlib import Path

from .config import get_settings


def _db():
    from .database import SessionLocal
    from .migrations import upgrade_database
    from .settings_store import ensure_defaults

    upgrade_database()
    db = SessionLocal()
    ensure_defaults(db)
    return db


def cmd_migrate(_: argparse.Namespace) -> int:
    from .migrations import upgrade_database

    upgrade_database()
    print("Database migrated to head.")
    return 0


EX_CONFIG = 78  # sysexits.h: configuration error


def cmd_check_config(args: argparse.Namespace) -> int:
    """Validate the start-up configuration before anything else runs (container entrypoint).

    Prints one summary line (``RTVIS configuration: ...``) and, for each problem, a single
    ``RTVIS cannot start: ...`` line on stderr, then exits with code 78. Hosting platforms often
    truncate long start-up logs; a lifespan traceback can hide its own message, this cannot.
    Secret values and their lengths are never printed; database host names are not printed.
    """
    from pydantic import ValidationError
    from pydantic_settings import SettingsError
    from sqlalchemy.exc import SQLAlchemyError

    from .config import Settings
    from .security import ConfigurationError, get_fernet, get_secret_key, key_source, validate_password_strength

    def fail(message: str) -> int:
        print(f"RTVIS cannot start: {message}", file=sys.stderr, flush=True)
        return EX_CONFIG

    try:
        settings = get_settings()
    except ValidationError as exc:
        # Only report known field names. Pydantic error messages can contain the raw input.
        errors = exc.errors(include_input=False, include_context=False)
        fields = {loc[0] for error in errors if (loc := error["loc"]) and loc[0] in Settings.model_fields}
        names = ", ".join(name.upper() for name in sorted(fields))
        return fail(f"Invalid setting: {names}." if names else "Invalid application settings.")
    except (SettingsError, OSError, ValueError):
        return fail("Application settings could not be loaded. Check the environment configuration.")

    problems: list[str] = []
    warnings: list[str] = []

    try:
        # Importing database constructs the actual engine (including driver/URL validation)
        # but opens no connection. Keep that import inside this error boundary.
        from .database import mysql_tls_enabled

        dialect = settings.database_dialect
        local_sqlite = settings.uses_local_sqlite
        if local_sqlite:
            database = "SQLite file in DATA_DIR"
        elif dialect == "sqlite":
            database = "SQLite (outside DATA_DIR)"
        elif dialect == "mysql":
            tls = "TLS verified" if mysql_tls_enabled(settings.resolved_database_url) else "TLS off"
            database = f"MySQL/TiDB server ({tls})"
        else:
            database = "postgresql server" if dialect == "postgresql" else "external server"
    except (SQLAlchemyError, OSError, ValueError, TypeError, ImportError):
        return fail("DATABASE_URL could not be used. Check its format, database driver and storage path.")

    try:
        get_secret_key()
        get_fernet()
    except ConfigurationError as exc:
        problems.append(str(exc))
    except (OSError, UnicodeError):
        return fail("Local key storage could not be read or written. Check DATA_DIR and its permissions.")

    if settings.bootstrap_admin_password:
        admin = "from RTVIS_ADMIN_PASSWORD"
        try:
            validate_password_strength(settings.bootstrap_admin_password)
        except ValueError as exc:
            message = f"RTVIS_ADMIN_PASSWORD is not accepted: {exc} Sign-in with it will not work until it is replaced."
            (problems if args.strict else warnings).append(message)
    else:
        admin = "not configured"

    if settings.is_production and local_sqlite:
        warnings.append(
            "data is kept in a SQLite file on the container disk. On hosts with temporary container "
            "storage it is lost on every restart or redeploy; set DATABASE_URL to a MySQL/TiDB or "
            "PostgreSQL database (docs/DEPLOYMENT.md, section 11)."
        )

    try:
        keys = key_source()
    except Exception:  # pragma: no cover - defensive, key_source only reads settings
        keys = "unknown"
    print(
        f"RTVIS configuration: env={settings.environment_label}; database={database}; keys={keys}; admin password={admin}",
        flush=True,
    )
    for warning in warnings:
        print(f"RTVIS warning: {warning}", file=sys.stderr, flush=True)
    for problem in problems:
        print(f"RTVIS cannot start: {problem}", file=sys.stderr, flush=True)
    return EX_CONFIG if problems else 0


def cmd_create_admin(args: argparse.Namespace) -> int:
    from .bootstrap import create_user, generate_password

    password = args.password
    generated = False
    if not password and args.prompt:
        password = getpass.getpass("Password (min 10 chars, letters and digits): ")
    if not password:
        password = generate_password()
        generated = True
    db = _db()
    try:
        user = create_user(db, args.username, password, args.role, args.display_name)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    finally:
        db.close()
    print(f"Created {user.role} account '{user.username}'.")
    if generated:
        print(f"Generated password (shown once, store it securely): {password}")
    return 0


def cmd_bootstrap_admin(args: argparse.Namespace) -> int:
    """Idempotent first-start bootstrap used by the container entrypoint.

    * An administrator already exists  -> nothing happens.
    * BOOTSTRAP_ADMIN_USERNAME/PASSWORD -> that account is created.
    * Otherwise -> ``--username`` is created with a generated password, printed once to
      stdout (never to the application log buffer) and written to
      DATA_DIR/.secrets/initial-admin-password (mode 600). Change it after signing in.
    """
    import os

    from .bootstrap import bootstrap_admin_from_env, create_user, generate_password
    from .models import AdminUser

    from .config import get_settings
    from .migrations import startup_lock

    if get_settings().bootstrap_admin_password:
        # Configured password (RTVIS_ADMIN_PASSWORD): create, recover or leave unchanged.
        # Never generate or print a password in this mode.
        with startup_lock():
            db = _db()
            try:
                user = bootstrap_admin_from_env(db, warn=False)
            finally:
                db.close()
        if user is not None:
            print(f"Administrator '{user.username}' is set up with the configured password (RTVIS_ADMIN_PASSWORD).")
        else:
            print("Administrator bootstrap: configured password already applied; nothing to do.")
        return 0
    db = _db()
    try:
        if db.query(AdminUser).filter(AdminUser.role == "admin", AdminUser.is_demo.is_(False)).count() > 0:
            print("An administrator account already exists; bootstrap skipped.")
            return 0
        password = generate_password(20)
        try:
            user = create_user(db, args.username, password, "admin", "Administrator")
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
    finally:
        db.close()

    from .security import _local_secret_file

    target = _local_secret_file("initial-admin-password")  # DATA_DIR/.secrets, mode 700
    target.write_text(f"username={user.username}\npassword={password}\n")
    try:
        os.chmod(target, 0o600)
    except OSError:
        pass
    banner = "=" * 72
    print(banner)
    print(f"RTVIS first start: created administrator '{user.username}'")
    print(f"Initial password (shown once): {password}")
    print(f"Also stored in {target} (mode 600). Change it under Settings > My account.")
    print(banner)
    return 0


def cmd_reset_password(args: argparse.Namespace) -> int:
    from .bootstrap import generate_password
    from .database import utcnow
    from .models import AdminSession, AdminUser
    from .security import hash_password, validate_password_strength

    db = _db()
    try:
        user = db.query(AdminUser).filter(AdminUser.username == args.username.lower()).one_or_none()
        if user is None:
            print("Error: user not found.", file=sys.stderr)
            return 1
        password = args.password or generate_password()
        validate_password_strength(password)
        user.password_hash = hash_password(password)
        user.password_changed_at = utcnow()
        db.query(AdminSession).filter(AdminSession.user_id == user.id, AdminSession.revoked_at.is_(None)).update(
            {AdminSession.revoked_at: utcnow()}, synchronize_session=False
        )
        db.commit()
        from .bootstrap import discard_initial_password

        discard_initial_password(user.username)
    finally:
        db.close()
    print(f"Password reset for '{args.username}'. All existing sessions were revoked.")
    if not args.password:
        print(f"New password (shown once): {password}")
    return 0


def cmd_seed_demo(args: argparse.Namespace) -> int:
    from .services.seed import seed_demo

    db = _db()
    try:
        stats = seed_demo(db, days=args.days, with_history=not args.no_history)
    finally:
        db.close()
    print("Seeded synthetic DEMO data:", json.dumps(stats))
    return 0


def cmd_clear_demo(_: argparse.Namespace) -> int:
    from .services.seed import clear_demo

    db = _db()
    try:
        stats = clear_demo(db)
    finally:
        db.close()
    print("Removed DEMO data:", json.dumps(stats))
    return 0


def _download_ultralytics_weights(target: Path, label: str) -> None:
    """Download official Ultralytics weights by filename if missing."""
    import os

    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        print(f"Downloading {label} weights to {target} ...")
        from ultralytics import YOLO

        cwd = os.getcwd()
        os.chdir(target.parent)
        try:
            YOLO(target.name)  # Ultralytics downloads official weights by name
        finally:
            os.chdir(cwd)
    print(f"{label} weights: {target} ({target.stat().st_size / 1_048_576:.1f} MB)")


def cmd_download_models(args: argparse.Namespace) -> int:
    settings = get_settings()
    _download_ultralytics_weights(settings.yolo_model_file, "YOLO")
    if not args.skip_face:
        root = settings.model_dir / "insightface"
        print(f"Preparing InsightFace '{settings.face_model_name}' under {root} (downloads on first use) ...")
        from insightface.app import FaceAnalysis

        app = FaceAnalysis(
            name=settings.face_model_name,
            root=str(root),
            allowed_modules=["detection", "recognition"],
            providers=["CPUExecutionProvider"],
        )
        app.prepare(ctx_id=-1, det_size=(640, 640))
        if getattr(args, "prune", False):
            _prune_face_models(root / "models", settings.face_model_name, app)
        print("InsightFace models ready. NOTE: InsightFace pretrained models are for non-commercial research use only.")
    if not getattr(args, "skip_weapon", False) and settings.enable_weapon_detection:
        if not _download_weapon_model(settings.weapon_model_file):
            return 1
        _download_ultralytics_weights(settings.weapon_supplement_file, "Weapon knife supplement")
    return 0


def _download_weapon_model(target: Path) -> bool:
    """Fetch the official Ultralytics Open Images V7 weights and verify their SHA-256."""
    import hashlib
    import urllib.request

    from .vision.weapons import OIV7_WEIGHTS

    info = OIV7_WEIGHTS.get(target.name)
    if info is None:
        print(f"Weapon model {target.name} is not a known release asset; place the file at {target} yourself.")
        return target.exists()

    def digest(path: Path) -> str:
        sha = hashlib.sha256()
        with path.open("rb") as handle:
            for block in iter(lambda: handle.read(1 << 20), b""):
                sha.update(block)
        return sha.hexdigest()

    if target.exists() and digest(target) == info["sha256"]:
        print(f"Weapon model: {target} ({target.stat().st_size / 1_048_576:.1f} MB, SHA-256 verified)")
        return True
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(target.suffix + ".part")
    print(f"Downloading weapon model {target.name} from {info['url']} ...")
    urllib.request.urlretrieve(info["url"], partial)  # noqa: S310 - fixed official HTTPS URL
    actual = digest(partial)
    if actual != info["sha256"]:
        partial.unlink(missing_ok=True)
        print(f"Weapon model checksum mismatch (expected {info['sha256']}, got {actual}); file discarded.")
        return False
    partial.replace(target)
    print(f"Weapon model: {target} ({target.stat().st_size / 1_048_576:.1f} MB, SHA-256 verified). Licence: AGPL-3.0 (Ultralytics).")
    return True


def _prune_face_models(models_root: Path, name: str, app: object) -> None:
    """Delete the downloaded archive and ONNX files the analyzer did not load.

    The set of files to keep is taken from the models InsightFace actually loaded for the
    ``detection`` and ``recognition`` tasks, not from hard-coded file names.
    """
    loaded = getattr(app, "models", {}) or {}
    keep = {Path(model.model_file).resolve() for model in loaded.values() if getattr(model, "model_file", None)}
    if not keep:
        print("Prune skipped: could not determine which model files are in use.")
        return
    freed = 0
    archive = models_root / f"{name}.zip"
    if archive.exists():
        freed += archive.stat().st_size
        archive.unlink()
    for candidate in (models_root / name).glob("*.onnx"):
        if candidate.resolve() not in keep:
            freed += candidate.stat().st_size
            candidate.unlink()
    kept = ", ".join(sorted(path.name for path in keep))
    print(f"Pruned unused InsightFace files ({freed / 1_048_576:.0f} MB freed); kept: {kept}")


def cmd_check_models(_: argparse.Namespace) -> int:
    from .vision.registry import VISION

    ok = True
    try:
        VISION.new_tracker()
        print("Detector: OK")
    except Exception as exc:
        ok = False
        print(f"Detector: FAILED - {exc}")
    try:
        VISION.face_analyzer()
        print("Face analyzer: OK")
    except Exception as exc:
        ok = False
        print(f"Face analyzer: FAILED - {exc}")
    if get_settings().enable_weapon_detection:
        try:
            detector = VISION.weapon_detector()
            note = "" if detector.source == "oiv7" else " (REDUCED: COCO fallback, knife/scissors/baseball bat only)"
            print(f"Weapon detector: OK - {detector.model_name}{note}")
        except Exception as exc:
            ok = False
            print(f"Weapon detector: FAILED - {exc}")
    print(json.dumps(VISION.status(), indent=2, default=str))
    return 0 if ok else 1


def cmd_add_video_camera(args: argparse.Namespace) -> int:
    from .api.cameras import attach_local_video
    from .models import Camera
    from .services.camera_sources import VIDEO_EXTENSIONS

    source = Path(args.file).expanduser().resolve()
    if not source.exists() or source.suffix.lower() not in VIDEO_EXTENSIONS:
        print(f"Error: {source} is not a supported video file.", file=sys.stderr)
        return 1
    db = _db()
    try:
        code = args.code.strip().upper()
        camera = db.query(Camera).filter(Camera.camera_code == code).one_or_none()
        if camera is None:
            camera = Camera(camera_code=code, name=args.name, location_label=args.location, source_type="upload", loop_video=True, is_demo=False)
            db.add(camera)
            db.commit()
        elif camera.source_type != "upload":
            print(f"Error: camera {code} exists and is not an upload camera.", file=sys.stderr)
            return 1
        attach_local_video(db, camera, source)
        print(f"Camera {code} now uses {source.name}. Start it from Live Monitoring or Camera Management.")
    finally:
        db.close()
    return 0


def cmd_retention(_: argparse.Namespace) -> int:
    from .services.retention import run_retention

    db = _db()
    try:
        stats = run_retention(db)
    finally:
        db.close()
    print("Retention purge:", json.dumps(stats, default=str))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="RTVIS administration commands")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("check-config", help="Validate keys and database settings (exit 78 when RTVIS cannot start)")
    p.add_argument("--strict", action="store_true", help="also fail when RTVIS_ADMIN_PASSWORD is rejected")
    p.set_defaults(func=cmd_check_config)

    sub.add_parser("migrate", help="Apply database migrations").set_defaults(func=cmd_migrate)

    p = sub.add_parser("create-admin", help="Create an account (admin/operator/viewer)")
    p.add_argument("--username", required=True)
    p.add_argument("--role", default="admin", choices=["admin", "operator", "viewer"])
    p.add_argument("--display-name", default=None)
    p.add_argument("--password", default=None, help="Omit to generate a strong password")
    p.add_argument("--prompt", action="store_true", help="Prompt for the password interactively")
    p.set_defaults(func=cmd_create_admin)

    p = sub.add_parser("bootstrap-admin", help="Create the first administrator if none exists (idempotent)")
    p.add_argument("--username", default="admin")
    p.set_defaults(func=cmd_bootstrap_admin)

    p = sub.add_parser("reset-password", help="Reset an account password and revoke its sessions")
    p.add_argument("--username", required=True)
    p.add_argument("--password", default=None)
    p.set_defaults(func=cmd_reset_password)

    p = sub.add_parser("seed-demo", help="Create synthetic DEMO people, cameras and history")
    p.add_argument("--days", type=int, default=7)
    p.add_argument("--no-history", action="store_true")
    p.set_defaults(func=cmd_seed_demo)

    sub.add_parser("clear-demo", help="Delete all DEMO-labelled records").set_defaults(func=cmd_clear_demo)

    p = sub.add_parser("download-models", help="Download YOLOv8, InsightFace and weapon-class model files")
    p.add_argument("--skip-face", action="store_true")
    p.add_argument("--skip-weapon", action="store_true", help="do not download the weapon-class model (YOLOv8s Open Images V7)")
    p.add_argument(
        "--prune",
        action="store_true",
        help="delete the downloaded archive and InsightFace files not used for detection/recognition (container images)",
    )
    p.set_defaults(func=cmd_download_models)

    sub.add_parser("check-models", help="Load models and print vision status").set_defaults(func=cmd_check_models)

    p = sub.add_parser("add-video-camera", help="Create/update an 'upload' camera from a local video file")
    p.add_argument("--code", required=True)
    p.add_argument("--name", default="Sample video")
    p.add_argument("--location", default=None)
    p.add_argument("--file", required=True)
    p.set_defaults(func=cmd_add_video_camera)

    sub.add_parser("retention", help="Run the retention purge now").set_defaults(func=cmd_retention)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    # The audit logger imports models, which initializes the engine and loads settings.
    # Let the preflight validate them first, without the logger's import-time side effects.
    if args.func is not cmd_check_config:
        from .audit import configure_logging

        configure_logging("WARNING")
    return int(args.func(args) or 0)


if __name__ == "__main__":
    raise SystemExit(main())
