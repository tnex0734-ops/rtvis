"""Administrator bootstrap. There is deliberately no default username/password."""

from __future__ import annotations

import logging
import secrets
import string

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .audit import record_audit
from .config import get_settings
from .database import utcnow
from .models import AdminSession, AdminUser, FaceEnrollment
from .security import (
    ConfigurationError,
    decrypt_bytes,
    encrypt_bytes,
    get_fernet,
    hash_password,
    key_source,
    validate_password_strength,
    verify_password,
)
from .services import blobstore

log = logging.getLogger("rtvis.bootstrap")


def generate_password(length: int = 16) -> str:
    alphabet = string.ascii_letters + string.digits
    while True:
        value = "".join(secrets.choice(alphabet) for _ in range(length))
        if any(c.isdigit() for c in value) and any(c.isalpha() for c in value):
            return value


def create_user(db: Session, username: str, password: str, role: str = "admin", display_name: str | None = None) -> AdminUser:
    username = username.strip().lower()
    if role not in {"admin", "operator", "viewer"}:
        raise ValueError("Role must be admin, operator or viewer.")
    validate_password_strength(password)
    if db.query(AdminUser).filter(AdminUser.username == username).first():
        raise ValueError(f"User '{username}' already exists.")
    user = AdminUser(
        username=username,
        display_name=display_name,
        password_hash=hash_password(password),
        role=role,
        password_changed_at=utcnow(),
    )
    db.add(user)
    db.commit()
    record_audit(db, "admin.created", username="system", target_type="admin_user", target_id=user.id, metadata={"username": username, "role": role, "via": "bootstrap"})
    return user


# Hash of the RTVIS_ADMIN_PASSWORD value last applied (stored_files kind "system").
ENV_PASSWORD_MARKER = "admin-env-password"


def ensure_prototype_user(db: Session) -> AdminUser:
    """Return (or create) the built-in local admin profile used when REQUIRE_AUTH=false."""
    user = db.query(AdminUser).filter(AdminUser.username == "local").one_or_none()
    if user is None:
        user = AdminUser(
            username="local",
            display_name="Local User",
            password_hash=hash_password(secrets.token_urlsafe(32)),
            role="admin",
            is_active=True,
            is_demo=False,
        )
        db.add(user)
        try:
            db.commit()
            db.refresh(user)
            return user
        except IntegrityError:
            db.rollback()
            user = db.query(AdminUser).filter(AdminUser.username == "local").one()
    changed = False
    if not user.is_active:
        user.is_active = True
        changed = True
    if user.role != "admin":
        user.role = "admin"
        changed = True
    if changed:
        db.commit()
    return user


def _real_admin_count(db: Session) -> int:
    return db.query(AdminUser).filter(AdminUser.role == "admin", AdminUser.is_demo.is_(False)).count()


def bootstrap_admin_from_env(db: Session, warn: bool = True) -> AdminUser | None:
    """Create or recover the administrator configured by RTVIS_ADMIN_PASSWORD.

    * No administrator exists: the account (RTVIS_ADMIN_USERNAME, default ``admin``) is
      created with that password.
    * The account exists and the configured password *changed* since it was last applied:
      the password is reset, existing sessions are revoked and the account is re-enabled.
      This is the recovery path for hosted deployments without shell access.
    * The account exists and the password is unchanged: nothing happens, so a password
      changed later in the interface is kept across restarts.
    * The account exists but no password was applied from the environment before (an
      install created by the CLI or an earlier version): the current state is adopted.

    Returns the created or reset account, otherwise None. Safe to run concurrently.
    """
    settings = get_settings()
    password = settings.bootstrap_admin_password
    if not password:
        if warn and settings.require_auth and _real_admin_count(db) == 0:
            log.warning(
                "No administrator account exists. Set RTVIS_ADMIN_PASSWORD or run: python -m app.cli "
                "bootstrap-admin (a strong password is generated and printed once)"
            )
        return None
    username = (settings.bootstrap_admin_username or "admin").strip().lower()
    try:
        validate_password_strength(password)
    except ValueError as exc:
        log.error("RTVIS_ADMIN_PASSWORD was not applied: %s", exc)
        return None

    user = db.query(AdminUser).filter(AdminUser.username == username).one_or_none()
    marker = blobstore.get("system", ENV_PASSWORD_MARKER, db=db)
    if user is None:
        if _real_admin_count(db) > 0:
            log.info("RTVIS_ADMIN_PASSWORD ignored: administrator accounts exist and '%s' is not one of them", username)
            return None
        try:
            user = create_user(db, username, password, "admin", "Administrator")
        except (IntegrityError, ValueError):
            db.rollback()  # another instance created it at the same moment
            log.info("Administrator '%s' was created concurrently by another instance", username)
            return None
        _store_marker(db, password)
        log.info("Administrator '%s' created from RTVIS_ADMIN_PASSWORD", user.username)
        return user
    if user.is_demo:
        log.error("RTVIS_ADMIN_USERNAME '%s' names a built-in demo account; not applied", username)
        return None
    if marker is None:
        _store_marker(db, password)
        log.info("Recorded the configured administrator password for '%s' (no change made)", username)
        return None
    if verify_password(password, marker.decode("utf-8")):
        return None
    now = utcnow()
    user.password_hash = hash_password(password)
    user.password_changed_at = now
    user.is_active = True
    if user.role != "admin":
        user.role = "admin"
    db.query(AdminSession).filter(AdminSession.user_id == user.id, AdminSession.revoked_at.is_(None)).update(
        {AdminSession.revoked_at: now}, synchronize_session=False
    )
    _store_marker(db, password, commit=False)
    db.commit()
    record_audit(
        db, "admin.password_reset", username="system", target_type="admin_user", target_id=user.id,
        metadata={"username": username, "via": "RTVIS_ADMIN_PASSWORD changed"},
    )
    log.warning("Password for administrator '%s' was reset because RTVIS_ADMIN_PASSWORD changed", username)
    return user


def _store_marker(db: Session, password: str, commit: bool = True) -> None:
    blobstore.put("system", ENV_PASSWORD_MARKER, hash_password(password).encode("utf-8"), db=db)
    if commit:
        db.commit()


# ---------------------------------------------------------------- encryption key check
KEY_CHECK_NAME = "key-check"
_KEY_CHECK_PLAINTEXT = b"rtvis-data-key-check-v1"


def verify_encryption_key(db: Session) -> str:
    """Refuse to start with a data key that cannot read this database.

    A small token encrypted with the data key is kept in the database. If it cannot be
    decrypted, the key changed (for example RTVIS_MASTER_KEY was edited) and every face
    template, camera address and evidence image would be unreadable, while new data would be
    written with a different key. Starting is refused with an explanation instead.
    Returns "created", "verified" or "adopted".
    """
    get_fernet()
    token = blobstore.get("system", KEY_CHECK_NAME, db=db)
    if token is not None:
        try:
            if decrypt_bytes(token) == _KEY_CHECK_PLAINTEXT:
                return "verified"
        except ConfigurationError:
            pass
        raise ConfigurationError(_key_mismatch_message())
    # First start with this check: make sure existing encrypted data is readable first.
    sample = db.query(FaceEnrollment.embedding_ciphertext).limit(1).scalar()
    if sample is not None:
        try:
            decrypt_bytes(sample.encode("ascii"))
        except ConfigurationError:
            raise ConfigurationError(_key_mismatch_message()) from None
    try:
        blobstore.put("system", KEY_CHECK_NAME, encrypt_bytes(_KEY_CHECK_PLAINTEXT), db=db)
        db.commit()
    except IntegrityError:
        db.rollback()  # written concurrently by another instance; verify that one instead
        return verify_encryption_key(db)
    return "adopted" if sample is not None else "created"


def _key_mismatch_message() -> str:
    return (
        "The data encryption key does not match the key this database was created with "
        f"(key source: {key_source()}). Restore the original RTVIS_MASTER_KEY (or SECRET_KEY / "
        "DATA_ENCRYPTION_KEY). Changing the key would make face templates, camera addresses and "
        "evidence unreadable."
    )


def discard_initial_password(username: str) -> bool:
    """Delete DATA_DIR/.secrets/initial-admin-password once that account's password changes."""
    path = get_settings().data_dir / ".secrets" / "initial-admin-password"
    try:
        first_line = path.read_text().splitlines()[0]
    except (OSError, IndexError):
        return False
    if first_line.strip() != f"username={username}":
        return False
    try:
        path.unlink()
    except OSError:
        return False
    log.info("Removed the stored initial password for '%s' after a password change", username)
    return True
