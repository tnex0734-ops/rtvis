"""Shared pytest fixtures.

The environment is configured *before* the application is imported so every test run
uses an isolated temporary database, data directory and generated local secrets.
"""

from __future__ import annotations

import os
import shutil
import tempfile
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest

_TMP = Path(tempfile.mkdtemp(prefix="rtvis-tests-"))
# scripts/run_against_mysql.py sets RTVIS_TEST_DATABASE_URL to a throwaway MySQL/TiDB schema;
# otherwise every run uses a fresh temporary SQLite file.
_TEST_DB = os.environ.get("RTVIS_TEST_DATABASE_URL") or f"sqlite:///{_TMP}/rtvis-test.db"
os.environ.update(
    {
        "RTVIS_ENV": "testing",
        "DATA_DIR": str(_TMP / "data"),
        "DATABASE_URL": _TEST_DB,
        "ALLOW_EXTERNAL_DATABASE": "false" if _TEST_DB.startswith("sqlite") else "true",
        "SERVE_FRONTEND": "false",
        "PRELOAD_MODELS": "false",
        "REQUIRE_AUTH": "true",
        # Never inherit deployment secrets: keys are generated per test run.
        "RTVIS_MASTER_KEY": "",
        "MASTER_KEY": "",
        "SECRET_KEY": "",
        "DATA_ENCRYPTION_KEY": "",
        "RTVIS_ADMIN_USERNAME": "",
        "RTVIS_ADMIN_PASSWORD": "",
        "BOOTSTRAP_ADMIN_USERNAME": "",
        "BOOTSTRAP_ADMIN_PASSWORD": "",
        "LOGIN_RATE_LIMIT": "5",
        "LOGIN_RATE_WINDOW_SECONDS": "900",
        "FRONTEND_ORIGIN": "http://testserver",
        "LOG_LEVEL": "WARNING",
    }
)

from fastapi.testclient import TestClient  # noqa: E402

from app.audit import LOGIN_LIMITER  # noqa: E402
from app.bootstrap import create_user  # noqa: E402
from app.config import BACKEND_DIR, PROJECT_DIR, get_settings  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402

PASSWORDS = {
    "admin": "AdminPassw0rd!",
    "operator": "OperatorPassw0rd!",
    "viewer": "ViewerPassw0rd!",
}
SAMPLES = PROJECT_DIR / "data" / "samples"


def models_available() -> bool:
    settings = get_settings()
    face_dir = settings.model_dir / "insightface" / "models" / settings.face_model_name
    return settings.yolo_model_file.exists() and face_dir.exists() and any(face_dir.glob("*.onnx"))


def pytest_sessionfinish(session, exitstatus):  # noqa: ARG001
    shutil.rmtree(_TMP, ignore_errors=True)


@pytest.fixture(scope="session")
def client() -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        with SessionLocal() as db:
            for role, password in PASSWORDS.items():
                create_user(db, f"test-{role}", password, role, f"Test {role}")
        yield test_client


@pytest.fixture(autouse=True)
def _reset_rate_limiter() -> Iterator[None]:
    LOGIN_LIMITER.reset()
    yield
    LOGIN_LIMITER.reset()


def login(client: TestClient, role: str) -> dict[str, str]:
    response = client.post("/api/auth/login", json={"username": f"test-{role}", "password": PASSWORDS[role]})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


@pytest.fixture(scope="session")
def admin(client) -> dict[str, str]:
    return login(client, "admin")


@pytest.fixture(scope="session")
def operator(client) -> dict[str, str]:
    return login(client, "operator")


@pytest.fixture(scope="session")
def viewer(client) -> dict[str, str]:
    return login(client, "viewer")


@pytest.fixture
def unique() -> str:
    return uuid.uuid4().hex[:8].upper()


def make_person(client: TestClient, headers: dict, roll: str, *, authorized: bool = True, name: str | None = None) -> dict:
    payload = {
        "full_name": name or f"Test Person {roll}",
        "roll_number": roll,
        "department": "QA",
        "authorization_status": "authorized" if authorized else "pending",
        "notice_provided": authorized,
        "consent_reference": f"CONSENT-{roll}" if authorized else None,
    }
    response = client.post("/api/people", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture(scope="session")
def demo_seeded(client, admin) -> dict:
    response = client.post("/api/system/demo/seed", headers=admin)
    assert response.status_code == 200, response.text
    return response.json()


__all__ = ["BACKEND_DIR", "SAMPLES", "login", "make_person", "models_available"]
