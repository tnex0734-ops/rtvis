"""Database-backed storage for binary artefacts (evidence images, report exports, markers).

Hosted RTVIS containers have an ephemeral file system: anything written to disk disappears
when the instance is recycled. Artefacts that must survive restarts are therefore stored in
the ``stored_files`` table, split into chunks of at most :data:`CHUNK_BYTES`.

Every function accepts an optional SQLAlchemy session. When one is given the rows join the
caller's transaction (so an evidence image commits or rolls back together with its event and
SQLite never sees two concurrent writers). Without a session a short-lived one is opened and
committed. Callers are responsible for encryption; this module stores bytes as given.
"""
from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..database import SessionLocal
from ..models import StoredFile

#: Maximum bytes per row. Well below TiDB's 6 MiB entry limit and the 16 MiB packet default.
CHUNK_BYTES = 2 * 1024 * 1024
KINDS = frozenset({"evidence", "report", "system"})
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


def valid_name(name: str | None) -> bool:
    """Names are flat identifiers (no paths), e.g. ``<uuid>.jpg.enc`` or ``<id>.pdf``."""
    return bool(name) and bool(_NAME.match(name or "")) and ".." not in (name or "")


def _check(kind: str, name: str) -> None:
    if kind not in KINDS:
        raise ValueError(f"Unknown stored file kind: {kind!r}")
    if not valid_name(name):
        raise ValueError(f"Invalid stored file name: {name!r}")


@contextmanager
def _session(db: Session | None) -> Iterator[Session]:
    if db is not None:
        yield db
        return
    own = SessionLocal()
    try:
        yield own
        own.commit()
    except Exception:
        own.rollback()
        raise
    finally:
        own.close()


def put(kind: str, name: str, data: bytes, db: Session | None = None) -> int:
    """Store ``data`` under (kind, name), replacing any previous content. Returns chunk count."""
    _check(kind, name)
    with _session(db) as session:
        session.execute(delete(StoredFile).where(StoredFile.kind == kind, StoredFile.name == name))
        chunks = [data[i : i + CHUNK_BYTES] for i in range(0, len(data), CHUNK_BYTES)] or [b""]
        for index, part in enumerate(chunks):
            session.add(StoredFile(kind=kind, name=name, chunk=index, content=part, size=len(part)))
        session.flush()
        return len(chunks)


def get(kind: str, name: str, db: Session | None = None) -> bytes | None:
    """Return the stored bytes, or ``None`` when nothing is stored under (kind, name)."""
    if kind not in KINDS or not valid_name(name):
        return None
    with _session(db) as session:
        parts = session.execute(
            select(StoredFile.content)
            .where(StoredFile.kind == kind, StoredFile.name == name)
            .order_by(StoredFile.chunk)
        ).scalars().all()
    if not parts:
        return None
    return b"".join(bytes(part) for part in parts)


def exists(kind: str, name: str, db: Session | None = None) -> bool:
    if kind not in KINDS or not valid_name(name):
        return False
    with _session(db) as session:
        return session.execute(
            select(StoredFile.chunk).where(StoredFile.kind == kind, StoredFile.name == name).limit(1)
        ).first() is not None


def remove(kind: str, name: str, db: Session | None = None) -> bool:
    """Delete (kind, name). Returns True when something was deleted."""
    if kind not in KINDS or not valid_name(name):
        return False
    with _session(db) as session:
        result = session.execute(delete(StoredFile).where(StoredFile.kind == kind, StoredFile.name == name))
        return bool(result.rowcount)


def usage(db: Session | None = None) -> dict[str, dict[str, int]]:
    """Files and bytes per kind (for diagnostics)."""
    with _session(db) as session:
        rows = session.execute(
            select(StoredFile.kind, func.count(func.distinct(StoredFile.name)), func.coalesce(func.sum(StoredFile.size), 0))
            .group_by(StoredFile.kind)
        ).all()
    return {kind: {"files": int(files), "bytes": int(size)} for kind, files, size in rows}
