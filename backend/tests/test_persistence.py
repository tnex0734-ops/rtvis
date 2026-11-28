"""Hosted-deployment persistence: database URLs, derived keys, key check, administrator
bootstrap from RTVIS_ADMIN_PASSWORD, and database-backed evidence / report storage."""

from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import bootstrap, security
from app.config import Settings, get_settings
from app.database import SessionLocal, database_connect_args, mysql_tls_enabled
from app.migrations import upgrade_database
from app.models import AdminSession, AdminUser, StoredFile
from app.services import blobstore
from app.services.evidence import _evidence_dir, delete_evidence, load_evidence, save_evidence
from app.services.report_service import reports_dir

STRONG = "Correct-horse-42"


# ---------------------------------------------------------------- database URLs


def test_mysql_url_is_normalised_for_pymysql():
    raw = 'mysql://user:p%40ss@gateway.example.com:4000/appdb?ssl={"rejectUnauthorized":true}'
    settings = Settings(app_env="production", database_url=raw)
    url = settings.resolved_database_url
    assert url.startswith("mysql+pymysql://user:p%40ss@gateway.example.com:4000/appdb?")
    assert "ssl" not in url.split("?", 1)[1] and "charset=utf8mb4" in url
    assert settings.database_dialect == "mysql" and not settings.uses_local_sqlite
    assert Settings(app_env="production", database_url="postgres://u:p@db/x").resolved_database_url.startswith("postgresql+psycopg://")


def test_external_database_is_ignored_outside_production(tmp_path):
    raw = "mysql://user:pw@gateway.example.com:4000/prod"
    # Explicit False: the MySQL test runner itself exports ALLOW_EXTERNAL_DATABASE=true.
    dev = Settings(app_env="development", database_url=raw, data_dir=tmp_path / "data", allow_external_database=False)
    assert dev.external_database_ignored and dev.resolved_database_url.startswith("sqlite:///")
    allowed = Settings(app_env="development", database_url=raw, allow_external_database=True)
    assert not allowed.external_database_ignored and allowed.resolved_database_url.startswith("mysql+pymysql://")
    assert not Settings(app_env="production", database_url=raw).external_database_ignored


def test_mysql_tls_is_verified_for_remote_hosts():
    remote = "mysql+pymysql://u:p@gateway.example.com:4000/db"
    assert mysql_tls_enabled(remote)
    assert not mysql_tls_enabled("mysql+pymysql://u:p@127.0.0.1:3306/db")
    args = database_connect_args(remote)
    context = args["ssl"]
    import ssl

    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
    assert database_connect_args("sqlite:////tmp/x.db") == {"check_same_thread": False, "timeout": 30}


# ---------------------------------------------------------------- keys


def test_master_key_derives_independent_stable_keys(monkeypatch):
    master = "m" * 40
    signing = security.derive_key(master, "session-signing", 48)
    data = security.derive_key(master, "data-encryption", 32)
    assert signing == security.derive_key(master, "session-signing", 48)
    assert signing[:32] != data and security.derive_key("n" * 40, "data-encryption") != data
    with pytest.raises(security.ConfigurationError, match="at least 32"):
        security.derive_key("short", "data-encryption")

    settings = Settings(app_env="production", master_key=master, database_url="mysql://u:p@h:4000/db")
    monkeypatch.setattr(security, "get_settings", lambda: settings)
    secret_key = security.get_secret_key.__wrapped__()
    fernet = security.get_fernet.__wrapped__()
    assert secret_key == base64.urlsafe_b64encode(signing).decode()
    token = fernet.encrypt(b"probe")
    from cryptography.fernet import Fernet

    assert Fernet(base64.urlsafe_b64encode(data)).decrypt(token) == b"probe"
    assert security.key_source() == "master-key"


def test_production_without_keys_explains_master_key(tmp_path, monkeypatch):
    settings = Settings(app_env="production", database_url="mysql://u:p@h:4000/db", data_dir=tmp_path, allow_generated_keys=True)
    monkeypatch.setattr(security, "get_settings", lambda: settings)
    with pytest.raises(security.ConfigurationError, match="RTVIS_MASTER_KEY"):
        security.get_secret_key.__wrapped__()


def test_encryption_key_check_refuses_a_changed_key(client, monkeypatch):
    with SessionLocal() as db:
        assert bootstrap.verify_encryption_key(db) == "verified"  # written at application start
        assert blobstore.exists("system", bootstrap.KEY_CHECK_NAME, db=db)

        def wrong_key(_token):
            raise security.ConfigurationError("bad key")

        monkeypatch.setattr(bootstrap, "decrypt_bytes", wrong_key)
        with pytest.raises(security.ConfigurationError, match="does not match"):
            bootstrap.verify_encryption_key(db)


# ---------------------------------------------------------------- administrator bootstrap


@pytest.fixture
def fresh_db(tmp_path):
    url = f"sqlite:///{tmp_path}/bootstrap.db"
    upgrade_database(url)
    engine = create_engine(url, connect_args={"check_same_thread": False})
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    yield factory
    engine.dispose()


def _with_env(monkeypatch, password: str, username: str = ""):
    settings = Settings(bootstrap_admin_password=password, bootstrap_admin_username=username)
    monkeypatch.setattr(bootstrap, "get_settings", lambda: settings)


def test_admin_created_from_password_secret_and_kept_across_restarts(fresh_db, monkeypatch):
    _with_env(monkeypatch, STRONG)
    with fresh_db() as db:
        created = bootstrap.bootstrap_admin_from_env(db)
        assert created is not None and created.username == "admin" and created.role == "admin"
        assert security.verify_password(STRONG, created.password_hash)
        assert blobstore.exists("system", bootstrap.ENV_PASSWORD_MARKER, db=db)
    # A restart with the same secret changes nothing ...
    with fresh_db() as db:
        assert bootstrap.bootstrap_admin_from_env(db) is None
        # ... and a password changed later in the interface is kept.
        user = db.query(AdminUser).filter_by(username="admin").one()
        user.password_hash = security.hash_password("Changed-in-ui-77")
        db.commit()
    with fresh_db() as db:
        assert bootstrap.bootstrap_admin_from_env(db) is None
        user = db.query(AdminUser).filter_by(username="admin").one()
        assert security.verify_password("Changed-in-ui-77", user.password_hash)
        assert db.query(AdminUser).count() == 1


def test_changing_the_secret_resets_the_password_and_revokes_sessions(fresh_db, monkeypatch):
    _with_env(monkeypatch, STRONG)
    with fresh_db() as db:
        user = bootstrap.bootstrap_admin_from_env(db)
        assert user is not None
        user.is_active = False
        db.add(AdminSession(user_id=user.id, token_hash="t" * 64, expires_at=datetime.now(timezone.utc) + timedelta(hours=1)))
        db.commit()
    _with_env(monkeypatch, "New-recovery-pass-9")
    with fresh_db() as db:
        reset = bootstrap.bootstrap_admin_from_env(db)
        assert reset is not None
        user = db.query(AdminUser).filter_by(username="admin").one()
        assert security.verify_password("New-recovery-pass-9", user.password_hash) and user.is_active
        assert db.query(AdminSession).filter(AdminSession.revoked_at.is_(None)).count() == 0
        assert bootstrap.bootstrap_admin_from_env(db) is None  # applied once


def test_existing_install_is_adopted_and_weak_secret_is_rejected(fresh_db, monkeypatch):
    with fresh_db() as db:
        bootstrap.create_user(db, "admin", "Original-pass-1", "admin")
    _with_env(monkeypatch, STRONG)
    with fresh_db() as db:
        assert bootstrap.bootstrap_admin_from_env(db) is None  # marker recorded, password untouched
        user = db.query(AdminUser).filter_by(username="admin").one()
        assert security.verify_password("Original-pass-1", user.password_hash)
        assert blobstore.exists("system", bootstrap.ENV_PASSWORD_MARKER, db=db)
    _with_env(monkeypatch, "weak", "other")
    with fresh_db() as db:
        assert bootstrap.bootstrap_admin_from_env(db) is None
        assert db.query(AdminUser).filter_by(username="other").count() == 0


# ---------------------------------------------------------------- blob store


def test_blobstore_splits_large_content_into_chunks(monkeypatch):
    monkeypatch.setattr(blobstore, "CHUNK_BYTES", 10)
    data = bytes(range(35))
    with SessionLocal() as db:
        assert blobstore.put("report", "chunk-test.bin", data, db=db) == 4
        db.commit()
        assert db.query(StoredFile).filter_by(kind="report", name="chunk-test.bin").count() == 4
    assert blobstore.get("report", "chunk-test.bin") == data
    assert blobstore.put("report", "chunk-test.bin", b"short") == 1  # replaces every old chunk
    assert blobstore.get("report", "chunk-test.bin") == b"short"
    assert blobstore.remove("report", "chunk-test.bin") and blobstore.get("report", "chunk-test.bin") is None
    for bad in ("../secret", "a/b", "", ".hidden"):
        assert blobstore.get("report", bad) is None
        with pytest.raises(ValueError):
            blobstore.put("report", bad, b"x")
    with pytest.raises(ValueError):
        blobstore.put("uploads", "x.bin", b"x")


def test_evidence_is_stored_encrypted_in_the_database(client):
    frame = np.full((240, 320, 3), 90, dtype=np.uint8)
    frame[60:180, 100:220] = 200
    name = save_evidence(frame, (100, 60, 220, 180))
    assert name and not (_evidence_dir() / name).exists()
    stored = blobstore.get("evidence", name)
    assert stored is not None and not stored.startswith(b"\xff\xd8")  # encrypted at rest
    image = load_evidence(name)
    assert image is not None and image.startswith(b"\xff\xd8")
    assert delete_evidence(name) and load_evidence(name) is None and not delete_evidence(name)


def test_legacy_evidence_files_remain_readable(client):
    legacy = "0" * 32 + ".jpg.enc"
    (_evidence_dir() / legacy).write_bytes(security.encrypt_bytes(b"\xff\xd8legacy"))
    assert load_evidence(legacy) == b"\xff\xd8legacy"
    assert delete_evidence(legacy) and not (_evidence_dir() / legacy).exists()


def test_reports_are_kept_in_the_database(client, operator, admin, demo_seeded):
    now = datetime.now(timezone.utc)
    payload = {"start": (now - timedelta(days=8)).isoformat(), "end": now.isoformat(), "title": "Persistence check"}
    report = client.post("/api/reports", json=payload, headers=operator).json()
    assert report["status"] == "ready"
    assert not (reports_dir() / f"{report['id']}.pdf").exists()
    with SessionLocal() as db:
        token = blobstore.get("report", f"{report['id']}.pdf", db=db)
    assert token is not None and not token.startswith(b"%PDF")  # encrypted at rest
    pdf = client.get(f"/api/reports/{report['id']}/download", params={"format": "pdf"}, headers=operator)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert "attachment" in pdf.headers["content-disposition"]
    assert client.delete(f"/api/reports/{report['id']}", headers=admin).status_code == 200
    assert blobstore.get("report", f"{report['id']}.pdf") is None
    assert blobstore.get("report", f"{report['id']}.csv") is None


def test_settings_singleton_uses_the_test_database():
    # Guard against accidentally pointing the suite at a shared database.
    url = get_settings().resolved_database_url
    assert url.startswith("sqlite:///") or "rtvis_ci_" in url
