"""Application configuration loaded from environment variables and `.env` files."""

from __future__ import annotations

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
    )

    # RTVIS_ENV takes precedence over the generic APP_ENV, which some hosting platforms
    # set globally. "production"/"prod" requires SECRET_KEY and DATA_ENCRYPTION_KEY.
    app_env: str = Field(default="development", validation_alias=AliasChoices("RTVIS_ENV", "APP_ENV"))
    app_name: str = "Real Time Visual Intelligence System"
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    frontend_origin: str = "http://localhost:5173,http://localhost:3000"

    database_url: str = "sqlite:///./data/rtvis.db"
    data_dir: Path = Path("data")
    model_dir: Path = Path("models")

    secret_key: str = ""
    data_encryption_key: str = ""
    # Production normally requires SECRET_KEY and DATA_ENCRYPTION_KEY from the environment.
    # ALLOW_GENERATED_KEYS=true lets a single-container deployment that uses the bundled
    # SQLite file generate them once under DATA_DIR/.secrets, next to the database they
    # protect (same lifetime). It has no effect for external databases such as PostgreSQL.
    allow_generated_keys: bool = False
    access_token_minutes: int = Field(default=30, ge=5, le=24 * 60)
    login_rate_limit: int = Field(default=5, ge=1, le=100)
    login_rate_window_seconds: int = Field(default=900, ge=30)

    demo_mode: bool = True
    # "Explore without signing in": one-click Admin/Operator/Viewer demo sessions. Unset means
    # on outside production and off in production; DEMO_ACCESS=true forces it on (logged warning).
    demo_access: bool | None = None
    enable_vision: bool = True
    serve_frontend: bool = True
    preload_models: bool = False
    static_dir: str = ""

    # Optional one-time bootstrap: creates this administrator on startup only when no
    # administrator exists yet. There is no built-in default password.
    bootstrap_admin_username: str = ""
    bootstrap_admin_password: str = ""

    yolo_model_path: str = "models/yolov8n.pt"
    # auto = CUDA when it is usable (onnxruntime-gpu / CUDA PyTorch installed), else CPU.
    inference_device: str = Field(default="auto", pattern="^(auto|cpu|cuda)$")
    yolo_confidence: float = Field(default=0.35, ge=0.05, le=0.95)
    yolo_imgsz: int = Field(default=640, ge=320, le=1280)
    face_model_name: str = "buffalo_l"
    face_det_size: int = Field(default=640, ge=160, le=1280)
    face_recognition_threshold: float = Field(default=0.45, ge=0.1, le=0.95)
    # Weapon-class detection: a second YOLOv8 model pretrained on Open Images V7, restricted to
    # weapon classes. When the file is missing the COCO model above is used as a reduced-coverage
    # fallback (knife, scissors, baseball bat only). See docs/MODELS.md for measured accuracy.
    enable_weapon_detection: bool = True
    weapon_model_path: str = "models/yolov8s-oiv7.pt"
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
    def resolved_database_url(self) -> str:
        """Resolve relative SQLite paths against the backend directory and ensure the folder exists."""
        url = self.database_url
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
        return url

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.frontend_origin.split(",") if origin.strip()]

    @property
    def yolo_model_file(self) -> Path:
        path = Path(self.yolo_model_path)
        return path if path.is_absolute() else (BACKEND_DIR / path).resolve()

    @property
    def weapon_model_file(self) -> Path:
        path = Path(self.weapon_model_path)
        return path if path.is_absolute() else (BACKEND_DIR / path).resolve()

    def subdir(self, name: str) -> Path:
        path = self.data_dir / name
        path.mkdir(parents=True, exist_ok=True)
        return path


@lru_cache
def get_settings() -> Settings:
    return Settings()
