"""One-click demo access ("explore without signing in") and its guard rails."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api import auth as auth_api
from app.bootstrap import bootstrap_admin_from_env
from app.config import get_settings
from app.models import AdminUser, Base

from .conftest import make_person


@pytest.fixture(autouse=True)
def _reset_demo_limiter() -> Iterator[None]:
    auth_api.DEMO_LIMITER.reset()
    yield
    auth_api.DEMO_LIMITER.reset()


def demo(client: TestClient, role: str, headers: dict | None = None) -> tuple[dict, dict]:
    response = client.post("/api/auth/demo", json={"role": role}, headers=headers or {})
    assert response.status_code == 200, response.text
    body = response.json()
    return {"Authorization": f"Bearer {body['token']}"}, body


def test_demo_access_is_advertised_publicly(client: TestClient) -> None:
    response = client.get("/api/auth/demo")
    assert response.status_code == 200
    body = response.json()
    assert body["enabled"] is True  # RTVIS_ENV=testing is not production, so the default is on
    assert [r["role"] for r in body["roles"]] == ["admin", "operator", "viewer"]
    assert all(r["username"] == f"demo-{r['role']}" and r["description"] for r in body["roles"])


def test_demo_access_can_be_disabled(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "demo_access", False)
    assert client.get("/api/auth/demo").json() == {"enabled": False, "roles": []}
    refused = client.post("/api/auth/demo", json={"role": "viewer"})
    assert refused.status_code == 403
    assert "DEMO_ACCESS" in refused.json()["detail"]


def test_demo_access_defaults_off_in_production(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "demo_access", None)
    assert settings.demo_access_enabled is False
    monkeypatch.setattr(settings, "demo_access", True)
    assert settings.demo_access_enabled is True


def test_invalid_role_is_rejected(client: TestClient) -> None:
    assert client.post("/api/auth/demo", json={"role": "root"}).status_code == 422


def test_each_demo_role_gets_a_real_role_scoped_session(client: TestClient, unique: str) -> None:
    viewer, body = demo(client, "viewer")
    assert body["user"]["username"] == "demo-viewer"
    assert body["user"]["role"] == "viewer" and body["user"]["is_demo"] is True
    assert client.get("/api/auth/me", headers=viewer).json()["user"]["is_demo"] is True
    # Viewer stays read-only: the server refuses writes, not just the UI.
    assert client.get("/api/people", headers=viewer).status_code == 200
    denied = client.post("/api/people", json={"full_name": "X", "roll_number": f"DV-{unique}"}, headers=viewer)
    assert denied.status_code == 403

    operator, body = demo(client, "operator")
    assert body["user"]["role"] == "operator"
    assert client.get("/api/audit", headers=operator).status_code == 200  # operators read the audit log
    assert client.post("/api/people", json={"full_name": "X", "roll_number": f"DO-{unique}"}, headers=operator).status_code == 403
    assert client.patch("/api/settings", json={"retention_days": 30}, headers=operator).status_code == 403

    admin, body = demo(client, "admin")
    assert body["user"]["role"] == "admin"
    assert client.get("/api/settings", headers=admin).status_code == 200
    assert client.get("/api/admins", headers=admin).status_code == 200
    make_person(client, admin, f"DA-{unique}")  # demo admins can enroll and authorize


def test_demo_sessions_cannot_manage_accounts_or_passwords(client: TestClient, admin: dict) -> None:
    demo_admin, _ = demo(client, "admin")
    target = next(u for u in client.get("/api/admins", headers=admin).json() if u["username"] == "test-viewer")
    attempts = [
        client.post("/api/admins", json={"username": "demo-made", "password": "Str0ngPassw0rd!x", "role": "admin"}, headers=demo_admin),
        client.patch(f"/api/admins/{target['id']}", json={"role": "admin"}, headers=demo_admin),
        client.delete(f"/api/admins/{target['id']}", headers=demo_admin),
        client.post("/api/auth/password", json={"current_password": "x", "new_password": "Str0ngPassw0rd!y"}, headers=demo_admin),
    ]
    for response in attempts:
        assert response.status_code == 403, response.text
        assert "demo session" in response.json()["detail"]
    usernames = {u["username"] for u in client.get("/api/admins", headers=admin).json()}
    assert "demo-made" not in usernames and "test-viewer" in usernames


def test_demo_accounts_cannot_sign_in_with_a_password(client: TestClient) -> None:
    demo(client, "viewer")  # make sure the account exists
    response = client.post("/api/auth/login", json={"username": "demo-viewer", "password": "anything-at-all"})
    assert response.status_code == 401


def test_role_switch_revokes_the_previous_demo_session_and_is_audited(client: TestClient, admin: dict) -> None:
    first, _ = demo(client, "viewer")
    second, body = demo(client, "operator", headers=first)
    assert body["user"]["role"] == "operator"
    assert client.get("/api/auth/me", headers=first).status_code == 401
    assert client.get("/api/auth/me", headers=second).json()["user"]["role"] == "operator"
    items = client.get("/api/audit", params={"action": "auth.demo_login", "page_size": 5}, headers=admin).json()["items"]
    latest = items[0]
    assert latest["actor_username"] == "demo-operator"
    assert latest["metadata"]["role"] == "operator" and latest["metadata"]["switched_from"] == "viewer"


def test_switching_never_revokes_a_real_account_session(client: TestClient, operator: dict) -> None:
    demo(client, "viewer", headers=operator)
    assert client.get("/api/auth/me", headers=operator).status_code == 200


def test_real_admins_see_demo_accounts_flagged(client: TestClient, admin: dict) -> None:
    demo(client, "admin")
    accounts = {u["username"]: u for u in client.get("/api/admins", headers=admin).json()}
    assert accounts["demo-admin"]["is_demo"] is True
    assert accounts["test-admin"]["is_demo"] is False


def test_disabled_demo_account_is_respected(client: TestClient, admin: dict) -> None:
    demo(client, "viewer")
    account = next(u for u in client.get("/api/admins", headers=admin).json() if u["username"] == "demo-viewer")
    assert client.patch(f"/api/admins/{account['id']}", json={"is_active": False}, headers=admin).status_code == 200
    try:
        refused = client.post("/api/auth/demo", json={"role": "viewer"})
        assert refused.status_code == 403 and "disabled" in refused.json()["detail"]
    finally:
        client.patch(f"/api/admins/{account['id']}", json={"is_active": True}, headers=admin)
    demo(client, "viewer")


def test_demo_login_is_rate_limited_per_address(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(auth_api, "DEMO_LOGIN_LIMIT", 2)
    demo(client, "viewer")
    demo(client, "viewer")
    limited = client.post("/api/auth/demo", json={"role": "viewer"})
    assert limited.status_code == 429
    assert "Retry-After" in limited.headers


def test_demo_admin_does_not_satisfy_first_admin_bootstrap(monkeypatch: pytest.MonkeyPatch) -> None:
    """A fresh install that only has a demo admin must still create its real administrator."""
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    try:
        session.add(AdminUser(username="demo-admin", password_hash="x", role="admin", is_demo=True))
        session.commit()
        settings = get_settings()
        monkeypatch.setattr(settings, "bootstrap_admin_username", "realadmin")
        monkeypatch.setattr(settings, "bootstrap_admin_password", "Str0ngPassw0rd!z")
        created = bootstrap_admin_from_env(session, warn=False)
        assert created is not None and created.username == "realadmin" and created.is_demo is False
    finally:
        session.close()
        engine.dispose()
