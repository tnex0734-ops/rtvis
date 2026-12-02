"""Start-up configuration check (``python -m app.cli check-config``) and the lifespan failure line.

The check runs first in docker/entrypoint.sh. It must name the problem on one line, exit with 78
when RTVIS cannot start, and never print secret values or database host names.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import security

BACKEND = Path(__file__).resolve().parents[1]
GOOD_KEY = "correct-horse-battery-staple-orbit-lantern-42"  # 45 characters
GOOD_PASSWORD = "Harbour7Lantern"
DB_HOST = "gateway01.example-tidb.test"
DB_PASSWORD = "dbSecretPw99"


def _run(tmp_path: Path, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
    clean = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("RTVIS_", "BOOTSTRAP_")) and key not in {
            "APP_ENV", "DATABASE_URL", "MASTER_KEY", "SECRET_KEY", "DATA_ENCRYPTION_KEY",
            "ALLOW_GENERATED_KEYS", "ALLOW_EXTERNAL_DATABASE", "DATA_DIR",
        }
    }
    data_dir = tmp_path / "data"
    clean.update({"DATA_DIR": str(data_dir), "DATABASE_URL": f"sqlite:///{data_dir}/rtvis.db"})
    clean.update(env)
    return subprocess.run(
        [sys.executable, "-m", "app.cli", "check-config", *args],
        cwd=BACKEND,
        env=clean,
        capture_output=True,
        text=True,
        timeout=120,
    )


def _assert_no_secrets(result: subprocess.CompletedProcess[str], *values: str) -> None:
    output = result.stdout + result.stderr
    for value in values:
        assert value not in output


def test_valid_production_configuration_passes_with_sqlite_warning(tmp_path):
    result = _run(
        tmp_path,
        RTVIS_ENV="production",
        ALLOW_GENERATED_KEYS="true",
        RTVIS_MASTER_KEY=GOOD_KEY,
        RTVIS_ADMIN_PASSWORD=GOOD_PASSWORD,
    )
    assert result.returncode == 0, result.stderr
    summary = result.stdout.strip().splitlines()[-1]
    assert summary == (
        "RTVIS configuration: env=production; database=SQLite file in DATA_DIR; keys=master-key; "
        "admin password=from RTVIS_ADMIN_PASSWORD"
    )
    # Production on the container's own disk: loud, but not fatal (volumes keep it).
    assert "RTVIS warning: data is kept in a SQLite file on the container disk" in result.stderr
    assert "DATABASE_URL" in result.stderr
    assert "cannot start" not in result.stderr
    _assert_no_secrets(result, GOOD_KEY, GOOD_PASSWORD)


def test_short_master_key_fails_fast_with_one_clear_line(tmp_path):
    short_key = "tooShortKey123"
    result = _run(tmp_path, RTVIS_ENV="production", ALLOW_GENERATED_KEYS="true", RTVIS_MASTER_KEY=short_key)
    assert result.returncode == 78
    lines = [line for line in result.stderr.splitlines() if line.startswith("RTVIS cannot start:")]
    assert len(lines) == 1
    assert "RTVIS_MASTER_KEY must contain at least 32 characters" in lines[0]
    assert "Restore the original key" in lines[0] and "new empty database only" in lines[0]
    assert "scripts/New-RtvisMasterKey.ps1" in lines[0]
    assert "Traceback" not in result.stderr
    assert "keys=master-key" in result.stdout
    _assert_no_secrets(result, short_key)
    assert str(len(short_key)) not in lines[0]  # not even the length is disclosed


@pytest.mark.parametrize("setting", ["MAX_UPLOAD_MB", "REQUIRE_AUTH", "INFERENCE_DEVICE"])
def test_invalid_typed_input_only_reports_its_field_name(tmp_path, setting):
    raw = "sensitive-input-wrong-field"
    result = _run(tmp_path, RTVIS_ENV="production", RTVIS_MASTER_KEY=GOOD_KEY, **{setting: raw})
    assert result.returncode == 78
    assert result.stderr.strip() == f"RTVIS cannot start: Invalid setting: {setting}."
    _assert_no_secrets(result, raw, GOOD_KEY)


@pytest.mark.parametrize("url", [
    f"mysql://rtvis_user:{DB_PASSWORD}@{DB_HOST}:secret-port/db",
    f"unsupported-secret-scheme://rtvis_user:{DB_PASSWORD}@{DB_HOST}/db",
    f"mysql://rtvis_user:{DB_PASSWORD}@[invalid-host/db",
])
def test_invalid_url_fails_before_keys_or_migrations_without_echoing_dsn(tmp_path, url):
    result = _run(tmp_path, RTVIS_ENV="production", DATABASE_URL=url)
    assert result.returncode == 78
    assert result.stderr.strip().splitlines() == [
        "RTVIS cannot start: DATABASE_URL could not be used. Check its format, database driver and storage path."
    ]
    assert not (tmp_path / "data" / ".secrets").exists()
    _assert_no_secrets(result, url, DB_HOST, DB_PASSWORD, "rtvis_user", "secret-port", "unsupported-secret-scheme")


def test_custom_env_label_is_not_echoed_even_when_external_db_is_ignored(tmp_path):
    raw = "secret-pasted-into-environment-name"
    result = _run(tmp_path, RTVIS_ENV=raw, DATABASE_URL=f"mysql://{DB_HOST}/test", RTVIS_MASTER_KEY=GOOD_KEY)
    assert result.returncode == 0
    assert "env=custom" in result.stdout
    _assert_no_secrets(result, raw, DB_HOST, GOOD_KEY)


def test_external_database_without_keys_fails_and_hides_host_and_password(tmp_path):
    url = f"mysql://rtvis_user:{DB_PASSWORD}@{DB_HOST}:4000/rtvis?ssl={{\"rejectUnauthorized\":true}}"
    result = _run(tmp_path, RTVIS_ENV="production", ALLOW_GENERATED_KEYS="true", DATABASE_URL=url)
    assert result.returncode == 78
    assert "database=MySQL/TiDB server (TLS verified)" in result.stdout
    assert "keys=generated" in result.stdout
    assert "RTVIS cannot start: SECRET_KEY must be provided in production" in result.stderr
    assert "SQLite file on the container disk" not in result.stderr
    _assert_no_secrets(result, DB_HOST, DB_PASSWORD, "rtvis_user")


def test_rejected_admin_password_warns_and_strict_mode_fails(tmp_path):
    weak = "letmein"
    common = {"RTVIS_ENV": "production", "RTVIS_MASTER_KEY": GOOD_KEY, "RTVIS_ADMIN_PASSWORD": weak}
    lenient = _run(tmp_path, **common)
    assert lenient.returncode == 0
    assert "RTVIS warning: RTVIS_ADMIN_PASSWORD is not accepted: Password must be at least 10 characters" in lenient.stderr
    strict = _run(tmp_path, "--strict", **common)
    assert strict.returncode == 78
    assert "RTVIS cannot start: RTVIS_ADMIN_PASSWORD is not accepted" in strict.stderr
    _assert_no_secrets(lenient, weak, GOOD_KEY)
    _assert_no_secrets(strict, weak, GOOD_KEY)


def test_development_defaults_pass_without_production_warning(tmp_path):
    result = _run(tmp_path, RTVIS_ENV="development")
    assert result.returncode == 0, result.stderr
    assert "env=development; database=SQLite file in DATA_DIR; keys=generated; admin password=not configured" in result.stdout
    assert "RTVIS warning" not in result.stderr


def test_entrypoint_checks_configuration_before_migrating():
    script = (BACKEND.parent / "docker" / "entrypoint.sh").read_text()
    assert "set -eu" in script
    commands = [line.strip() for line in script.splitlines() if line.strip().startswith("python -m app.cli")]
    assert commands[0] == "python -m app.cli check-config"
    assert commands[1] == "python -m app.cli migrate"


def test_lifespan_failure_logs_one_line_reason_before_traceback(monkeypatch, caplog):
    from app import main

    def failing_bootstrap() -> None:
        raise security.ConfigurationError(
            "RTVIS_MASTER_KEY must contain at least 32 characters; the configured value is shorter."
        )

    monkeypatch.setattr(main, "_bootstrap", failing_bootstrap)
    with caplog.at_level("CRITICAL", logger="rtvis.app"):
        with pytest.raises(security.ConfigurationError):
            with TestClient(main.create_app()):
                pass
    messages = [record.getMessage() for record in caplog.records if record.levelname == "CRITICAL"]
    assert messages == [
        "RTVIS cannot start: ConfigurationError: RTVIS_MASTER_KEY must contain at least 32 characters; "
        "the configured value is shorter."
    ]
