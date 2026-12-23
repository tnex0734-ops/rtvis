# RTVIS — Complete Project & Feature Context Dossier

> **Read-only context document.** Generated solely by inspecting the repository and local runtime metadata at commit `8f0244f5620ba9ac9b9ed5011b41ea71d36665c8`. No application code, configuration, model weights, migrations, database records, or deployments were modified, installed, started, stopped, committed, or pushed during this task.
>
> **Important privacy & redaction note:** Secret values (`RTVIS_MASTER_KEY`, `SECRET_KEY`, `DATA_ENCRYPTION_KEY`, passwords, tokens, DSNs), real personal names/emails/roll numbers, biometric embeddings, and private imagery are intentionally excluded. All examples use synthetic identifiers (`SYN-A001`, `MYCAM-EXAMPLE`).

---

## Table of Contents

1. [Document purpose, scope, date and evidence rules](#1-document-purpose-scope-date-and-evidence-rules)
2. [Executive summary](#2-executive-summary)
3. [Project identity and product goals](#3-project-identity-and-product-goals)
4. [Current repository and runtime state](#4-current-repository-and-runtime-state)
5. [Verified technology stack](#5-verified-technology-stack)
6. [Codebase map](#6-codebase-map)
7. [System architecture](#7-system-architecture)
8. [Runtime startup and process model](#8-runtime-startup-and-process-model)
9. [Complete feature/page inventory](#9-complete-featurepage-inventory)
10. [Backend architecture and module responsibilities](#10-backend-architecture-and-module-responsibilities)
11. [Frontend architecture and component relationships](#11-frontend-architecture-and-component-relationships)
12. [Database schema and relationships](#12-database-schema-and-relationships)
13. [REST API reference](#13-rest-api-reference)
14. [WebSocket reference](#14-websocket-reference)
15. [Camera sources and lifecycle](#15-camera-sources-and-lifecycle)
16. [Deep dive: Use my Camera](#16-deep-dive-use-my-camera)
17. [Deep dive: face detection and recognition](#17-deep-dive-face-detection-and-recognition)
18. [Deep dive: person/object detection and tracking](#18-deep-dive-personobject-detection-and-tracking)
19. [Deep dive: weapon/harmful-object detection](#19-deep-dive-weaponharmful-object-detection)
20. [Deep dive: bounding-box data and live visualization](#20-deep-dive-bounding-box-data-and-live-visualization)
21. [Event, sighting, evidence and review lifecycle](#21-event-sighting-evidence-and-review-lifecycle)
22. [Configuration and environment variables](#22-configuration-and-environment-variables)
23. [Security, privacy and responsible-use safeguards](#23-security-privacy-and-responsible-use-safeguards)
24. [Performance measurements and configured timing behavior](#24-performance-measurements-and-configured-timing-behavior)
25. [Engineering time/effort estimates for the live-overlay feature](#25-engineering-timeeffort-estimates-for-the-live-overlay-feature)
26. [Testing and quality assurance](#26-testing-and-quality-assurance)
27. [Deployment and operational procedures](#27-deployment-and-operational-procedures)
28. [Known limitations and licensing considerations](#28-known-limitations-and-licensing-considerations)
29. [Current bugs, unresolved questions and risks](#29-current-bugs-unresolved-questions-and-risks)
30. [Recommended next steps and implementation options](#30-recommended-next-steps-and-implementation-options)
31. [Glossary of project-specific terms](#31-glossary-of-project-specific-terms)
32. [Source index: important files, classes, functions, routes and tests](#32-source-index-important-files-classes-functions-routes-and-tests)
33. [Appendix: verified commands and sanitized example payloads](#33-appendix-verified-commands-and-sanitized-example-payloads)

---

## 1. Document purpose, scope, date and evidence rules

- **Purpose:** Transfer complete, source-verified engineering context about the current RTVIS checkout so another engineer or AI assistant can immediately understand every subsystem—especially **Use my Camera (`/camera`)**, live face recognition, weapon-class detection, frame transport, and bounding-box visualization—without re-auditing the repository.
- **Inspection date / timezone:** `2026-12-23` (`India Standard Time`, `+05:30`). Local clock read during Step 1: `2026-12-23T20:13:34+05:30`.
- **Inspected checkout:** `8f0244f5620ba9ac9b9ed5011b41ea71d36665c8` (`Capture brief camera objects with independent multi-frame confirmation`, commit date `2026-12-03`).
- **Scope:** Strictly read-only inspection. Only this Markdown file (`docs/RTVIS_COMPLETE_PROJECT_CONTEXT.md`) was created inside the repository.
- **Evidence labels used throughout this document:**
  - **Verified:** Confirmed directly from source code, local model/DB metadata, or tool output in this checkout.
  - **Reported but not independently verified:** Recorded in repository documentation, prior evidence logs, or operator notes—not re-executed during this read-only task.
  - **Inferred:** Logical conclusion drawn from verified code paths without direct runtime measurement.
  - **Not implemented:** Explicitly absent from the inspected source code.
  - **Unknown / not accessible:** Outside local workspace visibility (e.g., remote cloud secrets, external deployment logs, physical GPU/webcam hardware).
- **Methodology & skill availability check:**
  - **Ponytail** (`rizalrepo/ponytail-antigravity-IDE`): **Not installed / unavailable** (verified: workspace `.agents/` missing, `C:\Users\TNEX\.agents\skills` contains `agentation` only, `C:\Users\TNEX\.gemini\antigravity\skills` and `plugins` missing, `C:\Users\TNEX\.gemini\config\skills` contains `find-skills` only).
  - **Gravitas** (`udaysharmadev/Gravitas`): **Not installed / unavailable** (same directory check).
  - Neither skill was installed or claimed active. This investigation still followed evidence-first grounding, strict read-only scoping, explicit verification labelling, and concise reporting.
- **Document-vs-code drift detected during inspection:**

| Historical doc / operator lead | What it stated | Verified current truth in `8f0244f` / local DB | Source |
| --- | --- | --- | --- |
| `CONTEXT.md` (dated `2026-11-30`) | Claims latest commit is `fb48f38` | `HEAD` is `8f0244f` (5 commits ahead of `fb48f38`) | `git log -n 12` |
| `CONTEXT.md` | Lists 13 tables, omits `alembic_version`; omits `yolov8s.pt` supplement and decoupled browser weapon loop | 13 ORM tables + `alembic_version` (14 SQLite tables); `yolov8s.pt` supplement + `_browser_weapon_loop` exist | `backend/app/models.py`, `weapons.py:217-227`, `camera_manager.py:345-393` |
| `CONTEXT.md` & `docs/PRIVACY_SECURITY.md` | Says session `token_hash` is SHA-256 and evidence JPEGs live encrypted on disk under `DATA_DIR/evidence` | `hash_token()` uses **HMAC-SHA256** keyed by `SECRET_KEY`; evidence, reports, and the key canary are stored encrypted in DB table **`stored_files`** (disk dirs are legacy fallback only) | `security.py:216-217`, `evidence.py:39-44`, `blobstore.py:1-110`, `report_service.py:424-439` |
| `docs/evidence/RELEASE_FACTS_2026-11-27.md` | Says weapon evidence JPEG has "the box drawn" | `save_context_evidence()` saves an **unmodified** crop and stores normalized `evidence_box` in `metadata_json` so the UI draws the outline | `evidence.py:77-115`, `event_service.py:190-209` |
| Operator lead / `RELEASE_FACTS` | Reports `weapon_frame_interval = 3` | **First-run code default is `2`** (`settings_store.py:217-225`), **but** local `backend/data/rtvis.db` still persists **`3`** because `ensure_defaults()` preserves saved rows | `settings_store.py:217-225, 307-313`; local SQLite read |
| `backend/app/main.py:139` OpenAPI description | Says "All routes except `/api/health` and `/api/auth/login` require a Bearer session token" | `config.py:67` defaults **`require_auth: bool = False`** (open prototype mode); `Dockerfile:52` explicitly sets `REQUIRE_AUTH=true` | `config.py:67`, `deps.py:55-68`, `Dockerfile:52` |
| `docs/MODELS.md` / `weapon_status()` | `docs/MODELS.md` documents `WEAPON_SUPPLEMENT_PATH` & half-turn supplement; `registry.py:weapon_status()` reports `model`/`source`/`coverage` | `VISION.weapon_status()` does **not** expose `supplement_model_name`, `supplement_min_conf`, or `supplement_orientation` | `registry.py:137-163` |
| `TODO.md` / `docs/MODELS.md` | Says live weapon overlay boxes are red | Current `LiveViewer.tsx:14` renders weapon boxes in **orange** (`#f97316`), not red | `client/src/components/LiveViewer.tsx:8-15` |

---

## 2. Executive summary

**RTVIS (Real-Time Visual Intelligence System)** is a **single-process FastAPI + React/TypeScript SPA** that runs local computer-vision models (CPU by default, optional CUDA) for:

1. **Person & everyday object detection + tracking:** `YOLOv8n` (`yolov8n.pt`, COCO-80) + Ultralytics `ByteTrack`.
2. **Authorized face detection & recognition:** `InsightFace buffalo_l` (`det_10g.onnx` SCRFD + `w600k_r50.onnx` ArcFace 512-d embeddings on ONNX Runtime), matched by cosine similarity against Fernet-encrypted templates of consented, authorized people only.
3. **Weapon-class object detection:** Primary `YOLOv8s` pretrained on Open Images V7 (`yolov8s-oiv7.pt`, 601 classes) plus an optional supplemental COCO model (`yolov8s.pt`, class `knife` only, present locally on disk!) when `"knife"` is requested; falls back to `yolov8n.pt` (COCO `knife`, `scissors`, `baseball bat` only) if the OIV7 file is absent.
4. **Live monitoring, browser camera (`Use my Camera`), video/photo analysis, sightings/events review, search/trace, and encrypted CSV/PDF reports.**

### Most important findings for the current `Use my Camera` (`/camera`) focus

1. **Live bounding-box overlays ARE already implemented in `8f0244f` (Verified):** Contrary to older historical problem statements, `MyCamera.tsx` renders a local `<video>` preview with a DPR-aware, `object-fit`-aware, mirror-aware `<canvas data-testid="camera-overlay-canvas">` inside `BrowserRelay.tsx` fed by `LiveViewer` in `headless` mode over `/ws/cameras/{id}/stream`. Both face boxes (lime = matched, white = unknown, grey = pending) and weapon-class boxes (orange `#f97316`, dashed provisional on hit 1, solid on confirmation/alert) are drawn simultaneously.
2. **Important frame-synchronization limitation (Verified):** `BrowserRelay.tsx` sends raw JPEG bytes over `/ws/cameras/{id}/ingest` **with no frame ID or client timestamp**, displays the **live local `<video>`**, and paints the latest server-processed `FrameMeta` directly on top. Because server decode + YOLO + face/weapon inference lags behind local capture, **overlays are temporally offset relative to the live local video pixels** when subjects move rapidly.
3. **Key weapon-detection regression identified for the operator's knife screenshot (Verified against local weights in prior session, re-verified in code at `8f0244f`):**
   - In `backend/app/vision/weapons.py:176`, commit `8f0244f` changed `WeaponDetector.__init__` default `supplement_orientation` to **`"rotate_180"`** (runs `yolov8s.pt` on a 180°-rotated frame instead of upright!).
   - In prior diagnostics on the operator's attached screenshot (`media_1796046627530_03710a56.jpg` — person centered, holding a serrated knife **vertically upright** on the left side):
     - `yolov8s-oiv7.pt` upright returned **`[]`** (0 detections down to `conf=0.001`).
     - `yolov8s.pt` upright (`"none"`) returned **`knife` at `0.8280`**.
     - `yolov8s.pt` rotated 180° (`"rotate_180"`, the `8f0244f` default) returned **`[]`** (0 detections down to `conf=0.01`).
   - Additionally, `backend/app/vision/weapons.py:249` gates the supplement on `"knife" in requested` only (not `"kitchen knife"` alone).
   - **Per read-only rules, this was NOT modified.**
4. **Local DB vs code default drift (Verified):** `backend/data/rtvis.db` still holds `weapon_frame_interval = 3` (pre-`8f0244f`), whereas code default for fresh installs is `2`.
5. **Auth mode split (Verified):** Local default (`config.py:67`) is open prototype mode (`REQUIRE_AUTH=false`, persistent `local` admin user, no login screen). `Dockerfile:52` explicitly sets `REQUIRE_AUTH=true`.

---

## 3. Project identity and product goals

| Attribute | Value | Evidence |
| --- | --- | --- |
| Project name | RTVIS — Real-Time Visual Intelligence System | `backend/app/config.py:34`, `main.py:137` |
| Repository | `https://github.com/tnex0734-ops/rtvis` (private remote per `RELEASE_FACTS`; local `origin` configured) | `CONTEXT.md:4`, `docs/evidence/RELEASE_FACTS_2026-11-27.md:3` |
| Primary use cases | Live camera monitoring (webcam/RTSP/browser/upload/demo), personal browser-camera recognition & object detection (`/camera`), uploaded video & stateless photo analysis (`/analyze`), consented face enrollment (`/people`), human review of sightings/alerts (`/sightings`), movement trace search (`/trace`), CSV/PDF reporting (`/reports`) | `client/src/App.tsx:74-88`, `backend/app/api/*.py` |
| Core responsible-use rules | (1) Advisory AI only—human verification required. (2) Weapon-class alerts are strictly **object-only** (`person_id`, `sighting_id`, `tracking_session_id` always `NULL`); neutral wording ("Possible `<class>` · verify"). (3) Explicit notice + consent required before face enrollment. (4) Demo/synthetic records isolated via `source_mode="demo"` / `is_demo=True` / `is_synthetic=True`. (5) Track IDs are camera/session-scoped (`{camera_code}:{run_id}:{id}`), not cross-camera re-ID. | `event_service.py:173-223`, `api/people.py:86-90`, `services/retention.py:42-50`, `services/query_service.py:15-19`, `docs/PRIVACY_SECURITY.md` |

---

## 4. Current repository and runtime state

### 4.1 Git & workspace snapshot (Verified `2026-12-23T20:13:34+05:30`)

| Item | Verified value |
| --- | --- |
| Workspace root | `C:/Users/TNEX/OneDrive/Desktop/rtvis` |
| Branch / tracking | `main...origin/main` (clean working tree before creating this file) |
| `HEAD` commit | `8f0244f5620ba9ac9b9ed5011b41ea71d36665c8` |
| `HEAD` subject | `Capture brief camera objects with independent multi-frame confirmation` (`2026-12-03`) |
| Project version in manifests | `FastAPI` OpenAPI `1.0.0` (`main.py:141`), `client/package.json` `1.0.0` |
| Remote accessibility / visibility | `git ls-remote` not re-queried during this read-only run; repo documented as private on GitHub (`tnex0734-ops/rtvis`). Synced cleanly up to `8f0244f` in prior step. |
| Active background process note | A prior dev server daemon (`uvicorn app.main:app --host 127.0.0.1 --port 3000`) was launched before the checkpoint summary; port 3000 state was **not** modified or probed in this read-only documentation task. |

### 4.2 Recent commit history (Verified via `git log -n 12`)

| Commit | Date | Summary | Area |
| --- | --- | --- | --- |
| `8f0244f` | `2026-12-03` | Capture brief camera objects with independent multi-frame confirmation | `camera_sources.py`, `camera_manager.py`, `weapon_stage.py`, `weapons.py` (`rotate_180` default + `_knife_pivot`), `settings_store.py` (`weapon_frame_interval=2`), tests & evals |
| `5a82d65` | `2026-12-02` | Make startup failures safe and guide first-install key recovery | `cli.py` (`check-config`), `scripts/New-RtvisMasterKey.ps1`, `test_check_config.py` |
| `dcc496a` | `2026-12-01` | Report live weapon detections and detector health on the personal camera | `LiveWeaponPanel.tsx`, `ws.py` Stop→Start cursor reset, `Dockerfile` `REQUIRE_AUTH=true` |
| `21ef8ce` | `2026-11-30` | Improve handheld knife detection recall and live camera overlay stability | `yolov8s.pt` knife supplement integration, `cpu_inference_context`, face-box refresh |
| `fb261df` | `2026-11-30` | Render aligned real-time face and weapon overlays in Use my camera | `BrowserRelay.tsx`, `LiveViewer.tsx` (`computeVideoViewport`, `mapNormalizedBox`, headless mode), `MyCamera.tsx` |
| `27e725b` | `2026-11-30` | Add complete up-to-date `CONTEXT.md` reference | Docs (now stale relative to `8f0244f`) |
| `fb48f38` | `2026-11-29` | Open prototype mode: remove login wall and account/role switcher UI | `config.py` (`require_auth=False`), `deps.py`, `ws.py`, `AuthProvider.tsx`, `Layout.tsx` |
| `92602e6` | `2026-11-28` | Start-up configuration check with one-line reasons; no image `DATABASE_URL` default | `cli.py`, `Dockerfile`, `docker/entrypoint.sh` |
| `868e332` | `2026-11-28` | Hosted persistence, chunked video upload and live camera recognition | `stored_files`, `blobstore.py`, `upload_sessions.py`, `MyCamera.tsx`, `WebcamCapture.tsx` |
| `eaa8de2` | `2026-11-27` | Add weapon-class detection, video/photo analysis and a guided first-time UI | `weapons.py`, `weapon_stage.py`, `analyze.py`, `Home.tsx`, `Analyze.tsx`, `RegisterFaceWizard.tsx` |
| `ae41d2d` | `2026-11-25` | Add password-free demo access and onboarding guide | `api/auth.py` `/demo`, `0002_demo_users.py`, `Guide.tsx`, `WelcomeTour.tsx` |
| `85f1c5c` | `2026-11-24` | RTVIS: real-time visual intelligence system with tested AI pipeline | Core app |

### 4.3 Local model weights & SQLite files on disk (Verified)

| Path | Size (bytes) | Status |
| --- | ---: | --- |
| `backend/models/yolov8n.pt` | `6,549,796` | Present (COCO-80 detector + fallback weapon model) |
| `backend/models/yolov8s-oiv7.pt` | `22,986,811` | Present (Open Images V7 primary weapon model; SHA-256 constant in `weapons.py:79-83`) |
| `backend/models/yolov8s.pt` | `22,588,772` | Present (gitignored local COCO knife supplement; auto-loaded by `registry.py:106-116`) |
| `backend/models/insightface/models/buffalo_l/det_10g.onnx` | `16,923,827` | Present (SCRFD face detector) |
| `backend/models/insightface/models/buffalo_l/w600k_r50.onnx` | `174,383,860` | Present (ArcFace ResNet-50 512-d embedder) |
| `backend/data/rtvis.db` | `4,038,656` | Present (SQLite at Alembic head `0003_stored_files`) |
| `backend/data/rtvis.db-shm` / `rtvis.db-wal` | `32,768` / `469,712` | Present (SQLite WAL files) |

---

## 5. Verified technology stack

### 5.1 Local toolchains (Verified)

| Runtime / tool | Local version | Manifest / container target |
| --- | --- | --- |
| Python | `3.13.14` (local `.venv`) | `backend/requirements.txt`: `3.11+` (`3.12` in `Dockerfile:26,40`) |
| Node.js | `v22.20.0` | `Dockerfile:17`: `node:22-bookworm-slim` |
| pnpm | `11.1.2` / `11.25.0` seen in shell | `client/package.json:6`: `pnpm@11.25.0` |

### 5.2 Backend dependencies (`backend/requirements.txt` & `requirements-dev.txt`, Verified)

| Package | Constraint | Role |
| --- | --- | --- |
| `fastapi` | `>=0.115,<1` | REST + WebSocket ASGI framework + SPA static serving |
| `uvicorn[standard]` | `>=0.30` | Single-worker ASGI server (`websockets`, `httptools`, etc.) |
| `pydantic` / `pydantic-settings` | `>=2.7,<3` / `>=2.3,<3` | Request/response schemas and env/`.env` config |
| `python-multipart` | `>=0.0.9` | File/photo/enrollment/video uploads |
| `SQLAlchemy` / `alembic` | `>=2.0,<3` / `>=1.13` | ORM + migrations (`0001`–`0003`) |
| `psycopg[binary]` / `PyMySQL` / `certifi` | `>=3.1` / `>=1.1` / `>=2024.2.2` | Optional PostgreSQL / MySQL / TiDB drivers + TLS CA bundle |
| `cryptography` | `>=42` | Fernet (AES-128-CBC + HMAC-SHA256) + HKDF-SHA256 |
| `reportlab` | `>=4.0` | Landscape A4 PDF incident reports |
| `numpy` / `opencv-python-headless` | `>=1.26` / `>=4.9` | Array ops, CLAHE/gamma, JPEG encode/decode, video capture |
| `ultralytics` / `lap` | `>=8.2` / `>=0.5` | YOLOv8 inference + ByteTrack linear assignment |
| `onnxruntime` / `insightface` | `>=1.17` / `>=0.7.3` | SCRFD detection + ArcFace ResNet-50 embeddings (CPU provider by default) |
| Dev/test (`requirements-dev.txt`) | `pytest>=8`, `httpx>=0.27`, `pypdf>=4` | Unit/API/integration tests and PDF assertions |

### 5.3 Frontend dependencies (`client/package.json`, Verified)

| Package | Constraint | Role |
| --- | --- | --- |
| `react` / `react-dom` | `^19.3.1` | UI rendering |
| `react-router-dom` | `^7.18.6` | Client-side routing (14 routes + `*`) |
| `tailwindcss` / `@tailwindcss/vite` | `^4.3.5` | Styling with dark ops theme tokens |
| `vite` / `@vitejs/plugin-react` / `typescript` | `^8.3.8` / `^6.3.0` / `~5.9.3` | Dev proxy (`/api`, `/ws` → `:8000`) and production build to `client/dist` |
| `recharts` | `^3.11.0` | Dashboard & profile charts |
| `lucide-react` / `sonner` / `clsx` | `^1.78.0` / `^2.0.8` / `^2.1.1` | Icons, toast notifications, class helper |
| `@fontsource-variable/inter`, `manrope`, `@fontsource/ibm-plex-mono` | Bundled | Self-hosted fonts (zero external font CDN dependency) |

---

## 6. Codebase map

```text
rtvis/
├── backend/
│   ├── alembic.ini
│   ├── pytest.ini                         # testpaths=tests, markers=[integration]
│   ├── requirements.txt / requirements-dev.txt
│   ├── alembic/versions/
│   │   ├── 0001_initial.py                # 12 core tables
│   │   ├── 0002_demo_users.py             # admin_users.is_demo
│   │   └── 0003_stored_files.py           # DB-backed encrypted blobs
│   ├── app/
│   │   ├── main.py                        # FastAPI app factory, lifespan, SPA mount, /api/health
│   │   ├── config.py                      # Pydantic Settings (env/.env)
│   │   ├── database.py                    # SQLAlchemy engine, SessionLocal, MySQL TLS
│   │   ├── migrations.py                  # advisory_lock + upgrade_database + startup_lock
│   │   ├── models.py                      # 13 ORM models + check constraints/indexes
│   │   ├── schemas.py                     # Pydantic REST DTOs
│   │   ├── security.py                    # scrypt, HKDF-SHA256, Fernet, HMAC-SHA256, redact_text
│   │   ├── bootstrap.py                   # ensure_prototype_user, env admin, key canary
│   │   ├── deps.py                        # AuthContext, RBAC deps, TicketStore (45 s)
│   │   ├── settings_store.py              # 21 runtime-tunable settings + in-memory cache
│   │   ├── audit.py                       # record_audit, RedactingFilter, LOG_BUFFER, LoginRateLimiter
│   │   ├── cli.py                         # check-config, migrate, create/bootstrap/reset-admin, models, demo, retention
│   │   ├── api/
│   │   │   ├── auth.py                    # /api/auth/*
│   │   │   ├── people.py                  # /api/people/*
│   │   │   ├── cameras.py                 # /api/cameras/* (incl. /personal)
│   │   │   ├── analyze.py                 # /api/analyze/* (video, chunked uploads, photo, samples)
│   │   │   ├── events.py                  # /api/dashboard, /events, /sightings, /trace/*
│   │   │   ├── reports.py                 # /api/reports/*
│   │   │   ├── admin.py                   # /api/settings, /system/*, /admins, /audit
│   │   │   └── ws.py                      # /ws/events, /ws/cameras/{id}/stream, /ws/cameras/{id}/ingest
│   │   ├── services/
│   │   │   ├── blobstore.py               # Chunked DB storage (stored_files, 2 MiB chunks)
│   │   │   ├── evidence.py                # Encrypted evidence crops + EventBus (BUS)
│   │   │   ├── event_service.py           # TraceLogger (ordered event writer + heartbeat writer)
│   │   │   ├── camera_sources.py          # OpenCVSource, BrowserRelaySource, DemoSource
│   │   │   ├── camera_manager.py          # CameraWorker threads + CameraManager (CAMERAS)
│   │   │   ├── weapon_stage.py            # Per-camera async WeaponStage (epoch/neighbor/drain)
│   │   │   ├── photo_analysis.py          # Stateless single-image inference
│   │   │   ├── upload_sessions.py         # In-process 8 MiB chunked upload manager (1 h TTL)
│   │   │   ├── query_service.py           # Search, timelines, dashboard_stats
│   │   │   ├── report_service.py          # Report compilation, CSV + ReportLab PDF
│   │   │   ├── retention.py               # Enrollment, deletion, purge scheduler (6 h loop)
│   │   │   ├── serializers.py             # ORM -> DTO converters
│   │   │   └── seed.py                    # Synthetic demo data seeding/clearing
│   │   └── vision/
│   │       ├── types.py                   # Detection, FaceObservation, MatchResult, CPU lock, CLAHE/gamma
│   │       ├── device.py                  # onnx_providers(), torch_device()
│   │       ├── detector.py                # YoloTracker (YOLOv8 + ByteTrack)
│   │       ├── face.py                    # FaceAnalyzer (SCRFD+ArcFace), FaceMatcher
│   │       ├── weapons.py                 # CATALOGUE (14), WeaponDetector, WeaponTracker, _knife_pivot
│   │       ├── tracker.py                 # TrackManager (min_frames, TTL, identity cache, face_bbox scaling)
│   │       ├── registry.py                # VisionRegistry singleton (VISION)
│   │       └── demo.py                    # Procedural DemoScene + scripted weapon props
│   ├── data/                              # Local runtime DB (rtvis.db*), uploads/, .secrets/ (gitignored)
│   ├── models/                            # Local weights (yolov8n.pt, yolov8s-oiv7.pt, yolov8s.pt, buffalo_l)
│   └── tests/                             # 28 test modules (193 test functions via AST count)
├── client/
│   ├── package.json / vite.config.ts
│   ├── public/manus-routes.json
│   └── src/
│       ├── App.tsx                        # Router + AuthProvider + EventStreamProvider
│       ├── auth/AuthProvider.tsx          # /api/auth/me bootstrap, tokenStore (sessionStorage)
│       ├── realtime/EventStream.tsx       # Shared /ws/events connection + backoff reconnect
│       ├── lib/                           # api.ts, types.ts, format.ts, hooks.ts, coco.ts, upload.ts
│       ├── components/                    # Layout, LiveViewer, BrowserRelay, LiveWeaponPanel, WebcamCapture, ...
│       └── pages/                         # 14 routed pages + settings/{Admins,Logs,Processing,SettingsForm,System}Tab.tsx
├── data/samples/                          # Bundled attributed sample faces, videos, weapons
├── docker/entrypoint.sh                   # check-config -> migrate -> bootstrap-admin -> seed -> uvicorn
├── Dockerfile / docker-compose.yml / .env.example
├── scripts/                               # 26 operational, smoke, eval, and helper scripts
├── docs/                                  # Historical docs, OpenAPI, diagrams, evidence/, screenshots/
│   └── RTVIS_COMPLETE_PROJECT_CONTEXT.md  # THIS FILE
├── app.config.ts                          # External CDN logoUrl
├── CONTEXT.md / TODO.md / README.md
```

---

## 7. System architecture

### 7.1 Diagram 1 — System context & process boundaries (Verified)

```mermaid
flowchart LR
    subgraph Browser["User Browser (React 19 SPA)"]
        UI["Routes: /, /dashboard, /live, /camera, /analyze, /people, /sightings, /trace, /reports, /cameras, /settings, /guide"]
        Cam["getUserMedia (HTTPS or localhost)"]
        WSClient["EventStream (/ws/events) + LiveViewer (/ws/cameras/{id}/stream) + BrowserRelay (/ws/cameras/{id}/ingest)"]
        Cam --> WSClient
        UI --> WSClient
    end

    subgraph Process["Single Uvicorn Worker Process (FastAPI)"]
        API["REST Routers (/api/*) + SPA static files (client/dist)"]
        WS["WebSocket Handlers (api/ws.py)"]
        CM["CAMERAS (CameraManager) — 1 thread per camera"]
        WS_Stage["WeaponStage — 1 daemon thread per live camera"]
        EvWriter["TraceLogger — ordered event thread + heartbeat thread"]
        Bus["BUS (EventBus) — asyncio.Queue fan-out"]
        Reg["VISION (VisionRegistry) — shared FaceAnalyzer, FaceMatcher, WeaponDetector"]
        Ret["RetentionScheduler (6 h daemon thread)"]
        Upl["UPLOADS (in-process 8 MiB chunk sessions)"]

        API --> CM
        API --> Upl
        API --> Reg
        WS --> CM
        WS --> Bus
        CM --> WS_Stage
        CM --> Reg
        CM --> EvWriter
        WS_Stage --> Reg
        WS_Stage --> EvWriter
        EvWriter --> Bus
    end

    subgraph Models["Local Model Runtime (backend/models)"]
        Y8n["yolov8n.pt (COCO-80, PyTorch)"]
        Y8sOiv["yolov8s-oiv7.pt (OIV7 601, PyTorch)"]
        Y8sCoco["yolov8s.pt (COCO knife supplement, PyTorch)"]
        IF["InsightFace buffalo_l (det_10g.onnx + w600k_r50.onnx, ONNX Runtime)"]
    end

    subgraph Storage["Persistence"]
        DB["SQLAlchemy DB (SQLite local | PostgreSQL 16 | MySQL 8 / TiDB)"]
        Blobs["stored_files table (Fernet-encrypted evidence, reports, key canary)"]
        Disk["DATA_DIR/uploads (+ legacy .secrets, incoming chunks)"]
    end

    subgraph External["External / Optional (not verified live)"]
        RTSP["RTSP / HTTP / USB Webcam Sources"]
        Cloud["Hosted Container Platform (managed MySQL/TiDB; ephemeral disk)"]
    end

    UI -- "HTTPS / HTTP REST JSON + Multipart/Chunked" --> API
    WSClient <-- "WS / WSS" --> WS
    RTSP --> CM
    Reg --> Y8n
    Reg --> Y8sOiv
    Reg --> Y8sCoco
    Reg --> IF
    EvWriter --> DB
    EvWriter --> Blobs
    API --> DB
    API --> Blobs
    Upl --> Disk
    Ret --> DB
    Cloud -. "env: DATABASE_URL, RTVIS_MASTER_KEY (external)" .-> Process
```

### 7.2 Why RTVIS strictly requires one Uvicorn worker (Verified)

All of the following live **in-process memory** (no Redis or shared broker):

| Singleton / state | File | Impact of >1 worker |
| --- | --- | --- |
| `CAMERAS._workers` | `services/camera_manager.py:678,735` | Duplicate camera threads, broken `Stop`/`Start`, missing stream subscribers |
| `BUS._subscribers` | `services/evidence.py:143-198` | Events published on worker A never reach WS clients connected to worker B |
| `TICKETS._tickets` | `deps.py:114-143` | WS ticket issued on worker A fails `4401` when redeemed on worker B |
| `VISION` (`_face`, `_weapon`, `matcher`, `_template_version`) | `vision/registry.py:24-40, 245` | Multiplied RAM (~850 MB+ per worker); stale face templates across workers after revoke/enroll |
| `settings_store._cache` | `settings_store.py:276` | Stale runtime settings on non-updating workers |
| `UPLOADS._items` | `services/upload_sessions.py:81, 172` | Chunked upload `PUT .../chunks/{n}` fails `404` on another worker |
| `LOGIN_LIMITER`, `DEMO_LIMITER`, `LOG_BUFFER` | `audit.py:107, 168`, `api/auth.py:39` | Split rate-limit windows and partial log buffers |

---

## 8. Runtime startup and process model

### 8.1 Diagram 2 — Startup & lifespan sequence (Verified `main.py`, `docker/entrypoint.sh`, `cli.py`)

```mermaid
sequenceDiagram
    participant Entry as "Entrypoint / Shell"
    participant CLI as "app.cli"
    participant App as "FastAPI Lifespan (main.py)"
    participant DB as "Database + Alembic"
    participant Sec as "security.py / bootstrap.py"
    participant Bg as "Background Threads"

    opt Container startup (docker/entrypoint.sh)
        Entry->>CLI: "python -m app.cli check-config (exit 78 on error)"
        Entry->>CLI: "python -m app.cli migrate"
        Entry->>CLI: "python -m app.cli bootstrap-admin"
        opt SEED_DEMO=true and DEMO_MODE=true
            Entry->>CLI: "python -m app.cli seed-demo"
        end
    end

    Entry->>App: "uvicorn app.main:app --host ... --port 3000 (1 worker)"
    App->>App: "configure_logging(settings.log_level)"
    App->>Sec: "get_secret_key() & get_fernet() (fail-fast)"
    App->>DB: "upgrade_database() (advisory_lock on MySQL/PG)"
    App->>DB: "with startup_lock(): verify_encryption_key(db)"
    App->>DB: "ensure_defaults(db) (seeds missing system_settings only)"
    alt require_auth or bootstrap_admin_password
        App->>Sec: "bootstrap_admin_from_env(db)"
    end
    alt not require_auth (open prototype mode)
        App->>Sec: "ensure_prototype_user(db) ('local' admin)"
    end
    opt uses_local_sqlite
        App->>DB: "Reset all cameras status != 'offline' -> 'offline'"
    end
    App->>Bg: "BUS.bind_loop(running_loop)"
    App->>Bg: "Start RetentionScheduler (daemon, 60 s initial wait, 6 h interval)"
    opt enable_vision and preload_models
        App->>Bg: "Spawn model-preload thread (face_analyzer + reload_templates + new_tracker)"
        Note over Bg: "Does NOT preload VISION.weapon_detector() (lazy load on camera start or /models/load)"
    end
    App-->>Entry: "Ready to serve /api/*, /ws/*, client/dist SPA"
```

### 8.2 Key startup facts (Verified)

- **Model loading triggers:**
  - `PRELOAD_MODELS=true`: `main.py:61-69` loads `VISION.face_analyzer()`, `VISION.reload_templates()`, and a throwaway `VISION.new_tracker()` (to warm Ultralytics/verify weights). **`VISION.weapon_detector()` is NOT preloaded at startup.**
  - Lazy on camera start: `CameraWorker.run()` (`camera_manager.py:210-216`) loads per-worker `VISION.new_tracker()`, shared `face_analyzer()`, `get_matcher()`, and (if `weapon_detection_enabled`) `self.weapons.load()`.
  - Explicit API: `POST /api/system/models/load` (`api/admin.py:114-131`) loads all three including `weapon_detector()`.
- **Frontend serving:** When `SERVE_FRONTEND=true` (default), `main.py:173-196` serves static assets from `client/dist/` (or `STATIC_DIR`) on the same origin, returning `503` if `index.html` is absent. In Vite dev (`client/vite.config.ts:6-20`), `:5173` proxies `/api` and `/ws` to `VITE_BACKEND` (default `http://127.0.0.1:8000`).
- **Shutdown:** `lifespan` stops `RetentionScheduler` and awaits `asyncio.to_thread(CAMERAS.stop_all)` (`main.py:101-103`).

---

## 9. Complete feature/page inventory

All 14 routes declared in `client/src/App.tsx:74-88` (matching `client/public/manus-routes.json`) were inspected.

| Feature / page | Frontend route | Main component | Backend API / WebSocket | Main data / entities | Current status | Source evidence |
| --- | --- | --- | --- | --- | --- | --- |
| Start here (Home) | `/` | `pages/Home.tsx` | `GET /api/system/status`, `/api/events/weapon-summary`, `/api/people`, `/api/cameras` | Summary task cards & readiness chips | Verified | `App.tsx:75`, `Home.tsx:1-100` |
| Dashboard | `/dashboard` | `pages/Dashboard.tsx` | `GET /api/dashboard`, `GET /api/system/status`, `WS /ws/events` | `DetectionEvent`, `Sighting`, `AuditLog`, hourly series, weapon summary | Verified | `App.tsx:76`, `Dashboard.tsx:1-100`, `query_service.py:194-350` |
| Live monitoring | `/live` | `pages/LiveMonitoring.tsx` | `GET /api/cameras`, `POST /api/cameras/{id}/{start,stop,reconnect,test}`, `WS /ws/cameras/{id}/stream`, `WS /ws/events`, `BrowserRelay` | `Camera`, `LiveFrame`, `DetectionEvent` | Verified | `App.tsx:77`, `LiveMonitoring.tsx:1-100` |
| **Use my camera** | `/camera` | `pages/MyCamera.tsx` | `POST /api/cameras/personal`, `POST /api/cameras/{id}/{start,stop}`, `GET /api/cameras/{id}/status`, `GET /api/people`, `GET /api/events`, `WS /ws/cameras/{id}/ingest`, `WS /ws/cameras/{id}/stream`, `WS /ws/events` | Personal `MYCAM-*` `Camera`, live `FrameMeta` overlays, `DetectionEvent` | **Verified** (see Section 16 & Section 29 for knife `rotate_180` + frame-sync caveat) | `App.tsx:78`, `MyCamera.tsx:1-323`, `BrowserRelay.tsx:1-314`, `LiveWeaponPanel.tsx:1-47` |
| Analyse video / photo | `/analyze` | `pages/Analyze.tsx` | `POST /api/analyze/uploads`, `PUT .../chunks/{i}`, `POST .../finish`, `POST /api/analyze/video`, `GET /api/analyze/videos[/{id}]`, `POST /api/analyze/photo`, `GET /api/analyze/samples[/{key}/file]`, `POST /api/analyze/sample`, `LiveViewer` | Upload `VID-*` `Camera`, `Sighting`, `DetectionEvent`, stateless photo boxes | Verified | `App.tsx:79`, `Analyze.tsx:1-100`, `api/analyze.py:1-518` |
| People & faces | `/people` | `pages/People.tsx` + `RegisterFaceWizard.tsx` | `GET/POST /api/people`, `GET /api/people/departments`, `POST /api/people/{id}/enroll` | `Person`, `FaceEnrollment` (Fernet-encrypted) | Verified | `App.tsx:80`, `People.tsx:1-100`, `api/people.py:1-270` |
| Individual profile | `/people/:id` | `pages/PersonProfile.tsx` + `WebcamCapture.tsx` | `GET/PATCH/DELETE /api/people/{id}`, `GET/DELETE /api/people/{id}/enrollments`, `POST .../enroll`, `POST .../revoke`, `GET .../timeline` | `Person`, `FaceEnrollment`, `Sighting` timeline | Verified | `App.tsx:81`, `PersonProfile.tsx:1-100` |
| Sightings & alerts | `/sightings` | `pages/Sightings.tsx` + `RecordDrawers.tsx` | `GET /api/events`, `/api/events/classes`, `/api/events/{id}`, `/api/events/{id}/evidence`, `POST /api/events/{id}/review`, `GET /api/events-export.csv` | `DetectionEvent` (`events`, `objects`, `weapons` tabs) | Verified | `App.tsx:82`, `Sightings.tsx:1-120`, `api/events.py:1-386` |
| Search & trace | `/trace` | `pages/Trace.tsx` | `GET /api/trace/search`, `GET /api/trace/export.csv`, `GET /api/cameras` | `Sighting` (chronological camera sequence) | Verified | `App.tsx:83`, `Trace.tsx:1-60` |
| Reports | `/reports` | `pages/Reports.tsx` | `GET/POST /api/reports`, `GET/DELETE /api/reports/{id}`, `GET /api/reports/{id}/download?format=pdf|csv` | `IncidentReport`, `stored_files` (`report`) | Verified | `App.tsx:84`, `Reports.tsx:1-60`, `api/reports.py:1-150` |
| Cameras | `/cameras` | `pages/Cameras.tsx` | `GET/POST /api/cameras`, `PATCH/DELETE /api/cameras/{id}`, `POST /api/cameras/{id}/{video,start,stop,reconnect,test}` + chunked upload | `Camera` (`webcam`, `rtsp`, `upload`, `browser`, `demo`) | Verified | `App.tsx:85`, `Cameras.tsx:1-60` |
| Settings (7 tabs) | `/settings` | `pages/Settings.tsx` + `settings/*.tsx` | `GET/PATCH /api/settings`, `GET /api/system/status`, `POST /api/system/models/load`, `GET /api/system/logs`, `POST /api/system/retention/run`, `POST /api/system/demo/{seed,clear}`, `/api/admins`, `/api/audit` | `SystemSetting`, `AdminUser`, `AuditLog`, `LOG_BUFFER` | Verified (`admins` & `account` tabs hidden when `authRequired=false`) | `App.tsx:86`, `Settings.tsx:1-91`, `api/admin.py:1-317` |
| Guide & demo steps | `/guide` | `pages/Guide.tsx` | `POST /api/system/demo/seed` (optional trigger) | Static onboarding & role matrix | Verified | `App.tsx:87`, `Guide.tsx:1-60` |
| Login | `/login` | `pages/Login.tsx` | `POST /api/auth/login`, `GET/POST /api/auth/demo` | `AdminUser`, `AdminSession` | Verified (redirects to `/` when `require_auth=false`) | `App.tsx:41-46, 67`, `Login.tsx:1-60` |
| 404 fallback | `*` | `pages/NotFound.tsx` | None | None | Verified | `App.tsx:88` |

*Additional shell overlays (`Layout.tsx`):* Global sidebar (`NAV`), `ModeIndicator` (`LIVE`/`DEMO`), `KillSwitch` (`POST /api/cameras/stop-all` & `/resume-processing`), `DemoSessionControls` (only when `authRequired`), `WeaponAlertBar` (polls `/api/events/weapon-summary` every 30 s + listens for `weapon_alert` on `/ws/events`), `RecognitionToasts` (live `face_recognized` toast outside `/camera`, throttled 60 s/person & 5 s global), `WelcomeTour` (auto-opens only when `authRequired=true`).

*Edge case note:* There is no separate `/events` or `/admin` or `/logs` top-level route — events/weapon alerts live at `/sightings?tab=weapons`, and system status/logs/admins/audit are tabs inside `/settings?tab={processing|retention|system|admins|audit|logs|account}`.

---

## 10. Backend architecture and module responsibilities

| Module | Primary symbols | Responsibility | Thread / async boundary |
| --- | --- | --- | --- |
| `app/main.py` | `create_app`, `lifespan`, `_bootstrap`, `_preload_models`, `_mount_frontend` | App factory, CORS, security headers, JSON error handlers, `/api/health`, router registration, SPA mount | Asyncio event loop; spawns daemon threads (`retention`, optional `model-preload`) |
| `app/config.py` | `Settings`, `get_settings` | Env/`.env` settings, DSN normalization (`postgres://` → `postgresql+psycopg://`, `mysql://` → `mysql+pymysql://`), external-DB non-prod guard | `@lru_cache` immutable singleton |
| `app/database.py` | `engine`, `SessionLocal`, `get_db`, `mysql_tls_enabled`, `is_retryable_error` | Engine creation, SQLite WAL / PG / MySQL TLS setup | Per-request / short-lived worker sessions |
| `app/migrations.py` | `advisory_lock`, `upgrade_database`, `startup_lock` | Alembic `head` under MySQL `GET_LOCK` or PG `pg_advisory_lock` | Startup only |
| `app/security.py` | `hash_password`, `verify_password`, `derive_key`, `get_fernet`, `encrypt_*`, `decrypt_*`, `hash_token`, `mask_source_uri`, `redact_text` | `scrypt` (`N=16384,r=8,p=1`), HKDF-SHA256 from `RTVIS_MASTER_KEY`, Fernet, HMAC-SHA256, credential redaction | Pure / `@lru_cache` key helpers |
| `app/bootstrap.py` | `ensure_prototype_user`, `bootstrap_admin_from_env`, `verify_encryption_key`, `discard_initial_password` | Local `"local"` admin in open mode; env-driven admin create/reset; `stored_files` key canary | Startup / auth fallback |
| `app/deps.py` | `get_auth`, `require_viewer/operator/admin`, `forbid_demo_session`, `TicketStore` (`TICKETS`) | Session resolution with 30 s sliding-touch expiry, open-mode fallback, 45 s single-use WS tickets | `TicketStore._lock` |
| `app/settings_store.py` | `SPECS` (21 specs), `get_runtime_settings`, `ensure_defaults`, `update_settings`, `describe` | DB-backed runtime configuration with validation & in-memory cache | `_lock` (`RLock`) |
| `app/audit.py` | `record_audit`, `RedactingFilter`, `RingBufferHandler` (`LOG_BUFFER`, 1500 entries), `LoginRateLimiter` | Persistent audit trail, redacted log ring buffer, IP+username brute-force limiter | `_lock` per helper |
| `app/services/blobstore.py` | `put`, `get`, `exists`, `remove`, `usage` | Chunked (`2 MiB`) binary storage in `stored_files` (`evidence`, `report`, `system`) | Joins caller DB session or opens own |
| `app/services/evidence.py` | `save_evidence`, `save_context_evidence`, `load_evidence`, `EventBus` (`BUS`) | Fernet-encrypted crops (unmodified context crops for weapons) + thread-safe `call_soon_threadsafe` fan-out (`maxsize=500` per subscriber queue) | `BUS._lock` + event loop handoff |
| `app/services/event_service.py` | `TraceLogger` (`submit`, `handle`, `handle_weapons`, `heartbeat`, `flush`) | Ordered background event writer (`MAX_PENDING_BATCHES=32`), pre-assigned UUIDs, 3-attempt transient retry, coalesced `HeartbeatSnapshot` (`2.0 s`), strict object-only weapon writes | `_write_lock`, `_ev_cond`/`_ev_thread`, `_hb_lock`/`_hb_thread` |
| `app/services/camera_sources.py` | `OpenCVSource`, `BrowserRelaySource`, `DemoSource`, `test_source`, `probe_video_file` | Frame acquisition; `BrowserRelaySource.wait_latest()` shares one bounded latest-frame slot between independent cursors | `BrowserRelaySource._cond` |
| `app/services/camera_manager.py` | `CameraWorker`, `CameraManager` (`CAMERAS`) | One thread per camera; separate `_browser_weapon_thread` for browser cameras; `STOP_WAIT_SECONDS=8.0`; `STREAM_MAX_WIDTH=960`; `WEAPON_DRAIN_SECONDS=5.0`; `FINAL_WRITE_SECONDS=120.0` | `_frame_lock`, `_browser_weapon_lock`, `CAMERAS._lock` |
| `app/services/weapon_stage.py` | `WeaponStage` (`load`, `submit`, `drain`, `stop`, `reset`, `current_overlay`) | One working frame + one latest pending slot + at most one nearby `_neighbor` (`0.03–0.5 s`, consumed only on `first_hit` within `1.5 s`); `_epoch` invalidation on reset/disable/stop; `max_age_seconds=4.0` overlay expiry | `_lifecycle` (`RLock`), `_commit_lock`, `_cond`, `_overlay_lock` |
| `app/services/photo_analysis.py` | `analyze_photo` | Dedicated `YoloTracker` instance (`_object_lock`) + shared `VISION.weapon_detector()` + `VISION.face_analyzer()`, stateless in-memory | Threadpool via FastAPI |
| `app/services/upload_sessions.py` | `UploadSessions` (`UPLOADS`), `write_chunk` | Resumable 8 MiB chunked upload sessions (`SESSION_TTL_SECONDS=3600`) under `DATA_DIR/uploads/incoming` | `_mutex` + per-session `asyncio.Lock` |
| `app/services/query_service.py` | `search_sightings`, `search_events`, `person_timeline`, `dashboard_stats` | Paginated search, UTC day bounds, camera-sequence timeline, dashboard aggregations | Short-lived DB session |
| `app/services/report_service.py` | `compile_report`, `build_pdf`, `rows_to_csv`, `generate_report` | CSV/PDF compilation (ReportLab landscape A4), encrypted storage in `stored_files` (`report`) | Sync inside request |
| `app/services/retention.py` | `enroll_images`, `revoke_templates`, `delete_templates`, `delete_person_data`, `purge_older_than`, `RetentionScheduler` | Consent-gated enrollment + SHA-256 dedupe + cross-person clash check; retention purge every 6 h (never purges `audit_logs`) | Daemon thread |
| `app/vision/types.py` | `cpu_inference_context`, `enhance_low_light`, `person_head_crop`, `resize_max_width` | Shared dataclasses & `_CPU_INFERENCE_LOCK` serializing PyTorch CPU inference across threads (`YoloTracker` + `WeaponDetector`) | Global `_CPU_INFERENCE_LOCK` |
| `app/vision/registry.py` | `VisionRegistry` (`VISION`) | Lazy/shared `FaceAnalyzer`, `FaceMatcher`, `WeaponDetector`, per-worker `new_tracker()` factory | `_lock`, `_weapon_lock`, `_template_lock` |
| `app/vision/detector.py` | `YoloTracker` | Per-worker Ultralytics `model.track(persist=True, tracker="bytetrack.yaml")` and stateless `detect()` | Worker-owned |
| `app/vision/face.py` | `FaceAnalyzer`, `FaceMatcher` | InsightFace SCRFD + ArcFace wrapper (`det_size=640` enrollment, `320` live crop, optional `extract_embedding=False`), cosine matcher | `FaceAnalyzer._lock`, `FaceMatcher._lock` |
| `app/vision/weapons.py` | `CATALOGUE`, `WeaponDetector`, `WeaponTracker`, `_knife_pivot` | Primary OIV7 + optional COCO `knife` supplement (`supplement_orientation="rotate_180"` default), pure tracker logic | `WeaponDetector._lock` |
| `app/vision/tracker.py` | `TrackManager`, `TrackState`, `TrackEvent` | Min-frames confirmation, TTL exit, identity cache, proportional `last_face_bbox` scaling, `face_box_refresh_candidates()` | Worker-owned |
| `app/vision/demo.py` | `DemoScene` | Procedural `960×540` corridor with `"DEMO DATA"` watermark + alternate knife/handgun `"DEMO PROP"` | Worker-owned |

---

## 11. Frontend architecture and component relationships

- **State & transport providers (`App.tsx:62-97`):**
  - `AuthProvider` (`auth/AuthProvider.tsx`): calls `GET /api/auth/me` on mount; stores Bearer token in `sessionStorage["rtvis.token"]` (`lib/api.ts:4, 19-23`); exposes `can(role)` (`viewer=1, operator=2, admin=3`). Note: if `/api/auth/me` fails (e.g. backend down), `catch` sets `authRequired = true` temporarily (`AuthProvider.tsx:31-34`).
  - `EventStreamProvider` (`realtime/EventStream.tsx`): single shared `/ws/events` connection with exponential backoff (`1s → 15s` cap), storing up to `60` recent `DetectionEvent`s and per-camera `runtimes`.
  - `SystemContext` (`components/Layout.tsx:39-66`): polls `GET /api/system/status` every `10 s` (when tab visible) and debounced on `camera_status`/`settings` WS messages.
- **API client (`lib/api.ts`):** All URLs are relative; `wsUrl(path)` always fetches a single-use ticket via `POST /api/auth/ws-ticket` before opening `ws(s)://...${path}?ticket=...` (`lib/api.ts:157-161`).
- **Two video-rendering modes across the app:**
  1. **Standard `LiveViewer` (`/live`, `/analyze`):** Decodes incoming binary JPEG blobs via `createImageBitmap()` and draws the JPEG + `drawOverlay()` onto one `<canvas>` (`LiveViewer.tsx:266-310`).
  2. **`MyCamera` (`/camera`) local-preview + headless stream:** `BrowserRelay` (`showPreviewOverlay={true}`) shows the local `<video>` (`getUserMedia`) with `<canvas data-testid="camera-overlay-canvas">` layered directly above it, while `<LiveViewer cameraId={camera.id} onUpdate={setView} headless />` skips `createImageBitmap()` and only forwards `FrameMeta` (`LiveViewer.tsx:331-334`, `MyCamera.tsx:277-290`).
- **Unused / legacy props note:** `LiveViewer.tsx` still accepts JPEG bytes over `/ws/cameras/{id}/stream` even in `headless` mode; the browser simply discards `event.data` blobs.

---

## 12. Database schema and relationships

### 12.1 Migration history (Verified `backend/alembic/versions/`)

- `0001_initial` (`2026-11-23`) — Creates 12 core tables + all constraints/indexes.
- `0002_demo_users` (`2026-11-24`) — Adds `admin_users.is_demo` (`Boolean`, default `false`).
- `0003_stored_files` (`2026-11-28`) — Adds `stored_files` composite PK `(kind, name, chunk)`.
- **Local DB `alembic_version`:** `0003_stored_files` (head).

### 12.2 Diagram 8 — Core database ER diagram (Verified `0001`–`0003`)

```mermaid
erDiagram
    admin_users ||--o{ admin_sessions : "has"
    admin_users ||--o{ audit_logs : "acts (SET NULL)"
    admin_users ||--o{ people : "created_by / consent_recorded_by (SET NULL)"
    admin_users ||--o{ face_enrollments : "enrolled_by (SET NULL)"
    admin_users ||--o{ sightings : "reviewed_by (SET NULL)"
    admin_users ||--o{ detection_events : "reviewed_by (SET NULL)"
    admin_users ||--o{ incident_reports : "created_by (SET NULL)"
    admin_users ||--o{ system_settings : "updated_by (SET NULL)"

    people ||--o{ face_enrollments : "CASCADE"
    people ||--o{ tracking_sessions : "SET NULL"
    people ||--o{ sightings : "SET NULL"
    people ||--o{ detection_events : "SET NULL (always NULL for weapon_detected)"
    people ||--o{ face_recognition_records : "SET NULL"

    cameras ||--o{ tracking_sessions : "CASCADE"
    cameras ||--o{ sightings : "CASCADE"
    cameras ||--o{ detection_events : "CASCADE"
    cameras ||--o{ face_recognition_records : "CASCADE"

    tracking_sessions ||--o{ sightings : "SET NULL"
    tracking_sessions ||--o{ detection_events : "SET NULL (always NULL for weapon_detected)"
    tracking_sessions ||--o{ face_recognition_records : "SET NULL"

    sightings ||--o{ detection_events : "SET NULL (always NULL for weapon_detected)"
    detection_events ||--o{ face_recognition_records : "SET NULL"

    admin_users {
        string id PK
        string username UK
        string role "admin|operator|viewer"
        bool is_demo
        bool is_active
    }
    people {
        string id PK
        string roll_number UK
        string full_name
        string authorization_status "pending|authorized|revoked"
        bool notice_provided
        string consent_reference
        bool is_synthetic
    }
    face_enrollments {
        string id PK
        string person_id FK
        text embedding_ciphertext "Fernet float32 512-d"
        string model_name
        string image_sha256
        datetime revoked_at
    }
    cameras {
        string id PK
        string camera_code UK
        string source_type "webcam|rtsp|upload|browser|demo"
        text source_uri_encrypted "Fernet"
        bool enabled
        bool is_demo
    }
    tracking_sessions {
        string id PK
        string camera_id FK
        string track_key "code:run:id"
        string object_class
        string source_mode "live|demo"
        string person_id FK "nullable"
    }
    sightings {
        string id PK
        string person_id FK "nullable"
        string camera_id FK
        string tracking_session_id FK "nullable"
        string identity_status
        string source_mode "live|demo"
        string evidence_path "blob name"
        string human_review_status "unreviewed|verified|rejected"
    }
    detection_events {
        string id PK
        string camera_id FK
        string event_type "track_entered|track_exited|object_detected|face_recognized|face_unknown|weapon_detected"
        string detection_class
        float detection_confidence
        string person_id FK "NULL for weapon_detected"
        string sighting_id FK "NULL for weapon_detected"
        string tracking_session_id FK "NULL for weapon_detected"
        string bbox_json "xyxy pixels"
        string thumbnail_path "blob name"
        string source_mode "live|demo"
        string human_review_status "unreviewed|verified|rejected"
    }
    face_recognition_records {
        string id PK
        string camera_id FK
        string result
        float similarity
        float threshold
        bool enhanced
    }
    incident_reports {
        string id PK
        string created_by FK
        string csv_path "blob name"
        string pdf_path "blob name"
        string status
    }
    stored_files {
        string kind PK "evidence|report|system"
        string name PK
        int chunk PK "2 MiB chunks"
        blob content "Fernet ciphertext"
        int size
    }
    system_settings {
        string key PK
        text value_json
    }
    audit_logs {
        string id PK
        string action
        string actor_username
        text metadata_json
    }
```

### 12.3 Key schema & local DB snapshot (Verified, PII-free)

- **Sightings vs `detection_events`:** A `sighting` summarizes one continuous **person** track (`first_seen_at`, `last_seen_at`, `exited_at`, best `face_match_confidence`, single `evidence_path`). `detection_events` logs discrete lifecycle points (`track_entered`, `track_exited`, `object_detected`, `face_recognized`, `face_unknown`, `weapon_detected`).
- **Source-mode isolation:** `source_mode IN ('live','demo')` is enforced by DB `CHECK` constraints on `sightings` and `detection_events` and stored on `tracking_sessions` and `face_recognition_records`; `is_demo` on `cameras`/`admin_users`, `is_synthetic` on `people`.
- **SQLite vs external DB:** SQLite enables local file persistence (`backend/data/rtvis.db`). `config.py:163-196` ignores external `DATABASE_URL` outside `RTVIS_ENV=production` unless `ALLOW_EXTERNAL_DATABASE=true`. On MySQL/TiDB, `database.py` enables TLS (`certifi`) for non-local hosts and `migrations.py` serializes upgrades with `GET_LOCK`.
- **Aggregate local DB row counts (no personal values exposed):** `admin_users: 2` (non-demo admins), `admin_sessions: 1`, `people: 11` (3 non-synthetic authorized active + 8 synthetic authorized active), `face_enrollments: 6` (all active/non-revoked), `cameras: 7` (`BROWSER-01`, `DEMO-CAM-01..03`, `MYCAM-*`, `SAMPLE-PEDS`, `SAMPLE-WALK` — all offline), `tracking_sessions: 242`, `sightings: 242`, `detection_events: 805` (demo: 562 incl. 5 `weapon_detected`; live: 243 incl. 10 `weapon_detected`: 8 `knife`, 2 `handgun`, all `unreviewed`), `face_recognition_records: 119`, `incident_reports: 0`, `audit_logs: 55`, `system_settings: 21` (**note:** `weapon_frame_interval = 3` persisted!), `stored_files: 96` (`evidence`: 95 files / `2,557,484` bytes; `system`: 1 file / `120` bytes).

---

## 13. REST API reference

Minimum role column reflects `REQUIRE_AUTH=true`. When `REQUIRE_AUTH=false` (local default), all routes resolve to the persistent `"local"` admin (`deps.py:55-68`). `/api/health` and `/api/auth/login` + `GET /api/auth/demo` + `POST /api/auth/demo` are public.

| Group | Method | Path | Purpose | Req / Resp summary | Auth / role | Router / fn | Side effects |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Health | `GET` | `/api/health` | Liveness + DB ping | `-> {status, database}` | Public | `main.py:health` | `SELECT 1` |
| Auth | `POST` | `/api/auth/login` | Password sign-in | `LoginRequest -> LoginResponse` | Public | `auth.py:login` | Creates `admin_sessions`, audit, rate limit |
| Auth | `GET` | `/api/auth/demo` | Advertise demo roles | `-> {enabled, roles[]}` | Public | `auth.py:demo_access_info` | None |
| Auth | `POST` | `/api/auth/demo` | Start/switch demo session | `DemoLoginRequest -> LoginResponse` | Public (if `DEMO_ACCESS`) | `auth.py:demo_login` | Revokes prior demo session, audit |
| Auth | `POST` | `/api/auth/logout` | Revoke session | `-> 204` | Any auth | `auth.py:logout` | Sets `revoked_at`, audit |
| Auth | `GET` | `/api/auth/me` | Current user + mode | `-> {user, session_expires_at, auth_required}` | Any auth | `auth.py:me` | Sliding session touch |
| Auth | `POST` | `/api/auth/password` | Change password | `ChangePasswordRequest -> 204` | Real user only | `auth.py:change_password` | Updates hash, revokes other sessions, deletes initial pw file |
| Auth | `POST` | `/api/auth/ws-ticket` | Single-use 45 s WS ticket | `-> {ticket, expires_in}` | Any auth | `auth.py:ws_ticket` | Adds entry to `TICKETS` |
| People | `GET` | `/api/people` | Paginated people search | filters `q, authorization_status, department, active, synthetic -> Page[PersonOut]` | Viewer | `people.py:list_people` | None |
| People | `GET` | `/api/people/departments` | Distinct departments | `-> list[str]` | Viewer | `people.py:departments` | None |
| People | `POST` | `/api/people` | Create person | `PersonCreate -> PersonOut` (`201`) | Admin | `people.py:create_person` | Requires notice+consent if `authorized`; audit |
| People | `GET` | `/api/people/{person_id}` | Get person | `-> PersonOut` | Viewer | `people.py:get_person` | None |
| People | `PATCH` | `/api/people/{person_id}` | Update person | `PersonUpdate -> PersonOut` | Admin | `people.py:update_person` | Revoking revokes templates + `VISION.bump_templates()` |
| People | `DELETE` | `/api/people/{person_id}` | Delete person (+ optional history) | `?delete_history=true -> {deleted, ...}` | Admin | `people.py:delete_person` | Deletes blobs/rows or anonymizes (`SET NULL`), bumps templates |
| People | `GET` | `/api/people/{person_id}/enrollments` | List template metadata | `-> list[EnrollmentOut]` (no vectors) | Viewer | `people.py:list_enrollments` | None |
| People | `POST` | `/api/people/{person_id}/enroll` | Enroll 1–10 images | `multipart files -> EnrollmentResponse` | Admin | `people.py:enroll` | Discards raw bytes; stores Fernet vectors; bumps templates |
| People | `POST` | `/api/people/{person_id}/enrollments/revoke` | Revoke active templates | `-> {revoked}` | Admin | `people.py:revoke_enrollments` | Sets `revoked_at`, bumps templates |
| People | `DELETE` | `/api/people/{person_id}/enrollments` | Delete templates | `-> {deleted}` | Admin | `people.py:delete_enrollments` | Hard delete, bumps templates |
| People | `GET` | `/api/people/{person_id}/timeline` | Per-camera sequence | `?start, end, camera_id -> TimelineOut` | Viewer | `people.py:timeline` | None |
| Cameras | `GET` | `/api/cameras` | List cameras + runtime | `-> list[CameraOut]` | Viewer | `cameras.py:list_cameras` | None |
| Cameras | `POST` | `/api/cameras` | Create camera | `CameraCreate -> CameraOut` (`201`) | Admin | `cameras.py:create_camera` | Encrypts URI, masks `source_display` |
| Cameras | `POST` | `/api/cameras/stop-all` | Global kill switch | `?disable_processing=true -> {stopped, processing_enabled}` | Operator | `cameras.py:stop_all` | Stops all workers, sets cameras offline |
| Cameras | `POST` | `/api/cameras/resume-processing` | Re-enable processing | `-> {processing_enabled: true}` | Operator | `cameras.py:resume_processing` | Updates `system_settings` |
| Cameras | `POST` | `/api/cameras/personal` | Get/create `MYCAM-XXXXXX` | `-> CameraOut` | Operator | `cameras.py:personal_camera` | SHA-256 of `user.id`[:6] upper; re-enables if disabled |
| Cameras | `GET` | `/api/cameras/{camera_id}` | Get camera (by ID or code) | `-> CameraOut` | Viewer | `cameras.py:get_camera` | None |
| Cameras | `PATCH` | `/api/cameras/{camera_id}` | Update camera | `CameraUpdate -> CameraOut` | Admin | `cameras.py:update_camera` | Stops worker if `enabled=false` |
| Cameras | `DELETE` | `/api/cameras/{camera_id}` | Delete camera | `-> {deleted, events_deleted}` | Admin | `cameras.py:delete_camera` | Stops worker, deletes uploaded file, cascades DB rows |
| Cameras | `POST` | `/api/cameras/{camera_id}/video` | Single-request video upload | `multipart file -> CameraOut` | Admin | `cameras.py:upload_video` | Probes video, saves under `DATA_DIR/uploads` |
| Cameras | `POST` | `/api/cameras/{camera_id}/test` | Probe camera source | `-> CameraTestResult` | Operator | `cameras.py:test_camera` | 10 s thread timeout |
| Cameras | `POST` | `/api/cameras/{camera_id}/start` | Start worker (idempotent) | `-> CameraOut` | Operator | `cameras.py:start_camera` | Spawns `CameraWorker` |
| Cameras | `POST` | `/api/cameras/{camera_id}/stop` | Stop worker | `-> CameraOut` | Operator | `cameras.py:stop_camera` | Joins thread, marks offline |
| Cameras | `POST` | `/api/cameras/{camera_id}/reconnect` | Stop + start worker | `-> CameraOut` | Operator | `cameras.py:reconnect_camera` | Replaces worker |
| Cameras | `GET` | `/api/cameras/{camera_id}/status` | Runtime snapshot | `-> {camera_id, status, runtime, ...}` | Viewer | `cameras.py:camera_status` | None |
| Analyze | `POST` | `/api/analyze/video` | Single-request video analyze | `multipart file, name, loop_video, start -> CameraOut` (`201`) | Admin | `analyze.py:analyze_video` | Creates `VID-xxxx` upload cam, starts worker |
| Analyze | `POST` | `/api/analyze/uploads` | Start 8 MiB chunked upload | `UploadCreate -> state + max_bytes` (`201`) | Admin | `analyze.py:create_upload` | Creates temp `.part` file |
| Analyze | `PUT` | `/api/analyze/uploads/{upload_id}/chunks/{index}` | Upload raw chunk | `octet-stream -> state` | Admin | `analyze.py:upload_chunk` | Idempotent append |
| Analyze | `GET` | `/api/analyze/uploads/{upload_id}` | Resume/status | `-> state` | Admin | `analyze.py:upload_status` | Touches TTL |
| Analyze | `DELETE` | `/api/analyze/uploads/{upload_id}` | Cancel upload | `-> {cancelled: true}` | Admin | `analyze.py:cancel_upload` | Deletes `.part` |
| Analyze | `POST` | `/api/analyze/uploads/{upload_id}/finish` | Attach & start video | `UploadFinish -> CameraOut` (`201`) | Admin | `analyze.py:finish_upload` | Probes, moves `.part`, launches worker |
| Analyze | `GET` | `/api/analyze/videos` | List upload videos + counts | `-> list[dict]` | Viewer | `analyze.py:list_videos` | None |
| Analyze | `GET` | `/api/analyze/videos/{camera_id}` | Results summary | `-> {camera, counts, recognized_people, objects, weapon_alerts}` | Viewer | `analyze.py:video_results` | None |
| Analyze | `POST` | `/api/analyze/photo` | Stateless photo check | `multipart file (<=15 MB) -> boxes/timings/summary` | Operator | `analyze.py:analyze_photo_upload` | No storage; audits summary counts only |
| Analyze | `GET` | `/api/analyze/samples` | Sample catalogue | `-> list[dict]` | Viewer | `analyze.py:list_samples` | None |
| Analyze | `GET` | `/api/analyze/samples/{key}/file` | Download bundled sample | `FileResponse` | Viewer | `analyze.py:sample_file` | None |
| Analyze | `POST` | `/api/analyze/sample` | Run sample video | `SampleRun -> CameraOut` (`201`) | Admin | `analyze.py:analyze_sample` | Copies sample to uploads, starts worker |
| Events | `GET` | `/api/dashboard` | Dashboard KPIs & charts | `?hours=24 -> dict` | Viewer | `events.py:dashboard` | None |
| Events | `GET` | `/api/events` | Filter events | filters `event_type, detection_class, source_mode, review_status, ... -> Page[EventOut]` | Viewer | `events.py:list_events` | None |
| Events | `GET` | `/api/events/classes` | Seen class counts | `?event_type=object_detected\|weapon_detected` | Viewer | `events.py:event_classes` | None |
| Events | `GET` | `/api/events/weapon-summary` | Header alert bar summary | `-> {enabled, unreviewed, latest[5], model}` | Viewer | `events.py:weapon_summary` | None |
| Events | `GET` | `/api/events/{event_id}` | Event detail + related + face checks | `-> EventDetail` | Viewer | `events.py:get_event` | None |
| Events | `POST` | `/api/events/{event_id}/review` | Verify / reject event | `ReviewRequest -> EventOut` | Operator | `events.py:review_event` | Mirrors review to `Sighting` for `face_recognized`; audit |
| Events | `GET` | `/api/events/{event_id}/evidence` | Decrypted JPEG crop | `image/jpeg` (`no-store`) | Viewer | `events.py:event_evidence` | Decrypts from `stored_files` |
| Sightings | `GET` | `/api/sightings` | Paginated sightings | `_sighting_query_params -> Page[SightingOut]` | Viewer | `events.py:list_sightings` | None |
| Sightings | `GET` | `/api/sightings/{sighting_id}` | Single sighting | `-> SightingOut` | Viewer | `events.py:get_sighting` | None |
| Sightings | `GET` | `/api/sightings/{sighting_id}/events` | Events for sighting | `-> list[EventOut]` | Viewer | `events.py:sighting_events` | None |
| Sightings | `POST` | `/api/sightings/{sighting_id}/review` | Review sighting | `ReviewRequest -> SightingOut` | Operator | `events.py:review_sighting` | Updates linked `face_recognized` events; audit |
| Sightings | `GET` | `/api/sightings/{sighting_id}/evidence` | Decrypted JPEG crop | `image/jpeg` (`no-store`) | Viewer | `events.py:sighting_evidence` | Decrypts from `stored_files` |
| Trace | `GET` | `/api/trace/search` | Chronological trace search | `_sighting_query_params -> Page[SightingOut]` | Viewer | `events.py:trace_search` | None |
| Trace | `GET` | `/api/trace/export.csv` | Export filtered trace CSV | `text/csv` (up to 50,000 rows) | Operator | `events.py:trace_export` | Audited |
| Trace | `GET` | `/api/events-export.csv` | Export filtered events CSV | `text/csv` (up to 50,000 rows) | Operator | `events.py:events_export` | Audited |
| Reports | `GET` | `/api/reports` | List reports | `-> Page[ReportOut]` | Viewer | `reports.py:list_reports` | None |
| Reports | `POST` | `/api/reports` | Generate CSV+PDF report | `ReportCreate -> ReportOut` (`201`) | Operator | `reports.py:create_report` | Excludes objects/weapons on person-specific reports; encrypts into `stored_files` |
| Reports | `GET` | `/api/reports/{report_id}` | Report metadata | `-> ReportOut` | Viewer | `reports.py:get_report` | None |
| Reports | `GET` | `/api/reports/{report_id}/download` | Download PDF/CSV | `?format=pdf\|csv` | Operator | `reports.py:download_report` | Audited |
| Reports | `DELETE` | `/api/reports/{report_id}` | Delete report + blobs | `-> {deleted: true}` | Admin | `reports.py:delete_report` | Removes `stored_files` entries |
| Admin | `GET` | `/api/settings` | Read runtime settings + schema | `-> {values, schema}` | Viewer | `admin.py:get_settings_route` | None |
| Admin | `PATCH` | `/api/settings` | Update runtime settings | `SettingsPatch -> {values, schema, changed}` | Admin | `admin.py:patch_settings` | Stops all if `processing_enabled=false`; publishes `settings` on `BUS` |
| Admin | `GET` | `/api/system/status` | System, DB latency, workers, vision | `-> SystemStatus` | Viewer | `admin.py:system_status` | 3× `SELECT 1` timing |
| Admin | `POST` | `/api/system/models/load` | Load YOLO + Face + Weapon | `-> {ok, errors, vision}` | Admin | `admin.py:load_models` | Audited |
| Admin | `GET` | `/api/system/logs` | Redacted ring buffer | `?level, q, limit -> list[LogEntry]` | Admin | `admin.py:system_logs` | None |
| Admin | `POST` | `/api/system/retention/run` | Trigger purge now | `-> stats` | Admin | `admin.py:retention_run` | Deletes old rows/blobs, never audit logs |
| Admin | `POST` | `/api/system/demo/seed` | Seed demo data | `-> stats` | Admin (if `DEMO_MODE`) | `admin.py:demo_seed` | Creates synthetic rows |
| Admin | `POST` | `/api/system/demo/clear` | Clear demo data | `-> stats` | Admin | `admin.py:demo_clear` | Stops demo workers, deletes `demo`/`synthetic` rows |
| Admin | `GET/POST/PATCH/DELETE` | `/api/admins[/{user_id}]` | Manage users | `AdminCreate/Update -> UserOut` | Real admin only | `admin.py:*_admin` | Prevents self-demote/delete & last-admin removal |
| Admin | `GET` | `/api/audit` & `/api/audit/actions` | Browse audit trail | `-> Page[AuditOut]` / `list[str]` | Operator | `admin.py:audit_log` | None |

---

## 14. WebSocket reference

Auth rule (`api/ws.py:29-42`): single-use 45 s `?ticket=...` from `POST /api/auth/ws-ticket` (Bearer tokens never appear in URLs). When `not raw_ticket and not require_auth`, `_authenticate()` resolves directly to `ensure_prototype_user(db)`. Invalid/expired ticket or insufficient role closes with code **`4401`**.

| Endpoint | Direction | Min role | Message types & wire format | Backpressure / lifecycle | Reconnect behavior | Frontend consumer |
| --- | --- | --- | --- | --- | --- | --- |
| `WS /ws/events` | Server → Client | `viewer` | JSON text: `{"type":"hello","user":...}`, `{"type":"ping"}` (every 20 s idle), `{"type":"event","data":EventOut}`, `{"type":"weapon_alert","data":EventOut}`, `{"type":"camera_status","camera_id":...,"data":CameraRuntime}`, `{"type":"settings","data":values}` | Per-client `asyncio.Queue(maxsize=500)`; drops oldest item when full (`evidence.py:186-195`) | Exponential backoff `1s → 15s` (`EventStream.tsx:68-72`) | `EventStreamProvider` (shared across all pages) |
| `WS /ws/cameras/{camera_id}/stream` | Server → Client | `viewer` | Alternating frames: (1) JSON text `{"type":"frame","seq":int,...meta}` then (2) binary JPEG bytes (max width `960`, quality `72`); or JSON `{"type":"status",...}` when stopped/waiting/loading/error | Worker keeps **1** latest `LiveFrame` (`wait_frame(last_seq, 1.5)`); drops intermediate frames automatically. Tracks `previous_worker` to reset `last_seq=0` across Stop → Start (`ws.py:76-82`). Idle closes after `600` loops (~10 min). | Exponential backoff `0.8s → 10s` (`LiveViewer.tsx:346-349`) | `LiveViewer` (visible on `/live`, `/analyze`; `headless` on `/camera`) |
| `WS /ws/cameras/{camera_id}/ingest` | Bidirectional | `operator` | Client → Server: raw binary JPEG bytes (**max `3 MiB`** dropped silently if exceeded). Server → Client: `{"type":"ack","frames":accepted,"analysed":frames_processed}` every 10 accepted frames, or `{"type":"status","state":"stopped"}` if worker not running. Closes **`4404`** if not a `browser` camera. | `BrowserRelay` throttles send at `SEND_FPS = 8` and skips sending when `socket.bufferedAmount > 2_000_000`. Server `BrowserRelaySource` keeps **1** latest decoded frame (`numpy.ndarray`). **No frame IDs or timestamps on ingest bytes.** | **No auto-reconnect**; `onclose` calls `teardown()` and stops camera capture (`BrowserRelay.tsx:180-184`) | `BrowserRelay` (`/camera`, `/live` for `browser` cameras) |

---

## 15. Camera sources and lifecycle

All 5 source types share `CameraWorker` (`camera_manager.py:79-675`):

| Source type | Created / configured | Frame acquisition & format | Resize / skip / buffer | Threading & inference | Output & stop / reconnect |
| --- | --- | --- | --- | --- | --- |
| `browser` | `POST /api/cameras/personal` (`MYCAM-XXXXXX`) or `POST /api/cameras` | `getUserMedia` (`1280×720` ideal) → canvas JPEG q=`0.78` at `8 fps` → WS binary → `cv2.imdecode` (BGR) | Single latest-frame slot (`BrowserRelaySource`); resized `max_width=1280` for inference, `960` q=`72` for stream | **Decoupled:** `camera-*` thread runs YOLO/ByteTrack + faces (+ close-up `_direct_face_overlays` when YOLO sees no `person`); separate `browser-weapons-*` daemon thread calls `source.wait_latest()` and feeds `WeaponStage` | Stop/leave stops tracks + calls `POST /api/cameras/{id}/stop`; WS ingest does **not** auto-reconnect; `waiting_for_browser` after `10 s` silence |
| `webcam` | `POST /api/cameras` (`webcam_index`, encrypted) | `cv2.VideoCapture(index)`, buffer size `1` (BGR) | Resized `1280` / `960`; frame cap `max_processing_fps` (`10`) | `camera-*` thread calls `self.weapons.submit()` **before** YOLO/face path (`camera_manager.py:486-492`) | Reconnects after `camera_reconnect_seconds` (`5 s`) on 5 failed reads |
| `rtsp` | `POST /api/cameras` (URL validated & Fernet-encrypted; masked display) | `cv2.VideoCapture(url, cv2.CAP_FFMPEG)` with `rtsp_transport;tcp\|timeout;6000000` | Same as `webcam` | Same as `webcam` | Same `5 s` reconnect loop; credentials redacted from logs |
| `upload` | `POST /api/analyze/uploads` (8 MiB chunks) / `/video` / `/sample` / `/cameras/{id}/video` | `cv2.VideoCapture(path)`, real-time clock pacing via `grab()` frame-skip (`camera_sources.py:103-111`) | Same as `webcam`; `weapon_now` uses source playback time (`_frame_time()`, `camera_manager.py:446-477`) | Same as `webcam` | At EOF (if `loop_video=false`), calls `weapons.drain(5.0)` then `logger.flush(120.0)` then `completed` (`running=false`). If file missing after restart → `409 Conflict`. |
| `demo` | `seed_demo` / `POST /api/cameras` (`source_type="demo"`) | Procedural `DemoScene.render()` (`960×540` BGR, `"DEMO DATA"` watermark) | Scripted `10 fps`, no real models loaded | Inline `self.weapons.submit(..., scripted=self.source.weapon_truth)` (`camera_manager.py:534`) | `source_mode="demo"`; loops `48 s` cycles (prop window `6–15 s`) |

### 15.1 Diagram 3 — Browser-camera frame ingestion & output sequence (Verified)

```mermaid
sequenceDiagram
    participant Cam as "Browser getUserMedia (1280x720 ideal)"
    participant Relay as "BrowserRelay.tsx (SEND_FPS=8)"
    participant Ingest as "WS /ws/cameras/{id}/ingest"
    participant Src as "BrowserRelaySource (1-slot cond)"
    participant MainLoop as "CameraWorker Thread (camera-*)"
    participant WepLoop as "Weapon Listener Thread (browser-weapons-*)"
    participant WepStg as "WeaponStage Thread (weapons-*)"
    participant Stream as "WS /ws/cameras/{id}/stream"
    participant Viewer as "LiveViewer (headless) -> BrowserRelay Canvas"

    Cam->>Relay: "Local MediaStream -> <video muted playsInline>"
    loop Every 125 ms (if bufferedAmount <= 2 MB)
        Relay->>Ingest: "JPEG bytes (q=0.78, NO frame_id/timestamp)"
        Ingest->>Src: "decode_image() -> replace _frame, _seq++, notify_all()"
        Ingest-->>Relay: "Every 10 frames: {type:'ack', frames, analysed}"
    end

    par Person/Object + Face Thread
        MainLoop->>Src: "read() -> wait_latest(_read_seq)"
        MainLoop->>MainLoop: "resize_max_width(1280) -> YOLOv8n+ByteTrack -> Face/Refresh/Fallback"
        MainLoop->>WepStg: "current_overlay(max_age=4.0s)"
        MainLoop->>Stream: "Publish LiveFrame (seq++, JPEG<=960 q=72, meta)"
    and Independent Weapon Listener Thread (8f0244f)
        WepLoop->>Src: "wait_latest(cursor, not_before=next_due)"
        WepLoop->>WepLoop: "resize_max_width(1280)"
        WepLoop->>WepStg: "submit(normalized, utcnow(), settings, offer_index)"
        WepStg->>WepStg: "WeaponDetector.detect() + neighbor capture + WeaponTracker.update()"
    end

    Stream->>Viewer: "JSON {type:'frame', seq, detections, weapon} + binary JPEG (discarded in headless)"
    Viewer->>Relay: "onUpdate(view) -> overlayMeta prop"
    Relay->>Relay: "drawOverlay() over LIVE local <video> (not frame-matched to seq!)"
```

---

## 16. Deep dive: Use my Camera

### 16.1 Frontend behavior & component tree (Verified)

```text
MyCameraPage (client/src/pages/MyCamera.tsx)
├── PageHeader + PageHelp
├── BrowserRelay (showPreviewOverlay=true, stopOnLeave=true)
│   ├── Controls: Start/Stop my camera, Mirror toggle, Badge ("Relaying · X sent · Y received · Z analysed")
│   ├── <div className="viewfinder relative aspect-video ...">
│   │   ├── <video ref={videoRef} muted playsInline className="... object-contain {-scale-x-100 if mirrored}" />
│   │   └── <canvas ref={overlayRef} data-testid="camera-overlay-canvas" className="pointer-events-none absolute inset-0 h-full w-full" />
│   └── Status banner ("Loading AI models…" / error) + error Notice
├── LiveViewer (headless=true, onUpdate={setView})   <-- NO visible DOM; forwards FrameMeta only
├── LiveWeaponPanel (view={view}, active={active}, cameraId={camera.id})
├── InView (view={view}, active={active})             <-- people & non-weapon objects from meta.detections
└── RecentRecognitions (cameraId={camera.id})        <-- initial GET /api/events + live WS face_recognized
```

- **Permission & lifecycle (`BrowserRelay.tsx:148-216`):**
  1. Checks `navigator.mediaDevices?.getUserMedia` (HTTPS or `localhost` required).
  2. Requests `{ video: { width: { ideal: 1280 }, height: { ideal: 720 } }, audio: false }`.
  3. Calls `POST /api/cameras/{cameraId}/start` (idempotent; handles rapid Stop → Start).
  4. Opens `WS /ws/cameras/{cameraId}/ingest` (via ticketed `wsUrl()`).
  5. Every `1000 / 8 = 125 ms`, copies `<video>` onto an offscreen canvas (`videoWidth × videoHeight`), encodes JPEG (`0.78`), skips if `socket.bufferedAmount > 2_000_000`, sends raw bytes.
  6. Displays live **local** `<video>` — does **not** display the backend-re-encoded JPEG stream.
  7. Leaving `/camera` triggers unmount teardown (`stopOnLeave=true`): clears interval, closes WS, stops all `MediaStream` tracks, clears overlay canvas, fires `POST /api/cameras/{cameraId}/stop`.
  8. If camera is stopped externally, ingest WS sends `{"type":"status","state":"stopped"}` and `BrowserRelay` tears down and shows a toast.
- **Overlays rendered today (`LiveViewer.tsx:8-201`, `BrowserRelay.tsx:73-112`):**
  - **Matched face:** Lime `#c5f277`, label `"Registered: <Name> · <XX>%"`, solid box once confirmed/matched/unknown. Outer dashed person track box drawn if larger than `face_bbox` by `>6 px`.
  - **Unknown face:** White `#e4e8e6`, label `"Unknown Face"`.
  - **No face / pending:** Grey `#98a1a7`, `"#<n> Person · face not visible"` or `"#<n> Detecting face…"`.
  - **General object:** Cyan `#6cc4d9`, `"#<n> <Class> · <XX>%"`.
  - **Weapon-class object:** **Orange `#f97316`**, line width `3 * scale`, dashed when `!confirmed` (provisional hit 1), solid when `confirmed`, `"ALERT"` corner pill when `alerted` (`!suppressed`), two-line label `"Possible <Label> · <XX>%"` / `"Verify · human review"`.
  - **Stale clearing:** Both backend (`WeaponStage.current_overlay(max_age_seconds=4.0)`) and frontend (`BrowserRelay.tsx:11, 95-103`, `STALE_OVERLAY_MS = 4000`; `LiveWeaponPanel.tsx:13-17`, `4000 ms`) expire stale overlays after **4 seconds** with no fresh frame metadata.
- **Note on `RecentRecognitions` & `InView`:** `InView` excludes `d.kind === "weapon"` (weapon alerts appear in `LiveWeaponPanel`, not `InView`). `RecentRecognitions` fetches `GET /api/events?camera_id=...&event_type=face_recognized&page_size=12` and prepends matching live `/ws/events` messages.

### 16.2 Backend personal camera routing (Verified)

- `POST /api/cameras/personal` (`api/cameras.py:160-200`) computes `MYCAM-{sha256(user.id)[:6].upper()}`. In open prototype mode (`user.username="local"`), every browser session shares that single `MYCAM-XXXXXX` camera row (verified locally as one `MYCAM-*` row in `backend/data/rtvis.db`).
- Uses the exact same `CameraWorker` / `CAMERAS` / `TraceLogger` / `WeaponStage` pipeline as webcam, RTSP, and upload cameras—with two browser-specific enhancements:
  1. Independent `_browser_weapon_loop` thread (`camera_manager.py:345-393`).
  2. Live face-box refresh (`face_box_refresh_candidates`, `camera_manager.py:513-522`) + close-up fallback `_direct_face_overlays()` (`camera_manager.py:523-530, 549-586`) when YOLO misses the person torso.

---

## 17. Deep dive: face detection and recognition

### 17.1 Model & matching pipeline (Verified `vision/face.py`, `vision/registry.py`, `services/retention.py`)

| Stage | Implementation | Source |
| --- | --- | --- |
| Package / pack | `insightface` `FaceAnalysis(name="buffalo_l", allowed_modules=["detection","recognition"])` | `face.py:42-52` |
| Model files (verified on disk) | `det_10g.onnx` (SCRFD-10G, `16.9 MB`) + `w600k_r50.onnx` (ArcFace ResNet-50, `174.4 MB`, WebFace600K) | `backend/models/insightface/models/buffalo_l/` |
| Embedding | 512-d L2-normalized `float32` (`face.normed_embedding`), stored Fernet-encrypted in `face_enrollments.embedding_ciphertext`; **never returned by any API** | `face.py:157, 250-255`, `security.py:201-207` |
| Preprocessing (live) | `person_head_crop()` expands box `±15%` X, `-8%` top, down to `max(0.6*h, 1.1*w)`; if `low_light_enhancement` and `mean_luminance < 80.0`, applies LAB CLAHE (`clipLimit=3.0, tile=8×8`) + gamma `0.7` (falls back to original crop if CLAHE yields no faces) | `types.py:85-121`, `face.py:124-135` |
| Detector input size | Enrollment: `FACE_DET_SIZE` (`640×640`). Live crop & `_direct_face_overlays`: **`320×320`**. | `face.py:52, 118`, `camera_manager.py:556` |
| Min face width | Live: `face_min_size = 36 px` (`settings_store.py:154-162`). Enrollment: `80 px` (`face.py:184`). | Verified |
| Enrollment quality gates | `min(H,W) >= 112 px`, 1 face (2nd area `<= 25%` of 1st), `det_score >= 0.6`, `face_width >= 80 px`, brightness `40–235`, Laplacian sharpness `>= 15`, SHA-256 duplicate check, cross-person clash check at `max(threshold, 0.5)`. Raw image bytes discarded immediately. | `face.py:160-208`, `retention.py:42-117` |
| Matching & threshold | `self._matrix @ _normalise(embedding)` (cosine similarity, max per person across their templates). Default `recognition_threshold = 0.45` (range `0.10–0.95`). Below threshold or empty registry → `"unknown"` / `"no_templates"`. | `face.py:239-263`, `settings_store.py:83-94` |
| Track cache & refresh | Confirmed tracks checked every `frame_skip` (`3`) frames up to `MAX_FACES_PER_FRAME=5`. Matched identity cached for `identity_cache_seconds` (`20 s`), **always cleared on track exit**. Between identity checks on `browser` cameras, `extract_embedding=False` refreshes `last_face_bbox` (`camera_manager.py:513-547`), and `TrackManager.update()` scales `last_face_bbox` proportionally as YOLO's person box moves (`tracker.py:109-120`). | `tracker.py:109-120, 175-204`, `camera_manager.py:513-547` |
| Consent & revocation | Enrollment blocked (`403`, audited `enrollment.blocked`) unless `authorization_status="authorized"`, `notice_provided=True`, `consent_reference` present, `is_active=True`. Revoking sets `revoked_at` and calls `VISION.bump_templates()`; `get_matcher()` reloads only active, authorized, non-revoked templates matching `model_name`. | `api/people.py:148-153`, `registry.py:173-204`, `retention.py:42-50, 120-128` |
| Cross-camera re-ID | **Not implemented by design.** Each camera runs independent face matching against enrolled templates; unknown individuals are never re-identified across cameras. | `query_service.py:15-19` |
| Coordinate survival | Original `face_bbox` (crop-relative + `(ox, oy)` offset) is normalized by `(width, height)` in `TrackManager.overlay()` (`tracker.py:313-321`) and emitted in `FrameMeta.detections[].face_bbox`. | Verified |

### 17.2 Diagram 4 — Face enrollment & live recognition sequence (Verified)

```mermaid
sequenceDiagram
    participant Admin as "Admin UI (/people)"
    participant API as "api/people.py + retention.py"
    participant FA as "FaceAnalyzer (SCRFD + ArcFace)"
    participant DB as "people / face_enrollments"
    participant Reg as "VISION.matcher (in-memory)"
    participant Worker as "CameraWorker (browser/live)"

    Admin->>API: "POST /api/people/{id}/enroll (1-10 images)"
    API->>DB: "Check authorized + notice_provided + consent_reference + is_active"
    API->>FA: "enrollment_quality(img) (det_size=640, >=80px, det>=0.6, bright 40-235, sharp>=15)"
    API->>Reg: "Clash check >= max(threshold, 0.5) against other people"
    API->>DB: "Encrypt 512-d float32 (Fernet) + SHA-256 (discard raw photo)"
    API->>Reg: "VISION.bump_templates()"

    loop Live frame (every frame_skip=3 frames)
        Worker->>FA: "analyze_crop(person_head_crop, det_size=320, CLAHE if bright<80)"
        FA-->>Worker: "FaceObservation(face_bbox, embedding)"
        Worker->>Reg: "get_matcher() (reloads DB if version bumped) -> cosine match"
        Reg-->>Worker: "MatchResult(matched | unknown | no_templates)"
        Worker->>Worker: "TrackManager.apply_face() (cache 20 s; unknown logged after 2 checks)"
    end
```

---

## 18. Deep dive: person/object detection and tracking

- **Model & weights:** `YOLOv8n` (`backend/models/yolov8n.pt`, COCO-80, `6.5 MB`). Device from `INFERENCE_DEVICE` (`auto` | `cpu` | `cuda`, resolves to `cpu` locally). Serialized on CPU via `_CPU_INFERENCE_LOCK` (`vision/types.py:13-24`).
- **Configured classes (`settings_store.py:22-31`):** `person`, `backpack`, `handbag`, `suitcase`, `laptop`, `cell phone`, `book`, `bottle` (note: `"person"` is always forced first in `SettingSpec.validate()`).
- **Thresholds & cadence:** `detection_confidence = 0.35`, `yolo_imgsz = 640`, `max_processing_fps = 10.0`, `min_track_frames = 3`, `track_ttl_seconds = 5.0`. (Note: `frame_skip = 3` skips **face analysis**, **not** YOLO tracking—YOLO runs on every processed frame!)
- **ByteTrack integration (`vision/detector.py:55-68`):** Each `CameraWorker` owns its own `YoloTracker` (`persist=True, tracker="bytetrack.yaml"`). Un-tracked boxes (`track_id=None`) are shown on overlay (`confirmed=False`) but never logged (`tracker.py:85-86`).
- **Track key namespace:** `{camera_code}:{run_id}:{tracker_track_id}` (`tracker.py:69-70`). `run_id` is a random 6-hex token per worker (`camera_manager.py:88`), extended on reconnect (`+ "r" + token_hex(1)`).
- **Events generated:** Confirmed `person` track → `track_entered` (+ creates `tracking_sessions` + `sightings`). Confirmed non-person → `object_detected` (+ `tracking_sessions`, **no** sighting, **no** person link). Class change on same tracker ID closes previous track. Exit after `track_ttl_seconds` → `track_exited` (only `DetectionEvent` for `person`; object exit updates `tracking_sessions` only).

---

## 19. Deep dive: weapon/harmful-object detection

### 19.1 Models, active supplement & fallback (Verified `vision/weapons.py`, `vision/registry.py`, `config.py`)

| Layer | Model / file | Dataset / classes | Device / imgsz | Status in current checkout |
| --- | --- | --- | --- | --- |
| **Primary** | `yolov8s-oiv7.pt` (`22.99 MB`, SHA-256 `4663086e…1731a`) | Open Images V7 (**601 classes** total; **14** mapped in `CATALOGUE`) | CPU (or CUDA), `WEAPON_IMGSZ=640`, `conf=0.25` | Active (`source="oiv7"`) |
| **Knife supplement** | `yolov8s.pt` (`22.59 MB`, local gitignored file!) | COCO-80 (**class `knife` only**; never relabelled `kitchen knife`) | CPU (or CUDA), `640`, `conf=max(threshold, 0.35)` | **Loaded locally** when `primary` exists & `supplement` exists (`registry.py:106-116`). **Runs on 180°-rotated frame by default (`supplement_orientation="rotate_180"`, `weapons.py:176`)** ONLY when `"knife" in requested` (`weapons.py:249`). |
| **Fallback** | `yolov8n.pt` (`6.55 MB`) | COCO-80 (`knife`, `scissors`, `baseball bat` only — **no firearms**) | CPU (or CUDA), `YOLO_IMGSZ=640` | Used only if `yolov8s-oiv7.pt` is missing; sets `state="reduced"`, `reduced_coverage=True`. |
| **DEMO prop** | Procedural `DemoScene._draw_prop` | Alternates `knife` / `handgun` (6–15 s of 48 s cycle) | N/A (`demo-script`) | Synthetic only, `source_mode="demo"`. |

**Critical distinction (model vocabulary ≠ active alert classes):** `yolov8s-oiv7.pt` knows **601** Open Images V7 classes; RTVIS explicitly maps only **14** via `CATALOGUE` (`weapons.py:51-67`), enables **9** by default, and discards the remaining **587** classes at inference time (`classes=ids`).

### 19.2 Weapon class-support table (Verified `weapons.py:51-67`, `settings_store.py:209-216`, `db.system_settings`)

| Model class / label | Model supports it? | Enabled in RTVIS? | Alert-eligible? | Source evidence | Known caveats |
| --- | --- | --- | --- | --- | --- |
| `knife` (`Knife`) | OIV7 + COCO (`yolov8n`/`yolov8s`) | **Yes** (default + local DB) | **Yes** (`bladed`) | `weapons.py:52,249` | `yolov8s-oiv7` recall 66.1% @0.25 on OIV7 close-ups; `yolov8s.pt` supplement runs **rotated 180°** (`8f0244f` regression for upright held knives!). |
| `kitchen knife` (`Kitchen knife`) | OIV7 only (COCO maps only if `"knife"` unclaimed) | **Yes** (default + local DB) | **Yes** (`bladed`) | `weapons.py:53,205-208,249` | COCO supplement **never** relabels to `kitchen knife` and does **not** run if only `kitchen knife` is requested without `knife`. |
| `dagger` (`Dagger`) | OIV7 only | **Yes** (default + local DB) | **Yes** (`bladed`) | `weapons.py:54` | Not covered in COCO fallback. Recall 65.0% @0.25 (`RELEASE_FACTS`). |
| `sword` (`Sword`) | OIV7 only | **Yes** (default + local DB) | **Yes** (`bladed`) | `weapons.py:55` | Low recall: 16.7% @0.25, 12.5% @0.35 (`weapon_model_eval_640.txt`). Not in COCO fallback. |
| `axe` (`Axe`) | OIV7 only | **Yes** (default + local DB) | **Yes** (`bladed`) | `weapons.py:56` | Not in COCO fallback; no dedicated per-class row in `weapon_model_eval_640.txt` (0 positives or unprinted). |
| `handgun` (`Handgun`) | OIV7 only | **Yes** (default + local DB) | **Yes** (`firearm`) | `weapons.py:57` | Recall 76.5% @0.25 (n=17). Not in COCO fallback. |
| `rifle` (`Rifle`) | OIV7 only | **Yes** (default + local DB) | **Yes** (`firearm`) | `weapons.py:58` | Recall 69.8% @0.25 (n=86). Not in COCO fallback. |
| `shotgun` (`Shotgun`) | OIV7 only | **Yes** (default + local DB) | **Yes** (`firearm`) | `weapons.py:59` | Recall 61.5% @0.25 (n=39). Not in COCO fallback. |
| `weapon` (`Weapon (unspecified)`) | OIV7 only | **Yes** (default + local DB) | **Yes** (`generic`) | `weapons.py:60,378-383` | Recall 11.9% @0.25 (`RELEASE_FACTS`); merges with specific family via IoU (`_compatible`). |
| `baseball bat` (`Baseball bat`) | OIV7 + COCO | **No** (opt-in `tool`) | Only if admin enables | `weapons.py:62` | Off by default to reduce routine false alarms. |
| `scissors` (`Scissors`) | OIV7 + COCO | **No** (opt-in `tool`) | Only if admin enables | `weapons.py:63` | Off by default; only 1 sample in OIV7 eval split. |
| `hammer` (`Hammer`) | OIV7 only | **No** (opt-in `tool`) | Only if admin enables | `weapons.py:64` | Off by default; not in COCO fallback. |
| `chainsaw` (`Chainsaw`) | OIV7 only | **No** (opt-in `tool`) | Only if admin enables | `weapons.py:65` | Off by default; not in COCO fallback. |
| `bow and arrow` (`Bow and arrow`) | OIV7 only | **No** (opt-in `tool`) | Only if admin enables | `weapons.py:66` | Off by default; not in COCO fallback. |
| Other 587 OIV7 / 77 COCO classes | Yes (dataset vocab) | **No** | **No** | `weapons.py:242-243` | Filtered out by `classes=ids` at inference time. |

### 19.3 Filtering, confirmation, pivot & object-only invariant (Verified)

- **Provisional vs confirmed:** On hit 1, `WeaponTracker.overlay()` emits `{kind:"weapon", confirmed:false, alerted:false, hits:1}` immediately into `FrameMeta.detections` (dashed orange box). No event is persisted yet.
- **Confirmation floor:** `weapon_min_hits` is clamped to **`max(2, ...)`** in both `settings_store.py:227-237` and `WeaponStage._effective_settings()` (`weapon_stage.py:194-200`).
- **Temporal matching (`WeaponTracker.update`, `weapons.py:420-520`):** Expires stale/backward-jumping candidates **before** matching (`mono - last_mono > 4.0` or `not 0 <= age <= 4.0`). Matches by greedy IoU `>= 0.2` (same family or `generic`), with `_knife_pivot()` (`weapons.py:372-389`) as a narrow fallback for a lone turning knife (`misses==0`, crossed axis, intersecting, similar length `>=0.7x`, width `<=0.5x`, center shift `<=0.15x`, `<=1.0 s`). Allows `max_gap=2` missed analysed frames.
- **Fast follow-up & neighbor capture (`weapon_stage.py:280-360`):** While analysing a frame, `WeaponStage` may retain one distinct `_neighbor` frame (`0.03 <= delta <= 0.5 s`). If the working frame yields a new `first_hit`, that neighbor is immediately given its **own** inference (within `1.5 s`) instead of waiting for `weapon_frame_interval`.
- **Cooldown:** Per camera + family (`bladed`, `firearm`, `tool`, `generic`), `weapon_alert_cooldown_seconds = 30.0` suppresses repeated alerts while still drawing live boxes.
- **Object-only persistence:** `TraceLogger.handle_weapons()` (`event_service.py:173-223`) never sets `person_id`, `sighting_id`, or `tracking_session_id`.
- **Failure isolation:** Missing/broken weapon model disables only `WeaponStage` (`state="unavailable"` or `"error"`). Face/person tracking continues unaffected.

### 19.4 Diagram 5 — Weapon detection, filtering, confirmation & event sequence (Verified)

```mermaid
sequenceDiagram
    participant Src as "Frame Source (browser/webcam/rtsp/upload)"
    participant Stage as "WeaponStage (1 working + 1 pending + 1 neighbor)"
    participant Det as "WeaponDetector (OIV7 + optional COCO knife 180°)"
    participant Trk as "WeaponTracker (min_hits=2, max_gap=2, ttl=4s)"
    participant Log as "TraceLogger.handle_weapons()"
    participant DB as "detection_events + stored_files"
    participant Bus as "EventBus (/ws/events)"
    participant Stream as "FrameMeta (/ws/cameras/{id}/stream)"

    Src->>Stage: "submit(frame, frame_time, settings, idx)"
    Note over Stage: "If busy & delta 0.03..0.5s: stash 1 _neighbor"
    Stage->>Det: "detect(frame, conf=0.25, classes)"
    Det->>Det: "Primary yolov8s-oiv7 (upright, classes=ids)"
    opt 'knife' in requested and yolov8s.pt present
        Det->>Det: "Supplement yolov8s.pt (rotate_180, conf>=0.35, knife only) -> inverse map + NMS"
    end
    Det-->>Stage: "list[Detection] (raw boxes post-conf/class filter)"
    Stage->>Trk: "update(detections, now, min_hits>=2, cooldown=30s)"
    Trk-->>Stage: "Candidate hits=1 (confirmed=False) OR WeaponAlert (hits>=2)"
    Stage->>Stream: "current_overlay(max_age=4s) -> dashed/solid orange boxes"
    opt first_hit and _neighbor present (<=1.5s)
        Stage->>Det: "Run independent inference on _neighbor -> Trk.update()"
    end
    opt WeaponAlert (not in cooldown)
        Stage->>Log: "handle_weapons(alerts, frame)"
        Log->>DB: "Save unmodified context crop (stored_files) + weapon_detected (person_id=NULL)"
        Log->>Bus: "Publish 'event' AND 'weapon_alert'"
    end
```

---

## 20. Deep dive: bounding-box data and live visualization

### 20.1 End-to-end stage status matrix (Verified at `8f0244f`)

| Stage | Implemented? | Exact file / function | Evidence | Gap / limitation |
| --- | --- | --- | --- | --- |
| Model predicts box | **Yes** (subject to `rotate_180` knife bug) | `detector.py:86-107`, `face.py:137-158`, `weapons.py:293-336` | Returns pixel `xyxy` in `Detection` / `FaceObservation` | `yolov8s-oiv7` missed upright screenshot knife; `yolov8s` `rotate_180` missed it too (upright `yolov8s` hit `0.828`) |
| Backend retains box | **Yes** | `tracker.py:109-120`, `weapons.py:459-473` | Stored on `TrackState.bbox`, `last_face_bbox`, `WeaponCandidate.bbox` | `last_face_bbox` scaled proportionally between face refreshes |
| Result serialized | **Yes** | `tracker.py:285-322`, `weapons.py:525-545`, `camera_manager.py:560-585, 622-652` | Normalized `[x1/W, y1/H, x2/W, y2/H]` (4 decimals) in `meta.detections` | Weapon overlay uses `current_overlay()` from async stage, **not** tagged with the processed frame's `seq` |
| Result transported | **Yes** | `api/ws.py:67-98` (`/ws/cameras/{id}/stream`) | Alternating JSON `{"type":"frame","seq":N,...}` + JPEG bytes | `/camera` uses `headless` `LiveViewer`, so server still encodes/sends JPEGs that browser discards |
| Frontend receives result | **Yes** | `LiveViewer.tsx:318-341` → `MyCamera.tsx:287` | `setState` → `onUpdate(view)` → `BrowserRelay` `overlayMeta` prop | Uses `/ws/cameras/{id}/stream` (correctly does **not** rely on `/ws/events` for boxes) |
| Result matched to frame | **NO (Partial / Uncorrelated)** | `BrowserRelay.tsx:187-205`, `ws.py:101-131` | Ingest sends raw JPEG bytes without frame ID/timestamp; `BrowserRelay` paints latest `overlayMeta` onto live local `<video>` | **Visual lag / drift during motion:** boxes computed on frame *t - latency* are drawn over live video frame *t* |
| Overlay draws face box | **Yes** | `LiveViewer.tsx:148-181`, `BrowserRelay.tsx:73-93` | Solid/dashed lime (matched), white (unknown), grey (pending); outer dashed body box if larger | — |
| Overlay draws weapon box | **Yes** | `LiveViewer.tsx:183-201`, `BrowserRelay.tsx:73-93` | Orange `#f97316`, `3×` stroke, dashed provisional, solid confirmed, `ALERT` badge | — |
| Coordinates align correctly (static scene) | **Yes** | `LiveViewer.tsx:41-91` (`computeVideoViewport`, `mapNormalizedBox`) | Accounts for `videoWidth/Height`, `object-fit`, `object-position`, DPR, and horizontal `mirrored` (`1 - x2`, `1 - x1`; canvas text unmirrored) | Only spatially aligned when subject is near-stationary relative to processing latency |
| Stale boxes expire | **Yes** | `weapon_stage.py:143-152`, `BrowserRelay.tsx:11, 95-103`, `LiveWeaponPanel.tsx:13-17` | `4.0 s` max age on backend weapon overlay + `4000 ms` frontend timeout + `clearOverlay()` on teardown | If weapon disappears but camera keeps sending frames, weapon box clears on next `WeaponStage._apply()`; if stage stalls, waits up to `4.0 s` |

### 20.2 Coordinate system details (Verified)

- **Backend inference coords:** Pixel `(x1, y1, x2, y2)` top-left origin on the `resize_max_width(frame, 1280)` BGR image.
- **Supplement inverse transform:** `rotate_180` maps `(x1, y1, x2, y2)` → `(W - x2, H - y2, W - x1, H - y1)` and clips to `[0, W] × [0, H]` (`weapons.py:135-139, 114-125`).
- **Wire format:** Normalized `[0..1]` fractions rounded to 4 decimals (`round(x1 / width, 4)`).
- **Canvas mapping (`LiveViewer.tsx:41-91`):** Computes drawn video rectangle (`offsetX, offsetY, width, height`) from `video.videoWidth/videoHeight`, `clientWidth/clientHeight`, CSS `objectFit` (`contain` on `/camera`), and `objectPosition`. Mirroring flips X via `x1 = 1 - rawX2, x2 = 1 - rawX1` without flipping canvas context so text remains readable. Canvas backing store scaled by `window.devicePixelRatio` with `ResizeObserver` + `window.resize` + `loadedmetadata` listeners (`BrowserRelay.tsx:109-123`).

### 20.3 Diagram 6 — Unified frame-to-overlay sequence & sync gap (Verified)

```mermaid
sequenceDiagram
    participant V as "Local <video> (live frame T)"
    participant B as "BrowserRelay (capture T - lag)"
    participant S as "Backend Worker (frame T - lag)"
    participant W as "WeaponStage (async frame T - lag2)"
    participant O as "BrowserRelay <canvas> Overlay"

    V->>B: "getUserMedia frame T-lag (no frame_id)"
    B->>S: "JPEG bytes over /ws/cameras/{id}/ingest"
    S->>S: "YOLO + ByteTrack + Face/Refresh (on frame T-lag)"
    W-->>S: "latest weapon overlay (from frame T-lag2, <=4s old)"
    S->>O: "FrameMeta {seq, detections[person, face_bbox, object, weapon]} via /stream (headless)"
    Note over V,O: "GAP: FrameMeta is NOT correlated to displayed <video> frame T (no frame_id / buffered frame replay)"
    O->>O: "computeVideoViewport(video, mirrored) + mapNormalizedBox() + drawOverlay()"
    Note over O: "Stale timeout clears canvas after 4000 ms with no new FrameMeta"
```

---

## 21. Event, sighting, evidence and review lifecycle

- **Conceptual hierarchy:**
  1. **Raw model detection:** Ephemeral output of `YoloTracker` / `FaceAnalyzer` / `WeaponDetector` for one frame (never stored alone).
  2. **Tracked object/face:** In-memory `TrackState` (`TrackManager`) or `WeaponCandidate` (`WeaponTracker`).
  3. **Provisional visual detection:** Unconfirmed track (`confirmed=false`) or weapon hit 1 (`confirmed=false, hits=1`) — shown in UI overlay only.
  4. **Confirmed alert candidate:** Track reaching `min_track_frames=3` or weapon reaching `weapon_min_hits>=2` (subject to `30 s` family cooldown).
  5. **Persisted `detection_event`:** Written asynchronously by `TraceLogger` (`track_entered`, `track_exited`, `object_detected`, `face_recognized`, `face_unknown`, `weapon_detected`).
  6. **Person `sighting`:** Created on `track_entered` only; updated with match/evidence/exit. Never created for objects or weapons.
  7. **Human review:** `unreviewed` → `verified` (UI label for weapons: `"Confirmed weapon present"`) or `rejected` (UI label for weapons: `"False alarm"`), optional `review_note`, stamps `reviewed_by` + `reviewed_at`, audited as `event.reviewed` / `sighting.reviewed`.
- **Evidence crops:** `save_evidence()` (tight crop + `pad`, max width `360`, JPEG q=`82`) for faces/people/objects; `save_context_evidence()` (unmodified surrounding crop, `context=1.5`, min side `220 px`, max width `520 px`, JPEG q=`85`, plus normalized `evidence_box` in `metadata_json`) for weapons (`evidence.py:47-115`). All encrypted in `stored_files` (`kind="evidence"`).

### 21.1 Diagram 7 — Event review & reporting workflow (Verified)

```mermaid
flowchart LR
    Det["Confirmed Track / WeaponAlert"] --> Writer["TraceLogger (async ordered writer)"]
    Writer --> DB[("detection_events + sightings + stored_files (encrypted crop)")]
    Writer --> Bus["EventBus (/ws/events)"]
    Bus --> Bar["WeaponAlertBar + Toast + Live rail"]
    DB --> UI["/sightings (Events | Objects | Weapon alerts)"]
    UI --> Drawer["EventDrawer / SightingDrawer (loads /evidence JPEG)"]
    Drawer --> Review{"Operator/Admin review (audited)"}
    Review -->|"verified"| V["Human verified / Confirmed weapon present"]
    Review -->|"rejected"| R["Rejected / False alarm"]
    DB --> Rep["/reports (POST /api/reports)"]
    Rep -->|"person-specific"| NoObj["Excludes object_detected & weapon_detected"]
    Rep -->|"general"| All["Includes object & weapon summary"]
    NoObj --> Exp["Encrypted CSV + ReportLab PDF in stored_files"]
    All --> Exp
```

---

## 22. Configuration and environment variables

### 22.1 Process-level environment variables (`backend/app/config.py`, Verified)

| Variable (alias) | Default | Meaning / operational impact |
| --- | --- | --- |
| `RTVIS_ENV` (`APP_ENV`) | `development` | `production`/`prod` enforces strict key checks and ignores `ALLOW_GENERATED_KEYS` for external DBs |
| `REQUIRE_AUTH` | `false` | `false` = open prototype (`local` admin, no login); `true` = mandatory Bearer login & RBAC (`Dockerfile` sets `true`) |
| `DEMO_MODE` | `true` | Allows synthetic demo cameras and `seed-demo` / `clear-demo` |
| `DEMO_ACCESS` | `None` (on in dev, off in prod) | Password-free demo role sessions when `REQUIRE_AUTH=true` |
| `DATABASE_URL` | `sqlite:///./data/rtvis.db` | SQLite, `postgresql://`, or `mysql://` (credentials redacted) |
| `DATABASE_TLS` | `auto` | Verifies TLS (`certifi`) for non-local MySQL/TiDB; `disable` for private nets only |
| `ALLOW_EXTERNAL_DATABASE` | `false` | Prevents non-prod shells from accidentally writing to injected production DSNs |
| `DATA_DIR` / `MODEL_DIR` | `data` / `models` | Resolved relative to `backend/` |
| `SECRET_KEY` / `DATA_ENCRYPTION_KEY` | `""` | Explicit secrets (secret values never logged/documented) |
| `RTVIS_MASTER_KEY` (`MASTER_KEY`) | `""` | ≥32 chars; HKDF-SHA256 derives both keys above |
| `ALLOW_GENERATED_KEYS` | `false` (`true` in `Dockerfile`) | Generates keys in `DATA_DIR/.secrets` **only** for local SQLite |
| `RTVIS_ADMIN_USERNAME` / `RTVIS_ADMIN_PASSWORD` (`BOOTSTRAP_ADMIN_*`) | `""` | Bootstraps/resets admin when auth is enabled (never logged) |
| `ACCESS_TOKEN_MINUTES` | `30` (`5–1440`) | Sliding session expiry |
| `LOGIN_RATE_LIMIT` / `LOGIN_RATE_WINDOW_SECONDS` | `5` / `900` | Brute-force lockout per IP and username |
| `SERVE_FRONTEND` / `STATIC_DIR` | `true` / `""` | Serves `client/dist` from FastAPI |
| `FRONTEND_ORIGIN` | `http://localhost:5173,http://localhost:3000` | CORS origins |
| `ENABLE_VISION` / `PRELOAD_MODELS` | `true` / `false` | Toggle CV; startup preload (excl. weapon model) |
| `INFERENCE_DEVICE` | `auto` | `auto` \| `cpu` \| `cuda` |
| `YOLO_MODEL_PATH` / `YOLO_CONFIDENCE` / `YOLO_IMGSZ` | `models/yolov8n.pt` / `0.35` / `640` | Person/object model defaults |
| `FACE_MODEL_NAME` / `FACE_DET_SIZE` / `FACE_RECOGNITION_THRESHOLD` | `buffalo_l` / `640` / `0.45` | Face pack & defaults |
| `ENABLE_WEAPON_DETECTION` | `true` | Process-level weapon detector switch |
| `WEAPON_MODEL_PATH` / `WEAPON_CONFIDENCE` / `WEAPON_IMGSZ` | `models/yolov8s-oiv7.pt` / `0.25` / `640` | Primary weapon model |
| `WEAPON_SUPPLEMENT_PATH` / `WEAPON_SUPPLEMENT_MIN_CONFIDENCE` | `models/yolov8s.pt` / `0.35` | Optional COCO knife supplement (`rotate_180` default in code; no env var for orientation!) |
| `FRAME_SKIP` / `TRACK_ID_TTL_SECONDS` / `SIGHTING_DEDUPE_SECONDS` | `3` / `5.0` / `10.0` | Seed values for `system_settings` |
| `CAMERA_RECONNECT_SECONDS` / `MAX_UPLOAD_MB` / `RETENTION_DAYS` / `LOG_LEVEL` | `5.0` / `500` / `30` / `INFO` | Operational limits |

### 22.2 Runtime-tunable settings (`system_settings` — `settings_store.py`, Verified)

| Key | Code default | Range | Persisted local DB value |
| --- | --- | --- | --- |
| `recognition_threshold` | `0.45` | `0.10–0.95` | `0.45` |
| `detection_confidence` | `0.35` | `0.05–0.95` | `0.35` |
| `frame_skip` | `3` | `1–60` | `3` |
| `max_processing_fps` | `10.0` | `1–30` | `10.0` |
| `min_track_frames` | `3` | `1–60` | `3` |
| `track_ttl_seconds` | `5.0` | `0.5–120` | `5.0` |
| `identity_cache_seconds` | `20.0` | `1–600` | `20.0` |
| `sighting_dedupe_seconds` | `10.0` | `0–600` | `10.0` |
| `face_min_size` | `36` | `16–400` | `36` |
| `low_light_enhancement` | `true` | bool | `true` |
| `low_light_brightness_threshold` | `80.0` | `5–200` | `80.0` |
| `object_classes` | 8 COCO classes | list (≤40, `person` forced) | 8 default classes |
| `store_evidence` | `true` | bool | `true` |
| `weapon_detection_enabled` | `true` | bool | `true` |
| `weapon_confidence` | `0.25` | `0.05–0.95` | `0.25` |
| `weapon_classes` | 9 default classes | subset of 14 | 9 default classes |
| **`weapon_frame_interval`** | **`2`** | `1–30` | **`3` (drift — seeded pre-`8f0244f`!)** |
| `weapon_min_hits` | `2` | **`2–10`** | `2` |
| `weapon_alert_cooldown_seconds` | `30.0` | `0–3600` | `30.0` |
| `retention_days` | `30` | `1–3650` | `30` |
| `processing_enabled` | `true` | bool | `true` |

---

## 23. Security, privacy and responsible-use safeguards

- **Authentication-disabled (open prototype) consequences:** With `REQUIRE_AUTH=false`, *anyone* who can reach the server IP/port has **full `admin` privileges** on every REST route and WebSocket (`ensure_prototype_user` returns the `"local"` admin), including deleting people/cameras, viewing decrypted evidence, changing settings, and streaming the camera. Safe **only** on loopback (`127.0.0.1`) or an isolated lab network.
- **RBAC (when `REQUIRE_AUTH=true`):** `viewer` (1) < `operator` (2) < `admin` (3), enforced server-side (`deps.py:76-90`). Demo sessions (`is_demo=true`) cannot manage user accounts or change passwords (`forbid_demo_session`).
- **Cryptography (Verified `security.py`):**
  - Passwords: `scrypt` (`N=2^14, r=8, p=1, dklen=64`, 16-byte salt), dummy hash for timing uniformity.
  - Session tokens: 256-bit `token_urlsafe(32)`, stored as **HMAC-SHA256** (`hash_token()` keyed with `SECRET_KEY`).
  - Master key derivation: HKDF-SHA256 (`salt=b"rtvis/master-key/v1"`, `info=b"rtvis/session-signing/v1"` / `b"rtvis/data-encryption/v1"`).
  - At-rest encryption: Fernet for `face_enrollments.embedding_ciphertext`, `cameras.source_uri_encrypted`, evidence JPEGs (`stored_files.kind="evidence"`), reports (`kind="report"`), and key canary (`kind="system"`).
  - Key-mismatch guard: `verify_encryption_key()` fails fast on startup if active key cannot decrypt the canary (`bootstrap.py:190-222`).
- **Storage distinctions:** Ephemeral chunked uploads (`DATA_DIR/uploads/incoming/*.part`, 1 h TTL) and uploaded videos (`DATA_DIR/uploads/*`) are **unencrypted temporary disk files**. Durable evidence, reports, embeddings, and camera URIs are **encrypted in the database**.
- **Web headers & redaction:** `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store` on `/api/`. `X-Frame-Options` intentionally omitted. `redact_text()` strips `user:pass@` from URLs in logs/errors; `mask_source_uri()` masks passwords and sensitive query keys.
- **Auditing & retention:** Every state-changing/export/auth/enrollment action logged to `audit_logs`. `RetentionScheduler` runs every 6 h and deletes records/evidence/reports older than `retention_days` (`30`), **never** deleting `audit_logs`.
- **Upload validation:** Extension allow-list (`VIDEO_EXTENSIONS`, `PHOTO_EXTENSIONS`), `MAX_UPLOAD_MB` (`500`) / `MAX_PHOTO_BYTES` (`15 MB`), `MAX_ENROLLMENT_IMAGE_BYTES` (`8 MB`), `probe_video_file()` decodes frame 1 before accepting videos.
- **Residual risks / unverified assumptions:** No MFA, no CSP header, no rate-limit on non-login API routes, unencrypted uploaded video files on disk, `app.config.ts` references an external CDN logo URL, and `stored_files` grows inside SQLite/managed DB until retention runs.

---

## 24. Performance measurements and configured timing behavior

> **Three categories strictly separated:** (1) **Measured runtime timings** (all cited with exact source/environment/date — **no benchmarks were re-run during this read-only task**); (2) **Configured timing behavior** (from code/settings); (3) **Engineering estimates** (Section 25).

### 24.1 Runtime timing table

| Operation | Measured latency | Method / environment | Configured interval / timeout | Measurement confidence | Notes |
| --- | ---: | --- | --- | --- | --- |
| Browser frame capture | **Not measured** | — | `SEND_FPS = 8` (`125 ms` interval) | Configured only | `BrowserRelay.tsx:10` |
| Browser frame encoding (JPEG `0.78`) | **Not measured** | — | `quality = 0.78`, `bufferedAmount <= 2 MB` | Configured only | `BrowserRelay.tsx:194-206` |
| WebSocket frame transfer (`/ingest`) | **Not measured** | — | Max `3 MiB`/frame, ACK every 10 | Configured only | `api/ws.py:119-128` |
| Frame decode / preprocessing | **Not measured** | — | `resize_max_width(1280)` | Configured only | `camera_manager.py:416` |
| YOLOv8n + ByteTrack + face combined (full loop) | `83–128 ms`/frame (`6.9–9.8 fps`); browser smoke `101.1–276.4 ms` (`3.79–7.77 fps`) | 6 vCPU Linux, no GPU, CPU providers (`container_smoke_sqlite.txt`, `browser_camera_smoke.txt` `2026-11-24`) | `max_processing_fps = 10.0` (`100 ms` floor) | Reported (historical pre-`8f0244f`) | Heavily loaded CPU dropped to ~`1.9 fps` / `~500 ms` (`docs/MODELS.md:196`) |
| YOLOv8n alone (object/person) | `median 42.5 ms`, `mean 46.5 ms`, `p95 62.9 ms` | 918 OIV7 val images, CPU (`weapon_model_eval_640.txt`, `2026-11-26`) | `YOLO_IMGSZ = 640`, `conf = 0.35` | Reported (historical) | Weapon-eval script measured `yolov8n.pt` standalone |
| ByteTrack update alone | **Not measured** | — | `min_track_frames = 3`, `track_ttl_seconds = 5.0` | Not measured | Runs inside `model.track()` |
| Face detection / embedding / matching | **Not measured** separately | — | `frame_skip = 3`, `det_size = 320` live / `640` enroll, `identity_cache_seconds = 20.0` | Not measured | Combined inside loop numbers above |
| Weapon primary (`yolov8s-oiv7.pt`) alone | `median 114.5 ms`, `mean 121.0 ms`, `p95 172.1 ms` (`640 px`); `205.5 ms` (`960 px`) | 918 OIV7 val images, CPU (`weapon_model_eval_640.txt`, `2026-11-26`) | `WEAPON_IMGSZ = 640`, `conf = 0.25` | Reported (historical) | Excludes supplement |
| Weapon primary + `yolov8s.pt` supplement (`rotate_180`) | `p50 372.79 ms`, `mean 385.79 ms`, `p95 522.97 ms` (locked split, 2 CPU threads) | `weapon_orientation_2026-12-03.json` (190 warm frames) | `supplement_min_conf = 0.35`, `max_age_seconds = 4.0` | Reported (historical `2026-12-03`) | ~3.3× slower than primary alone because two `yolov8s` passes run sequentially under `_CPU_INFERENCE_LOCK` |
| Weapon filtering / confirmation (replay) | `750 ms` clip: first overlay `972 ms` median, confirmed `1545 ms` median (5/5 alerts). `2000 ms` clip: first `1090 ms`, confirmed `1742 ms` (5/5 alerts) | `weapon_relay_2026-12-03.json` (`release` section, 3 pinned CPUs, loopback WS, `interval=2`, `min_hits=2`, `8 fps`) | `weapon_frame_interval = 2` (DB: **`3`**!), `weapon_min_hits = 2`, `cooldown = 30.0 s` | Reported (historical `8f0244f` release benchmark) | **Note:** On `750 ms` clips, warning arrived *after* object left view (0/5 while present). Not hardware capture or paint latency! |
| Backend-to-browser delivery (`/stream`) | **Not measured** separately | — | `wait_frame(last_seq, 1.5)`, `STREAM_MAX_WIDTH = 960`, JPEG q=`72` | Configured only | `camera_manager.py:40, 623` |
| Overlay rendering (`drawOverlay`) | **Not measured** | — | `STALE_OVERLAY_MS = 4000` | Configured only | `BrowserRelay.tsx:11, 73-93` |
| Capture-to-visible-overlay end-to-end | **Not measured** (hardware capture→paint) | — | — | Not measured | Loopback send→WS metadata median `972–1090 ms` for weapon first overlay |
| Event persistence | **Not measured** | — | `MAX_PENDING_BATCHES = 32`, `HEARTBEAT_SECONDS = 2.0`, `WRITE_ATTEMPTS = 3` | Configured only | Remote TiDB latency previously motivated async writer |
| Cold / warm model startup | First frame warm-up ~`2.4 s` reported (`docs/MODELS.md:201`); full load time **Not measured** | Historical Linux CPU | `PRELOAD_MODELS = false` default | Reported (incomplete) | Exact `load_ms` logged on startup |

### 24.2 Confirmation timing lower bound & hardware notes

- **Theoretical lower bound (Configured behavior):** With `SEND_FPS = 8` (`125 ms`/frame), `weapon_min_hits = 2`, and `weapon_frame_interval = 2` (fresh install): if frame 1 hits, `_neighbor` (`0.03–0.5 s`) triggers a second inference as soon as primary inference finishes. On CPU at ~`373 ms` per primary+supplement pass, two passes alone require **`~746 ms` minimum** (ignoring capture, decode, lock contention with `YOLOv8n`, and WS transfer). With the local DB's saved `weapon_frame_interval = 3` without `_neighbor` hitting, latency increases further.
- **CPU contention:** `_CPU_INFERENCE_LOCK` (`vision/types.py:13`) serializes PyTorch CPU inference (`YoloTracker` + `WeaponDetector`), so weapon passes (~`373 ms`) directly contend with YOLO tracking (~`43 ms`).
- **RAM / VRAM:** Server process ~`850 MB` RSS reported with YOLOv8n + `buffalo_l` loaded (`docs/DEPLOYMENT.md:148`). VRAM **Not measured** (no CUDA run verified).
- **Safe profiling procedure (do NOT mutate code in this task):** In a future authorized profiling branch, stamp `performance.now()` on canvas encode → send binary frame ID header → `time.monotonic_ns()` on WS receive, decode, YOLO start/end, face start/end, weapon start/end, `_publish_frame`, WS send → `performance.now()` on `LiveViewer` receipt and `requestAnimationFrame` paint. Collect `N >= 200` frames per scenario (person only, person + knife, idle) and report `p50 / p95 / p99`.

---

## 25. Engineering time/effort estimates for the live-overlay feature

> **Assumptions:** Live face and weapon overlays **already exist** in `8f0244f` (`BrowserRelay.tsx`, `LiveViewer.tsx`, `MyCamera.tsx`, `WeaponStage`). The remaining engineering work covers: (a) diagnosing/fixing the `rotate_180` upright-knife regression, (b) optionally adding true frame-ID / frame-buffered synchronization so boxes do not lag behind the live `<video>`, and (c) verifying end-to-end with test media. Estimates are **ranges**, not guarantees.

| Work item | Estimated engineering time | Dependencies | Risk | Why this estimate |
| --- | ---: | --- | --- | --- |
| Root-cause confirmation (knife `rotate_180` + DB `interval=3` vs code `2` + sync offset) | `1–2 h` | Local weights & safe test images | Low | Mostly already evidenced; verify on user's camera angle without storing private photo |
| Backend result propagation (expose `supplement_model_name`/`orientation` in `weapon_status()`, fix supplement orientation strategy) | `2–4 h` | Decision on upright vs rotated pass (or env flag / dual-pass cost) | Medium | Running both upright and rotated adds ~`100–200 ms`/frame CPU unless budgeted |
| Frame synchronization (optional: send `frame_id` header with JPEG, echo in `FrameMeta`, render matched frame or keep low-latency local video) | `4–10 h` | Protocol change in `ws.py` + `BrowserRelay.tsx` + `camera_sources.py` | Medium-High | Biggest architectural choice: showing processed frame eliminates lag but feels choppy (~`4–7 fps`); keeping local `<video>` feels smooth but introduces box lag |
| Face overlay integration | `0–1 h` | Already implemented | Low | Maintenance/regression checks only |
| Weapon/object overlay integration | `0–2 h` | Already implemented | Low | Already renders orange boxes + dashed/solid + `ALERT` badge |
| Coordinate/mirroring correction | `1–2 h` | Already implemented (`computeVideoViewport`) | Low | Re-verify across portrait mobile, `cover` vs `contain`, DPR `1.5/2`, mirrored toggle |
| Unit / integration tests (upright + rotated knife, frame-ID correlation, `weapon_status`) | `2–4 h` | Safe test fixtures | Low | Extend `test_weapon_orientation.py`, `test_live_weapon_status.py` |
| Browser end-to-end verification (Playwright + fake camera + screenshots) | `2–4 h` | Chromium + `ffmpeg` | Medium | `scripts/test_live_weapon_camera.py` already exists as baseline |
| Regression review (full pytest + typecheck + build) | `1–2 h` | Clean CPU window (~5 min pytest) | Low | Windows RTSP test flakiness known |
| **Total range** | **`13–31 h` (~2–4 eng days)** *(or `5–11 h` if skipping frame-matched video buffering)* | Hardware/camera availability | **Largest uncertainty:** acceptable CPU latency vs multi-orientation knife recall and smooth-video vs exact-frame overlay trade-off | Existing pipeline reuse keeps scope small |

---

## 26. Testing and quality assurance

> **Note:** No tests were re-executed during this read-only documentation task. Test counts below were verified via AST scan (`backend/tests/*.py` = **193 test functions across 28 test modules**). Historical results include their exact date/commit/context.

| Test / script | What it verifies | Dependencies | Last known result | Can safely run now? | Gaps |
| --- | --- | --- | --- | --- | --- |
| `backend/tests/` (28 files, 193 tests; e.g. `test_weapons.py` 17, `test_weapon_orientation.py` 8, `test_weapon_pivot.py` 4, `test_weapon_scheduling.py` 7, `test_weapon_browser_sampling.py` 3, `test_live_weapon_status.py` 2, `test_open_prototype.py` 3, `test_auth.py` 12, `test_demo_access.py` 13, `test_check_config.py` 10, `test_persistence.py` 14, `test_event_writes.py` 9, `test_vision_integration.py` 10, etc.) | API, RBAC, open mode, migrations, encryption, `WeaponTracker`, pivot, scheduling, orientation math, browser sampling, real models | `pytest`, temp SQLite (`conftest.py` sets `REQUIRE_AUTH=true`); integration needs model weights | Reported `234 passed, 9 warnings in 269.84s` (Linux `8f0244f`, `pytest_weapon_release_2026-12-03.txt`; parametrized cases > 193 defs). Earlier Windows run on `8f0244f` (prior turn): 67 passed in 7 suites + 3 `browser_camera` passed in `349.88s` (`test_cameras.py` RTSP timeout known on Windows). | **Yes** (uses isolated temp SQLite; `-m "not integration"` is fast) | Does **not** test upright handheld kitchen knives on real webcam frames |
| `client`: `pnpm typecheck` / `pnpm build` | TypeScript strictness + Vite bundle | Node 22 + pnpm | Reported PASS (`3.45s` build on `8f0244f` in prior turn) | **Yes** (writes `client/dist`, skip in strict read-only) | No Vitest/Jest unit test suite configured in `client/package.json` |
| `scripts/check_color_tokens.py` | Guards undefined Tailwind color tokens | Python | Reported PASS (38 files, 0 unknown tokens in prior turn) | **Yes** (read-only) | Static check only |
| `scripts/test_live_weapon_camera.py` | Full Playwright `/camera` fake-cam knife positive + car negative + photo + video | Chromium, `ffmpeg`, bundled photos | Reported ALL PASS (`live_weapon_camera_2026-12-03.txt`) | **Yes** (isolated temp SQLite) | Uses `openimages_knife_4b00a3af.jpg` (scores high both upright & `rotate_180`) |
| `scripts/browser_camera_smoke.py` | `/live` browser camera relay + face recognition | Running server, Chromium, `ffmpeg` | Reported ALL PASS (`browser_camera_smoke.txt`, `2026-11-24`) | Needs isolated server | Tests pre-`/camera` `/live` flow |
| `scripts/e2e_register_and_recognise.py` | Webcam enroll → `/camera` live match → chunked upload | Running server, Chromium | Reported ALL PASS (`2026-11-28`, pre-`8f0244f`) | Needs isolated server | Writes/deletes test person on target |
| `scripts/weapon_eval.py` | OIV7 323 pos / 600 neg accuracy & CPU latency | Downloaded OIV7 cache | Reported (`weapon_model_eval_640.txt`, `2026-11-26`) | Only if cache present | Close-up photos only, not CCTV/webcam |
| `scripts/weapon_orientation_eval.py` | Natural vs 90°-CCW paired comparison (48 pos / 48 neg) | Downloaded OIV7 cache | Reported (`weapon_orientation_2026-12-03.json`) | Only if cache present | Paired rotations, not independent viewpoints; **did not test upright handheld kitchen knives** |
| `scripts/benchmark_weapon_relay.py` | Loopback 8 fps WS relay latency (750 ms & 2000 ms) | Loopback WS + temp SQLite | Reported (`weapon_relay_2026-12-03.json`) | Yes (isolated temp DB, slow) | Not hardware capture/paint latency |
| `scripts/live_analyze_check.py`, `ux_walkthrough.py`, `demo_access_smoke.py`, `container_smoke.py`, `rtsp_smoke.py`, `a11y_audit.py`, `capture_screenshots.py`, `smoke_api.py`, `verify_compose.sh`, `verify_native_install.sh`, `run_against_mysql.py`, `calibrate_threshold.py`, `gen_api_docs.py`, `New-RtvisMasterKey.ps1` | Specialized smoke, accessibility, MySQL/TiDB CI, key generation, API docs | Varies (Docker, MediaMTX, MySQL DSN, PowerShell) | Historical docs/evidence logs | Varies | Some mutate target DB if pointed at real server |

---

## 27. Deployment and operational procedures

- **Windows local development (PowerShell):** See [Section 33](#33-appendix-verified-commands-and-sanitized-example-payloads). Run from `backend/` using `.venv\Scripts\python.exe`; open `http://127.0.0.1:3000`.
- **Linux/native systemd (`docs/DEPLOYMENT.md:54-98`):** Python `3.11+` (`3.12` tested), Node `20+` (`22` tested), `libgomp1`, `libglib2.0-0`, `opencv-python-headless` (uninstall `opencv-python` after `pip install`), `SupplementaryGroups=video` for `/dev/video*`.
- **Docker single container (`Dockerfile:1-102`):** Multi-stage build (`node:22-bookworm-slim` → `python:3.12-slim-bookworm` with CPU-only PyTorch + pruned models). Runs as uid `10001` under `tini`, `REQUIRE_AUTH=true`, `ALLOW_GENERATED_KEYS=true` (honored only for local SQLite), `VOLUME ["/app/backend/data"]`, `HEALTHCHECK` on `/api/health`, `docker/entrypoint.sh` runs `check-config` → `migrate` → `bootstrap-admin` → optional `seed-demo` → single-worker `uvicorn --port ${PORT:-3000} --proxy-headers`. **Note:** `Dockerfile` downloads `yolov8n.pt`, `buffalo_l` (pruned), `yolov8s-oiv7.pt`, and `yolov8s.pt` (`cli.py:305-308` downloads `weapon_supplement_file` automatically!).
- **Docker Compose (`docker-compose.yml`):** `postgres:16-alpine` (`pgdata`) + `app` (`rtvis-data`), `ALLOW_GENERATED_KEYS="false"`, requires `POSTGRES_PASSWORD`, `SECRET_KEY`, `DATA_ENCRYPTION_KEY`.
- **Hosted platform / cloud deployment state (`TODO.md`, `docs/DEPLOYMENT.md:196-259`, `CONTEXT.md`):**
  - **Historical / unverified live status:** Linked Manus WebDev project (`rtvis-fzjarozz.manus.space`) was last reported serving older commit **`eaa8de2`**. Subsequent deployments (`868e332`, `92602e6`, `5a82d65`) were blocked at startup because `RTVIS_MASTER_KEY` in the remote secret store was shorter than 32 characters (`TODO.md`). **Current live cloud status is Unknown / not accessible** from this local read-only session.
- **One-worker constraint:** Mandatory across all deployment targets (see Section 7.2).
- **GPU enablement:** Swap `torch` to CUDA wheel and `onnxruntime` to `onnxruntime-gpu`; keep `INFERENCE_DEVICE=auto` or `cuda`. **Not tested on physical GPU hardware.**

---

## 28. Known limitations and licensing considerations

- **Small-object & viewpoint recall (`weapon_model_eval_640.txt`, `RELEASE_FACTS`):** At `640 px`, `conf=0.25`, `yolov8s-oiv7.pt` found `0/103` small objects (`<1%` frame area), `17/196` (`8.7%`) medium (`1–10%`), and `194/396` (`49.0%`) large (`>10%`). Close-up photo metrics do **not** represent CCTV or varied webcam viewpoints.
- **Upright handheld knife sensitivity (`8f0244f`):** `yolov8s-oiv7.pt` misses some vertical handheld kitchen knives; `yolov8s.pt` detects upright knives better than rotated-180° ones on the operator's tested screenshot (details in Section 29).
- **CPU latency & contention:** `_CPU_INFERENCE_LOCK` serializes YOLO + weapon CPU passes; adding `yolov8s.pt` raises weapon pass time from `~115 ms` median to **`~373 ms` median** (`2` CPUs).
- **Hardware & browser limits:** Physical USB webcams and physical CUDA GPUs have **not** been validated in recorded evidence. `getUserMedia` requires HTTPS or `localhost`/`127.0.0.1`.
- **Cross-camera identity:** Unknown people are never re-identified across cameras; movement history is strictly independent per-camera face matches against consented enrollees.
- **Synthetic accuracy caveats:** Face threshold `0.45` was calibrated on **fictional, AI-generated faces** (`Person A/B/C`) — not a real-world biometric accuracy claim (`docs/MODELS.md:166`).
- **Windows RTSP test timeout:** `test_cameras.py::test_stream_failure_and_reconnect_keep_api_responsive` timed out on Windows FFmpeg connecting to `127.0.0.1:1` (reported in prior Windows run).
- **Model & dataset licensing (`docs/MODELS.md:216-226`, `cli.py:302,340`):**
  - **Ultralytics YOLOv8 code & weights (`yolov8n.pt`, `yolov8s.pt`, `yolov8s-oiv7.pt`):** **AGPL-3.0** — commercial closed-source deployment requires an Ultralytics Enterprise license.
  - **InsightFace pretrained models (`buffalo_l`):** **Non-commercial research use only** (InsightFace Python library itself is MIT).
  - **Open Images V7:** Images **CC BY 2.0** (attribution required); annotations **CC BY 4.0**.
  - **ONNX Runtime / OpenCV / PyTorch:** MIT / Apache-2.0 / BSD.

---

## 29. Current bugs, unresolved questions and risks

### 29.1 Primary investigated symptom — held knife in `Use my Camera` (`/camera`)

**Operator symptom:** Face recognition works in `Use my Camera`, returning registered identity details, but a held knife-like object on the left side of the webcam frame is not reliably detected or shown with a bounding box.

**Stage-by-stage separation (`frame received → overlay draw`):**

| Pipeline stage | Status | Evidence / label |
| --- | --- | --- |
| Screenshot file present locally? | **Yes** | `C:/Users/TNEX/.gemini/antigravity/brain/49bedfd5-b772-4891-ad09-0ddbd36257f6/.user_uploaded/media_1796046627530_03710a56.jpg` (not copied into repo; not embedded here). Visually shows a person centered facing camera holding a serrated silver knife with red/orange collar vertically on the left side. |
| Browser frames received by `MYCAM-*`? | **Reported yes** | Local DB holds `MYCAM-*` camera & prior live `weapon_detected` events (`8 knife, 2 handgun` across earlier runs); operator reported frames ingesting with no weapon alert during one session. |
| Weapon inference executed? | **Unknown for that exact past session** (no per-frame log persisted) | `WeaponStage` logs only errors and confirmed alerts, not negative predictions. |
| Raw prediction — `yolov8s-oiv7.pt` (upright) | **0 detections (`[]`)** down to `conf=0.001` | **Reported from prior-turn local diagnostic** on `media_1796046627530_03710a56.jpg` (not re-run in this read-only doc task). |
| Raw prediction — `yolov8s.pt` (upright `"none"`) | **`knife` at `0.8280`** (`[55.0, 227.5, 157.5, 472.3]`) | **Reported from prior-turn local diagnostic** (above `0.35` supplement floor!). |
| Raw prediction — `yolov8s.pt` (`rotate_180`, **`8f0244f` default!**) | **0 detections (`[]`)** down to `conf=0.01` | **Reported from prior-turn local diagnostic** — directly explains why Manus's `8f0244f` commit regressed upright held-knife detection (`weapons.py:176`). |
| Raw prediction — `yolov8s.pt` (`rotate_ccw` 90° / `rotate_cw` 270°) | `0.2662` (below `0.35` floor) / `0.0221` | **Reported from prior-turn local diagnostic**. |
| Confidence / class filter | **Not the culprit for `yolov8s-oiv7` upright or `yolov8s` `rotate_180`** (both returned `[]` even at `0.001–0.01`); **would** drop `rotate_ccw` (`0.2662 < 0.35`). `"knife"` is enabled in both code and DB. | Verified in `settings_store.py`, DB read, and prior diagnostic. |
| Confirmation & persistence | Requires `weapon_min_hits=2`, `max_gap=2`, `cooldown=30 s`. Also local DB has `weapon_frame_interval=3` (code default `2`). | Verified in `weapon_stage.py`, `backend/data/rtvis.db`. |
| Transport & frontend overlay | **Already implemented** (`BrowserRelay.tsx` + headless `LiveViewer.tsx` + `LiveWeaponPanel.tsx`). | Verified in source; works on `openimages_knife_4b00a3af.jpg` (`live_weapon_camera_2026-12-03.txt`). |
| Frame synchronization | **Gap verified:** local `<video>` renders frame *T*, overlay draws `FrameMeta` from delayed processed frame *T - lag* (no frame ID on ingest). | Verified in `BrowserRelay.tsx:187-205`, `ws.py:101-131`. |

### 29.2 Full open issue & risk register

| ID | Issue / Risk | Severity | Evidence | Status |
| --- | --- | --- | --- | --- |
| BUG-01 | `WeaponDetector.__init__` defaults to `supplement_orientation="rotate_180"` (`8f0244f`), causing `yolov8s.pt` to miss the upright held knife (`0.8280` upright → `[]` at 180°) | **High** | `weapons.py:176` + prior screenshot diagnostic | Open (not modified per read-only scope) |
| BUG-02 | `LiveViewer` headless mode on `/camera` paints delayed `FrameMeta` onto live local `<video>` with no frame-ID correlation (boxes drift during motion) | **Medium** | `BrowserRelay.tsx:187-205`, `MyCamera.tsx:287` | Open |
| BUG-03 | Local `backend/data/rtvis.db` retains `weapon_frame_interval = 3` (pre-`8f0244f`), whereas code default is `2` | **Low-Medium** | SQLite `system_settings` vs `settings_store.py:222` | Open |
| BUG-04 | `VISION.weapon_status()` omits `supplement_model_name`, `supplement_min_conf`, and `supplement_orientation`, hiding active supplement state from `/settings?tab=system` | **Low** | `registry.py:137-163` | Open |
| BUG-05 | `headless` `LiveViewer` on `/camera` still forces server to JPEG-encode (`960 px`, q=`72`) and transmit binary frames that the browser immediately discards | **Low** | `camera_manager.py:623-627`, `ws.py:94-95`, `LiveViewer.tsx:331-334` | Open (wasted CPU/bandwidth) |
| BUG-06 | `BrowserRelay.tsx` WS ingest has no auto-reconnect on transient network drops | **Low** | `BrowserRelay.tsx:180-184` | Open |
| BUG-07 | Remote hosted deployment (`rtvis-fzjarozz.manus.space`) blocked / stale at `eaa8de2` due to short `RTVIS_MASTER_KEY` secret | **High (if hosting)** | `TODO.md`, `CONTEXT.md` (current status Unknown) | Open externally |
| RISK-01 | `REQUIRE_AUTH=false` default exposes full admin control without login if mistakenly bound to `0.0.0.0` or exposed publicly | **High (deployment)** | `config.py:67`, `deps.py:64-65` | Mitigated in `Dockerfile:52` (`REQUIRE_AUTH=true`) |
| RISK-02 | `AGPL-3.0` (Ultralytics) + non-commercial research license (`buffalo_l`) restrict commercial closed-source distribution | **Legal** | `docs/MODELS.md:216-226` | Open for production |
| RISK-03 | Doc drift in `CONTEXT.md`, `RELEASE_FACTS`, `PRIVACY_SECURITY.md`, `main.py` OpenAPI description | **Low** | Section 1 drift table | Open |
| Q-01 | Should `weapon_supplement_orientation` become upright (`"none"`), configurable via env/setting, or dual-pass (upright + 180°)? | Open question | Trade-off: upright recall vs rotated recall vs `+115–200 ms` CPU | Pending owner decision |
| Q-02 | Should `/camera` keep smooth live local `<video>` (low latency, minor box lag) or switch to backend-processed frames / buffered replay (exact alignment, lower FPS)? | Open question | `BrowserRelay.tsx` vs `LiveViewer.tsx` | Pending owner decision |
| Q-03 | What exact per-frame latency occurs on the operator's Windows machine (CPU model, RAM, webcam resolution, whether `yolov8s.pt` is causing frame drops)? | Unknown | Not measured on operator hardware | Pending profiling |

---

## 30. Recommended next steps and implementation options

> **Recommendations only — none executed.** Ranked by evidence strength and minimal diff size:

1. **Option 1 (Smallest targeted fix for the held-knife symptom):** Change `supplement_orientation` in `backend/app/vision/weapons.py:176` from `"rotate_180"` back to `"none"` (or expose `WEAPON_SUPPLEMENT_ORIENTATION` env setting defaulting to `"none"`). Optionally expose `supplement_model_name` & `supplement_orientation` in `VISION.weapon_status()` (`registry.py:137-163`), and update local DB `weapon_frame_interval` from `3` to `2` via `/settings`. *Trade-off:* Restores `0.8280` upright detection on the operator's screenshot without adding a 3rd neural pass, while losing the modest `+4/108` rotated-annotation gain reported in `weapon_orientation_2026-12-03.json`.
2. **Option 2 (Dual-orientation supplement, higher CPU):** Run `yolov8s.pt` upright when a frame is negative or alternate upright/`rotate_180` across consecutive frames (`offer_index % 2`). *Trade-off:* Covers both orientations without doubling steady-state CPU cost on alternating frames, though confirmation takes 1 extra frame if only one orientation detects the knife.
3. **Option 3 (Optional stream optimization & true frame sync):** Add `?meta_only=1` on `/ws/cameras/{id}/stream` for `headless` `LiveViewer` to stop encoding/sending discarded `960 px` JPEGs during `/camera`. If exact pixel-locked overlays are required during rapid movement, add a `uint32` `frame_id` prefix on `/ingest` JPEG frames, echo it in `FrameMeta`, and either draw matched frames from a short client ring buffer or display the backend-processed stream directly (accepting `4–7 fps` CPU smoothness).
4. **Separate non-code ops step:** Fix the remote `RTVIS_MASTER_KEY` secret (≥32 chars using `scripts/New-RtvisMasterKey.ps1`) only on a **new/empty** target DB (or restore the original key if encrypted data exists) before re-publishing the hosted deployment.

---

## 31. Glossary of project-specific terms

| Term | Meaning in RTVIS |
| --- | --- |
| **Open prototype mode** | `REQUIRE_AUTH=false` (local default); skips login/RBAC and binds all requests/WS to built-in `"local"` admin (`bootstrap.py`). |
| **`MYCAM-XXXXXX`** | Personal browser camera code derived from `sha256(user.id)[:6].upper()` via `POST /api/cameras/personal`. |
| **`track_key` / `track_id`** | Camera- and run-scoped identifier `{camera_code}:{run_id}:{id}` (or `:w{n}` for weapons). Never globally unique across cameras/restarts. |
| **Provisional vs Confirmed (weapon)** | Provisional = `hits=1` (`confirmed=false`, dashed orange box, visual only). Confirmed = `hits>=weapon_min_hits` (min `2`, solid orange box; persists `weapon_detected` if outside `30 s` cooldown). |
| **`_neighbor` capture** | One extra frame saved inside `WeaponStage` (`0.03–0.5 s` after the working frame) and given its own inference **only** if the working frame produces a new `first_hit`. |
| **`_knife_pivot`** | Narrow geometry rule in `weapons.py` matching a lone turning knife whose axis-aligned box flips between horizontal and vertical around nearly the same center. |
| **COCO fallback (`reduced_coverage`)** | Using `yolov8n.pt` (only `knife`, `scissors`, `baseball bat` — no firearms) when `yolov8s-oiv7.pt` is missing. |
| **Knife supplement** | Optional `yolov8s.pt` COCO model run alongside `yolov8s-oiv7.pt` strictly for class `knife` (never `kitchen knife`). |
| **`stored_files`** | DB table storing Fernet-encrypted `evidence`, `report`, and `system` (key canary) blobs in `2 MiB` chunks. |
| **Key canary** | Small encrypted marker in `stored_files` (`kind="system"`) checked at startup to prevent silent key rotation. |
| **`DEMO` / `LIVE`** | `source_mode="demo"` = procedural scripted output (`DemoScene`, not a model); `source_mode="live"` = real CV model inference. |
| **Headless `LiveViewer`** | `<LiveViewer headless />` on `/camera` — connects to `/ws/cameras/{id}/stream` for `FrameMeta` while discarding JPEG bytes so `BrowserRelay` draws overlays over the live local `<video>`. |

---

## 32. Source index: important files, classes, functions, routes and tests

| Path | Key symbols / line ranges |
| --- | --- |
| `backend/app/main.py` | `create_app` (135–170), `lifespan` (72–104), `_bootstrap` (33–58), `_preload_models` (61–69), `_mount_frontend` (173–196) |
| `backend/app/config.py` | `Settings` (17–228), `require_auth` (67), `weapon_supplement_path` (98), `resolved_database_url` (163–196) |
| `backend/app/security.py` | `hash_password` (45–55), `derive_key` (124–140), `get_fernet` (171–181), `hash_token` (216–217), `mask_source_uri` (225–246), `redact_text` (249–251) |
| `backend/app/bootstrap.py` | `verify_encryption_key` (190–222), `discard_initial_password` (225–241) |
| `backend/app/deps.py` | `get_auth` (55–68), `require_role` (76–90), `forbid_demo_session` (93–101), `TicketStore` (114–143) |
| `backend/app/settings_store.py` | `DEFAULT_OBJECT_CLASSES` (22–31), `SPECS` (78–272), `weapon_frame_interval` (217–225), `ensure_defaults` (307–313) |
| `backend/app/api/ws.py` | `_authenticate` (29–42), `events_ws` (45–64), `camera_stream` (67–98), `browser_ingest` (101–131) |
| `backend/app/api/cameras.py` | `personal_camera` (160–200), `start_camera` (367–385), `stop_camera` (388–399) |
| `backend/app/api/events.py` | `weapon_summary` (104–125), `review_event` (174–203), `event_evidence` (206–214) |
| `backend/app/services/camera_sources.py` | `OpenCVSource` (57–150), `BrowserRelaySource.wait_latest` (178–215), `DemoSource` (230–250) |
| `backend/app/services/camera_manager.py` | `MAX_FACES_PER_FRAME`/`STREAM_MAX_WIDTH` (39–40), `_browser_weapon_loop` (345–393), `_frame_time` (446–477), `_process_frame` (479–538), `_direct_face_overlays` (549–586), `_publish_frame` (613–652), `CameraManager` (655–735) |
| `backend/app/services/weapon_stage.py` | `WeaponStage` (35–442), `current_overlay` (143–152), `drain` (165–180), `submit` (202–302), `_loop` (314–364), `_apply` (394–426) |
| `backend/app/services/event_service.py` | `TraceLogger.submit` (85–105), `handle_weapons` (173–223), `heartbeat` (225–252), `_apply` (426–608) |
| `backend/app/services/evidence.py` | `save_evidence` (47–74), `save_context_evidence` (77–115), `EventBus` (143–198) |
| `backend/app/services/blobstore.py` | `CHUNK_BYTES` (25), `put`/`get`/`exists`/`remove`/`usage` (58–109) |
| `backend/app/vision/weapons.py` | `CATALOGUE` (51–67), `OIV7_WEIGHTS` (72–84), `_inverse_rotate_180_box` (135–139), `WeaponDetector` (160–336), `_knife_pivot` (372–389), `WeaponTracker` (392–545) |
| `backend/app/vision/face.py` | `FaceAnalyzer` (37–208), `enrollment_quality` (160–208), `FaceMatcher` (219–263) |
| `backend/app/vision/tracker.py` | `TrackManager` (61–323), `face_box_refresh_candidates` (190–204), `overlay` (285–322) |
| `backend/app/vision/registry.py` | `VisionRegistry` (23–245), `weapon_detector` (88–130), `weapon_status` (137–163), `reload_templates` (177–204) |
| `backend/app/vision/types.py` | `_CPU_INFERENCE_LOCK` / `cpu_inference_context` (13–24), `enhance_low_light` (85–94), `person_head_crop` (113–121) |
| `client/src/pages/MyCamera.tsx` | `PersonRow`, `InView`, `RecentRecognitions`, `MyCameraPage` (1–323) |
| `client/src/components/BrowserRelay.tsx` | `SEND_FPS`/`STALE_OVERLAY_MS` (10–11), `paintOverlay` (73–93), `start` (148–216), `<canvas data-testid="camera-overlay-canvas">` (289–294) |
| `client/src/components/LiveViewer.tsx` | `COLORS` (8–15), `computeVideoViewport` (41–77), `mapNormalizedBox` (79–91), `drawOverlay` (148–201), `LiveViewer` headless branch (331–334) |
| `client/src/components/LiveWeaponPanel.tsx` | `LiveWeaponPanel` (1–47) |
| `backend/tests/test_weapon_*.py`, `test_weapons.py`, `test_live_weapon_status.py` | Weapon tracker, orientation math, pivot, scheduling, browser sampling, WS cursor reset |
| `scripts/test_live_weapon_camera.py`, `benchmark_weapon_relay.py`, `weapon_orientation_eval.py`, `weapon_eval.py`, `New-RtvisMasterKey.ps1` | Verification, benchmarks, evaluations, and Windows key recovery helper |

---

## 33. Appendix: verified commands and sanitized example payloads

### 33.1 Documented operational commands (do NOT execute mutating commands without intent)

**Windows PowerShell — run backend locally:**
```powershell
cd backend
$env:RTVIS_ENV = "development"
$env:PRELOAD_MODELS = "true"
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 3000
```

**Windows PowerShell — frontend build / typecheck (`client/`):**
```powershell
cd client
pnpm install --frozen-lockfile
pnpm typecheck
pnpm build
```

**Windows PowerShell — backend tests & CLI:**
```powershell
cd backend
$env:RTVIS_ENV = "testing"
.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider -m "not integration"
.venv\Scripts\python.exe -m app.cli check-config
.venv\Scripts\python.exe -m app.cli migrate
.venv\Scripts\python.exe -m app.cli check-models
```

**Docker / Compose:**
```bash
docker build -t rtvis .
docker run -d --name rtvis -p 3000:3000 -v rtvis-data:/app/backend/data rtvis
docker compose up -d --build
```

### 33.2 Sanitized example payloads (derived directly from serializers/handlers)

**`FrameMeta` on `WS /ws/cameras/{id}/stream` (illustrative, synthetic values matching `camera_manager.py:622-652`, `tracker.py:285-322`, `weapons.py:525-545`):**
```json
{
  "type": "frame",
  "seq": 42,
  "camera_id": "00000000-0000-0000-0000-000000000001",
  "camera_code": "MYCAM-EXAMPLE",
  "mode": "live",
  "timestamp": "2026-12-23T14:30:00.123456+00:00",
  "width": 1280,
  "height": 720,
  "fps": 6.4,
  "latency_ms": 142.5,
  "frames_processed": 42,
  "active_tracks": 1,
  "threshold": 0.45,
  "detections": [
    {
      "class": "person",
      "confidence": 0.912,
      "bbox": [0.3125, 0.25, 0.6875, 0.99],
      "track_id": "MYCAM-EXAMPLE:a1b2c3:1",
      "track_number": 1,
      "confirmed": true,
      "identity_status": "matched",
      "identity": {
        "person_id": "00000000-0000-0000-0000-000000000099",
        "name": "Synthetic Person A",
        "roll_number": "SYN-A001",
        "similarity": 0.873
      },
      "face_bbox": [0.4219, 0.3194, 0.5781, 0.6111]
    },
    {
      "kind": "weapon",
      "class": "knife",
      "label": "Knife",
      "family": "bladed",
      "confidence": 0.828,
      "bbox": [0.043, 0.316, 0.123, 0.656],
      "track_id": "MYCAM-EXAMPLE:a1b2c3:w1",
      "track_number": 1,
      "confirmed": false,
      "alerted": false,
      "hits": 1
    }
  ],
  "weapon": {
    "state": "ready",
    "message": null,
    "frames_analysed": 14,
    "frames_dropped": 2,
    "frames_submitted": 16,
    "fast_followups": 1,
    "alerts": 0,
    "last_inference_ms": 371.2
  },
  "progress": null
}
```

**`weapon_detected` event on `GET /api/events` & `WS /ws/events` (illustrative, matching `event_service.py:193-223`, `serializers.py:21-57`):**
```json
{
  "id": "00000000-0000-0000-0000-000000000101",
  "camera_id": "00000000-0000-0000-0000-000000000001",
  "event_type": "weapon_detected",
  "track_id": "MYCAM-EXAMPLE:a1b2c3:w1",
  "tracking_session_id": null,
  "sighting_id": null,
  "person_id": null,
  "detection_class": "knife",
  "detection_confidence": 0.8935,
  "bbox": [55.0, 227.5, 157.5, 472.3],
  "source_mode": "live",
  "has_evidence": true,
  "human_review_status": "unreviewed",
  "metadata": {
    "label": "Knife",
    "family": "bladed",
    "model": "yolov8s-oiv7.pt",
    "model_source": "oiv7",
    "confidence_threshold": 0.25,
    "hits": 2,
    "min_hits": 2,
    "seconds_to_confirm": 0.62,
    "frame_size": [1280, 720],
    "evidence_box": [0.35, 0.24, 0.65, 0.76],
    "advisory": "Possible weapon-class object detected by AI. This is not a determination about any person; a human must verify the evidence before any action."
  }
}
```

**`WS /ws/cameras/{id}/ingest` server ACK:** `{"type":"ack","frames":10,"analysed":7}`  
**`GET /api/health`:** `{"status":"ok","database":"ok"}`

---

### Consistency Audit Sign-off (Section 14 Checklist)

1. **Diagrams match code:** All 8 Mermaid diagrams (`System context`, `Startup/lifespan`, `Browser-camera ingest`, `Face enroll/recognition`, `Weapon detection/confirmation`, `Unified frame-to-overlay` [with `GAP` labelled], `Event review/reporting`, `Core DB ER`) reflect inspected code at `8f0244f`.
2. **Routes & payloads verified:** Every route in Section 13 matches `backend/app/api/*.py` & `main.py`; WS payloads match `api/ws.py`, `camera_manager.py`, `tracker.py`, `weapons.py`, `event_service.py`, `serializers.py`.
3. **Model vocab vs active classes separated:** Explicitly distinguishes 601 OIV7 / 80 COCO classes vs 14 `CATALOGUE` classes vs 9 default-enabled classes vs 5 opt-in tool classes (Section 19.2).
4. **Configured vs measured vs estimated timings separated:** Distinct columns and Section 25 range table.
5. **Visual rendering status explicit:** Verified live overlays ARE implemented in `8f0244f`, with exact sync gap & `rotate_180` knife regression clearly documented.
6. **Evidence labels applied:** Every claim distinguishes `Verified`, `Reported`, `Inferred`, `Not implemented`, `Unknown / not accessible`.
7. **Secrets & PII check:** Zero keys, tokens, passwords, DSNs, emails, real enrolled names, roll numbers, embeddings, or private imagery included.
8. **Read-only compliance:** Verified via `git status` below — only `docs/RTVIS_COMPLETE_PROJECT_CONTEXT.md` created.
