"""Programmatic Alembic helpers so the API, CLI and Docker entrypoint share one schema path.

Hosted deployments can start several instances at once against one shared MySQL/TiDB or
PostgreSQL database. Schema upgrades and first-start seeding are therefore serialised with a
database advisory lock (``GET_LOCK`` / ``pg_advisory_lock``); SQLite needs no lock because a
SQLite file is only ever used by one container.
"""

from __future__ import annotations

import logging
import zlib
from collections.abc import Iterator
from contextlib import contextmanager

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection
from sqlalchemy.pool import NullPool

from .config import BACKEND_DIR, get_settings
from .database import database_connect_args

log = logging.getLogger("rtvis.migrations")

LOCK_TIMEOUT_SECONDS = 180


def alembic_config(database_url: str | None = None) -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    config.set_main_option("sqlalchemy.url", (database_url or get_settings().resolved_database_url).replace("%", "%%"))
    config.attributes["configure_logger"] = False
    return config


@contextmanager
def advisory_lock(connection: Connection, name: str, timeout: int = LOCK_TIMEOUT_SECONDS) -> Iterator[None]:
    """Hold a named, session-level database lock for the duration of the block."""
    dialect = connection.dialect.name
    if dialect == "mysql":
        acquired = connection.execute(text("SELECT GET_LOCK(:name, :timeout)"), {"name": name, "timeout": timeout}).scalar()
        if acquired != 1:
            raise RuntimeError(f"Timed out after {timeout}s waiting for database lock '{name}'")
        try:
            yield
        finally:
            connection.execute(text("SELECT RELEASE_LOCK(:name)"), {"name": name})
    elif dialect == "postgresql":
        key = zlib.crc32(name.encode())
        connection.execute(text("SELECT pg_advisory_lock(:key)"), {"key": key})
        try:
            yield
        finally:
            connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": key})
    else:
        yield


def _engine(url: str):
    return create_engine(url, poolclass=NullPool, connect_args=database_connect_args(url), future=True)


def upgrade_database(database_url: str | None = None) -> None:
    """Apply all pending migrations (idempotent and safe to run from several instances)."""
    url = database_url or get_settings().resolved_database_url
    config = alembic_config(url)
    engine = _engine(url)
    try:
        with engine.connect() as connection:
            with advisory_lock(connection, "rtvis_migrations"):
                config.attributes["connection"] = connection
                command.upgrade(config, "head")
                connection.commit()
    finally:
        engine.dispose()
    log.info("Database schema is at the latest Alembic revision (%s)", url.split(":", 1)[0])


@contextmanager
def startup_lock(database_url: str | None = None) -> Iterator[None]:
    """Serialise first-start seeding (defaults, administrator, key check) across instances."""
    url = database_url or get_settings().resolved_database_url
    if url.startswith("sqlite"):
        yield
        return
    engine = _engine(url)
    try:
        with engine.connect() as connection:
            with advisory_lock(connection, "rtvis_startup"):
                connection.commit()  # the lock is session-scoped; end the implicit transaction
                yield
    finally:
        engine.dispose()
