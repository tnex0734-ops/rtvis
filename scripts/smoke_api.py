"""Quick HTTP smoke test against a running RTVIS server (development only)."""

import json
import sys
import time

import httpx

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8811"
ADMIN_PW = sys.argv[2] if len(sys.argv) > 2 else ""

c = httpx.Client(base_url=BASE, timeout=60)
for _ in range(60):
    try:
        if c.get("/api/health").status_code == 200:
            break
    except httpx.HTTPError:
        time.sleep(0.5)
print("health", c.get("/api/health").json())


def show(label, r):
    body = r.text[:300].replace("\n", " ")
    print(f"{label}: {r.status_code} {body}")
    return r


show("unauth /api/people", c.get("/api/people"))
show("bad login", c.post("/api/auth/login", json={"username": "admin", "password": "wrongpass1"}))
r = show("login", c.post("/api/auth/login", json={"username": "admin", "password": ADMIN_PW}))
token = r.json()["token"]
h = {"Authorization": f"Bearer {token}"}
show("me", c.get("/api/auth/me", headers=h))
show("dashboard", c.get("/api/dashboard", headers=h))
show("people", c.get("/api/people", headers=h))
show("cameras", c.get("/api/cameras", headers=h))
show("trace DEMO0001", c.get("/api/trace/search", params={"roll_number": "DEMO0001", "page_size": 3}, headers=h))
show("events objects", c.get("/api/events", params={"event_type": "object_detected", "page_size": 2}, headers=h))
show("event classes", c.get("/api/events/classes", headers=h))
show("settings", c.get("/api/settings", headers=h))
show("system status", c.get("/api/system/status", headers=h))
show("audit", c.get("/api/audit", params={"page_size": 3}, headers=h))
show("logs", c.get("/api/system/logs", params={"limit": 3}, headers=h))
people = c.get("/api/people", params={"q": "DEMO0001"}, headers=h).json()["items"]
if people:
    pid = people[0]["id"]
    show("timeline", c.get(f"/api/people/{pid}/timeline", headers=h))
now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
week = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 8 * 86400))
r = show("report create", c.post("/api/reports", json={"start": week, "end": now}, headers=h))
if r.status_code == 201:
    rid = r.json()["id"]
    show("report pdf", c.get(f"/api/reports/{rid}/download", params={"format": "pdf"}, headers=h))
    show("report csv", c.get(f"/api/reports/{rid}/download", params={"format": "csv"}, headers=h))
show("trace csv", c.get("/api/trace/export.csv", params={"roll_number": "DEMO0002"}, headers=h))
show("validation error", c.post("/api/people", json={"full_name": "x", "roll_number": "!!"}, headers=h))
show("ws ticket", c.post("/api/auth/ws-ticket", headers=h))
show("logout", c.post("/api/auth/logout", headers=h))
show("after logout", c.get("/api/auth/me", headers=h))
