# RTVIS: Real-Time Visual Intelligence System

RTVIS is a self-hosted campus/site monitoring system that runs **real computer-vision models** on live or recorded video. It detects people and objects with **YOLOv8**, follows them across frames with **ByteTrack**, and recognizes **pre-enrolled, authorized** individuals with **InsightFace (SCRFD + ArcFace on ONNX Runtime)**. Every sighting is stored with a timestamp, camera, track ID and the model's actual confidence. Operators can search by name or roll number, follow a person's movement history, review evidence and export CSV/PDF reports. Administrators control enrollment, consent records, cameras, thresholds, retention, accounts and the audit trail.

The application is a React + TypeScript single-page app served by a FastAPI backend (REST + WebSockets), backed by SQLite or PostgreSQL through SQLAlchemy and Alembic.

> **Status:** working software, validated end-to-end on CPU. The automated suite runs the real YOLOv8/ByteTrack/InsightFace models against bundled sample videos. The Docker image has been exercised against both SQLite and PostgreSQL 16. Measured results and the feature status table (implemented & tested / not tested / partial / blocked) are in [`docs/TEST_RESULTS.md`](docs/TEST_RESULTS.md).

![Main dashboard](docs/screenshots/02-dashboard.png)

| Live monitoring (real YOLOv8 + InsightFace output) | Search & trace by roll number |
| --- | --- |
| ![Live monitoring](docs/screenshots/03-live-monitoring.png) | ![Search and trace](docs/screenshots/07-search-trace.png) |

## What it does

| Module | Capabilities |
| --- | --- |
| **A. Auth & dashboard** | Username/password sign-in (scrypt hashes), revocable server-side sessions with sliding expiry, login rate limiting, three roles (admin / operator / viewer), protected routes. Dashboard shows registered people, active cameras, detections, recent sightings, hourly activity, per-camera FPS/latency and a **LIVE vs DEMO** indicator. |
| **B. Live monitoring** | Webcam, RTSP/HTTP stream, uploaded video and **browser-camera relay** sources. Continuous processing in a worker thread per camera; annotated stream with boxes, class, confidence, track ID and identity; live event feed over WebSockets; start/stop/reconnect; connection test; global kill switch. |
| **C. Face recognition** | Admin-only registration (name, roll number, department, email, notes), notice + consent reference required before enrollment, multiple images with quality checks (single face, minimum size, detector score). 512-d ArcFace templates are **encrypted at rest** (Fernet). Cosine-similarity matching with an admin-tunable threshold; anything below it is shown as **Unknown**. Low-light enhancement (CLAHE + gamma) for dark frames. |
| **D. Tracking** | ByteTrack IDs, confirmed after N frames; entry/exit events; grace period for temporary occlusion; identity attached only after a confident match and cached per track; class changes close a track. |
| **E. Sightings** | Name, roll number, camera, start/end time, duration, detection and face-match confidence, track ID, source mode (`live`/`demo`), encrypted evidence thumbnail and human-review status. |
| **F. Search & trace** | Search by name, roll number, date range, camera, event type and known/unknown; chronological, paginated results with thumbnails; per-person timeline and **camera sequence view**; CSV export. Cross-camera identity is shown only as separate per-camera face matches. No re-identification or location claims are made. |
| **G. Reports** | Date range, person and camera filters, objects/unknown toggles, live/demo scope; summary statistics; **PDF** (criteria, generation time, human-review disclaimer) and **CSV** download. |
| **H. Settings** | People and camera management, recognition/detection thresholds, frame skip, FPS cap, tracking timings, object classes, evidence storage, **retention** (with manual purge), system status and redacted logs, administrators and the **audit log**. |

**Demo mode** (`DEMO_MODE=true`) seeds synthetic records and a synthetic camera. Every row carries `source_mode=demo` and the UI shows a **DEMO** badge, so simulated data is never presented as model output. Real pipeline output is always `source_mode=live`.

### Explore without signing in

The sign-in page offers **Explore the demo without signing in** with Admin, Operator and Viewer choices whenever demo access is enabled. A demo session uses normal server-side role enforcement, is marked **DEMO SESSION**, and cannot create, edit, delete or reset user accounts/passwords. Use the top-bar **Viewing as** control to switch roles, or **Exit demo** to end the session. First-time users see a short tour; reopen it from **Tour** or visit **Guide** for page-by-page instructions, demo exercises and test commands.

`DEMO_ACCESS` defaults on in development/testing and off in production. Set `DEMO_ACCESS=false` to disable it everywhere, or explicitly `DEMO_ACCESS=true` to enable it in production (the server logs a security warning; do this only on an isolated demo instance). This is separate from `DEMO_MODE`, which controls the labelled synthetic camera/data. The one-click demo access does not replace the real admin login or load the real-model sample pipeline.

## Architecture

![Architecture](docs/diagrams/architecture.png)

The architecture, per-frame pipeline, threading model, WebSocket protocol and security design are described in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## Quick start

### Option 1: single container (SQLite, models baked in)

```bash
docker build -t rtvis .
docker run --name rtvis -p 3000:3000 -v rtvis-data:/app/backend/data rtvis
docker logs rtvis 2>&1 | grep -A4 "first start"      # one-time generated admin password
```

Open <http://localhost:3000>. To explore without an account, choose Admin, Operator or Viewer under **Explore the demo without signing in**. For full, persistent administration, sign in as `admin` with the printed password, then change it under **Settings → My account** (the stored initial-password file is deleted on change). The image is about 3.2 GB: CPU-only PyTorch plus the pruned InsightFace pack (189 MB of models). The secret and encryption keys are generated once into the data volume (`ALLOW_GENERATED_KEYS=true` applies only to the bundled SQLite file).

### Option 2: Docker Compose (PostgreSQL 16)

```bash
cp .env.example .env
# fill SECRET_KEY, DATA_ENCRYPTION_KEY and POSTGRES_PASSWORD (generation commands are in .env.example)
docker compose up --build
docker compose logs app | grep -A4 "first start"
```

With PostgreSQL, the keys **must** come from the environment. The app refuses to start without them, because generated keys could be lost independently of the database. See [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md).

### Option 3: native (Linux/macOS, Python 3.11+ and Node 20+)

```bash
# Backend
cd backend
python3 -m venv .venv && . .venv/bin/activate
pip install --extra-index-url https://download.pytorch.org/whl/cpu -r requirements-dev.txt
pip uninstall -y opencv-python && pip install --force-reinstall --no-deps opencv-python-headless
python -m app.cli migrate                 # create/upgrade the database (Alembic)
python -m app.cli download-models --prune # YOLOv8n + InsightFace buffalo_l from official sources
python -m app.cli bootstrap-admin         # creates 'admin' and prints a generated password once

# Frontend (built once; the backend serves client/dist on the same origin)
cd ../client && pnpm install && pnpm build

# Run
cd ../backend && uvicorn app.main:app --host 127.0.0.1 --port 3000
```

For frontend development with hot reload, run the backend on port 8000 and `pnpm dev` in `client/` (Vite on :5173 proxies `/api` and `/ws`).

### Load the sample environment

```bash
RTVIS_ADMIN_PASSWORD='<admin password>' python scripts/setup_sample_env.py --base http://127.0.0.1:3000 [--with-demo-data]
```

This enrolls two **fictional, AI-generated** people (`SYN-A001`, `SYN-B001`) through the real enrollment API and registers two recorded-video cameras (`SAMPLE-WALK`, `SAMPLE-PEDS`) plus a browser-camera entry (`BROWSER-01`). Then open **Live monitoring**, start `SAMPLE-WALK` and watch the real pipeline recognize A and B and report person C as **Unknown**. The full walkthrough is in [`docs/DEMO_WORKFLOW.md`](docs/DEMO_WORKFLOW.md).

## Configuration

All configuration is via environment variables or a `.env` file; [`.env.example`](.env.example) documents every variable. The most important ones:

| Variable | Default | Purpose |
| --- | --- | --- |
| `RTVIS_ENV` | `development` | `production` enforces externally supplied keys and disables generated secrets (except bundled SQLite with `ALLOW_GENERATED_KEYS=true`). |
| `DATABASE_URL` | `sqlite:///./data/rtvis.db` | Any SQLAlchemy URL; `postgresql://…` uses psycopg 3. |
| `SECRET_KEY`, `DATA_ENCRYPTION_KEY` | generated in development | Session signing and Fernet encryption of templates, RTSP URLs and evidence. |
| `BOOTSTRAP_ADMIN_USERNAME/PASSWORD` | empty | Optional first administrator; no default account exists. |
| `DEMO_MODE` | `true` (image: `false`) | Allows the labelled synthetic demo generator and seed data. |
| `DEMO_ACCESS` | unset (on outside production; off in production) | Enables password-free demo Admin/Operator/Viewer sessions. Explicit production enablement logs a warning. |
| `ENABLE_VISION`, `PRELOAD_MODELS` | `true`, `false` | Load YOLOv8 + InsightFace; preload at startup instead of on first camera start. |
| `FACE_RECOGNITION_THRESHOLD` | `0.45` | Initial cosine-similarity threshold (admins tune it in Settings). |
| `ACCESS_TOKEN_MINUTES` | `30` | Sliding inactivity timeout of a session. |
| `RETENTION_DAYS` | `30` | Initial retention for events, sightings and evidence. |

Runtime processing parameters (thresholds, frame skip, FPS cap, tracking timings, object classes, evidence storage, retention, kill switch) are stored in the database. Administrators edit them under **Settings → Processing**, and every change is audited.

## Models

`python -m app.cli download-models` fetches `yolov8n.pt` from the Ultralytics release assets and `buffalo_l` from the InsightFace model zoo. `--prune` keeps only the two ONNX files actually loaded (`det_10g.onnx`, `w600k_r50.onnx`). `python -m app.cli check-models` verifies them, and **Settings → System → Load models** validates them from the UI. Model choices, the threshold calibration (0.45 instead of the pack's 0.75, with measured evidence), GPU notes and licences are in [`docs/MODELS.md`](docs/MODELS.md).

## Tests

```bash
cd backend
RTVIS_ENV=testing .venv/bin/python -m pytest -v -p no:cacheprovider  # full suite, including real-model tests and demo-access tests
RTVIS_ENV=testing .venv/bin/python -m pytest -q -m "not integration"   # fast subset without model inference
cd ../client && pnpm typecheck && pnpm build
```

Against a running instance or container:

```bash
RTVIS_ADMIN_PASSWORD=… python scripts/setup_sample_env.py --base http://127.0.0.1:3000
RTVIS_ADMIN_PASSWORD=… python scripts/container_smoke.py --base http://127.0.0.1:3000 --seconds 40
python scripts/demo_access_smoke.py --base http://127.0.0.1:3000                       # no-password demo entry, tour, role switch and exit
RTVIS_ADMIN_PASSWORD=… python scripts/capture_screenshots.py --base http://127.0.0.1:3000   # UI smoke + screenshots
RTVIS_ADMIN_PASSWORD=… python scripts/browser_camera_smoke.py --base http://127.0.0.1:3000  # browser camera via Chromium fake capture
RTVIS_ADMIN_PASSWORD=… python scripts/a11y_audit.py --base http://127.0.0.1:3000           # axe-core WCAG 2.0/2.1 A+AA audit of every page
# RTSP: start MediaMTX with scripts/mediamtx-test.yml (see the script docstring), then
RTVIS_ADMIN_PASSWORD=… backend/.venv/bin/python scripts/rtsp_smoke.py --base http://127.0.0.1:3000 --seconds 30
scripts/verify_native_install.sh      # clean copy -> README Option 3 install -> end-to-end smoke
scripts/verify_compose.sh             # README Option 2 (Docker Compose + PostgreSQL) -> smoke -> restart persistence
```

Results, raw logs and the acceptance checklist are in [`docs/TEST_RESULTS.md`](docs/TEST_RESULTS.md) and [`docs/evidence/`](docs/evidence/).

## Project structure

```
backend/
  app/
    api/            REST routers (auth, people, cameras, events/sightings/trace, reports, admin) + WebSockets
    services/       camera manager & sources, event logging, queries, reports, evidence, retention, seed
    vision/         YOLOv8 detector, InsightFace analyzer/matcher, track manager, model registry, demo generator
    models.py       SQLAlchemy models (12 tables)    schemas.py   Pydantic API schemas
    security.py     hashing, tokens, Fernet          audit.py     audit trail
    config.py       environment settings             settings_store.py  admin-tunable runtime settings
    cli.py          migrate, bootstrap-admin, create-admin, reset-password, download-models, seed-demo, …
  alembic/          migrations                      tests/       pytest suite (unit, API, real-model integration)
client/
  src/pages/        the 10 application pages        src/components/  layout, live viewer, browser relay, charts, UI kit
  src/lib, auth/, realtime/   API client, session handling, WebSocket hooks
data/samples/       fictional face images, sample videos, people CSV template (see data/samples/README.md)
docker/             container entrypoint            Dockerfile, docker-compose.yml, .env.example
scripts/            sample setup, smoke tests, screenshots, API doc generator, sample-video builder
docs/               architecture, API, database, models, privacy, deployment, troubleshooting, demo, test results
```

## Documentation

| Document | Contents |
| --- | --- |
| [ARCHITECTURE.md](docs/ARCHITECTURE.md) | Components, data flow, pipeline, threading, WebSocket protocol, security design |
| [API.md](docs/API.md) / [API_ENDPOINTS.md](docs/API_ENDPOINTS.md) | Conventions and examples / generated reference of all REST and WebSocket endpoints |
| [DATABASE.md](docs/DATABASE.md) | Schema, relationships, migrations, PostgreSQL |
| [MODELS.md](docs/MODELS.md) | Model download, configuration, calibration, performance, licences |
| [PRIVACY_SECURITY.md](docs/PRIVACY_SECURITY.md) | Consent, RBAC, encryption, retention, audit, responsible-use rules |
| [DEPLOYMENT.md](docs/DEPLOYMENT.md) | Docker, Compose, native service, keys, scaling, backups |
| [DEMO_WORKFLOW.md](docs/DEMO_WORKFLOW.md) | Step-by-step walkthrough with screenshots |
| [In-app usage guide](client/src/pages/Guide.tsx) | Page guide, role matrix, safe demo exercises and test commands |
| [TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | Common problems and fixes |
| [TEST_RESULTS.md](docs/TEST_RESULTS.md) | Automated and manual test results, acceptance checklist, feature status |
| [SAMPLE_DATA.md](docs/SAMPLE_DATA.md) | Provenance of sample images and videos |

## Limitations

- **CPU only in the reference environment.** Measured throughput is about 7–10 processed frames/s per camera at 83–128 ms per frame (YOLOv8n + face analysis on a 6-vCPU container). Several simultaneous cameras share the CPU. A CUDA GPU with `onnxruntime-gpu` and a CUDA PyTorch build is the scaling path ([MODELS.md](docs/MODELS.md)).
- **No physical USB webcam or CCTV hardware was available during validation.** RTSP was tested end-to-end against a local MediaMTX server (credential masking, wrong-password failure, stream loss, automatic reconnect, recognition: [rtsp_smoke.txt](docs/evidence/rtsp_smoke.txt)), and the browser camera was tested through the real UI in Chromium with its fake capture device playing the sample video ([browser_camera_smoke.txt](docs/evidence/browser_camera_smoke.txt)). A local USB webcam (`webcam` source, device index) uses the same OpenCV capture path but has not been run against a physical device.
- **Recognition accuracy depends on enrollment quality, camera angle, resolution and lighting.** The default threshold was calibrated on the bundled fictional samples only, so calibrate it on your own authorized validation set before relying on it. All matches are labelled *AI match* and must be human-verified before any action.
- **No cross-camera re-identification.** Movement history is a time-ordered list of independent per-camera face matches.
- **Small objects** (phones, books) at distance are often missed by YOLOv8n. `yolov8s.pt` or larger improves this at higher cost.
- **One process per deployment:** camera workers run in-process, so scale vertically or split cameras across instances.

## Responsible use and licences

RTVIS is designed for authorized, consent-based use (for example attendance or access auditing of enrolled members). It never labels anyone as suspicious, criminal or guilty. The UI wording is limited to *AI match*, *Unknown*, *Needs review* and *Human verified*. See [`docs/PRIVACY_SECURITY.md`](docs/PRIVACY_SECURITY.md) and check local law (for example GDPR/DPDP) before deploying.

Third-party models and libraries keep their own licences. **Ultralytics YOLOv8 is AGPL-3.0** (commercial use requires an Ultralytics licence or AGPL compliance), and the **InsightFace pretrained models are for non-commercial research use only**. For commercial deployment, substitute licensed detection and recognition models; both are behind small interfaces in `backend/app/vision/`.
