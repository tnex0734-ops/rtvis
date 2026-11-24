"""First-start administrator bootstrap (container entrypoint) and initial-password cleanup."""
from __future__ import annotations

import uuid

from app import cli
from app.bootstrap import create_user
from app.config import get_settings
from app.database import SessionLocal


def _initial_file():
    return get_settings().data_dir / ".secrets" / "initial-admin-password"


def test_bootstrap_admin_skips_when_admin_exists(client, capsys):  # noqa: ARG001 - client creates test admins
    assert cli.main(["bootstrap-admin"]) == 0
    assert "already exists" in capsys.readouterr().out


def test_initial_password_file_removed_after_password_change(client):
    username = f"boot-{uuid.uuid4().hex[:8]}"
    password = "InitialPassw0rd1"
    with SessionLocal() as db:
        create_user(db, username, password, "admin", "Bootstrap test")
    path = _initial_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"username={username}\npassword={password}\n")

    token = client.post("/api/auth/login", json={"username": username, "password": password}).json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    response = client.post(
        "/api/auth/password",
        json={"current_password": password, "new_password": "ChangedPassw0rd2"},
        headers=headers,
    )
    assert response.status_code == 204, response.text
    assert not path.exists()


def test_initial_password_file_kept_for_other_accounts(client, admin):
    path = _initial_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("username=someone-else\npassword=x\n")
    try:
        from app.bootstrap import discard_initial_password

        assert discard_initial_password("test-admin") is False
        assert path.exists()
    finally:
        path.unlink(missing_ok=True)
