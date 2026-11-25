"""Administrator bootstrap. There is deliberately no default username/password."""

from __future__ import annotations

import logging
import secrets
import string

from sqlalchemy.orm import Session

from .audit import record_audit
from .config import get_settings
from .database import utcnow
from .models import AdminUser
from .security import hash_password, validate_password_strength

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


def bootstrap_admin_from_env(db: Session, warn: bool = True) -> AdminUser | None:
    settings = get_settings()
    if db.query(AdminUser).filter(AdminUser.role == "admin", AdminUser.is_demo.is_(False)).count() > 0:
        return None
    if settings.bootstrap_admin_username and settings.bootstrap_admin_password:
        user = create_user(db, settings.bootstrap_admin_username, settings.bootstrap_admin_password, "admin", "Administrator")
        log.info("Bootstrap administrator '%s' created from environment", user.username)
        return user
    if warn:
        log.warning(
            "No administrator account exists. Create one with: python -m app.cli bootstrap-admin "
            "(or create-admin --username <name>); a strong password is generated and printed once"
        )
    return None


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
