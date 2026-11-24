"""Programmatic Alembic helpers so the API, CLI and Docker entrypoint share one schema path."""

from __future__ import annotations

import logging

from alembic import command
from alembic.config import Config

from .config import BACKEND_DIR, get_settings

log = logging.getLogger("rtvis.migrations")


def alembic_config(database_url: str | None = None) -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    config.set_main_option("sqlalchemy.url", (database_url or get_settings().resolved_database_url).replace("%", "%%"))
    config.attributes["configure_logger"] = False
    return config


def upgrade_database(database_url: str | None = None) -> None:
    """Apply all pending migrations (idempotent)."""
    command.upgrade(alembic_config(database_url), "head")
    log.info("Database schema is at the latest Alembic revision")
