"""Authentication and role-based access dependencies."""

from __future__ import annotations

import secrets
import threading
import time
from dataclasses import dataclass
from datetime import timedelta

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from .bootstrap import ensure_prototype_user
from .config import get_settings
from .database import get_db, utcnow
from .models import AdminSession, AdminUser
from .security import hash_token

ROLE_RANK = {"viewer": 1, "operator": 2, "admin": 3}


@dataclass
class AuthContext:
    user: AdminUser
    session: AdminSession | None


def bearer_token(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        token = header[7:].strip()
        return token or None
    return None


def resolve_session(db: Session, token: str, *, touch: bool = True) -> AuthContext | None:
    session = db.query(AdminSession).filter(AdminSession.token_hash == hash_token(token)).one_or_none()
    now = utcnow()
    if session is None or session.revoked_at is not None or session.expires_at <= now:
        return None
    user = session.user
    if user is None or not user.is_active:
        return None
    if touch and (now - session.last_seen_at).total_seconds() > 30:
        # Sliding inactivity expiry.
        session.last_seen_at = now
        session.expires_at = now + timedelta(minutes=get_settings().access_token_minutes)
        db.commit()
    return AuthContext(user=user, session=session)


def get_auth(request: Request, db: Session = Depends(get_db)) -> AuthContext:
    token = bearer_token(request)
    if token:
        context = resolve_session(db, token)
        if context is not None:
            return context
        if get_settings().require_auth:
            raise HTTPException(
                status.HTTP_401_UNAUTHORIZED,
                detail="Session expired or invalid. Please sign in again.",
                headers={"WWW-Authenticate": "Bearer"},
            )
    if not get_settings().require_auth:
        return AuthContext(user=ensure_prototype_user(db), session=None)
    raise HTTPException(
        status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required.",
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_user(context: AuthContext = Depends(get_auth)) -> AdminUser:
    return context.user


def require_role(minimum: str):
    def dependency(user: AdminUser = Depends(get_current_user)) -> AdminUser:
        if ROLE_RANK.get(user.role, 0) < ROLE_RANK[minimum]:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                detail=f"This action requires the '{minimum}' role or higher.",
            )
        return user

    return dependency


require_viewer = require_role("viewer")
require_operator = require_role("operator")
require_admin = require_role("admin")


def forbid_demo_session(user: AdminUser, action: str) -> None:
    """Demo ("explore without signing in") sessions may use every feature their role allows
    except account and password management, so a public demo can never create, change or
    remove real accounts."""
    if getattr(user, "is_demo", False):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            detail=f"{action} is not available in a demo session. Sign in with a real account to do this.",
        )


# ---------------------------------------------------------------- WebSocket tickets


@dataclass
class Ticket:
    user_id: str
    username: str
    role: str
    expires: float


class TicketStore:
    """Short-lived, single-use tickets so bearer tokens never appear in WebSocket URLs."""

    def __init__(self, ttl_seconds: float = 45.0) -> None:
        self.ttl = ttl_seconds
        self._tickets: dict[str, Ticket] = {}
        self._lock = threading.Lock()

    def issue(self, user: AdminUser) -> str:
        ticket = secrets.token_urlsafe(24)
        with self._lock:
            now = time.monotonic()
            self._tickets = {k: v for k, v in self._tickets.items() if v.expires > now}
            self._tickets[ticket] = Ticket(user.id, user.username, user.role, now + self.ttl)
        return ticket

    def redeem(self, ticket: str | None) -> Ticket | None:
        if not ticket:
            return None
        with self._lock:
            item = self._tickets.pop(ticket, None)
        if item is None or item.expires < time.monotonic():
            return None
        return item


TICKETS = TicketStore()
