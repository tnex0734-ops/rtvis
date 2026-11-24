"""Production key policy: no silently generated secrets except co-located SQLite opt-in."""
from __future__ import annotations

import pytest

from app import security
from app.config import Settings


def _settings(tmp_path, **overrides) -> Settings:
    values = {
        "app_env": "production",
        "data_dir": tmp_path / "data",
        "database_url": f"sqlite:///{tmp_path}/data/rtvis.db",
        "secret_key": "",
        "data_encryption_key": "",
    }
    values.update(overrides)
    return Settings(**values)


def test_production_requires_keys_by_default(tmp_path, monkeypatch):
    monkeypatch.setattr(security, "get_settings", lambda: _settings(tmp_path))
    with pytest.raises(security.ConfigurationError, match="must be provided"):
        security._load_or_create_local_secret("secret_key", lambda: "x" * 48)


def test_generated_keys_allowed_only_for_local_sqlite(tmp_path, monkeypatch):
    local = _settings(tmp_path, allow_generated_keys=True)
    assert local.uses_local_sqlite
    monkeypatch.setattr(security, "get_settings", lambda: local)
    first = security._load_or_create_local_secret("secret_key", lambda: "generated-" + "x" * 40)
    again = security._load_or_create_local_secret("secret_key", lambda: "different")
    assert first == again  # persisted once, reused afterwards
    secret_file = tmp_path / "data" / ".secrets" / "secret_key"
    assert secret_file.exists() and (secret_file.stat().st_mode & 0o777) == 0o600

    external = _settings(tmp_path, allow_generated_keys=True, database_url="postgresql://u:p@db:5432/rtvis")
    assert not external.uses_local_sqlite
    monkeypatch.setattr(security, "get_settings", lambda: external)
    with pytest.raises(security.ConfigurationError):
        security._load_or_create_local_secret("data_encryption_key", lambda: "k")


def test_sqlite_outside_data_dir_is_not_local(tmp_path):
    settings = _settings(tmp_path, database_url=f"sqlite:///{tmp_path}/elsewhere/rtvis.db", allow_generated_keys=True)
    assert not settings.uses_local_sqlite
    assert not _settings(tmp_path, database_url="sqlite:///:memory:").uses_local_sqlite
