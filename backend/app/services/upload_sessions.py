"""Resumable, chunked uploads for large videos.

Hosting gateways reject request bodies above about 32 MiB, so the interface uploads a video
as a series of ``CHUNK_BYTES`` pieces (``PUT .../chunks/{index}``) and then calls ``finish``.
Chunks are appended in order to a part file under ``DATA_DIR/uploads/incoming``; a retried
chunk that was already stored is acknowledged without being written twice.

Sessions live in this process (camera workers do too, see docs/DEPLOYMENT.md) and expire
after :data:`SESSION_TTL_SECONDS` without activity. If the server restarts mid-upload the
session is gone and the client is told to start the upload again (HTTP 404).
"""
from __future__ import annotations

import asyncio
import secrets
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from ..config import get_settings

CHUNK_BYTES = 8 * 1024 * 1024
SESSION_TTL_SECONDS = 3600


class UploadError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


@dataclass
class UploadSession:
    id: str
    user_id: str
    filename: str
    size: int
    suffix: str
    path: Path
    options: dict
    chunk_size: int = CHUNK_BYTES
    received: int = 0
    next_index: int = 0
    created: float = field(default_factory=time.monotonic)
    touched: float = field(default_factory=time.monotonic)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    @property
    def total_chunks(self) -> int:
        return max(1, -(-self.size // self.chunk_size))

    @property
    def complete(self) -> bool:
        return self.received == self.size

    def expected_length(self, index: int) -> int:
        return min(self.chunk_size, self.size - index * self.chunk_size)

    def state(self) -> dict:
        return {
            "upload_id": self.id,
            "filename": self.filename,
            "size": self.size,
            "chunk_size": self.chunk_size,
            "total_chunks": self.total_chunks,
            "received_bytes": self.received,
            "next_index": self.next_index,
            "complete": self.complete,
        }


def incoming_dir() -> Path:
    directory = get_settings().subdir("uploads") / "incoming"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


class UploadSessions:
    def __init__(self) -> None:
        self._items: dict[str, UploadSession] = {}
        self._mutex = threading.Lock()

    def create(self, *, user_id: str, filename: str, size: int, suffix: str, options: dict) -> UploadSession:
        self.purge_expired()
        upload_id = secrets.token_urlsafe(16)
        path = incoming_dir() / f"{upload_id}.part"
        path.write_bytes(b"")
        session = UploadSession(
            id=upload_id, user_id=user_id, filename=filename, size=size, suffix=suffix, path=path, options=options, chunk_size=CHUNK_BYTES
        )
        with self._mutex:
            self._items[upload_id] = session
        return session

    def get(self, upload_id: str, user_id: str) -> UploadSession:
        with self._mutex:
            session = self._items.get(upload_id)
        if session is None or not session.path.exists():
            raise UploadError(
                404,
                "This upload is no longer known to the server (it expired or the server restarted). Start the upload again.",
            )
        if session.user_id != user_id:
            raise UploadError(403, "This upload belongs to another user.")
        session.touched = time.monotonic()
        return session

    def discard(self, upload_id: str, *, delete_file: bool = True) -> None:
        with self._mutex:
            session = self._items.pop(upload_id, None)
        if session is not None and delete_file:
            session.path.unlink(missing_ok=True)

    def purge_expired(self) -> int:
        now = time.monotonic()
        with self._mutex:
            expired = [key for key, item in self._items.items() if now - item.touched > SESSION_TTL_SECONDS]
            sessions = [self._items.pop(key) for key in expired]
        for session in sessions:
            session.path.unlink(missing_ok=True)
        # Part files left behind by a previous process (no session refers to them any more).
        known = {item.path for item in self._items.values()}
        cutoff = time.time() - SESSION_TTL_SECONDS
        for part in incoming_dir().glob("*.part"):
            try:
                if part not in known and part.stat().st_mtime < cutoff:
                    part.unlink()
            except OSError:
                pass
        return len(sessions)

    def __len__(self) -> int:
        return len(self._items)


async def write_chunk(session: UploadSession, index: int, body, declared_length: int | None) -> dict:
    """Append chunk ``index`` from the async byte iterator ``body``. Idempotent for retries."""
    async with session.lock:
        if index < 0 or index >= session.total_chunks:
            raise UploadError(422, f"Chunk index {index} is outside 0..{session.total_chunks - 1}.")
        if index < session.next_index:
            async for _ in body:  # already stored (a retried request): drain and acknowledge
                pass
            return session.state()
        if index > session.next_index:
            raise UploadError(409, f"Chunks must be sent in order: expected chunk {session.next_index}, received {index}.")
        expected = session.expected_length(index)
        if declared_length is not None and declared_length > expected:
            raise UploadError(413, f"Chunk {index} must be at most {expected} bytes.")
        offset = index * session.chunk_size
        written = 0
        with session.path.open("r+b") as handle:
            handle.seek(offset)
            async for part in body:
                written += len(part)
                if written > expected:
                    handle.truncate(offset)
                    raise UploadError(413, f"Chunk {index} must be at most {expected} bytes.")
                handle.write(part)
            if written != expected:
                handle.truncate(offset)
                raise UploadError(400, f"Chunk {index} was incomplete ({written} of {expected} bytes). Send it again.")
            handle.truncate(offset + written)
        session.received = offset + written
        session.next_index = index + 1
        session.touched = time.monotonic()
        return session.state()


UPLOADS = UploadSessions()
