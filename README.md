# RTVIS: Real-Time Visual Intelligence System

RTVIS is a self-hosted campus/site monitoring system that runs **real computer-vision models** on live or recorded video. It detects people and objects with **YOLOv8**, follows them across frames with **ByteTrack**, recognizes **pre-enrolled, authorized** individuals with **InsightFace (SCRFD + ArcFace on ONNX Runtime)**, and flags **possible weapon-class objects** (knives, handguns, rifles, swords and similar) with a second YOLOv8 model for a person to verify. You can point it at cameras, **upload a video (up to 500 MB) or photo** to analyse, register faces from photos or straight from your webcam, and open **Use my camera** to see registered people recognised live by your own device's camera. Every sighting is stored with a timestamp, camera, track ID and the model's actual confidence. Operators can search by name or roll number, follow a person's movement history, review evidence and export CSV/PDF reports. Administrators control enrollment, consent records, cameras, thresholds, retention, accounts and the audit trail.

The application is a React + TypeScript single-page app served by a FastAPI backend (REST + WebSockets), backed by SQLite, PostgreSQL or MySQL/TiDB through SQLAlchemy and Alembic.

> **Status:** working software, validated end-to-end on CPU. The automated suite (182 tests) runs the real YOLOv8/ByteTrack/InsightFace models against bundled sample videos. The Docker image has been exercised against SQLite and PostgreSQL 16, and the 81 database-sensitive tests (write path, cameras, uploads, persistence, weapons and the real-model pipeline) also pass against TiDB Cloud Serverless (MySQL-compatible), the database used by the hosted deployment. Measured results and the feature status table (implemented & tested / not tested / partial / blocked) are in [`docs/TEST_RESULTS.md`](docs/TEST_RESULTS.md).

![Start here page with the seven main tasks](docs/screenshots/ux-02-start-here.png)

| Analyse a video (sample clip: knife and handgun alerts) | Check a photo (boxes drawn on the picture) |
| --- | --- |
| ![Analyse video results](docs/screenshots/ux-10-video-results.png) | ![Photo check finding a knife](docs/screenshots/ux-04-photo-knife.png) |
| **Guided face registration (3 steps)** | **Reviewing a weapon-class alert** |
| ![Register a face wizard result](docs/screenshots/ux-07-register-result.png) | ![Weapon-class alert drawer](docs/screenshots/ux-12-weapon-alert-drawer.png) |
| **Use my camera: a registered person recognised live** | **Registering a face with the webcam** |
| ![Use my camera page with an AI match name tag](docs/screenshots/16-use-my-camera.png) | ![Register a face wizard with webcam photos](docs/screenshots/17-register-face-webcam.png) |

## New here? Five minutes to see everything

1. Open the app and choose **Explore the demo without signing in → Admin** on the sign-in page (on the hosted site, where demo access is off, sign in as `admin` with the administrator password). A short tour explains the screen; the **Start here** page then lists seven tasks.
2. **Watch the demo**: *Live monitoring* plays the labelled DEMO corridor camera. Boxes: lime = registered person (AI match), white = not recognised, cyan = object, red = possible weapon (verify); dashed = not yet confirmed. A drawn DEMO knife/handgun prop lies on the bench from about 6 s to 15 s of every 48 s loop and raises a DEMO weapon-class alert.
3. **Analyse a video**: *Analyse video / photo → Video → Analyse this sample* on the 15 s weapon-class test clip. The real models run on it (about 9 frames/s on CPU) and report one knife and one handgun alert, with nothing for the car. Drop your own video (mp4, avi, mov, mkv or webm, up to 500 MB) into the same box to analyse it. Large files are sent in 8 MB pieces with a progress bar and automatic retries; keep the page open until the upload finishes.
4. **Check a photo**: the *Photo* tab gives an instant answer for a single picture (faces, objects, weapon-class objects). Nothing is stored.
5. **Register a face**: *People & faces → Register a face (guided)* → **Use sample Person A** → confirm consent → **Use sample photo of Person A** → **Register 1 photo**. Then test it with *Analyse video / photo → Photo → Different photo of Person A*: the result is an *AI match* for `SYN-A001` (similarity 0.91 against the 0.45 threshold in our run). To register a real person, type their details and use **Take a photo with my camera** (or upload photos) in step 2.
6. **Recognise people with your camera**: *Use my camera* (sidebar, under *Watch & analyse*) → **Start my camera** → allow camera access. Registered people get a lime name tag on the analysed picture and appear under *In view now*; each recognition is saved as a sighting and listed under *Recognised on this camera*. Leaving the page stops the camera. While you are on other pages, any camera's recognitions pop up as a short notification.
7. **Review**: the red bar under the header counts weapon-class alerts waiting for review. *Review now* opens *Sightings & alerts → Weapon alerts*, where an operator marks each one **Confirm weapon present** or **False alarm**.

Use **Viewing as** in the top bar to see the same screens as an Operator or Viewer. Every page has a closable **How this page works** panel, and **Guide & demo steps** in the sidebar has the full page-by-page guide. The automated version of this path is `python3 scripts/ux_walkthrough.py` ([transcript](docs/evidence/ux_walkthrough.txt)).

## What it does

| Module | Capabilities |
| --- | --- |
| **A. Auth & dashboard** | Username/password sign-in (scrypt hashes), revocable server-side sessions with sliding expiry, login rate limiting, three roles (admin / operator / viewer), protected routes. Dashboard shows registered people, active cameras, detections, recent sightings, hourly activity, per-camera FPS/latency and a **LIVE vs DEMO** indicator. |
| **B. Live monitoring** | Webcam, RTSP/HTTP stream, uploaded video and **browser-camera relay** sources. Continuous processing in a worker thread per camera; annotated stream with boxes, class, confidence, track ID and identity; live event feed over WebSockets; start/stop/reconnect; connection test; global kill switch. **Use my camera** gives each operator a personal browser camera with one Start button, an *In view now* list of recognised people and a list of recognitions; recognitions from any camera also appear as notifications on other pages. |
| **C. Face recognition** | Admin-only registration with a **guided 3-step wizard** (details and consent → photos, uploaded or **taken with the webcam** → per-photo result and how to test it) or a plain form (name, roll number, department, email, notes); notice + consent reference required before enrollment, multiple images with quality checks (single face, minimum size, detector score). 512-d ArcFace templates are **encrypted at rest** (Fernet). Cosine-similarity matching with an admin-tunable threshold; anything below it is shown as **Unknown**. Low-light enhancement (CLAHE + gamma) for dark frames. |
| **D. Tracking** | ByteTrack IDs, confirmed after N frames; entry/exit events; grace period for temporary occlusion; identity attached only after a confident match and cached per track; class changes close a track. |
| **E. Sightings** | Name, roll number, camera, start/end time, duration, detection and face-match confidence, track ID, source mode (`live`/`demo`), encrypted evidence thumbnail and human-review status. |
| **F. Search & trace** | Search by name, roll number, date range, camera, event type and known/unknown; chronological, paginated results with thumbnails; per-person timeline and **camera sequence view**; CSV export. Cross-camera identity is shown only as separate per-camera face matches. No re-identification or location claims are made. |
| **G. Reports** | Date range, person and camera filters, objects/unknown toggles, live/demo scope; summary statistics; **PDF** (criteria, generation time, human-review disclaimer) and **CSV** download. |
| **I. Weapon-class detection** | Second YOLOv8s model pretrained on Open Images V7, restricted to weapon classes (default: knife, kitchen knife, dagger, sword, axe, handgun, rifle, shotgun, generic weapon; scissors, baseball bat, hammer, chainsaw and bow and arrow are opt-in). An alert needs the object in at least 2 analysed frames, with a 30 s cooldown per camera and weapon family. Alerts are **object-only events, never linked to a person**, carry an evidence picture and must be reviewed by an operator (*Confirm weapon present* / *False alarm*). Shown as red boxes, a header alert bar, a *Weapon alerts* tab, a dashboard card and a report section. Measured accuracy and limits are in [MODELS.md](docs/MODELS.md#weapon-class-detection-model). |
| **J. Analyse video / photo** | Upload a video (admin, up to `MAX_UPLOAD_MB`, sent in 8 MB chunks, each retried automatically if it fails, so it passes proxies with small request limits) or pick a bundled sample: it is processed by the same live pipeline with a progress bar, then shows counts, weapon-class alerts with evidence, recognised people and objects. The photo check (operator or admin) returns faces, objects and weapon-class objects drawn on the picture without storing anything. |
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
| `DATABASE_URL` | `sqlite:///./data/rtvis.db` | Any SQLAlchemy URL; `postgresql://…` uses psycopg 3 and `mysql://…` (MySQL 8 or TiDB) uses PyMySQL. With an external database, evidence pictures and reports are stored in it (encrypted), so nothing is lost when the container is replaced. |
| `ALLOW_EXTERNAL_DATABASE` | `false` | Outside production an external `DATABASE_URL` is ignored (local SQLite is used) unless this is `true`, so development shells that inherit a production DSN cannot write to it. |
| `DATABASE_TLS` | `auto` | TLS for remote MySQL/TiDB: `auto` verifies the server certificate for every non-local host; `disable` is for private networks only. |
| `SECRET_KEY`, `DATA_ENCRYPTION_KEY` | generated in development | Session signing and Fernet encryption of templates, RTSP URLs and evidence. |
| `RTVIS_MASTER_KEY` | empty | One random secret (at least 32 characters) from which both keys above are derived (HKDF-SHA256) when they are not set. Meant for hosted secret stores; never change it once data exists (a stored key check refuses to start with a different key). |
| `RTVIS_ADMIN_PASSWORD` (`RTVIS_ADMIN_USERNAME`) | empty | Creates the administrator (`admin` by default) on startup. Changing the value later resets that administrator's password on the next start, which is the account-recovery path for hosted use. No default account exists. `BOOTSTRAP_ADMIN_USERNAME/PASSWORD` are accepted aliases. |
| `DEMO_MODE` | `true` (image: `false`) | Allows the labelled synthetic demo generator and seed data. |
| `DEMO_ACCESS` | unset (on outside production; off in production) | Enables password-free demo Admin/Operator/Viewer sessions. Explicit production enablement logs a warning. |
| `ENABLE_VISION`, `PRELOAD_MODELS` | `true`, `false` | Load YOLOv8 + InsightFace; preload at startup instead of on first camera start. |
| `FACE_RECOGNITION_THRESHOLD` | `0.45` | Initial cosine-similarity threshold (admins tune it in Settings). |
| `ACCESS_TOKEN_MINUTES` | `30` | Sliding inactivity timeout of a session. |
| `RETENTION_DAYS` | `30` | Initial retention for events, sightings and evidence. |
| `ENABLE_WEAPON_DETECTION`, `WEAPON_MODEL_PATH` | `true`, `models/yolov8s-oiv7.pt` | Weapon-class stage and its model file; without the file the COCO model is used with reduced coverage (knife, scissors, baseball bat). |
| `WEAPON_CONFIDENCE`, `WEAPON_IMGSZ` | `0.25`, `640` | Initial weapon-class confidence threshold and inference size (admins tune the threshold and classes in Settings). |
| `MAX_UPLOAD_MB` | `500` | Largest video accepted by *Analyse video* and camera uploads. The browser sends videos in 8 MB chunks, so a reverse proxy only needs to allow about 9 MB per request. |

Runtime processing parameters (thresholds, frame skip, FPS cap, tracking timings, object classes, evidence storage, retention, kill switch) are stored in the database. Administrators edit them under **Settings → Processing**, and every change is audited.

## Models

`python -m app.cli download-models` fetches `yolov8n.pt` and the weapon-class model `yolov8s-oiv7.pt` (SHA-256 checked; skip it with `--skip-weapon`) from the Ultralytics release assets and `buffalo_l` from the InsightFace model zoo. `--prune` keeps only the two ONNX files actually loaded (`det_10g.onnx`, `w600k_r50.onnx`). `python -m app.cli check-models` verifies them, and **Settings → System → Load models** validates them from the UI. Model choices, the threshold calibration (0.45 instead of the pack's 0.75, with measured evidence), the weapon-class evaluation, GPU notes and licences are in [`docs/MODELS.md`](docs/MODELS.md).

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
python3 scripts/ux_walkthrough.py                     # no password: tour, Start here, photo check, guided registration, sample video, review, viewer role
python3 scripts/e2e_register_and_recognise.py         # webcam face registration -> live recognition on Use my camera -> stop/restart -> 23 MB chunked upload
python3 scripts/live_analyze_check.py                 # no password: photo checks and the sample weapon video through the API
python3 scripts/check_color_tokens.py                 # every Tailwind colour class used in client/src exists in the theme
RTVIS_ADMIN_PASSWORD=… python scripts/capture_screenshots.py --base http://127.0.0.1:3000   # UI smoke + screenshots
RTVIS_ADMIN_PASSWORD=… python scripts/browser_camera_smoke.py --base http://127.0.0.1:3000  # browser camera via Chromium fake capture
RTVIS_ADMIN_PASSWORD=… python scripts/a11y_audit.py --base http://127.0.0.1:3000           # axe-core WCAG 2.0/2.1 A+AA audit of every page
# RTSP: start MediaMTX with scripts/mediamtx-test.yml (see the script docstring), then
RTVIS_ADMIN_PASSWORD=… backend/.venv/bin/python scripts/rtsp_smoke.py --base http://127.0.0.1:3000 --seconds 30
scripts/verify_native_install.sh      # clean copy -> README Option 3 install -> end-to-end smoke
scripts/verify_compose.sh             # README Option 2 (Docker Compose + PostgreSQL) -> smoke -> restart persistence
# MySQL/TiDB: run the suite in a throwaway schema that is dropped afterwards
cd backend && RTVIS_ENV=testing .venv/bin/python ../scripts/run_against_mysql.py --url-file /path/to/dsn.txt -- .venv/bin/python -m pytest -q -p no:cacheprovider
```

Results, raw logs and the acceptance checklist are in [`docs/TEST_RESULTS.md`](docs/TEST_RESULTS.md) and [`docs/evidence/`](docs/evidence/).

## Project structure

```
backend/
  app/
    api/            REST routers (auth, people, cameras, events/sightings/trace, analyze, reports, admin) + WebSockets
    services/       camera manager & sources, weapon stage, photo analysis, event logging, queries, reports, evidence, retention, seed
    vision/         YOLOv8 detector, weapon-class catalogue/tracker, InsightFace analyzer/matcher, track manager, model registry, demo generator
    models.py       SQLAlchemy models (13 tables)    schemas.py   Pydantic API schemas
    security.py     hashing, tokens, Fernet          audit.py     audit trail
    config.py       environment settings             settings_store.py  admin-tunable runtime settings
    cli.py          migrate, bootstrap-admin, create-admin, reset-password, download-models, seed-demo, …
  alembic/          migrations                      tests/       pytest suite (unit, API, real-model integration)
client/
  src/pages/        the 13 application pages (Start here, Analyse, Use my camera, …)   src/components/  layout, live viewer, face wizard, webcam capture, page help, charts, UI kit
  src/lib, auth/, realtime/   API client, chunked upload, session handling, WebSocket hooks
data/samples/       fictional face images, sample videos, attributed weapon test photos, people CSV template (see data/samples/README.md)
docker/             container entrypoint            Dockerfile, docker-compose.yml, .env.example
scripts/            sample setup, smoke tests, UX walkthrough, screenshots, weapon-model evaluation, API doc generator, sample-video builders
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
- **Weapon-class detection misses many weapons and is advisory only.** On Open Images V7 validation photos at the default settings it raised an alert on 35% of photos containing a weapon-class object (knife 66%, handgun 77%, rifle 70%, sword 17%), found none of 103 objects smaller than 1% of the picture, and raised 0 false alerts on 600 photos with no weapon labelled ([weapon_model_eval_640.txt](docs/evidence/weapon_model_eval_640.txt)). These are close-up photos; CCTV footage will usually do worse, and kitchen tools, phones or toys can be mistaken for weapons. Every alert must be checked by a person, and the absence of an alert proves nothing.
- **One process per deployment:** camera workers and upload sessions live in-process, so run a single instance; scale vertically or split cameras across instances.
- **Hosted deployment specifics.** The hosted instance sleeps when idle and may restart, which stops running cameras (start them again). Uploaded video *files* are kept on the instance's temporary disk and are discarded on restart. Everything the analysis produced (sightings, alerts, evidence pictures, reports, people and face templates) is in the database and kept; the results page offers **Upload the video again** if you want to re-run an analysis. Browsers only allow camera access over HTTPS, and some embedded previews block it, so open the site in its own tab to use the camera.

## Responsible use and licences

RTVIS is designed for authorized, consent-based use (for example attendance or access auditing of enrolled members). It never labels anyone as suspicious, criminal or guilty. The UI wording is limited to *AI match*, *Unknown*, *Needs review* and *Human verified*; weapon-class alerts describe an object in a frame (*possible knife · verify*) and are never attached to a person. See [`docs/PRIVACY_SECURITY.md`](docs/PRIVACY_SECURITY.md) and check local law (for example GDPR/DPDP) before deploying.

Third-party models and libraries keep their own licences. **Ultralytics YOLOv8, including the Open Images V7 weapon-class weights, is AGPL-3.0** (commercial use requires an Ultralytics licence or AGPL compliance), the Open Images sample photos are CC BY 2.0 with attribution in [`data/samples/weapons/ATTRIBUTION.csv`](data/samples/weapons/ATTRIBUTION.csv), and the **InsightFace pretrained models are for non-commercial research use only**. For commercial deployment, substitute licensed detection and recognition models; both are behind small interfaces in `backend/app/vision/`.
