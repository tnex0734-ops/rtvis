# API guide

The backend exposes a JSON REST API under `/api` and three WebSocket endpoints under `/ws`. This guide explains the conventions and shows complete examples. [API_ENDPOINTS.md](API_ENDPOINTS.md) lists every operation with its minimum role; it is generated from the live route table by `scripts/gen_api_docs.py`. The running server also provides:

- Swagger UI: `/api/docs`
- ReDoc: `/api/redoc`
- OpenAPI 3 schema: `/api/openapi.json` (snapshot in [openapi.json](openapi.json))

## Conventions

| Topic | Convention |
| --- | --- |
| Base URL | Same origin as the UI, e.g. `http://localhost:3000`. All REST paths start with `/api`. |
| Authentication | `Authorization: Bearer <token>` obtained from `POST /api/auth/login`, or password-free `POST /api/auth/demo` when `DEMO_ACCESS` is enabled. Tokens are opaque and expire after `ACCESS_TOKEN_MINUTES` (30) of inactivity; activity extends them. |
| Roles | `viewer` (read-only), `operator` (cameras, reviews, reports, exports, audit view), `admin` (people/enrollment, settings, accounts, retention, demo data, logs). Higher roles include lower ones. Missing or invalid token → `401`; insufficient role → `403`. |
| IDs | UUID strings. |
| Time | ISO 8601 in UTC (`2026-11-24T05:54:53Z`). Query filters `start`/`end` accept ISO date-times; the UI sends the operator's local range converted to UTC. |
| Pagination | List endpoints return `{"items": [...], "total": n, "page": p, "page_size": s}`; parameters `page` (from 1) and `page_size` (1–500, default 50). |
| Sorting | Search endpoints accept `order=asc` (chronological, default) or `order=desc`. |
| Errors | Always JSON: `{"detail": "Human-readable message"}`. Validation failures are `422` with an extra `errors: [{"field": "roll_number", "message": "..."}]`. Conflicts (duplicate roll number or camera code) are `409`; not found is `404`; rate limiting is `429` with `Retry-After`. Unhandled errors return a generic `500` without internals. |
| Source mode | Every event, sighting and face record has `source_mode` = `live` (real model output) or `demo` (synthetic, DEMO_MODE only). Filters accept `source_mode=live|demo`. |
| Confidence | `detection_confidence` is the YOLOv8 class confidence (0–1). `face_match_confidence` is the ArcFace **cosine similarity** of the best template (≥ threshold for a match). It is not a probability and is labelled "AI match" in the UI. |

## Authentication

```bash
BASE=http://localhost:3000
TOKEN=$(curl -s -X POST $BASE/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"username":"admin","password":"<password>"}' | python3 -c 'import sys,json; print(json.load(sys.stdin)["token"])')
AUTH="Authorization: Bearer $TOKEN"

curl -s $BASE/api/auth/me -H "$AUTH"
# {"user":{"id":"…","username":"admin","display_name":"…","role":"admin","is_active":true,"is_demo":false,"created_at":"…","last_login_at":"…"},"session_expires_at":"…"}

curl -s -X POST $BASE/api/auth/password -H "$AUTH" -H 'Content-Type: application/json' \
  -d '{"current_password":"<old>","new_password":"<new, 10+ chars, letters and digits>"}'   # 204; other sessions are revoked

curl -s -X POST $BASE/api/auth/logout -H "$AUTH"   # 204; the token stops working immediately
```

A wrong username or password returns the same generic `401` and is audited. After 5 failed attempts within 15 minutes for the same IP or username, login returns `429`.

### Password-free demo access

`GET /api/auth/demo` is public and returns whether demo access is enabled and the offered roles. `POST /api/auth/demo` with one valid JSON body such as `{"role":"viewer"}` (allowed roles: `admin`, `operator`, `viewer`) returns the same token/user response as login. Demo users are `demo-admin`, `demo-operator` and `demo-viewer`, flagged `is_demo=true`, and have no usable password. An existing demo bearer token is revoked when it switches role. Demo accounts follow the ordinary RBAC matrix but cannot create/update/delete accounts or change passwords; the API returns 403 with a clear “not available in a demo session” message. Each successful demo login is audited as `auth.demo_login` with role and optional `switched_from` metadata. Access defaults off in production; set `DEMO_ACCESS=false` to disable it or explicitly `true` to enable it (warning logged).

```bash
curl -s $BASE/api/auth/demo
curl -s -X POST $BASE/api/auth/demo -H 'Content-Type: application/json' -d '{"role":"viewer"}'
```

## People and enrollment (admin)

```bash
# 1. Register a person. "authorized" requires notice_provided=true and a consent reference.
PERSON=$(curl -s -X POST $BASE/api/people -H "$AUTH" -H 'Content-Type: application/json' -d '{
  "full_name": "Asha Rao", "roll_number": "CSE2024017", "department": "CSE",
  "email": "asha@example.edu", "authorization_status": "authorized",
  "notice_provided": true, "consent_reference": "Consent form 2026-117 (signed 2026-11-20)"
}' | python3 -c 'import sys,json; print(json.load(sys.stdin)["id"])')

# 2. Enroll 1-10 face images (multipart field "files"). Each image is quality-checked.
curl -s -X POST $BASE/api/people/$PERSON/enroll -H "$AUTH" \
  -F files=@front.jpg -F files=@slight_left.jpg
# {"person_id":"…","accepted":2,"rejected":0,"results":[{"filename":"front.jpg","accepted":true,"reason":null,
#   "quality_score":0.86,"det_score":0.88,"face_width":212,"brightness":131.4,"sharpness":96.2,"enrollment_id":"…"},…]}

# Search / filter
curl -s "$BASE/api/people?q=CSE2024&authorization_status=authorized&page=1&page_size=20" -H "$AUTH"

# Withdraw consent: revoke templates (kept for audit, excluded from matching) or delete them
curl -s -X POST   $BASE/api/people/$PERSON/enrollments/revoke -H "$AUTH"
curl -s -X DELETE $BASE/api/people/$PERSON/enrollments       -H "$AUTH"
```

Enrollment returns `403` (and is audited as `enrollment.blocked`) while the person is not *authorized* with a notice and consent record. It returns `503` if the face model is unavailable. Otherwise each image is accepted or rejected individually, and rejections carry a human-readable `reason`: no face, several faces, image under 112 px, face narrower than 80 px, detector score below 0.6, too dark, over-exposed, blurry, already enrolled, or a face that already matches a *different* enrolled person.

## Cameras (create, update, delete and video upload: admin; test, start, stop, reconnect, kill switch: operator)

```bash
# Recorded video
CAM=$(curl -s -X POST $BASE/api/cameras -H "$AUTH" -H 'Content-Type: application/json' \
  -d '{"camera_code":"GATE-01","name":"Main gate","location_label":"North entrance","source_type":"upload","loop_video":false}' \
  | python3 -c 'import sys,json; print(json.load(sys.stdin)["id"])')
curl -s -X POST $BASE/api/cameras/$CAM/video -H "$AUTH" -F file=@gate.mp4

# RTSP camera: the URL (including credentials) is encrypted at rest and returned masked
curl -s -X POST $BASE/api/cameras -H "$AUTH" -H 'Content-Type: application/json' \
  -d '{"camera_code":"LAB-02","name":"Lab 2","source_type":"rtsp","source_uri":"rtsp://user:pass@10.0.0.12:554/stream1"}'

curl -s -X POST $BASE/api/cameras/$CAM/test  -H "$AUTH"   # opens the source and reads one frame
curl -s -X POST $BASE/api/cameras/$CAM/start -H "$AUTH"
curl -s        $BASE/api/cameras/$CAM/status -H "$AUTH"
# {"status":"running","runtime":{"state":"running","fps":9.3,"latency_ms":96.3,"frames_processed":133,"active_tracks":2,…}}
curl -s -X POST $BASE/api/cameras/$CAM/stop  -H "$AUTH"

# Kill switch: stop everything and block new starts until resumed
curl -s -X POST $BASE/api/cameras/stop-all          -H "$AUTH"
curl -s -X POST $BASE/api/cameras/resume-processing -H "$AUTH"
```

The source types are `webcam` (`webcam_index`), `rtsp` (any `rtsp://`, `rtsps://`, `rtmp://`, `http://` or `https://` stream URL with a host; RTSP uses TCP transport with a 6 s timeout), `upload` (`.mp4 .avi .mov .mkv .webm .m4v .mpg .mpeg` up to `MAX_UPLOAD_MB`; the upload is rejected with HTTP 422 unless OpenCV can decode a frame from it), `browser` (operator webcam relayed by the UI) and `demo` (synthetic, DEMO_MODE only).

## Search, trace and review

```bash
# Chronological sightings of a person by roll number in a date range, on one camera
curl -s "$BASE/api/trace/search?roll_number=CSE2024017&start=2026-11-24T00:00:00Z&end=2026-11-24T23:59:59Z&camera_id=$CAM&order=asc" -H "$AUTH"

# Unknown faces only, newest first
curl -s "$BASE/api/sightings?identity=unknown&order=desc&page_size=25" -H "$AUTH"

# Movement history (per-camera visit sequence) for a person
curl -s "$BASE/api/people/$PERSON/timeline?start=2026-11-24T00:00:00Z" -H "$AUTH"

# Events: by type/class/track
curl -s "$BASE/api/events?event_type=face_recognized&event_type=face_unknown&source_mode=live" -H "$AUTH"
curl -s "$BASE/api/events?detection_class=laptop&camera_id=$CAM" -H "$AUTH"

# Evidence thumbnail (decrypted on the fly, JPEG)
curl -s "$BASE/api/sightings/<sighting_id>/evidence" -H "$AUTH" -o evidence.jpg

# Human verification (operator): unreviewed | verified | rejected
curl -s -X POST $BASE/api/sightings/<sighting_id>/review -H "$AUTH" -H 'Content-Type: application/json' \
  -d '{"status":"verified","note":"Confirmed against ID card at gate"}'

# CSV exports (audited)
curl -s "$BASE/api/trace/export.csv?roll_number=CSE2024017" -H "$AUTH" -o trace.csv
curl -s "$BASE/api/events-export.csv?camera_id=$CAM&start=2026-11-24T00:00:00Z" -H "$AUTH" -o events.csv
```

`identity=known|unknown`, `review_status=unreviewed|verified|rejected` and `source_mode=live|demo` are available on sightings, trace and events. `q` matches name or roll number.

## Reports (operator)

```bash
REPORT=$(curl -s -X POST $BASE/api/reports -H "$AUTH" -H 'Content-Type: application/json' -d '{
  "title": "Gate activity, 24 Nov",
  "start": "2026-11-24T00:00:00Z", "end": "2026-11-24T23:59:59Z",
  "roll_number": "CSE2024017", "camera_ids": [],
  "include_objects": true, "include_unknown": true, "source_mode": "live"
}' | python3 -c 'import sys,json; print(json.load(sys.stdin)["id"])')

curl -s "$BASE/api/reports/$REPORT/download?format=pdf" -H "$AUTH" -o report.pdf
curl -s "$BASE/api/reports/$REPORT/download?format=csv" -H "$AUTH" -o report.csv
```

`end` must be after `start` and the window cannot exceed 366 days (`422`). An unknown person, roll number or camera returns `404`. The PDF contains the generation time (UTC) and generating account, a *Human verification required* notice, a *DEMO DATA* banner when demo records are included, the filter criteria, summary statistics, the identities with AI matches, the chronological sighting timeline and, optionally, object detections (with an explicit "no ownership inferred" note).

## Administration (admin unless noted)

```bash
curl -s $BASE/api/settings -H "$AUTH"                        # viewer
curl -s -X PATCH $BASE/api/settings -H "$AUTH" -H 'Content-Type: application/json' \
  -d '{"values":{"recognition_threshold":0.5,"frame_skip":2,"retention_days":14}}'
curl -s $BASE/api/system/status -H "$AUTH"                   # viewer: database, models, workers, websocket clients
curl -s -X POST $BASE/api/system/models/load -H "$AUTH"      # load + validate YOLOv8 and InsightFace
curl -s "$BASE/api/system/logs?level=WARNING&limit=200" -H "$AUTH"   # recent server log lines, secrets redacted
curl -s -X POST $BASE/api/system/retention/run -H "$AUTH"
curl -s "$BASE/api/audit?action=auth.login&page_size=50" -H "$AUTH"   # operator
curl -s -X POST $BASE/api/admins -H "$AUTH" -H 'Content-Type: application/json' \
  -d '{"username":"gate.operator","display_name":"Gate operator","password":"<10+ chars>","role":"operator"}'
```

Unknown setting keys or out-of-range values return `422` and nothing is changed. Every accepted change is audited with before/after values. The last active administrator cannot be deleted, deactivated or demoted, and administrators cannot delete themselves.

## WebSockets

```js
// 1. Get a single-use ticket (valid 45 s) with the bearer token
const { ticket } = await fetch("/api/auth/ws-ticket", { method: "POST", headers: { Authorization: `Bearer ${token}` } }).then(r => r.json());
// 2. Connect
const ws = new WebSocket(`${location.origin.replace("http", "ws")}/ws/events?ticket=${ticket}`);
ws.onmessage = (m) => { const msg = JSON.parse(m.data); if (msg.type === "event") console.log(msg.data.event_type, msg.data); };
```

| Endpoint | Role | Messages |
| --- | --- | --- |
| `/ws/events` | viewer | `hello`, `ping` (every 20 s idle), `event` (`data` = event as in `GET /api/events`), `camera_status` |
| `/ws/cameras/{id}/stream` | viewer | text `{"type":"frame", seq, fps, latency_ms, detections:[…], …}` followed by a binary JPEG; `{"type":"status"}` while stopped |
| `/ws/cameras/{id}/ingest` | operator | client sends binary JPEG frames (≤ 3 MB) for a `browser` camera; server sends `{"type":"ack","frames":n,"analysed":m}` every 10 accepted frames (`frames` = accepted into the worker buffer, `analysed` = frames the pipeline actually ran on; the worker keeps only the latest frame, so `analysed` can be lower under load) |

Close codes: `4401` for a missing, invalid, expired, reused or under-privileged ticket, and `4404` when the ingest target is not a browser camera.
