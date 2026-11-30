# RTVIS — Complete Application Context & Technical Reference

**Project:** Real-Time Visual Intelligence System (`RTVIS`)  
**Repository:** `https://github.com/tnex0734-ops/rtvis.git` (private, branch `main`)  
**Local workspace:** `c:\Users\TNEX\OneDrive\Desktop\rtvis` (Windows)  
**Last updated:** 2026-11-30  

---

## 1. Executive Summary

RTVIS is a self-hosted visual intelligence prototype and monitoring application built as a **single-process FastAPI + React SPA** application. It runs real computer-vision models locally on CPU (or CUDA if configured) to:

1. **Detect & track people and objects** in live or uploaded video (`YOLOv8n` + `ByteTrack`).
2. **Recognize enrolled, consented individuals** (`InsightFace buffalo_l` — SCRFD detection + ArcFace 512-d embeddings on ONNX Runtime, encrypted at rest with Fernet).
3. **Flag possible weapon-class objects** (`YOLOv8s` trained on Open Images V7 — `yolov8s-oiv7.pt`, with reduced-coverage COCO fallback).
4. **Analyze uploaded videos (up to 500 MB via 8 MB chunked uploads) and single photos**, recognize faces live via **Use my camera** (`getUserMedia` → WebSocket ingest), record **sightings & events** with encrypted visual evidence, **search & trace** movement timelines, and generate **CSV / PDF reports**.

### Current Mode: Open Prototype (`REQUIRE_AUTH=false`)
By default (`REQUIRE_AUTH=false` in `backend/app/config.py`), RTVIS runs in **open prototype mode**:
- Opening `http://127.0.0.1:3000` lands directly on the **Start here** workspace (`/`), with **no login wall**, no password prompts, no demo role-switcher bar, and no account-management tabs.
- All backend API routes and WebSockets resolve to a persistent built-in local admin profile (`username="local"` in `admin_users`), preserving every foreign key (`created_by`, `reviewed_by`, `enrolled_by`, `created_by` on reports, personal camera ownership `MYCAM-...`, upload sessions, and audit trails).
- Setting `REQUIRE_AUTH=true` re-enables full multi-user authentication (scrypt password hashing, Bearer sessions with sliding expiry, rate limiting, `admin` / `operator` / `viewer` RBAC, WebSocket tickets, and optional password-free demo sessions).

---

## 2. Deployment, Git & Manus Sync State

| Item | Details |
| --- | --- |
| **Local app URL** | `http://127.0.0.1:3000` (FastAPI serves API, WebSockets, and `client/dist`) |
| **Local database** | SQLite at `backend/data/rtvis.db` (Alembic head `0003_stored_files`) |
| **Git remote** | `origin` → `https://github.com/tnex0734-ops/rtvis.git` (`main`) |
| **Latest feature commit** | `fb48f38` (*Open prototype mode: remove login wall and account/role switcher UI*) |
| **Manus WebDev project** | `wdp_a93d9ef5768be413eb315ea4` (`https://rtvis-fzjarozz.manus.space`), linked to `tnex0734-ops/rtvis` `main` |
| **Manus live site status** | Still serves older commit `eaa8de2` (`eaa8de24ff89ca95875c5ceb4f42070e4fb7bdeb`). Newer commits (`868e332`, `92602e6`) failed container startup on Manus because `RTVIS_MASTER_KEY` in Manus Secrets is shorter than 32 characters (and Manus credits/auto-publish govern cloud rebuilds). |

### Commit History on `main`
- `49f78ea` — Initial project scaffold
- `85f1c5c` — RTVIS: real-time visual intelligence system with tested AI pipeline
- `ae41d2d` — Password-free demo access (Admin/Operator/Viewer) and onboarding guide
- `eaa8de2` — Weapon-class detection, video/photo analysis, and guided first-time UI
- `868e332` — Hosted MySQL/TiDB persistence (`stored_files`), 8 MB chunked uploads, *Use my camera*
- `92602e6` — Start-up configuration check (`app.cli check-config`), clearer `RTVIS_MASTER_KEY` error, removed image `DATABASE_URL` default
- `fb48f38` — Open prototype mode (`REQUIRE_AUTH=false` default, direct UI entry without login/role switcher)

---

## 3. Product & Responsible-Use Rules

1. **Advisory AI only:** Every recognition match and weapon-class alert is advisory and requires human review (`unreviewed` → `verified` or `rejected` / `Confirm weapon present` / `False alarm`). Never use accusatory words such as "threat" or "suspect".
2. **Weapon alerts are object-only:** `weapon_detected` events never link to a `person_id` and are phrased neutrally (`Possible <class> · verify`).
3. **Consent & biometric protection:** Face enrollment requires `authorization_status="authorized"`, `notice_provided=True`, and a `consent_reference`. Embeddings (512-d) are Fernet-encrypted at rest (`embedding_ciphertext`), never returned by the API, and revoking authorization clears live matcher templates.
4. **Demo isolation:** Synthetic/demo records always carry `source_mode="demo"` and `is_demo=True`, visibly badged `DEMO`. Real pipeline outputs always carry `source_mode="live"`.
5. **No cross-camera re-identification:** Movement history is an ordered sequence of independent per-camera face matches; `track_id` values (`{camera_code}:{run_id}:{id}`) are strictly camera/session-scoped.

---

## 4. Architecture & Runtime Process Model

RTVIS runs inside **one Uvicorn worker process** (`--workers` must remain 1):
- **Single origin:** FastAPI serves `/api/*`, `/ws/*`, and the compiled React SPA (`client/dist/`).
- **Camera workers (`backend/app/services/camera_manager.py`):** Each active camera (`webcam`, `rtsp`, `upload`, `browser`, or `demo`) runs in a dedicated Python thread inside `CAMERAS` (`CameraManager`).
  - Restarting a camera (`Stop → Start`) joins the stopping thread (up to `STOP_WAIT_SECONDS=8`) before spawning a new worker.
  - Frames are resized to max width `1280` for processing and `960` for MJPEG-over-WebSocket streaming.
- **Weapon stage (`backend/app/services/weapon_stage.py`):** Runs `yolov8s-oiv7.pt` asynchronously on a background thread per live camera (or inline for demo/uploaded video as configured), dropping stale frames when busy so person tracking stays responsive.
- **Ordered async event writer (`backend/app/services/event_service.py`):**
  - Camera worker threads do **not** write directly to remote databases on the frame path. Instead, `TraceLogger.submit()` pre-assigns session/sighting UUIDs, snapshots tracks, and queues batches (`MAX_PENDING_BATCHES=32` back-pressure) to an ordered background writer protected by a write lock (`_write_lock`) with transient deadlock retry (`is_retryable_error`).
  - Camera heartbeats are coalesced asynchronously (`HeartbeatSnapshot`) so remote DB latency never stalls video processing.
- **Live event bus (`backend/app/services/evidence.py`):** `BUS` (`asyncio.Queue` subscribers) broadcasts `{type: "event"}`, `{type: "weapon_alert"}`, `{type: "camera_status"}`, and `{type: "settings"}` messages to `/ws/events`.
- **Blob storage (`backend/app/services/blobstore.py`):**
  - On external databases (PostgreSQL, MySQL/TiDB), evidence JPEGs and PDF/CSV reports are encrypted and stored chunked inside the `stored_files` table (`kind`, `name`, `chunk`).
  - On local SQLite (`DATA_DIR`), files reside encrypted under `DATA_DIR/{evidence,reports,uploads,.secrets}`.
  - Uploaded video files live on temporary disk (`DATA_DIR/uploads`); chunked uploads (`UploadSessionManager`, 8 MB chunks, 1-hour expiry) live in-process.
- **Retention scheduler (`backend/app/services/retention.py`):** Background thread purging records/evidence/reports older than `retention_days` (default `30`).

---

## 5. AI & Computer Vision Pipeline

| Stage | Model / Tech | Location | Notes |
| --- | --- | --- | --- |
| **Object & person detection** | `YOLOv8n` (`yolov8n.pt`) | `backend/app/vision/detector.py` | Default COCO classes: `person`, `backpack`, `handbag`, `suitcase`, `laptop`, `cell phone`, `book`, `bottle`. Default `yolo_confidence=0.35`, `yolo_imgsz=640`, `frame_skip=3`. |
| **Multi-object tracking** | `ByteTrack` (Ultralytics + `lap`) | `backend/app/vision/tracker.py` | Namespaced track keys `{camera_code}:{run_id}:{track_id}`. Confirms tracks after `min_track_frames=3`, expires after `track_ttl_seconds=5`, caches matched identity for `identity_cache_seconds=20`. |
| **Face detection & recognition** | `InsightFace buffalo_l` (`det_10g.onnx` + `w600k_r50.onnx`) | `backend/app/vision/face.py` | Cosine similarity against encrypted templates in memory (`VISION` registry). Default `face_recognition_threshold=0.45`, `face_min_size=36`. Low-light frames (`brightness < 80`) use LAB CLAHE + gamma enhancement. |
| **Weapon-class detection** | `YOLOv8s` Open Images V7 (`yolov8s-oiv7.pt`) | `backend/app/vision/weapons.py` | Default alert classes: `knife`, `kitchen knife`, `dagger`, `sword`, `axe`, `handgun`, `rifle`, `shotgun`, `weapon` (opt-in: `baseball bat`, `scissors`, `hammer`, `chainsaw`, `bow and arrow`). Requires `weapon_min_hits=2` consecutive analysed frames, `30 s` cooldown per camera/family. Falls back to COCO (`knife`, `scissors`, `baseball bat`) if OIV7 weights are absent. |
| **Compute device** | `auto` \| `cpu` \| `cuda` | `backend/app/vision/device.py` | Defaults to CPU (`CPUExecutionProvider` + PyTorch CPU); switches to CUDA when `onnxruntime-gpu` + CUDA PyTorch are present. |

### Measured Reference Quality (from `docs/TEST_RESULTS.md` & `docs/MODELS.md`)
- **Face recognition (`buffalo_l`):** Synthetic Person A `0.912`, Person B `0.819`, Unenrolled Person C `0.168` (`Unknown`), Low-light Person A `0.817`.
- **Weapon evaluation (`yolov8s-oiv7.pt` @ 640 px, `conf=0.25`, 323 Open Images V7 positives / 600 negatives):**
  - Overall image alert recall: `114/323` (`35.3%`), false alerts: `0/600` (`0%`), CPU median latency: `114.5 ms`.
  - Per-class recall (`@0.25` / `@0.35`): knife `66%` (`@0.25`), handgun `77%`, rifle `70%`, sword `17%`; small objects `<1%` of frame area: `0/103`.
- **Licences:** Ultralytics YOLOv8 + OIV7 weights are **AGPL-3.0**; InsightFace `buffalo_l` pretrained weights are **non-commercial research only**.

---

## 6. Database Schema & Migrations

Defined in [`backend/app/models.py`](backend/app/models.py); managed by Alembic in `backend/alembic/versions/`:
- `0001_initial.py` — Core 12 tables
- `0002_demo_users.py` — Adds `admin_users.is_demo`
- `0003_stored_files.py` — Adds `stored_files` for DB-backed encrypted binary storage

### Tables (13 total)
1. `admin_users` — Users/profiles (`id`, `username`, `display_name`, `password_hash`, `role`, `is_active`, `is_demo`, timestamps)
2. `admin_sessions` — Bearer session tokens (SHA-256 `token_hash`, sliding `expires_at`, `revoked_at`)
3. `people` — Enrolled individuals (`full_name`, `roll_number`, `department`, `email`, `authorization_status`, `notice_provided`, `consent_reference`, `is_synthetic`)
4. `face_enrollments` — Encrypted 512-d face embeddings (`embedding_ciphertext`, `model_name`, `quality_score`, `det_score`, `face_width`, `brightness`, `sharpness`, `image_sha256`, `revoked_at`)
5. `cameras` — Video/stream sources (`camera_code`, `source_type` in `webcam|rtsp|upload|browser|demo`, `source_uri_encrypted`, `source_display`, `loop_video`, `status`, `is_demo`)
6. `tracking_sessions` — Per-camera tracker runs (`track_key`, `tracker_track_id`, `object_class`, `source_mode`, `person_id`, `identity_confidence`)
7. `sightings` — Person presence summaries (`person_id`, `camera_id`, `track_key`, `identity_status`, `detection_confidence`, `face_match_confidence`, `evidence_path`, `human_review_status`)
8. `detection_events` — Granular events (`track_entered`, `track_exited`, `object_detected`, `face_recognized`, `face_unknown`, `weapon_detected`) with `bbox_json`, `thumbnail_path`, `metadata_json`, `human_review_status`
9. `face_recognition_records` — Every face comparison executed (`result`, `similarity`, `threshold`, `brightness`, `enhanced`)
10. `incident_reports` — Report metadata + `csv_path` / `pdf_path` pointers
11. `audit_logs` — Action audit trail (`action`, `actor_username`, `target_type`, `target_id`, `metadata_json`, `ip_address`)
12. `system_settings` — Runtime-tunable JSON settings (`key`, `value_json`, `updated_by`)
13. `stored_files` — Chunked encrypted evidence/report/system blobs (`kind`, `name`, `chunk`, `content`, `size`)

---

## 7. Complete Codebase Layout

### Backend (`backend/app/`)
- **Core:** `__init__.py`, `main.py` (FastAPI app, lifespan `_bootstrap`, SPA serving, `/api/health`), `config.py` (`Settings`), `database.py` (SQLAlchemy engine, `@compiles` MySQL column adapters, TLS setup), `migrations.py` (`GET_LOCK` advisory locking + Alembic runner), `models.py`, `schemas.py`, `security.py` (scrypt, HKDF-SHA256 from `RTVIS_MASTER_KEY`, Fernet, credential redaction), `bootstrap.py` (`ensure_prototype_user`, `bootstrap_admin_from_env`, `verify_encryption_key` canary), `deps.py` (`get_auth`, `require_*`, `TicketStore`), `settings_store.py`, `audit.py`, `cli.py`
- **API Routers (`backend/app/api/`):** `auth.py`, `people.py`, `cameras.py`, `events.py`, `analyze.py`, `reports.py`, `admin.py`, `ws.py`
- **Services (`backend/app/services/`):** `blobstore.py`, `camera_manager.py`, `camera_sources.py`, `event_service.py`, `evidence.py`, `photo_analysis.py`, `query_service.py`, `report_service.py`, `retention.py`, `seed.py`, `serializers.py`, `upload_sessions.py`, `weapon_stage.py`
- **Vision (`backend/app/vision/`):** `demo.py`, `detector.py`, `device.py`, `face.py`, `registry.py`, `tracker.py`, `types.py`, `weapons.py`

### Frontend (`client/src/`)
- **Bootstrap & Auth:** `main.tsx`, `App.tsx`, `auth/AuthProvider.tsx`, `realtime/EventStream.tsx`, `index.css`
- **Lib:** `lib/api.ts`, `lib/coco.ts`, `lib/format.ts`, `lib/hooks.ts`, `lib/types.ts`, `lib/upload.ts` (8 MB chunked uploader with retries & resync)
- **Components:** `Layout.tsx`, `LiveViewer.tsx`, `BrowserRelay.tsx`, `WebcamCapture.tsx`, `RegisterFaceWizard.tsx`, `PersonForm.tsx`, `RecordDrawers.tsx`, `UploadProgress.tsx`, `PageHelp.tsx`, `WelcomeTour.tsx`, `charts.tsx`, `domain.tsx`, `ui.tsx`
- **Pages (`client/src/pages/`):**
  - `/` — `Home.tsx` (*Start here* 5-step overview + 7 task cards)
  - `/dashboard` — `Dashboard.tsx` (KPIs, hourly chart, camera health, recent sightings & weapon alerts)
  - `/live` — `LiveMonitoring.tsx` (annotated live stream viewer, event feed, camera controls)
  - `/camera` — `MyCamera.tsx` (*Use my camera* — auto-creates personal `MYCAM-...` browser camera, live overlay, *In view now*, recognition history)
  - `/analyze` — `Analyze.tsx` (chunked video upload / sample video analysis + instant stateless photo check)
  - `/people`, `/people/:id` — `People.tsx`, `PersonProfile.tsx` (guided 3-step face registration with webcam/upload/samples, authorization, timeline)
  - `/sightings` — `Sightings.tsx` (Sightings, Events, and *Weapon alerts* tabs + review drawer)
  - `/trace` — `Trace.tsx` (search by roll number / name / track + chronological sequence + CSV export)
  - `/reports` — `Reports.tsx` (date/camera/person/weapon report builder + PDF/CSV download)
  - `/cameras` — `Cameras.tsx` (manage webcam/RTSP/upload/browser/demo sources)
  - `/settings` — `Settings.tsx` + `settings/{ProcessingTab,SettingsForm,SystemTab,LogsTab,AdminsTab}.tsx`
  - `/guide` — `Guide.tsx` (in-app documentation, sample checklist, test commands)
  - `/login` — `Login.tsx` (redirects to `/` when `REQUIRE_AUTH=false`)
  - `*` — `NotFound.tsx`

### Sample Data, Docker, Scripts & Docs
- **`data/samples/`:**
  - `synthetic/`: `synthetic_person_a.jpg`, `synthetic_person_a_alt.jpg`, `synthetic_person_b.jpg`, `synthetic_person_b_alt.jpg`, `synthetic_person_c.jpg`, `synthetic_corridor.jpg`
  - `video/`: `synthetic_walkthrough.mp4` (727 frames, 15 fps), `vtest.avi`, `weapon_photo_sample.mp4` (15 s clip with knife, handgun, car)
  - `weapons/`: `openimages_knife_4b00a3af.jpg`, `openimages_handgun_c7c3b5fc.jpg`, `openimages_negative_car_00d9efcc.jpg`, `ATTRIBUTION.csv`
  - `people_template.csv`
- **`docker/` & container files:** `Dockerfile` (multi-stage Node 22 + Python 3.12 CPU PyTorch + pruned models), `docker/entrypoint.sh`, `docker-compose.yml` (PostgreSQL 16 + app), `.env.example`
- **`scripts/`:** `setup_sample_env.py`, `run_against_mysql.py`, `weapon_eval.py`, `calibrate_threshold.py`, `gen_api_docs.py`, `check_color_tokens.py`, `e2e_register_and_recognise.py`, `ux_walkthrough.py`, `live_analyze_check.py`, `demo_access_smoke.py`, `container_smoke.py`, `browser_camera_smoke.py`, `rtsp_smoke.py`, `a11y_audit.py`, `capture_screenshots.py`, `smoke_api.py`, `verify_compose.sh`, `verify_native_install.sh`
- **`docs/`:** `ARCHITECTURE.md`, `API.md`, `API_ENDPOINTS.md`, `DATABASE.md`, `DEMO_WORKFLOW.md`, `DEPLOYMENT.md`, `MODELS.md`, `PRIVACY_SECURITY.md`, `SAMPLE_DATA.md`, `TEST_RESULTS.md`, `TROUBLESHOOTING.md`, `openapi.json`, `diagrams/`, `evidence/`, `screenshots/`

---

## 8. REST & WebSocket API Summary

When `REQUIRE_AUTH=false` (default), all endpoints below are directly accessible without a Bearer token or WebSocket ticket; when `REQUIRE_AUTH=true`, minimum roles (`admin` > `operator` > `viewer`) and WebSocket tickets apply.

- **System & Health:** `GET /api/health` (public), `GET /api/system/status`, `GET /api/system/logs`, `POST /api/system/models/load`, `POST /api/system/retention/run`, `POST /api/system/demo/seed`, `POST /api/system/demo/clear`
- **Auth & Sessions:** `GET /api/auth/me` (returns `user`, `session_expires_at`, `auth_required`), `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/demo`, `POST /api/auth/demo`, `POST /api/auth/password`, `POST /api/auth/ws-ticket`
- **Settings, Admins & Audit:** `GET /api/settings`, `PATCH /api/settings`, `GET|POST /api/admins`, `PATCH|DELETE /api/admins/{user_id}`, `GET /api/audit`, `GET /api/audit/actions`
- **People & Faces:** `GET|POST /api/people`, `GET /api/people/departments`, `GET|PATCH|DELETE /api/people/{person_id}`, `GET|POST|DELETE /api/people/{person_id}/enroll[ments]`, `POST /api/people/{person_id}/enrollments/revoke`, `GET /api/people/{person_id}/timeline`
- **Cameras:** `GET|POST /api/cameras`, `POST /api/cameras/personal`, `POST /api/cameras/stop-all`, `POST /api/cameras/resume-processing`, `GET|PATCH|DELETE /api/cameras/{camera_id}`, `GET /api/cameras/{camera_id}/status`, `POST /api/cameras/{camera_id}/{start|stop|reconnect|test|video}`
- **Analyze (Video & Photo):** `GET /api/analyze/samples`, `GET /api/analyze/samples/{key}/file`, `POST /api/analyze/sample`, `POST /api/analyze/video`, `POST /api/analyze/uploads`, `GET|DELETE /api/analyze/uploads/{upload_id}`, `PUT /api/analyze/uploads/{upload_id}/chunks/{index}`, `POST /api/analyze/uploads/{upload_id}/finish`, `GET /api/analyze/videos`, `GET /api/analyze/videos/{camera_id}`, `POST /api/analyze/photo`
- **Events, Sightings & Trace:** `GET /api/dashboard`, `GET /api/events`, `GET /api/events/classes`, `GET /api/events/weapon-summary`, `GET /api/events-export.csv`, `GET /api/events/{event_id}`, `GET /api/events/{event_id}/evidence`, `POST /api/events/{event_id}/review`, `GET /api/sightings`, `GET /api/sightings/{sighting_id}`, `GET /api/sightings/{sighting_id}/events`, `GET /api/sightings/{sighting_id}/evidence`, `POST /api/sightings/{sighting_id}/review`, `GET /api/trace/search`, `GET /api/trace/export.csv`
- **Reports:** `GET|POST /api/reports`, `GET|DELETE /api/reports/{report_id}`, `GET /api/reports/{report_id}/download`
- **WebSockets:** `WS /ws/events`, `WS /ws/cameras/{camera_id}/stream`, `WS /ws/cameras/{camera_id}/ingest`

---

## 9. Key Environment Variables (`backend/app/config.py`)

| Variable | Default | Meaning |
| --- | --- | --- |
| `REQUIRE_AUTH` | `false` | `false` = open prototype mode (no login); `true` = enforce Bearer login & RBAC |
| `RTVIS_ENV` / `APP_ENV` | `development` | `production` disables local generated keys unless `ALLOW_GENERATED_KEYS=true` with local SQLite |
| `DATABASE_URL` | `sqlite:///./data/rtvis.db` | SQLite, `postgresql://...`, or `mysql://...` |
| `ALLOW_EXTERNAL_DATABASE` | `false` | Ignores external DB outside `production` unless `true` |
| `RTVIS_MASTER_KEY` | `""` | 32+ char secret deriving `SECRET_KEY` and `DATA_ENCRYPTION_KEY` via HKDF-SHA256 |
| `RTVIS_ADMIN_PASSWORD` | `""` | Bootstraps/resets `admin` password when auth is enabled |
| `DEMO_MODE` | `true` | Enables synthetic demo camera & seed data |
| `DEMO_ACCESS` | `None` (on in dev, off in prod) | One-click demo role login when `REQUIRE_AUTH=true` |
| `ENABLE_VISION` / `PRELOAD_MODELS` | `true` / `false` | Vision subsystem toggle and startup model preload |
| `INFERENCE_DEVICE` | `auto` | `auto` \| `cpu` \| `cuda` |
| `ENABLE_WEAPON_DETECTION` | `true` | Enables second-stage weapon detector (`yolov8s-oiv7.pt`) |
| `MAX_UPLOAD_MB` | `500` | Max video upload size |

---

## 10. Local Windows Commands (PowerShell)

### Start the Local Server
```powershell
cd backend
$env:RTVIS_ENV = "development"
$env:PRELOAD_MODELS = "true"
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 3000
```
Open **`http://127.0.0.1:3000`** in your browser.

### Frontend Development / Build
```powershell
cd client
pnpm install --frozen-lockfile
pnpm typecheck
pnpm build
```
*(For Vite hot-reload dev on `:5173`, run backend on `:8000` and `pnpm dev` in `client/`.)*

### Backend Tests
*(Note: `backend/tests/conftest.py` sets `REQUIRE_AUTH=true` for RBAC/auth tests; `test_open_prototype.py` tests `REQUIRE_AUTH=false`.)*
```powershell
cd backend
$env:RTVIS_ENV = "testing"
.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
# Fast subset without real-model inference:
.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider -m "not integration"
# Open prototype tests only:
.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests/test_open_prototype.py
```

### CLI & Models
```powershell
cd backend
$env:RTVIS_ENV = "development"
.venv\Scripts\python.exe -m app.cli check-config
.venv\Scripts\python.exe -m app.cli migrate
.venv\Scripts\python.exe -m app.cli download-models --prune
.venv\Scripts\python.exe -m app.cli check-models
.venv\Scripts\python.exe -m app.cli seed-demo
```

### Sync Changes to GitHub (and Linked Manus Repo)
```powershell
git add -A
git -c user.name="tnex0734-ops" -c user.email="tnex0734-ops@users.noreply.github.com" commit -m "Describe change"
git push origin HEAD:main
```

---

## 11. Known Limitations & Test Notes

- **Windows RTSP timeout test:** In the Windows test run (`test_open_prototype.py`, `test_auth.py`, `test_demo_access.py`, `test_check_config.py`, `test_cameras.py`), 53 passed and `test_cameras.py::test_stream_failure_and_reconnect_keep_api_responsive` timed out at 30 s waiting for Windows FFmpeg/RTSP connect on `127.0.0.1:1`.
- **Full 182-test Linux/TiDB runs (pre-`fb48f38`):** Recorded in `docs/evidence/pytest_full_2026-11-28.txt` (182 passed on SQLite) and `docs/evidence/pytest_tidb_2026-11-28.txt` (81 passed on TiDB).
- **Hardware / Inference limits:**
  - CPU-only in reference setup (~7–10 fps at 83–128 ms/frame); GPU path is implemented but untested on physical CUDA hardware.
  - Physical USB webcams have not been tested (RTSP via MediaMTX and browser `getUserMedia` via Chromium fake device are verified).
  - Browsers require `https://` or `localhost` / `127.0.0.1` for `getUserMedia` (*Use my camera* and webcam face capture).
  - Weapon-class detection misses small objects (`<1%` of frame area) and is strictly advisory.
