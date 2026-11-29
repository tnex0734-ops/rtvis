"""Authentication routes: login, demo access, logout, current user, password change, WebSocket tickets."""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from ..audit import LOGIN_LIMITER, LoginRateLimiter, client_ip, record_audit
from ..config import get_settings
from ..database import get_db, utcnow
from ..deps import TICKETS, AuthContext, bearer_token, forbid_demo_session, get_auth, resolve_session
from ..models import AdminSession, AdminUser
from ..schemas import ChangePasswordRequest, DemoLoginRequest, LoginRequest, LoginResponse, UserOut
from ..security import DUMMY_PASSWORD_HASH, hash_password, hash_token, new_token, validate_password_strength, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])

# One-click "explore without signing in" roles. Each maps to a built-in demo account
# (demo-admin / demo-operator / demo-viewer) that has an unusable random password.
DEMO_ROLES: dict[str, tuple[str, str]] = {
    "admin": (
        "Demo administrator",
        "Full control: add cameras and upload video, enroll and authorize people, change settings, "
        "run retention and load or clear demo data. Creating, changing or deleting user accounts and "
        "passwords stays disabled in demo sessions.",
    ),
    "operator": (
        "Demo operator",
        "Run operations: start, stop and test cameras, stream a browser camera, review sightings and "
        "events, generate CSV/PDF reports and read the audit log. Cannot enroll people or change settings.",
    ),
    "viewer": (
        "Demo viewer",
        "Read-only: dashboard, live monitoring, search, movement history, sightings and reports. "
        "The server refuses every change.",
    ),
}
DEMO_LIMITER = LoginRateLimiter()
DEMO_LOGIN_LIMIT = 60
DEMO_LOGIN_WINDOW_SECONDS = 900


def _issue_session(db: Session, user: AdminUser, request: Request) -> tuple[str, AdminSession]:
    settings = get_settings()
    token = new_token()
    now = utcnow()
    session = AdminSession(
        user_id=user.id,
        token_hash=hash_token(token),
        created_at=now,
        last_seen_at=now,
        expires_at=now + timedelta(minutes=settings.access_token_minutes),
        ip_address=(client_ip(request) or "unknown")[:64],
        user_agent=(request.headers.get("user-agent") or "")[:255],
    )
    user.last_login_at = now
    db.add(session)
    db.commit()
    return token, session


@router.post("/login", response_model=LoginResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)) -> LoginResponse:
    settings = get_settings()
    username = payload.username.strip().lower()
    ip = client_ip(request) or "unknown"
    keys = [f"ip:{ip}", f"user:{username}"]
    retry = LOGIN_LIMITER.retry_after(keys, settings.login_rate_limit, settings.login_rate_window_seconds)
    if retry:
        record_audit(db, "auth.login_rate_limited", username=username, request=request, metadata={"retry_after": retry})
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many failed sign-in attempts. Try again in {max(1, retry // 60)} minute(s).",
            headers={"Retry-After": str(retry)},
        )
    user = db.query(AdminUser).filter(AdminUser.username == username).one_or_none()
    valid = verify_password(payload.password, user.password_hash if user else DUMMY_PASSWORD_HASH)
    # Demo accounts have an unusable password; they are reachable only through /api/auth/demo.
    if not user or not valid or not user.is_active or user.is_demo:
        LOGIN_LIMITER.register_failure(keys)
        record_audit(
            db,
            "auth.login_failed",
            username=username,
            request=request,
            metadata={"reason": "inactive" if user and valid else "invalid_credentials"},
        )
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Invalid username or password.")
    LOGIN_LIMITER.reset([f"user:{username}"])
    token, session = _issue_session(db, user, request)
    record_audit(db, "auth.login", user=user, request=request, target_type="session", target_id=session.id)
    return LoginResponse(token=token, expires_at=session.expires_at, user=UserOut.model_validate(user))


@router.get("/demo")
def demo_access_info() -> dict:
    """Public: whether one-click demo access is enabled and which roles it offers."""
    enabled = get_settings().demo_access_enabled
    roles = [
        {"role": role, "username": f"demo-{role}", "label": label, "description": description}
        for role, (label, description) in DEMO_ROLES.items()
    ]
    return {"enabled": enabled, "roles": roles if enabled else []}


@router.post("/demo", response_model=LoginResponse)
def demo_login(payload: DemoLoginRequest, request: Request, db: Session = Depends(get_db)) -> LoginResponse:
    """Start (or switch) a demo session for the requested role without a password.

    If the request carries a bearer token for an existing demo session, that session is
    revoked, so the navbar role switcher never leaves orphaned sessions behind.
    """
    settings = get_settings()
    if not settings.demo_access_enabled:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Demo access is disabled on this server (DEMO_ACCESS=false).")
    ip = client_ip(request) or "unknown"
    retry = DEMO_LIMITER.retry_after([f"demo:{ip}"], DEMO_LOGIN_LIMIT, DEMO_LOGIN_WINDOW_SECONDS)
    if retry:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many demo sessions from this address. Try again in {max(1, retry // 60)} minute(s).",
            headers={"Retry-After": str(retry)},
        )
    role = payload.role
    label, _description = DEMO_ROLES[role]
    username = f"demo-{role}"
    user = db.query(AdminUser).filter(AdminUser.username == username).one_or_none()
    if user is None:
        user = AdminUser(
            username=username,
            display_name=label,
            password_hash=hash_password(new_token()),  # random and never stored: unusable
            role=role,
            is_demo=True,
        )
        db.add(user)
        db.commit()
        record_audit(db, "admin.created", username="system", target_type="admin_user", target_id=user.id, metadata={"username": username, "role": role, "via": "demo_access"})
    elif not user.is_demo:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=f"The username '{username}' belongs to a real account, so the {role} demo is unavailable.")
    elif not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail=f"An administrator has disabled the {role} demo account.")
    if user.role != role:
        user.role = role
    switched_from = None
    previous = bearer_token(request)
    if previous:
        context = resolve_session(db, previous, touch=False)
        if context is not None and context.user.is_demo:
            switched_from = context.user.role
            context.session.revoked_at = utcnow()
            db.commit()
    DEMO_LIMITER.register_failure([f"demo:{ip}"])  # counts sessions started, not failures
    token, session = _issue_session(db, user, request)
    record_audit(db, "auth.demo_login", user=user, request=request, target_type="session", target_id=session.id, metadata={"role": role, "switched_from": switched_from})
    return LoginResponse(token=token, expires_at=session.expires_at, user=UserOut.model_validate(user))


@router.post("/logout", status_code=204)
def logout(request: Request, context: AuthContext = Depends(get_auth), db: Session = Depends(get_db)) -> None:
    if context.session is None:
        return
    session = db.get(AdminSession, context.session.id)
    if session is not None:
        session.revoked_at = utcnow()
        db.commit()
    record_audit(db, "auth.logout", user=context.user, request=request, target_type="session", target_id=context.session.id)


@router.get("/me")
def me(context: AuthContext = Depends(get_auth)) -> dict:
    return {
        "user": UserOut.model_validate(context.user).model_dump(mode="json"),
        "session_expires_at": context.session.expires_at.isoformat() if context.session else None,
        "auth_required": get_settings().require_auth,
    }


@router.post("/password", status_code=204)
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    context: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> None:
    if context.session is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Password management is disabled when authentication is off.")
    forbid_demo_session(context.user, "Changing the password")
    user = db.get(AdminUser, context.user.id)
    assert user is not None
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect.")
    try:
        validate_password_strength(payload.new_password)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
    user.password_hash = hash_password(payload.new_password)
    user.password_changed_at = utcnow()
    # Revoke every other session for this user.
    db.query(AdminSession).filter(
        AdminSession.user_id == user.id, AdminSession.id != context.session.id, AdminSession.revoked_at.is_(None)
    ).update({AdminSession.revoked_at: utcnow()}, synchronize_session=False)
    db.commit()
    record_audit(db, "auth.password_changed", user=user, request=request, target_type="admin_user", target_id=user.id)
    from ..bootstrap import discard_initial_password

    discard_initial_password(user.username)


@router.post("/ws-ticket")
def ws_ticket(context: AuthContext = Depends(get_auth)) -> dict:
    """Single-use ticket (45 s) used to authenticate a WebSocket connection."""
    return {"ticket": TICKETS.issue(context.user), "expires_in": int(TICKETS.ttl)}
