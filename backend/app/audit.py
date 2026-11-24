"""Audit logging, redacted in-memory system log buffer, and login rate limiting."""

from __future__ import annotations

import collections
import json
import logging
import threading
import time
from datetime import datetime, timezone
from typing import Any

from fastapi import Request
from sqlalchemy.orm import Session

from .models import AdminUser, AuditLog
from .security import redact_text

# ---------------------------------------------------------------- audit


def client_ip(request: Request | None) -> str | None:
    if request is None:
        return None
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    return request.client.host if request.client else None


def record_audit(
    db: Session,
    action: str,
    *,
    user: AdminUser | None = None,
    username: str | None = None,
    target_type: str | None = None,
    target_id: str | None = None,
    metadata: dict[str, Any] | None = None,
    request: Request | None = None,
    commit: bool = True,
) -> AuditLog:
    entry = AuditLog(
        admin_user_id=user.id if user else None,
        actor_username=(user.username if user else username),
        action=action,
        target_type=target_type,
        target_id=target_id,
        metadata_json=json.dumps(metadata, default=str) if metadata else None,
        ip_address=client_ip(request),
    )
    db.add(entry)
    if commit:
        db.commit()
    logging.getLogger("rtvis.audit").info(
        "audit action=%s actor=%s target=%s:%s", action, entry.actor_username, target_type, target_id
    )
    return entry


# ---------------------------------------------------------------- system log buffer


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # pragma: no cover - malformed log call
            return True
        record.msg = redact_text(message)
        record.args = ()
        return True


class RingBufferHandler(logging.Handler):
    def __init__(self, capacity: int = 1500) -> None:
        super().__init__()
        self.records: collections.deque[dict[str, Any]] = collections.deque(maxlen=capacity)
        self._lock = threading.Lock()

    def emit(self, record: logging.LogRecord) -> None:
        try:
            entry = {
                "time": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
                "level": record.levelname,
                "logger": record.name,
                "message": redact_text(record.getMessage())[:2000],
            }
        except Exception:  # pragma: no cover
            return
        with self._lock:
            self.records.append(entry)

    def snapshot(self, level: str | None = None, limit: int = 300, query: str | None = None) -> list[dict[str, Any]]:
        threshold = int(logging.getLevelNamesMapping().get(level.upper(), 0)) if level else 0
        with self._lock:
            items = list(self.records)
        if threshold:
            items = [i for i in items if int(logging.getLevelNamesMapping().get(i["level"], 0)) >= threshold]
        if query:
            q = query.lower()
            items = [i for i in items if q in i["message"].lower() or q in i["logger"].lower()]
        return list(reversed(items[-limit:]))


LOG_BUFFER = RingBufferHandler()


def configure_logging(level: str = "INFO") -> None:
    root = logging.getLogger()
    if any(isinstance(h, RingBufferHandler) for h in root.handlers):
        return
    root.setLevel(level.upper())
    stream = logging.StreamHandler()
    stream.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    redactor = RedactingFilter()
    stream.addFilter(redactor)
    LOG_BUFFER.addFilter(redactor)
    LOG_BUFFER.setLevel(logging.INFO)
    root.addHandler(stream)
    root.addHandler(LOG_BUFFER)
    for noisy in ("ultralytics", "httpx", "multipart", "PIL", "matplotlib", "alembic.runtime.plugins", "alembic.runtime.migration"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


# ---------------------------------------------------------------- rate limiting


class LoginRateLimiter:
    """Sliding-window limiter for failed logins, keyed by client IP and username.

    It is process-local; deployments with several API replicas should place an
    equivalent limit at the gateway or back this with Redis.
    """

    def __init__(self) -> None:
        self._failures: dict[str, collections.deque[float]] = collections.defaultdict(collections.deque)
        self._lock = threading.Lock()

    def _prune(self, key: str, window: float, now: float) -> collections.deque[float]:
        bucket = self._failures[key]
        while bucket and now - bucket[0] > window:
            bucket.popleft()
        return bucket

    def retry_after(self, keys: list[str], limit: int, window: float) -> int:
        now = time.monotonic()
        with self._lock:
            worst = 0.0
            for key in keys:
                bucket = self._prune(key, window, now)
                if len(bucket) >= limit:
                    worst = max(worst, window - (now - bucket[0]))
            return int(worst) + 1 if worst else 0

    def register_failure(self, keys: list[str]) -> None:
        now = time.monotonic()
        with self._lock:
            for key in keys:
                self._failures[key].append(now)

    def reset(self, keys: list[str] | None = None) -> None:
        with self._lock:
            if keys is None:
                self._failures.clear()
            else:
                for key in keys:
                    self._failures.pop(key, None)


LOGIN_LIMITER = LoginRateLimiter()
