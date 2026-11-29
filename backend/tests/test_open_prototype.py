"""Open prototype mode (REQUIRE_AUTH=false): direct access without login or tokens."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app


@pytest.fixture
def open_client(monkeypatch) -> TestClient:
    monkeypatch.setenv("REQUIRE_AUTH", "false")
    get_settings.cache_clear()
    try:
        with TestClient(app) as client:
            yield client
    finally:
        get_settings.cache_clear()


def test_default_setting_is_open_prototype(monkeypatch):
    monkeypatch.delenv("REQUIRE_AUTH", raising=False)
    get_settings.cache_clear()
    try:
        assert get_settings().require_auth is False
    finally:
        get_settings.cache_clear()


def test_open_prototype_allows_routes_and_personal_camera_without_login(open_client: TestClient):
    me = open_client.get("/api/auth/me")
    assert me.status_code == 200
    body = me.json()
    assert body["auth_required"] is False
    assert body["user"]["username"] == "local"
    assert body["user"]["role"] == "admin"

    for path in ("/api/people", "/api/cameras", "/api/dashboard", "/api/events", "/api/settings", "/api/system/status"):
        res = open_client.get(path)
        assert res.status_code == 200, f"{path}: {res.status_code} {res.text}"

    personal = open_client.post("/api/cameras/personal")
    assert personal.status_code == 200, personal.text
    assert personal.json()["source_type"] == "browser"

    ticket = open_client.post("/api/auth/ws-ticket")
    assert ticket.status_code == 200
    assert ticket.json()["ticket"]


def test_open_prototype_websockets_work_with_or_without_ticket(open_client: TestClient):
    with open_client.websocket_connect("/ws/events") as ws:
        hello = ws.receive_json()
        assert hello == {"type": "hello", "user": "local"}

    ticket = open_client.post("/api/auth/ws-ticket").json()["ticket"]
    with open_client.websocket_connect(f"/ws/events?ticket={ticket}") as ws:
        hello = ws.receive_json()
        assert hello == {"type": "hello", "user": "local"}
