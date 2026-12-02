"""Application configuration loaded from environment variables and `.env` files."""

from __future__ import annotations

import logging
import urllib.parse
from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    """Process-level settings.

    Values marked as runtime-tunable (thresholds, retention, frame skipping) only seed
    the database on first start. Administrators then change them through the
    authenticated Settings API, which stores them in ``system_settings``.
    """

    model_config = SettingsConfigDict(
        env_file=(str(PROJECT_DIR / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,  # Settings(master_key=...) in tests; env uses the aliases
    )

    # RTVIS_ENV takes precedence over the generic APP_ENV, which some hosting platforms
    # set globally. "production"/"prod" requires SECRET_KEY and DATA_ENCRYPTION_KEY.
    app_env: str = Field(default="development", validation_alias=AliasChoices("RTVIS_ENV", "APP_ENV"))
    app_name: str = "Real Time Visual Intelligence System"
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    frontend_origin: str = "http://localhost:5173,http://localhost:3000"

    database_url: str = "sqlite:///./data/rtvis.db"
    # Outside production an external (non-SQLite) DATABASE_URL is ignored unless this is true.
    # Hosting platforms inject the *production* database DSN into development shells too; this
    # guard keeps tests, scripts and the dev server from writing to that shared database.
    allow_external_database: bool = False
    # TLS to a remote MySQL/TiDB server: "auto" verifies the server certificate for every
    # non-local host (recommended); "disable" is for private networks only.
    database_tls: str = "auto"
    data_dir: Path = Path("data")
    model_dir: Path = Path("models")

    secret_key: str = ""
    data_encryption_key: str = ""
    # One protected secret (any random text, at least 32 characters) from which SECRET_KEY and
    # DATA_ENCRYPTION_KEY are derived (HKDF-SHA256) when they are not set individually. Intended
    # for hosted deployments whose secret store accepts free text rather than a Fernet key.
    master_key: str = Field(default="", validation_alias=AliasChoices("RTVIS_MASTER_KEY", "MASTER_KEY"))
    # Production normally requires SECRET_KEY and DATA_ENCRYPTION_KEY from the environment.
    # ALLOW_GENERATED_KEYS=true lets a single-container deployment that uses the bundled
    # SQLite file generate them once under DATA_DIR/.secrets, next to the database they
    # protect (same lifetime). It has no effect for external databases such as PostgreSQL.
    allow_generated_keys: bool = False
    access_token_minutes: int = Field(default=30, ge=5, le=24 * 60)
    login_rate_limit: int = Field(default=5, ge=1, le=100)
    login_rate_window_seconds: int = Field(default=900, ge=30)

    demo_mode: bool = True
    # When False (open prototype mode), RTVIS opens directly without a login screen or Bearer
    # tokens using a built-in local admin profile. Set REQUIRE_AUTH=true for multi-user login.
    require_auth: bool = False
    # "Explore without signing in": one-click Admin/Operator/Viewer demo sessions. Unset means
    # on outside production and off in production; DEMO_ACCESS=true forces it on (logged warning).
    demo_access: bool | None = None
    enable_vision: bool = True
    serve_frontend: bool = True
    preload_models: bool = False
    static_dir: str = ""

    # Optional one-time bootstrap: creates this administrator on startup only when no
    # administrator exists yet. There is no built-in default password.
    # RTVIS_ADMIN_PASSWORD alone creates the administrator "admin". Changing that secret later
    # resets this administrator's password on the next start (account recovery for hosted use).
    bootstrap_admin_username: str = Field(
        default="", validation_alias=AliasChoices("RTVIS_ADMIN_USERNAME", "BOOTSTRAP_ADMIN_USERNAME")
    )
    bootstrap_admin_password: str = Field(
        default="", validation_alias=AliasChoices("RTVIS_ADMIN_PASSWORD", "BOOTSTRAP_ADMIN_PASSWORD")
    )

    yolo_model_path: str = "models/yolov8n.pt"
    # auto = CUDA when it is usable (onnxruntime-gpu / CUDA PyTorch installed), else CPU.
    inference_device: str = Field(default="auto", pattern="^(auto|cpu|cuda)$")
    yolo_confidence: float = Field(default=0.35, ge=0.05, le=0.95)
    yolo_imgsz: int = Field(default=640, ge=320, le=1280)
    face_model_name: str = "buffalo_l"
    face_det_size: int = Field(default=640, ge=160, le=1280)
    face_recognition_threshold: float = Field(default=0.45, ge=0.1, le=0.95)
    # Weapon-class detection: a second YOLOv8 model pretrained on Open Images V7, restricted to
    # weapon classes, plus an optional supplemental COCO weights file for handheld knives. When the
    # OIV7 file is missing the COCO model above is used as a reduced-coverage fallback.
    enable_weapon_detection: bool = True
    weapon_model_path: str = "models/yolov8s-oiv7.pt"
    weapon_supplement_path: str = "models/yolov8s.pt"
    weapon_supplement_min_confidence: float = Field(default=0.35, ge=0.05, le=0.95)
    weapon_confidence: float = Field(default=0.25, ge=0.05, le=0.95)
    weapon_imgsz: int = Field(default=640, ge=320, le=1280)
    frame_skip: int = Field(default=3, ge=1, le=60)
    track_id_ttl_seconds: float = Field(default=5.0, ge=0.5, le=120)
    sighting_dedupe_seconds: float = Field(default=10.0, ge=0, le=600)
    camera_reconnect_seconds: float = Field(default=5.0, ge=1, le=120)
    max_upload_mb: int = Field(default=500, ge=1, le=4096)

    retention_days: int = Field(default=30, ge=1, le=3650)
    log_level: str = "INFO"

    @field_validator("data_dir", "model_dir", mode="after")
    @classmethod
    def _absolute(cls, value: Path) -> Path:
        return value if value.is_absolute() else (BACKEND_DIR / value).resolve()

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() in {"production", "prod"}

    @property
    def environment_label(self) -> str:
        """Safe diagnostic label; never echo arbitrary operator input into logs."""
        env = self.app_env.lower()
        return env if env in {"production", "prod", "development", "dev", "testing", "test", "staging"} else "custom"

    @property
    def demo_access_enabled(self) -> bool:
        if self.demo_access is None:
            return not self.is_production
        return bool(self.demo_access)

    @property
    def uses_local_sqlite(self) -> bool:
        """True when the database is a SQLite file inside DATA_DIR (not in-memory, not external)."""
        url = self.resolved_database_url
        prefix = "sqlite:///"
        if not url.startswith(prefix) or url.endswith(":memory:"):
            return False
        try:
            Path(url[len(prefix):]).resolve().relative_to(self.data_dir.resolve())
            return True
        except ValueError:
            return False

    @property
    def external_database_ignored(self) -> bool:
        """True when a non-SQLite DATABASE_URL is set but ignored by the non-production guard."""
        return (
            not self.database_url.startswith("sqlite")
            and not self.is_production
            and not self.allow_external_database
        )

    @property
    def database_dialect(self) -> str:
        url = self.resolved_database_url
        return url.split(":", 1)[0].split("+", 1)[0]

    @property
    def resolved_database_url(self) -> str:
        """Normalise DATABASE_URL into an SQLAlchemy URL.

        * relative SQLite paths resolve against the backend directory (folder is created);
        * ``postgres://`` / ``postgresql://`` use psycopg 3;
        * ``mysql://`` uses PyMySQL. Driver-specific query options written for other clients
          (for example ``ssl={"rejectUnauthorized":true}`` from Node's mysql2) are removed;
          TLS is configured by :func:`database_connect_args` instead.
        """
        url = self.database_url
        if self.external_database_ignored:
            _warn_once(
                "external-db-ignored",
                "Ignoring the external DATABASE_URL because RTVIS_ENV=%s is not production. Using the local "
                "SQLite database instead (set ALLOW_EXTERNAL_DATABASE=true to override).",
                self.environment_label,
            )
            url = "sqlite:///./data/rtvis.db"
        prefix = "sqlite:///"
        if url.startswith(prefix):
            raw = url[len(prefix):]
            if raw and raw != ":memory:":
                path = Path(raw)
                path = path if path.is_absolute() else (BACKEND_DIR / path).resolve()
                path.parent.mkdir(parents=True, exist_ok=True)
                return f"{prefix}{path}"
            return url
        if url.startswith("postgres://"):
            return "postgresql+psycopg://" + url[len("postgres://"):]
        if url.startswith("postgresql://"):
            return "postgresql+psycopg://" + url[len("postgresql://"):]
        if url.startswith(("mysql://", "mysql+pymysql://", "mariadb://")):
            parts = urllib.parse.urlsplit(url)
            query = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query) if k.lower() not in _NON_PYMYSQL_QUERY_KEYS]
            if not any(k == "charset" for k, _ in query):
                query.append(("charset", "utf8mb4"))
            return urllib.parse.urlunsplit(("mysql+pymysql", parts.netloc, parts.path, urllib.parse.urlencode(query), ""))
        return url

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.frontend_origin.split(",") if origin.strip()]

    def _model_file(self, raw: str) -> Path:
        path = Path(raw)
        return path if path.is_absolute() else (BACKEND_DIR / path).resolve()

    @property
    def yolo_model_file(self) -> Path:
        return self._model_file(self.yolo_model_path)

    @property
    def weapon_model_file(self) -> Path:
        return self._model_file(self.weapon_model_path)

    @property
    def weapon_supplement_file(self) -> Path:
        return self._model_file(self.weapon_supplement_path)

    def subdir(self, name: str) -> Path:
        path = self.data_dir / name
        path.mkdir(parents=True, exist_ok=True)
        return path


# Query options that PyMySQL would reject; TLS is configured in database.py instead.
_NON_PYMYSQL_QUERY_KEYS = {"ssl", "ssl-mode", "ssl_mode", "sslmode", "sslaccept", "ssl-ca", "ssl_ca"}
_WARNED: set[str] = set()


def _warn_once(key: str, message: str, *args: object) -> None:
    if key not in _WARNED:
        _WARNED.add(key)
        logging.getLogger("rtvis.config").warning(message, *args)


@lru_cache
def get_settings() -> Settings:
    return Settings()
