"""Authentication routes: login, logout, current user, password change, WebSocket tickets."""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from ..audit import LOGIN_LIMITER, client_ip, record_audit
from ..config import get_settings
from ..database import get_db, utcnow
from ..deps import TICKETS, AuthContext, get_auth
from ..models import AdminSession, AdminUser
from ..schemas import ChangePasswordRequest, LoginRequest, LoginResponse, UserOut
from ..security import DUMMY_PASSWORD_HASH, hash_password, hash_token, new_token, validate_password_strength, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])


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
    if not user or not valid or not user.is_active:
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
    token = new_token()
    now = utcnow()
    session = AdminSession(
        user_id=user.id,
        token_hash=hash_token(token),
        created_at=now,
        last_seen_at=now,
        expires_at=now + timedelta(minutes=settings.access_token_minutes),
        ip_address=ip[:64],
        user_agent=(request.headers.get("user-agent") or "")[:255],
    )
    user.last_login_at = now
    db.add(session)
    db.commit()
    record_audit(db, "auth.login", user=user, request=request, target_type="session", target_id=session.id)
    return LoginResponse(token=token, expires_at=session.expires_at, user=UserOut.model_validate(user))


@router.post("/logout", status_code=204)
def logout(request: Request, context: AuthContext = Depends(get_auth), db: Session = Depends(get_db)) -> None:
    session = db.get(AdminSession, context.session.id)
    if session is not None:
        session.revoked_at = utcnow()
        db.commit()
    record_audit(db, "auth.logout", user=context.user, request=request, target_type="session", target_id=context.session.id)


@router.get("/me")
def me(context: AuthContext = Depends(get_auth)) -> dict:
    return {
        "user": UserOut.model_validate(context.user).model_dump(mode="json"),
        "session_expires_at": context.session.expires_at.isoformat(),
    }


@router.post("/password", status_code=204)
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    context: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> None:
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
