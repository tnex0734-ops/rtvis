"""Database engine, session factory and shared column types."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone

from sqlalchemy import DateTime, Float, LargeBinary, Text, create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.types import TypeDecorator

from .config import get_settings


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# MySQL/TiDB error codes that mean "this transaction lost a race; run it again":
#   1213 deadlock, 1205 lock wait timeout, 9007 TiDB write conflict, 8002/8022/8028 TiDB
#   transaction retry / schema-change conflicts. 2006/2013 are dropped connections, which
#   the pool replaces (pre_ping) so a retry starts on a fresh connection.
_RETRYABLE_MYSQL_CODES = frozenset({1205, 1213, 8002, 8022, 8028, 9007, 2006, 2013})
# PostgreSQL SQLSTATEs: deadlock_detected, serialization_failure.
_RETRYABLE_PG_STATES = frozenset({"40P01", "40001"})


def is_retryable_error(exc: BaseException) -> bool:
    """True when a database error is transient and the whole transaction can safely be retried."""
    if not isinstance(exc, DBAPIError):
        return False
    if exc.connection_invalidated:
        return True
    orig = exc.orig
    args = getattr(orig, "args", ()) or ()
    if args and isinstance(args[0], int) and args[0] in _RETRYABLE_MYSQL_CODES:
        return True
    if getattr(orig, "pgcode", None) in _RETRYABLE_PG_STATES or getattr(orig, "sqlstate", None) in _RETRYABLE_PG_STATES:
        return True
    return "database is locked" in str(orig).lower()  # SQLite writer contention


class UTCDateTime(TypeDecorator):
    """Stores naive UTC values and always returns timezone-aware UTC datetimes."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value, dialect):  # type: ignore[override]
        if value is None:
            return None
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).replace(tzinfo=None)

    def process_result_value(self, value, dialect):  # type: ignore[override]
        if value is None:
            return None
        return value.replace(tzinfo=timezone.utc)


class Base(DeclarativeBase):
    pass


# ---------------------------------------------------------------- MySQL / TiDB DDL types
# Generic types map to MySQL types that are too small or too coarse for this schema:
#   TEXT (64 KB) -> MEDIUMTEXT (16 MB) for JSON summaries and audit metadata,
#   DATETIME (whole seconds) -> DATETIME(6) so event ordering keeps microseconds,
#   BLOB (64 KB) -> LONGBLOB for stored evidence and report chunks,
#   FLOAT (single precision) -> DOUBLE so scores read back exactly as written.
# The hooks apply to ORM metadata and Alembic migrations alike; other dialects are unaffected.


@compiles(Text, "mysql")
def _mysql_text(type_, compiler, **kw):  # pragma: no cover - exercised against MySQL/TiDB
    return "MEDIUMTEXT" if type_.length is None else compiler.visit_text(type_, **kw)


@compiles(DateTime, "mysql")
def _mysql_datetime(type_, compiler, **kw):  # pragma: no cover - exercised against MySQL/TiDB
    return "DATETIME(6)"


@compiles(LargeBinary, "mysql")
def _mysql_blob(type_, compiler, **kw):  # pragma: no cover - exercised against MySQL/TiDB
    return "LONGBLOB"


@compiles(Float, "mysql")
def _mysql_float(type_, compiler, **kw):  # pragma: no cover - exercised against MySQL/TiDB
    return "DOUBLE" if type_.precision is None else compiler.visit_float(type_, **kw)


_LOCAL_DB_HOSTS = {"", "localhost", "127.0.0.1", "::1", "db", "mysql"}


def mysql_tls_enabled(url: str) -> bool:
    """Verified TLS for MySQL/TiDB unless the host is local or DATABASE_TLS=disable."""
    from sqlalchemy.engine import make_url

    host = (make_url(url).host or "").lower()
    if host in _LOCAL_DB_HOSTS:
        return False
    return get_settings().database_tls.lower() != "disable"


def database_connect_args(url: str) -> dict:
    """Driver arguments: SQLite threading/timeout, or verified TLS for remote MySQL/TiDB."""
    if url.startswith("sqlite"):
        return {"check_same_thread": False, "timeout": 30}
    if url.startswith("mysql"):
        args: dict = {"connect_timeout": 15, "read_timeout": 120, "write_timeout": 120}
        if mysql_tls_enabled(url):
            import ssl

            try:
                import certifi

                context = ssl.create_default_context(cafile=certifi.where())
            except ImportError:  # pragma: no cover - certifi is a declared dependency
                context = ssl.create_default_context()
            args["ssl"] = context
        return args
    return {}


def _build_engine(url: str) -> Engine:
    kwargs: dict = {"pool_pre_ping": True, "future": True, "connect_args": database_connect_args(url)}
    if url.startswith("mysql"):
        # Managed MySQL/TiDB closes connections after ~340 s without traffic: recycle sooner.
        kwargs.update(pool_recycle=240, pool_size=5, max_overflow=10, pool_timeout=30)
    engine = create_engine(url, **kwargs)
    if url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(dbapi_connection, _record):  # pragma: no cover - driver hook
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA busy_timeout=10000")
            cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.close()

    return engine


engine: Engine = _build_engine(get_settings().resolved_database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, class_=Session)


def configure_engine(url: str) -> None:
    """Rebind the global engine (used by tests and the CLI)."""
    global engine
    engine.dispose()
    engine = _build_engine(url)
    SessionLocal.configure(bind=engine)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
