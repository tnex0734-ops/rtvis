"""Authentication, session expiry, rate limiting, RBAC and WebSocket tickets."""

from __future__ import annotations

from datetime import timedelta

import pytest
from starlette.websockets import WebSocketDisconnect

from app.database import SessionLocal, utcnow
from app.models import AdminSession, AuditLog
from app.security import hash_token

from .conftest import PASSWORDS, login


def test_health_is_public(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_protected_routes_require_token(client):
    for path in ("/api/people", "/api/cameras", "/api/dashboard", "/api/events", "/api/trace/search", "/api/reports"):
        response = client.get(path)
        assert response.status_code == 401, path
        assert response.json()["detail"] == "Authentication required."


def test_login_me_logout(client):
    response = client.post("/api/auth/login", json={"username": "test-viewer", "password": PASSWORDS["viewer"]})
    assert response.status_code == 200
    body = response.json()
    assert body["user"]["role"] == "viewer"
    assert "password_hash" not in body["user"]
    headers = {"Authorization": f"Bearer {body['token']}"}
    me = client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200 and me.json()["user"]["username"] == "test-viewer"
    assert client.post("/api/auth/logout", headers=headers).status_code == 204
    after = client.get("/api/auth/me", headers=headers)
    assert after.status_code == 401
    with SessionLocal() as db:
        actions = {a for (a,) in db.query(AuditLog.action).filter(AuditLog.actor_username == "test-viewer")}
    assert {"auth.login", "auth.logout"} <= actions


def test_wrong_password_is_generic_and_audited(client):
    response = client.post("/api/auth/login", json={"username": "test-admin", "password": "not-the-password"})
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid username or password."
    unknown = client.post("/api/auth/login", json={"username": "nobody-here", "password": "whatever123"})
    assert unknown.status_code == 401
    assert unknown.json()["detail"] == response.json()["detail"]  # no user enumeration
    with SessionLocal() as db:
        assert db.query(AuditLog).filter(AuditLog.action == "auth.login_failed").count() >= 2


def test_login_rate_limit(client):
    for _ in range(5):
        assert client.post("/api/auth/login", json={"username": "test-operator", "password": "bad-password-1"}).status_code == 401
    blocked = client.post("/api/auth/login", json={"username": "test-operator", "password": PASSWORDS["operator"]})
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) > 0


def test_session_expiry(client):
    headers = login(client, "viewer")
    token = headers["Authorization"].split()[1]
    with SessionLocal() as db:
        session = db.query(AdminSession).filter(AdminSession.token_hash == hash_token(token)).one()
        session.expires_at = utcnow() - timedelta(seconds=1)
        db.commit()
    response = client.get("/api/auth/me", headers=headers)
    assert response.status_code == 401
    assert "expired" in response.json()["detail"].lower()


def test_tokens_are_stored_hashed(client):
    headers = login(client, "viewer")
    token = headers["Authorization"].split()[1]
    with SessionLocal() as db:
        stored = [s.token_hash for s in db.query(AdminSession).all()]
    assert token not in stored
    assert hash_token(token) in stored


@pytest.mark.parametrize(
    ("method", "path", "role", "expected"),
    [
        ("post", "/api/people", "viewer", 403),
        ("post", "/api/people", "operator", 403),
        ("post", "/api/cameras", "operator", 403),
        ("get", "/api/admins", "operator", 403),
        ("get", "/api/system/logs", "operator", 403),
        ("patch", "/api/settings", "operator", 403),
        ("get", "/api/audit", "viewer", 403),
        ("get", "/api/trace/export.csv", "viewer", 403),
        ("post", "/api/cameras/stop-all", "viewer", 403),
        ("get", "/api/audit", "operator", 200),
        ("get", "/api/people", "viewer", 200),
    ],
)
def test_role_based_access(client, request, method, path, role, expected):
    headers = request.getfixturevalue(role)
    kwargs = {"json": {}} if method in {"post", "patch"} else {}
    response = getattr(client, method)(path, headers=headers, **kwargs)
    assert response.status_code == expected, f"{method} {path} as {role}: {response.status_code} {response.text[:200]}"


def test_password_change_revokes_other_sessions(client, admin):
    created = client.post(
        "/api/admins",
        json={"username": "pw-change-user", "password": "FirstPassw0rd!", "role": "viewer"},
        headers=admin,
    )
    assert created.status_code == 201, created.text
    first = client.post("/api/auth/login", json={"username": "pw-change-user", "password": "FirstPassw0rd!"}).json()["token"]
    second = client.post("/api/auth/login", json={"username": "pw-change-user", "password": "FirstPassw0rd!"}).json()["token"]
    change = client.post(
        "/api/auth/password",
        json={"current_password": "FirstPassw0rd!", "new_password": "SecondPassw0rd!"},
        headers={"Authorization": f"Bearer {first}"},
    )
    assert change.status_code == 204, change.text
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {second}"}).status_code == 401
    assert client.post("/api/auth/login", json={"username": "pw-change-user", "password": "SecondPassw0rd!"}).status_code == 200


def test_cannot_remove_last_admin_or_self(client, admin):
    admins = client.get("/api/admins", headers=admin).json()
    me = client.get("/api/auth/me", headers=admin).json()["user"]
    assert any(a["id"] == me["id"] for a in admins)
    demote = client.patch(f"/api/admins/{me['id']}", json={"role": "viewer"}, headers=admin)
    assert demote.status_code in {400, 409}
    delete = client.delete(f"/api/admins/{me['id']}", headers=admin)
    assert delete.status_code in {400, 409}


def test_ws_ticket_is_single_use(client, viewer):
    ticket = client.post("/api/auth/ws-ticket", headers=viewer).json()["ticket"]
    with client.websocket_connect(f"/ws/events?ticket={ticket}") as ws:
        hello = ws.receive_json()
        assert hello["type"] == "hello"
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"/ws/events?ticket={ticket}") as ws:
            ws.receive_json()


def test_ws_without_ticket_rejected(client):
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/events") as ws:
            ws.receive_json()
