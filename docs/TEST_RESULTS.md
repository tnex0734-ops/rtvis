# Test results

Everything on this page was produced by running the listed commands against this repository. Raw, unedited output for every run is in [`docs/evidence/`](evidence/). No item is marked **PASS** unless it was executed. Items that could not be executed in the validation environment are marked **BLOCKED**, with the reason.

## 1. Validation environment

| Item | Value |
| --- | --- |
| Host | Manus cloud sandbox, Ubuntu 24.04, 6 vCPU, 23 GB RAM, **no GPU**, no camera hardware |
| Backend | Python 3.12.3, FastAPI, SQLAlchemy 2 + Alembic, pytest 9.2 |
| Frontend | Node v22.23.4, pnpm 11.25.0, React 19 + TypeScript + Vite |
| Browser for UI tests | Chromium 156.0.8078.73 (Playwright); axe-core 4.10.2 for the accessibility audit |
| Models | `yolov8n.pt` (Ultralytics) + ByteTrack (Ultralytics) on PyTorch CPU; InsightFace `buffalo_l` (`det_10g.onnx` + `w600k_r50.onnx`) on ONNX Runtime `CPUExecutionProvider`; weapon-class stage `yolov8s-oiv7.pt` (Ultralytics, Open Images V7) on PyTorch CPU |
| Databases | SQLite (development, tests, single container); PostgreSQL 16 (Docker Compose, `postgres:16-alpine`); TiDB Cloud Serverless v8.5.3 (MySQL 8.0-compatible, the hosted database of the published site), always in a throwaway schema created and dropped by [`scripts/run_against_mysql.py`](../scripts/run_against_mysql.py) |
| Containers | Docker with Compose v2.40.3. This sandbox's kernel has no iptables `raw` table, so Docker bridge networks cannot be created here. Compose was therefore run with the optional host-network override [`scripts/compose.host-network.yml`](../scripts/compose.host-network.yml); the shipped `docker-compose.yml` is unchanged. |
| Stream server for RTSP tests | MediaMTX v1.21.4 ([`scripts/mediamtx-test.yml`](../scripts/mediamtx-test.yml)), ffmpeg 6.1.1 publishing H.264 over RTSP/TCP |
| Test data | Fictional, AI-generated identities `SYN-A001`, `SYN-B001` (enrolled) and `SYN-C001` (not enrolled), the rendered walkthrough video and OpenCV's `vtest.avi`; three attributed Open Images photos (knife, handgun, car) and the 15 s weapon-class test clip built from them ([SAMPLE_DATA.md](SAMPLE_DATA.md)); Open Images V7 validation photos for the weapon-model evaluation (section 13) |

## 2. Summary of runs

| Check | What was run | Result | Evidence |
| --- | --- | --- | --- |
| Backend test suite | `RTVIS_ENV=testing .venv/bin/python -m pytest -v -p no:cacheprovider` (all 22 files, real models included) | PASS: 182 passed, 0 failed, 0 skipped (179.83 s) | [pytest_full_2026-11-28.txt](evidence/pytest_full_2026-11-28.txt) (previous run: [133 tests, 2026-11-27](evidence/pytest_full_2026-11-27.txt)) |
| Database-sensitive tests on TiDB | `run_against_mysql.py -- pytest` on 10 files (81 tests): write path, seed, heartbeat, camera restart, cameras, persistence, uploads, weapons, system, real-model integration | PASS: 81 passed, 0 failed, 0 skipped (757.22 s); throwaway schema dropped afterwards | [pytest_tidb_2026-11-28.txt](evidence/pytest_tidb_2026-11-28.txt) |
| Register a face and be recognised by a camera | [`scripts/e2e_register_and_recognise.py`](../scripts/e2e_register_and_recognise.py): sign in through the form → Start here card → register a person with two webcam photos → **Use my camera** recognises them live → stop, restart, leave the page → 22.7 MB video uploaded in 8 MB chunks and analysed | PASS: 23 checks, 0 console errors, 0 page errors, 0 HTTP 5xx | [e2e_register_and_recognise.txt](evidence/e2e_register_and_recognise.txt) |
| Real-model measurements | `pytest -v -s tests/test_vision_integration.py tests/test_device.py` | PASS: 15 passed; values in section 4 | [vision_integration_measured.txt](evidence/vision_integration_measured.txt) |
| Frontend typecheck and build | `pnpm typecheck && pnpm build`, plus [`scripts/check_color_tokens.py`](../scripts/check_color_tokens.py) | PASS (`TYPECHECK_EXIT=0`, `BUILD_EXIT=0`, 0 undefined colour tokens) | [frontend_build_2026-11-27.txt](evidence/frontend_build_2026-11-27.txt) |
| UI smoke | [`scripts/capture_screenshots.py`](../scripts/capture_screenshots.py): real login form, every page, tablet viewport, guided empty state, console/page/5xx errors | PASS: 18 routes (Start here, Dashboard, Analyse video and photo, Weapon alerts tab, …) plus tablet, empty state confirmed, no console, page or server errors | [ui_smoke_2026-11-27.txt](evidence/ui_smoke_2026-11-27.txt), [screenshots](screenshots/) |
| Accessibility audit | [`scripts/a11y_audit.py`](../scripts/a11y_audit.py): axe-core 4.10.2 with the WCAG 2.0/2.1 A and AA rules on 18 page views | PASS: 0 violations. The first run found low-contrast attribution text on the two Analyse tabs (serious, `color-contrast`); it was fixed and the final run has no violations | [a11y_audit_2026-11-27.txt](evidence/a11y_audit_2026-11-27.txt) |
| Password-free demo UI flow | [`scripts/demo_access_smoke.py`](../scripts/demo_access_smoke.py): login-page role cards → Viewer demo → first-open tour → Start here with six task cards → mobile navbar switch to Operator → role tour → reopen tour → exit at 390px viewport | PASS, all checks | [demo_access_smoke_2026-11-27.txt](evidence/demo_access_smoke_2026-11-27.txt) |
| Beginner UX walkthrough | [`scripts/ux_walkthrough.py`](../scripts/ux_walkthrough.py) (no password): tour → Start here → DEMO live view → knife photo → guided registration of Person A → recognition on a different photo → sample weapon video to completion → alert review drawer → dashboard and settings → Viewer role limits | PASS: 10/10 steps, 0 console errors, 0 page errors, 0 HTTP 5xx; 15 screenshots | [ux_walkthrough.txt](evidence/ux_walkthrough.txt), `screenshots/ux-*.png` |
| Analyse API against the running server | [`scripts/live_analyze_check.py`](../scripts/live_analyze_check.py) (no password): sample catalogue, three photo checks, Person C face, sample video run with alerts, evidence and clean-up | PASS: 33 checks | [live_analyze_check.txt](evidence/live_analyze_check.txt) |
| Weapon-class model evaluation | [`scripts/weapon_eval.py`](../scripts/weapon_eval.py) on 323 Open Images V7 validation photos with a weapon box and 600 without, at 640 and 960 px | Completed (see section 13) | [weapon_model_eval_640.txt](evidence/weapon_model_eval_640.txt), [weapon_model_eval_960.txt](evidence/weapon_model_eval_960.txt) |
| Browser camera end to end | [`scripts/browser_camera_smoke.py`](../scripts/browser_camera_smoke.py): Chromium fake capture device → **Share this device's camera** → WebSocket relay → real pipeline | PASS, all checks | [browser_camera_smoke.txt](evidence/browser_camera_smoke.txt) |
| RTSP end to end | [`scripts/rtsp_smoke.py`](../scripts/rtsp_smoke.py) against MediaMTX: masking, connection test, wrong password, stream loss, automatic reconnect, recognition | PASS, all checks | [rtsp_smoke.txt](evidence/rtsp_smoke.txt) |
| Fresh native install (README option 3) | [`scripts/verify_native_install.sh`](../scripts/verify_native_install.sh): clean copy of the shipped files → venv → migrate → models → bootstrap admin → `pnpm build` → serve → end-to-end smoke | PASS, all checks (`SYN-A001` recognized at 0.912) | [native_fresh_install.txt](evidence/native_fresh_install.txt) |
| Docker Compose with PostgreSQL (README option 2) | [`scripts/verify_compose.sh`](../scripts/verify_compose.sh): `.env.example` filled → `up --build` → smoke → restart both services → data still present → `down -v` | PASS, all checks; data still present after restarting both services | [compose_smoke.txt](evidence/compose_smoke.txt) |
| Single container, SQLite | `docker run` + [`scripts/container_smoke.py`](../scripts/container_smoke.py) | PASS, all checks | [container_smoke_sqlite.txt](evidence/container_smoke_sqlite.txt) |
| Single container, PostgreSQL | `docker run` against PostgreSQL 16 + `container_smoke.py` | PASS, all checks | [container_smoke_postgres.txt](evidence/container_smoke_postgres.txt) |
| Docker image build | `docker build` (multi-stage; models downloaded and pruned in the image) | PASS (`BUILD_EXIT=0`, 418 MB of unused model files pruned) | [docker_build_summary.txt](evidence/docker_build_summary.txt) |
| Threshold calibration | [`scripts/calibrate_threshold.py --samples`](../scripts/calibrate_threshold.py) | Completed (see section 6) | [threshold_calibration_samples.txt](evidence/threshold_calibration_samples.txt) |
| Live similarity distribution | Query over 3,461 stored real face comparisons | Completed (see section 6) | [live_similarity_distribution.txt](evidence/live_similarity_distribution.txt) |

## 3. Automated test suite

Run with `cd backend && RTVIS_ENV=testing .venv/bin/python -m pytest -v -p no:cacheprovider`. The suite runs against one temporary SQLite database. It is created from empty by the application's real Alembic migrations at start-up (`upgrade_database()` in the FastAPI lifespan) and deleted when the run ends. Tests share that database and use unique codes and roll numbers instead of relying on a clean state. `test_migrations_upgrade_and_downgrade` additionally migrates a separate empty database up, down and up again. The `integration` tests load the real YOLOv8n and InsightFace models and are skipped automatically only when the weights are not downloaded. In this run they were not skipped. The current 182-test run adds seven files for hosted persistence, chunked uploads, the personal camera, the database write path and the start-up configuration check (section 14).

| File | Tests | Result | What it covers |
| --- | ---: | --- | --- |
| `test_analyze.py` | 10 | 10 passed | Video analysis is admin-only; bad files rejected and cleaned up; photo-check RBAC and validation; unknown video 404; sample catalogue and download without server paths; samples that are photos cannot be "run"; real photo check finds the knife and the handgun and nothing on the car; unknown face reported as not recognised; uploaded clip analysed end to end with knife and handgun alerts (object-only, `live`) and a final status that already says `running=false`; one-click sample start |
| `test_auth.py` | 22 | 22 passed | Public health check, token-protected routes, login / `/me` / logout, generic wrong-password message with audit, rate limiting (HTTP 429 + `Retry-After`), session expiry, hashed session tokens, 11 role/endpoint permission cases, password change revoking other sessions, last-admin and self-removal protection, single-use WebSocket tickets |
| `test_bootstrap.py` | 3 | 3 passed | `bootstrap-admin` is idempotent; the one-time initial-password file is removed once that account changes its password and kept for other accounts |
| `test_camera_restart.py` | 3 | 3 passed | Start is idempotent while running; Start right after Stop waits for the old worker and starts a new one; a clear error when the old worker does not finish |
| `test_cameras.py` | 9 | 9 passed | RTSP credentials masked in every response and encrypted at rest, invalid URLs and duplicate codes, upload validation (wrong type, wrong camera type, undecodable file), real video upload with connection test, unreachable stream failing cleanly, demo pipeline with labelled DEMO events, kill switch, delete, stream failure and reconnect with the API still responsive |
| `test_check_config.py` | 7 | 7 passed | `check-config` on a valid production configuration (one summary line, SQLite-on-container-disk warning), a short `RTVIS_MASTER_KEY` (exit 78, one clear line, no traceback, neither the value nor its length printed), an external database without keys (database host, user and password never printed), a rejected admin password (warning; failure with `--strict`), development defaults; the entrypoint runs it before migrating; the lifespan logs one `RTVIS cannot start:` line before its traceback |
| `test_cli_prune.py` | 2 | 2 passed | Model pruning keeps the files that are actually loaded and is skipped when that is unknown |
| `test_demo_scene.py` | 3 | 3 passed | DEMO script invariants: an identity is never on two simultaneous tracks (40 cycles × 3 cameras), overlapping actors fall back to Unknown when identities run out, the script is deterministic per camera |
| `test_device.py` | 7 | 7 passed | CPU/GPU selection for PyTorch and ONNX Runtime (mocked GPU), warnings when CUDA is requested without one, and the real providers on this host |
| `test_demo_access.py` | 13 | 13 passed | Demo access defaults, public advertisement and disabled behavior; role-scoped demo logins, viewer/operator write limits, demo account/password restrictions, password-login refusal, role-switch revocation and audit, disabled demo users, rate limit, and bootstrap isolation |
| `test_event_writes.py` | 16 | 16 passed | A deadlock in the middle of a batch is retried without orphans or duplicates; a permanent failure keeps the other events and never links to rolled-back rows; the heartbeat waits for the camera's event writes; `submit()` never waits for a slow database and keeps order; queued batches link to rows written later; back-pressure when the queue is full; evidence storage passes database errors to the caller; 8 cases of the retryable-error classifier |
| `test_heartbeat.py` | 2 | 2 passed | Last-seen updates are written in the background and never move backwards; a slow database does not block the camera thread |
| `test_people.py` | 10 | 10 passed | Registry CRUD, duplicate roll numbers (HTTP 409, case-insensitive), validation messages, notice and consent required for authorization, enrollment blocked until authorized and without files, revocation removing live templates, encrypted embeddings, departments and filters, audit of registry changes |
| `test_persistence.py` | 14 | 14 passed | MySQL URL normalisation and verified TLS for remote hosts; an external database is ignored outside production unless allowed; independent, stable keys derived from `RTVIS_MASTER_KEY`; a changed key is refused at start-up; the admin account is created from `RTVIS_ADMIN_PASSWORD`, kept across restarts, reset (with sessions revoked) when the secret changes, and weak secrets are rejected; evidence, reports and large files are stored encrypted in the database in chunks; older evidence files stay readable |
| `test_search_reports.py` | 11 | 11 passed | Trace by roll number (chronological) and by name with date and camera filters, CSV export equal to the search results, movement-history timeline, event filters and detail, audited human review, dashboard counts, PDF and CSV reports with criteria and disclaimer, report validation, audit-log filters, labelled demo seed data |
| `test_security_config.py` | 3 | 3 passed | Production refuses to start without `SECRET_KEY` and `DATA_ENCRYPTION_KEY`; generated keys are allowed only for a local SQLite database |
| `test_seed_batching.py` | 2 | 2 passed | The demo seed uses a constant number of statements (8, independent of the number of rows); event rows have uniform keys and unknown columns are rejected |
| `test_system.py` | 8 | 8 passed | Settings validation and audit, retention purging only expired records, JSON error responses, security headers, system status (including database type, version and round-trip time) and logs, redaction of stream credentials in logs, persistence across sessions, Alembic upgrade and downgrade |
| `test_tracker.py` | 10 | 10 passed | Entry after a minimum number of frames and exit only after a timeout (brief loss tolerated), one-frame flickers never logged, objects and untracked detections, class change closing the previous track, identity association and cache expiry, identity cleared on exit, Unknown logged once after two checks, frames with no face, unchecked faces prioritised, threshold below/above with best-template selection |
| `test_uploads_and_personal_camera.py` | 5 | 5 passed | A chunked upload reassembles the exact file; validation (wrong type 415, over 500 MB or oversized chunk 413, operator 403, short chunk 400, bad chunk index 422, finishing early 409, cancel, unknown upload 404 "start the upload again"); undecodable uploads rejected and cleaned up; a chunked upload can replace a camera's video; one personal browser camera per user |
| `test_vision_integration.py` | 8 | 8 passed | Real YOLOv8n, ByteTrack and InsightFace: enrollment quality checks, refusal of another person's face, recognition on unseen photos, low light, cross-identity similarity, pedestrian tracking, browser relay over WebSocket, full pipeline on an uploaded video |
| `test_weapons.py` | 14 | 14 passed | Default classes exclude everyday tools; one-frame detections never alert; alert after minimum hits with gap tolerance and metadata; per-family cooldown; generic/specific label merging and incompatible families; candidate expiry; settings validation and RBAC; stored event is object-only (no person, sighting or track) with evidence; filters, summary and audited review; dashboard and report (JSON + PDF) sections; seeded and live DEMO alerts labelled synthetic; weight checksum |
| **Total** | **182** | **182 passed, 0 failed, 0 skipped** | 179.83 s on 6 vCPU; 8 upstream InsightFace FutureWarnings; [raw output](evidence/pytest_full_2026-11-28.txt) |

The warnings are a third-party `FutureWarning` raised inside InsightFace's `face_align.py` (scikit-image deprecation). They do not affect results.

## 4. Real-model measurements

All values come from the real models on CPU, measured on images and video the models were not enrolled with ([vision_integration_measured.txt](evidence/vision_integration_measured.txt)).

| Measurement | Result | Test |
| --- | --- | --- |
| Unseen photo of each enrolled person | `SYN-A001` matched at **0.912** and `SYN-B001` at **0.819** cosine similarity (threshold 0.45) | `test_recognition_on_unseen_photos` |
| Person who is not enrolled (`SYN-C001`) | Best similarity to any template **0.168**, reported as **Unknown** | `test_recognition_on_unseen_photos` |
| Low light (mean brightness 23.2 of 255) | Enhancement applied; still matched at **0.817** | `test_low_light_recognition_with_enhancement` |
| YOLOv8n + ByteTrack on 40 frames of OpenCV's `vtest.avi` | Up to **5** people per frame, **6** distinct track IDs, **3** IDs held without change over frames 20–39 | `test_yolo_bytetrack_on_real_pedestrian_video` |
| Browser relay over `/ws/cameras/{id}/ingest` | **363** JPEG frames sent, **363** analysed (the test waits for each frame); 6 entered, 6 exited, 3 recognized, 1 unknown | `test_browser_camera_relay_over_websocket` |
| Full pipeline on an uploaded video | **16** events (6 entered, 6 exited, 3 recognized, 1 unknown), 6 sightings, 13 face records (1 low-light enhanced). Every event names the camera, class, 0–1 confidence and box, and each track ID (`SYN-VID-1:<run>:<n>`) is unique | `test_full_pipeline_on_uploaded_video` |
| Inference device on this host | PyTorch on CPU, ONNX Runtime `CPUExecutionProvider`; requesting `cuda` falls back to CPU with a warning | `test_device.py` |

## 5. End-to-end runs

Every run used the same sample environment ([`scripts/setup_sample_env.py`](../scripts/setup_sample_env.py): `SYN-A001` and `SYN-B001` enrolled through the API with consent recorded, `SYN-C001` not enrolled) and the real models. Frame rates are steady-state *processed* frames per second for one 1280×720 stream on 6 CPU cores, not camera frame rates.

| Run | Database | Source | Events (entered / exited / recognized / unknown) | `SYN-A001` similarity | Steady fps | Latency (ms) | Evidence |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Fresh native install | SQLite | Uploaded video | 16 (6 / 6 / 3 / 1) | 0.912, 0.784 | 6.78–9.74 | 77.5–134.7 | [native_fresh_install.txt](evidence/native_fresh_install.txt) |
| Docker Compose | PostgreSQL 16 | Uploaded video | 18 (7 / 7 / 3 / 1) | 0.910, 0.771 | 6.43–8.92 | 90.9–146.2 | [compose_smoke.txt](evidence/compose_smoke.txt) |
| Single container | SQLite | Uploaded video | 16 (6 / 6 / 3 / 1) | 0.907, 0.774 | 6.89–9.31 | 93.6–127.6 | [container_smoke_sqlite.txt](evidence/container_smoke_sqlite.txt) |
| Single container | PostgreSQL 16 | Uploaded video | 20 (8 / 8 / 3 / 1) | 0.912, 0.763 | 6.34–9.49 | 75.8–132.0 | [container_smoke_postgres.txt](evidence/container_smoke_postgres.txt) |
| RTSP through MediaMTX | SQLite | H.264 over RTSP/TCP, two passes with an outage in between | 40 (18 / 18 / 3 / 1) | 0.759, 0.904 (`SYN-B001` 0.813) | 7.30–8.97 | 91.6–125.7 | [rtsp_smoke.txt](evidence/rtsp_smoke.txt) |
| Browser camera (UI) | SQLite | Chromium fake camera → WebSocket relay, 50 s | 26 (10 / 10 / 5 / 1) | 0.877, 0.637, 0.888, 0.881 (`SYN-B001` 0.819) | 3.79–7.77 | 101.1–276.4 | [browser_camera_smoke.txt](evidence/browser_camera_smoke.txt) |

The first runtime sample of each run is excluded from the fps and latency ranges, because it includes model warm-up (263.8 ms native, 668.7 ms Compose, 2,415 ms SQLite container, 524 ms PostgreSQL container). In the browser run the same CPU also decoded and re-encoded the fake camera feed in Chromium, which explains its lower frame rate.

Event counts differ between runs (16–20 for one pass of the clip; the RTSP and browser runs streamed for longer) because processing is real time: the worker always analyses the newest frame and skips frames it cannot keep up with, so the exact frames analysed depend on CPU load. In every run the enrolled people were recognized, the unenrolled person stayed **Unknown**, and no other identity was matched. The lower `SYN-A001` similarities in the browser and RTSP runs (0.637 and 0.759) come from frames where the face is turned or blurred after an extra JPEG or H.264 encode. They remain well above the 0.45 threshold. Across all 2,731 stored live comparisons that ended as Unknown (the unenrolled person and unusable views of anyone), the best similarity was 0.219 (section 6).

**Browser camera details.** Chromium's fake capture device played the sample video as the camera. The test pressed **Share this device's camera** on Live monitoring and relayed for 50 s. The page badge reported frames *sent*, *received* (accepted by the server) and *analysed* (frames the pipeline actually ran on). At the end of the run the page showed 410 sent, 400 received and 288 analysed, while the server's own counter read 294. The badge therefore lags slightly behind real processing, because acknowledgements arrive every 10 frames, but never runs ahead of it. It then checked **Stop relaying**, and that the camera's own **Stop** button also ends the page's relay. There were no console errors. See the screenshot below.

![Browser camera relaying on Live monitoring](screenshots/15-live-browser-camera.png)

**RTSP details.** The stream password never appeared in API responses, lists or error messages. **Test connection** succeeded in 2.9 s with the right credentials and failed cleanly with a wrong password. When the publisher was killed, the worker switched to `reconnecting` within 26 s while `/api/health`, the camera list and the dashboard stayed available. It recovered on its own 4 s after the stream returned. Tracks after the reconnect used a new namespace (`RTSP-070554:6adf0b` → `RTSP-070554:6adf0brc3`), so track IDs are never reused across a reconnect.

## 6. Threshold calibration and score distribution

**Still images** (`calibrate_threshold.py --samples`; 5 images, 2 genuine and 8 impostor pairs): genuine similarity 0.819–0.912, impostor 0.092–0.197. The gap midpoint is 0.508, and the shipped default threshold of **0.45** sits inside the gap with margin on both sides. With only five images this is a sanity check, not a statistically meaningful calibration. Calibrate on your own authorized validation set ([MODELS.md](MODELS.md)).

**Live video** (3,461 real comparisons stored by the pipeline on the walkthrough video):

| Result | Person | Comparisons | Similarity min / p05 / median / max | Low-light enhanced |
| --- | --- | --- | --- | --- |
| matched | SYN-A001 | 486 | 0.753 / 0.757 / 0.903 / 0.913 | 242 |
| matched | SYN-B001 | 244 | 0.803 / 0.817 / 0.821 / 0.828 | 0 |
| unknown | – | 2,731 | 0.167 / 0.177 / 0.194 / 0.219 | 0 |

**Controlled below/above-threshold behaviour** is unit-tested in `test_tracker.py::test_matcher_threshold_and_best_template`: the same vector is matched at a threshold below its similarity and returned as Unknown at a threshold above it, and the best of several templates wins.

## 7. Build-pack acceptance checklist

The checklist from the build pack's `docs/ACCEPTANCE_TESTS.md`, with the outcome of an executed test for every item.

| # | Item | Result | How it was verified |
| --- | --- | --- | --- |
| **Setup** | | | |
| 1 | Fresh install succeeds using README instructions | PASS | Native install on a clean copy ([native_fresh_install.txt](evidence/native_fresh_install.txt)) and Docker Compose from `.env.example` ([compose_smoke.txt](evidence/compose_smoke.txt)) |
| 2 | Backend starts and health endpoint responds | PASS | `test_auth.py::test_health_is_public`; `GET /api/health` → `{"status":"ok","database":"ok"}` in every container, native and Compose run |
| 3 | Frontend starts and loads without console errors | PASS | UI smoke over all 18 routes plus tablet: "No console errors, page errors or server errors" ([ui_smoke_2026-11-27.txt](evidence/ui_smoke_2026-11-27.txt)); UX walkthrough and browser-camera runs likewise |
| 4 | Database migrations run from an empty database | PASS | The test database is created from empty by `alembic upgrade head` at application start-up; `test_system.py::test_migrations_upgrade_and_downgrade` (upgrade, `alembic check`, downgrade to base, upgrade again on an empty DB); `app.cli migrate` on an empty DB in the native install; "Database migrated to head." on empty PostgreSQL in Compose |
| 5 | Demo mode works without a webcam or GPU | PASS | `test_cameras.py::test_demo_camera_pipeline_records_labelled_events`, `test_search_reports.py::test_seed_creates_labelled_demo_data`; the host has no GPU and no camera |
| **Authentication and permissions** | | | |
| 6 | Valid admin login works | PASS | `test_auth.py::test_login_me_logout`; real login form in the UI and browser-camera runs |
| 7 | Invalid password is rejected | PASS | `test_auth.py::test_wrong_password_is_generic_and_audited` (generic message, audited) |
| 8 | Rate limiting / lockout behaviour is verified | PASS | `test_auth.py::test_login_rate_limit` (HTTP 429 after repeated failures) |
| 9 | Viewer cannot modify people/cameras/settings | PASS | `test_auth.py::test_role_based_access` (11 role/endpoint cases, including viewer → 403 on people, cameras stop-all, audit and CSV export) |
| 10 | Logout invalidates session/token | PASS | `test_auth.py::test_login_me_logout`; `container_smoke.py` "token rejected after logout -> 401" in every end-to-end run |
| 11 | Protected endpoints reject unauthenticated requests | PASS | `test_auth.py::test_protected_routes_require_token`, `test_ws_without_ticket_rejected`, `test_ws_ticket_is_single_use` |
| **Registry** | | | |
| 12 | Create person with name and unique roll number | PASS | `test_people.py::test_create_list_get_update_delete` |
| 13 | Duplicate roll number is rejected | PASS | `test_people.py::test_duplicate_roll_number_rejected` (HTTP 409, case-insensitive) |
| 14 | Enrollment is blocked unless authorization status is authorized | PASS | `test_people.py::test_enrollment_blocked_until_authorized`, `test_authorized_requires_notice_and_consent` |
| 15 | Face template is not returned in API responses | PASS | `test_people.py::test_revoking_authorization_revokes_templates` (no `embedding` key in enrollment responses), `test_embeddings_encrypted_at_rest` (ciphertext only) |
| 16 | Revoking authorization prevents future matching | PASS | `test_people.py::test_revoking_authorization_revokes_templates`: the live matcher used by camera workers matches the person before revocation and returns Unknown/no templates afterwards |
| **Video and detection** | | | |
| 17 | Demo video starts and produces labelled DEMO events | PASS | `test_cameras.py::test_demo_camera_pipeline_records_labelled_events` (`source_mode=demo`, *DEMO DATA* in exports) |
| 18 | Webcam connection can be started and stopped if hardware is available | **BLOCKED** (no USB camera in the sandbox). Browser camera start/stop: PASS | A local USB `webcam` source uses the same OpenCV capture path as files and RTSP but was not run against a physical device. The browser-camera path (the operator's own webcam through the browser) was started and stopped through the UI: [browser_camera_smoke.txt](evidence/browser_camera_smoke.txt) |
| 19 | Invalid camera source returns a useful error | PASS | `test_cameras.py::test_invalid_stream_url_and_duplicates`, `test_unreachable_stream_test_fails_cleanly`, `test_upload_validation` (wrong file type → 415, a `.mp4` that is not decodable video → 422 with guidance); RTSP wrong password → "Could not open stream. Check the device/URL, permissions and network access." |
| 20 | Disconnect/reconnect does not crash the API | PASS | `test_cameras.py::test_stream_failure_and_reconnect_keep_api_responsive`; real RTSP outage and automatic recovery ([rtsp_smoke.txt](evidence/rtsp_smoke.txt)) |
| 21 | Person and object detections show confidence and camera ID | PASS | `test_vision_integration.py::test_full_pipeline_on_uploaded_video` (every stored detection has class, 0–1 confidence, box and camera code) and `test_browser_camera_relay_over_websocket` (live overlay metadata names the camera and gives class + confidence per box); visible in [04-live-monitoring.png](screenshots/04-live-monitoring.png) |
| 22 | Track IDs are namespaced by camera/session | PASS | `test_tracker.py::test_track_entered_after_min_frames_and_exit_after_ttl` (`CAM-1:run:1`); `test_full_pipeline_on_uploaded_video` (`SYN-VID-1:<run>:<n>`, unique per entry); new namespace after an RTSP reconnect |
| 23 | Unknown face remains Unknown | PASS | `test_vision_integration.py::test_recognition_on_unseen_photos` (SYN-C001 best 0.168 → Unknown), `test_full_pipeline_on_uploaded_video` (face_unknown recorded, no unexpected identity), `test_tracker.py::test_unknown_logged_once_after_two_checks` |
| 24 | Threshold below/above behaviour is tested with controlled samples | PASS | `test_tracker.py::test_matcher_threshold_and_best_template`; calibration on the sample set (section 6) |
| **Search and reports** | | | |
| 25 | Search by roll number returns matching records only | PASS | `test_search_reports.py::test_trace_by_roll_number_is_chronological` (every row has the searched roll number) |
| 26 | Date and camera filters work together | PASS | `test_search_reports.py::test_trace_filters_by_name_date_and_camera`; combined roll number + camera CSV export in `test_trace_csv_export` |
| 27 | Empty results show a useful empty state | PASS | UI smoke: unknown roll number → "No sightings found" with spelling guidance and zero rows ([ui_smoke_2026-11-27.txt](evidence/ui_smoke_2026-11-27.txt)) |
| 28 | Timeline is chronologically ordered | PASS | `test_search_reports.py::test_trace_by_roll_number_is_chronological`, `test_movement_history_timeline` |
| 29 | CSV export opens and contains the selected filtered records | PASS | `test_search_reports.py::test_trace_csv_export`: the CSV is parsed and its rows equal the search results exactly; the filter preamble is present |
| 30 | PDF report includes criteria, generated time and human-review disclaimer | PASS | `test_search_reports.py::test_report_generation_pdf_and_csv` (PDF text contains the title, "Filter criteria", time window, camera scope, generated time and the disclaimer) |
| **Privacy and audit** | | | |
| 31 | Enrollment, export, login and registry changes create audit records | PASS | `enrollment.created` (integration fixture), `export.trace_csv` / `export.report_download` / `report.generated` (`test_search_reports.py`), `auth.*` (`test_wrong_password_is_generic_and_audited`, `test_audit_filters`), `person.created/updated/deleted`, `enrollment.revoked` (`test_people.py::test_registry_changes_are_audited`) |
| 32 | Secrets and face embeddings do not appear in logs or frontend payloads | PASS | `test_system.py::test_logs_redact_stream_credentials`, `test_cameras.py::test_rtsp_credentials_are_masked_and_encrypted`, `test_auth.py::test_tokens_are_stored_hashed`, `test_people.py::test_embeddings_encrypted_at_rest`; the enrollment audit metadata contains no embedding; RTSP password masked in every response and error |
| 33 | Retention job deletes or anonymizes records according to policy | PASS | `test_system.py::test_retention_purges_only_old_records`; `test_cli_prune.py` covers model-file pruning separately |
| 34 | Kill switch stops all camera workers | PASS | `test_cameras.py::test_kill_switch_blocks_starts` (workers stopped, new starts refused until resumed, audited) |

**Result: 33 PASS, 1 BLOCKED (USB webcam hardware).**

## 8. Test areas requested in the brief

| Requested area | Where it is tested |
| --- | --- |
| Login and logout | `test_auth.py` (login, `/me`, logout, expiry, rate limit, hashed tokens); UI smoke and browser-camera runs use the real login form |
| Individual registration | `test_people.py` (CRUD, validation, consent gating, duplicates, audit); real enrollment with quality checks in `test_vision_integration.py` |
| Face recognition | `test_recognition_on_unseen_photos`, `test_cross_identity_similarity_is_low`, `test_enrollment_refuses_face_of_another_person`, all end-to-end runs |
| Object/person detection | `test_yolo_bytetrack_on_real_pedestrian_video`, `test_full_pipeline_on_uploaded_video`, `test_tracker.py::test_objects_and_untracked_detections` |
| Tracking | `test_tracker.py` (10 tests: entry/exit, brief loss tolerated before exit, flicker, identity association and cache, class changes); ByteTrack IDs persisting on `vtest.avi` |
| Live video processing | Browser relay over WebSocket (pytest and real UI), RTSP via MediaMTX, uploaded video, demo generator |
| Sighting storage | `test_full_pipeline_on_uploaded_video`, `test_search_reports.py`, end-to-end runs (sightings and face records stored) |
| Roll-number search | `test_trace_by_roll_number_is_chronological`, `test_trace_csv_export`, UI smoke (`/trace` by roll number, empty state) |
| Movement history | `test_movement_history_timeline` (ordered steps with camera code), [08-individual-profile.png](screenshots/08-individual-profile.png) |
| Report generation | `test_report_generation_pdf_and_csv`, `test_report_validation`; PDF and CSV downloaded in every end-to-end run |
| Database persistence | `test_system.py::test_data_persists_across_sessions`; Compose restart of both services with the data still present |
| API responses and error handling | `test_system.py::test_error_responses_are_json`, `test_security_headers`, `test_settings_patch_validation_and_audit`, `test_people.py::test_validation_messages`, `test_report_validation` |
| Low-light conditions | `test_low_light_recognition_with_enhancement` (mean brightness 23 → enhanced → matched); 242 low-light-enhanced live matches in the stored distribution |
| Weapon-class detection | `test_weapons.py` (14), `test_analyze.py::test_photo_check_finds_knife_and_handgun_not_car`, `test_uploaded_video_is_analysed_end_to_end`; offline evaluation in section 13 |
| Video / photo input | `test_analyze.py` (10); `live_analyze_check.py` (33 checks) and `ux_walkthrough.py` steps 4, 6 and 7 through the real UI |
| Unknown-person handling | `test_recognition_on_unseen_photos`, `test_unknown_logged_once_after_two_checks`, `test_no_face_does_not_count_as_check`; Unknown recorded in every end-to-end run |

## 9. Feature status

**Implemented and tested.** Authentication with roles, session expiry, rate limiting, bootstrap admin and no default password. Dashboard with real counts, FPS/latency and the LIVE/DEMO indicator. Camera management for RTSP/HTTP, uploaded video, browser camera and the demo generator: start, stop, reconnect, connection test, masked credentials and the kill switch. YOLOv8 + ByteTrack detection and tracking. InsightFace enrollment with quality checks, duplicate-face prevention and encrypted templates. Recognition with a configurable threshold and Unknown fallback. Low-light enhancement. Sightings, face records and events. Search and trace with filters, pagination, thumbnails and CSV export. Movement history. Reports in PDF and CSV. Human review. Audit log. Retention. Settings. All application routes plus sign-in, including Start here, Analyse video / photo, the Guide and password-free demo onboarding; axe-core WCAG A/AA audit shows no violations across 18 views. Weapon-class detection (model stage, confirmation rule, cooldown, object-only events with evidence, human review, alert bar, Weapon alerts tab, dashboard and report sections, labelled DEMO prop). Video upload and sample analysis with progress and results; instant photo check. Guided three-step face registration, with photos uploaded or taken with the webcam. **Use my camera** (`/camera`): the signed-in user's own browser camera with live recognition. Chunked uploads of videos up to 500 MB. A MySQL/TiDB database for hosted deployments, with evidence, reports and settings kept in the database, keys derived from one master secret and the admin account created from a secret (section 14). Migrations on SQLite, PostgreSQL and MySQL/TiDB. Docker image. Docker Compose. Native install.

**Implemented but not tested.**
- Local USB webcam source (`webcam`, device index): no camera hardware in the validation host (see item 18).
- CUDA execution: device selection is unit-tested with mocks (`test_device.py`), but no GPU was available for a real run.
- The systemd unit and nginx/TLS examples in [DEPLOYMENT.md](DEPLOYMENT.md).
- The Vite development proxy (`pnpm dev`). Validation used the production build served by FastAPI.
- Weapon-class detection on real CCTV footage: it was measured on close-up photographs and the bundled clip only (section 13).
- Manual accessibility review. The automated axe-core WCAG 2.0/2.1 A and AA audit passes on every page ([a11y_audit_2026-11-27.txt](evidence/a11y_audit_2026-11-27.txt)), but automated rules cover only part of WCAG. No screen-reader session or full keyboard-only walkthrough was recorded.

**Partially implemented.**
- *Cross-camera identity continuity.* Movement history lists each camera's independent face matches in time order, and the UI states that track IDs are scoped to a camera and session. There is no appearance-based re-identification across cameras, and none is claimed.
- *Horizontal scaling.* Camera workers run inside the API process, so one deployment scales vertically. Split cameras across instances for more streams.

**Blocked.**
- Physical USB webcam and real CCTV hardware. RTSP was exercised with a real RTSP server and H.264 stream instead.
- GPU throughput measurements.

## 10. Known limitations found during testing

- **CPU throughput.** One 1280×720 stream runs at about 5–10 analysed frames/s (75–230 ms per frame) on 6 vCPU with YOLOv8n plus face analysis. Several simultaneous cameras share the CPU.
- **Small objects** such as phones and books at a distance are often missed by `yolov8n`. `yolov8s.pt` or larger improves this at higher cost ([MODELS.md](MODELS.md)).
- **Calibration data is small and synthetic.** The default threshold must be validated on the deployment's own authorized data.
- **Weapon-class sensitivity is limited.** At the default settings 35% of photos containing a weapon-class object raised an alert, and none of 103 objects smaller than 1% of the picture was found (section 13). An absent alert proves nothing.
- **Licences.** Ultralytics YOLOv8 (including the Open Images V7 weapon-class weights) is AGPL-3.0, and the InsightFace pretrained models are for non-commercial research only. Commercial deployments must substitute licensed models.
- **No multi-factor authentication.** Place RTVIS behind an identity-aware proxy if MFA is required.
- **Sandbox-only workarounds** (not part of the product): the sandbox exports `APP_ENV=PROD`, so commands set `RTVIS_ENV` explicitly; Compose used the host-network override because the sandbox cannot create bridge networks.

## 11. Reproducing these results

```bash
# backend suite (about 2.5 minutes on 6 vCPU, real models included)
cd backend && RTVIS_ENV=testing .venv/bin/python -m pytest -v -p no:cacheprovider
# the same tests against a MySQL or TiDB server: a throwaway schema is created, migrated and dropped afterwards
#   (the file holds mysql://user:password@host:port/; or export RTVIS_CI_MYSQL_URL instead of --url-file)
cd backend && RTVIS_ENV=testing .venv/bin/python ../scripts/run_against_mysql.py --url-file /path/to/dsn -- .venv/bin/python -m pytest -v -p no:cacheprovider tests/test_event_writes.py tests/test_cameras.py
# frontend
cd client && pnpm typecheck && pnpm build
# against a running instance (default http://127.0.0.1:3000)
python3 scripts/demo_access_smoke.py
python3 scripts/ux_walkthrough.py         # beginner path through the real UI, writes screenshots/ux-*.png
RTVIS_E2E_ADMIN_PASSWORD=… python3 scripts/e2e_register_and_recognise.py   # webcam registration, live recognition on Use my camera, chunked upload
python3 scripts/live_analyze_check.py     # photo checks and the sample weapon video through the API
python3 scripts/check_color_tokens.py     # no running server needed
# weapon-model evaluation (downloads Open Images V7 validation photos into the cache first)
backend/.venv/bin/python scripts/weapon_eval.py fetch --cache data/runtime/weapon_eval
# optional fictional SYN-A001 / sample video data for real-model integration tests
RTVIS_ADMIN_PASSWORD=… python3 scripts/setup_sample_env.py --base http://127.0.0.1:3000
RTVIS_ADMIN_PASSWORD=… python3 scripts/capture_screenshots.py
RTVIS_ADMIN_PASSWORD=… python3 scripts/browser_camera_smoke.py
RTVIS_ADMIN_PASSWORD=… python3 scripts/a11y_audit.py          # downloads axe-core 4.10.2 unless --axe is given
RTVIS_ADMIN_PASSWORD=… backend/.venv/bin/python scripts/container_smoke.py --seconds 40
# RTSP: MediaMTX with the test config, then the smoke test
docker run -d --rm --name rtvis-rtsp --network host -v "$PWD/scripts/mediamtx-test.yml:/mediamtx.yml:ro" bluenviron/mediamtx:1.21.4
RTVIS_ADMIN_PASSWORD=… backend/.venv/bin/python scripts/rtsp_smoke.py --seconds 30
# clean installs
scripts/verify_native_install.sh
scripts/verify_compose.sh        # add COMPOSE_OVERRIDE=scripts/compose.host-network.yml RTVIS_PORT=3200 where bridge networking is unavailable
```

## 12. Password-free demo and onboarding verification

| Requirement | Result | Evidence |
| --- | --- | --- |
| Public entry advertises Admin, Operator and Viewer roles without credentials | PASS | `GET /api/auth/demo` returned enabled and all three roles; [demo_access_smoke.txt](evidence/demo_access_smoke.txt) exercises the login-page role card. |
| Demo sessions are properly role-scoped and account/password administration is blocked | PASS | 13 dedicated backend tests in `test_demo_access.py`, included in the full run (106 tests at the time: [pytest_full_demo_access.txt](evidence/pytest_full_demo_access.txt); 133 now: [pytest_full_2026-11-27.txt](evidence/pytest_full_2026-11-27.txt)). |
| Role switcher and demo exit work in the navbar | PASS | Browser smoke switches Viewer → Operator and exits to the login page ([demo_access_smoke.txt](evidence/demo_access_smoke.txt)). |
| First-open tour is shown per role, dismissible and reopenable; Guide route is present | PASS | Browser smoke confirms the first-open tour for Viewer and Operator; UI smoke and axe audit include `/guide`. The navbar launcher is implemented in `Layout.tsx`. |
| Demo access defaults off in production unless explicitly enabled; explicit enablement warns | PASS | `test_demo_access.py` covers production defaults and explicit enablement; runtime configuration and warning are in `backend/app/config.py` and startup. |
| In-app test commands and demo exercise limitations are documented | PASS | Guide page verified in the UI and audited; README and `docs/DEMO_WORKFLOW.md` updated. |

## 13. Weapon-class detection, video/photo input and the guided interface (2026-11-27)

### 13.1 Offline model evaluation

[`scripts/weapon_eval.py`](../scripts/weapon_eval.py) ran each candidate model on Open Images V7 **validation** photographs: 323 images with at least one human-drawn weapon-class box and 600 images with no weapon labelled (300 with people, 300 without; seed 20261126). An *alert* is at least one weapon-class box at or above the threshold; *localised* means it overlaps a ground-truth box with IoU ≥ 0.5. Images without weapon labels are a weaker negative set than verified weapon-free images. Full tables: [weapon_model_eval_640.txt](evidence/weapon_model_eval_640.txt) ([json](evidence/weapon_model_eval_640.json)), [weapon_model_eval_960.txt](evidence/weapon_model_eval_960.txt) ([json](evidence/weapon_model_eval_960.json)).

| Model, size, threshold 0.25, default classes | Photos with a weapon raising an alert | Localised | False alerts (600 photos) | Weapon stage latency, CPU median / p95 |
| --- | --- | --- | --- | --- |
| `yolov8n-oiv7`, 640 px | 69/323 (21.4%) | 64/323 (19.8%) | 0/600 | 65.2 / 96.2 ms |
| **`yolov8s-oiv7`, 640 px (shipped default)** | **114/323 (35.3%)** | **113/323 (35.0%)** | **0/600** | **114.5 / 172.1 ms** |
| `yolov8s-oiv7`, 960 px | 114/323 (35.3%) | 109/323 (33.7%) | 2/600 | 205.5 / 321.7 ms |

Per class for the shipped default (`yolov8s-oiv7`, 640 px, 0.25; images with an alert): knife 39/59 (66.1%), kitchen knife 14/25 (56.0%), dagger 26/40 (65.0%), sword 4/24 (16.7%), handgun 13/17 (76.5%), rifle 60/86 (69.8%), shotgun 24/39 (61.5%), generic "weapon" 16/135 (11.9%). By object size (ground-truth boxes found): smaller than 1% of the frame 0/103, 1–10% 17/196, larger than 10% 194/396. 960 px doubled the cost without finding more and added false alerts, so 640 px is the default. These are close-up photos: CCTV footage, with smaller and blurrier objects, is expected to do worse. Weapon-class alerts are therefore advisory, and the UI says so wherever they appear.

### 13.2 End-to-end checks

| Check | Result | Evidence |
| --- | --- | --- |
| Photo check: knife photo / handgun photo / car photo | knife 0.85 / handgun found / no weapon-class object | `test_analyze.py::test_photo_check_finds_knife_and_handgun_not_car`, [live_analyze_check.txt](evidence/live_analyze_check.txt) |
| Photo check: unregistered Person C | face found, not recognised | `test_photo_check_reports_unknown_face`, live check |
| Sample clip (15 s) through the live pipeline | completed at about 9 frames/s; 2 alerts (knife 0.85, handgun 0.94), `source_mode=live`, no person attached, evidence stored; nothing for the car; the person/object model also reported a cell phone (×2) and a suitcase (×1) in the clip | `test_uploaded_video_is_analysed_end_to_end`, live check, [ux-10-video-results.png](screenshots/ux-10-video-results.png) |
| DEMO camera prop | labelled DEMO alert (`synthetic=true`, `model_source=demo-script`, no person) | `test_weapons.py::test_demo_camera_raises_labelled_demo_weapon_alert` |
| Guided registration and recognition | wizard reached the result step through the existing-record (HTTP 409) path; a *different* photo of Person A returned "AI match: Synthetic Person A (SYN-A001), similarity 0.91 vs threshold 0.45" | [ux_walkthrough.txt](evidence/ux_walkthrough.txt) steps 5–6, [ux-08-photo-recognised.png](screenshots/ux-08-photo-recognised.png) |
| Review | drawer offers *Confirm weapon present* / *False alarm* to operators; viewers read only | walkthrough step 8, `test_weapon_filters_summary_and_review` |
| Role limits on Analyse | Viewer sees "Admin role needed" with how to switch | walkthrough step 10, [ux-15-viewer-analyze.png](screenshots/ux-15-viewer-analyze.png) |

### 13.3 Defects found and fixed in this round

- **DEMO identity on two tracks at once.** The live DEMO screenshot showed "Demo Person 04" on two simultaneous tracks. The script now never puts one identity on screen twice (it falls back to Unknown). Covered by `test_demo_scene.py`.
- **Finished video still offered "Stop".** The "completed" status was published from inside the worker thread while it was still alive, so it said `running=true`. Terminal states (`completed`, `error`, `stopped`) now always report `running=false`. The new assertion in `test_uploaded_video_is_analysed_end_to_end` was confirmed to fail with the old code and pass with the fix.
- **Test-order dependency.** The weapon test fixture recorded a `live` event on the DEMO camera, which broke the "DEMO camera records only demo events" test when run after it. The fixture now uses its own camera.
- **Undefined colour classes.** Five Tailwind colour shades used by the Guide, tour and sign-in page were not defined in the theme; they are now defined, and `check_color_tokens.py` guards against regressions.
- **Contrast.** Sample-credit text on the Analyse page failed WCAG AA contrast; fixed (section 2).

## 14. Hosted persistence, chunked upload and live camera recognition (2026-11-28)

The published site had four problems: nobody could sign in (no account existed and demo access is off in production), data was lost whenever the hosting container restarted (SQLite on a temporary disk), videos larger than about 32 MiB failed (the hosting gateway's request limit), and recognising people with a camera was hard to find. The fixes are a MySQL/TiDB database for hosted deployments with evidence and reports stored in it, an admin account created from the `RTVIS_ADMIN_PASSWORD` secret, uploads split into 8 MB chunks, and a **Use my camera** page linked from the sidebar and Start here ([DEPLOYMENT.md](DEPLOYMENT.md) section 11).

### 14.1 Checks

| Check | Result | Evidence |
| --- | --- | --- |
| Full suite on SQLite | 182 passed, 0 failed (section 3) | [pytest_full_2026-11-28.txt](evidence/pytest_full_2026-11-28.txt) |
| Database-sensitive tests on TiDB Cloud Serverless | 81 passed, 0 failed in 12 min 37 s, including the demo camera's 20-frames-in-20-seconds budget (which failed before the background writer), the browser relay and the full pipeline on an uploaded video. Each statement crosses the network (about 220 ms round trip from the test host), which is why the run is slower than on SQLite | [pytest_tidb_2026-11-28.txt](evidence/pytest_tidb_2026-11-28.txt) |
| Register with the webcam, recognised on **Use my camera**, chunked upload (real UI, Chromium fake camera showing a fictional face) | 23 checks passed: the person registered from two webcam photos was shown as an AI match under *In view now* and listed under *Recognised on this camera*; Stop, restart and leaving the page each stopped or started the camera worker; a 22.7 MB video went up in three 8 MB chunks with a progress bar and its analysis started; 0 console errors, page errors or HTTP 5xx | [e2e_register_and_recognise.txt](evidence/e2e_register_and_recognise.txt) |
| Beginner walkthrough after these changes | 10/10 steps, no console, page or server errors | [ux_walkthrough.txt](evidence/ux_walkthrough.txt) |

| Use my camera recognising the person registered from the webcam | Register a face with webcam photos | Large video uploaded in chunks and analysed |
| --- | --- | --- |
| ![Use my camera with an AI match](screenshots/16-use-my-camera.png) | ![Register a face with webcam photos](screenshots/17-register-face-webcam.png) | ![Chunked upload results](screenshots/18-chunked-upload-results.png) |

### 14.2 Defects found and fixed in this round

Running the real code against TiDB, a remote database about 220 ms away from the test host, exposed problems that a local SQLite file hides. The first TiDB run passed 134 of 136 tests; the two failures were a test assumption and the demo camera's frame budget, and investigating them led to the items below.

- **Restarting a camera left it doing nothing.** Pressing Start right after Stop handed back the old worker, which was still winding down and about to exit, so the camera looked started while nothing was analysed. Start now waits up to `STOP_WAIT_SECONDS` (8 s) for the old worker and then starts a new one, or says "The camera is still stopping. Try again in a few seconds."; the browser relay always asks the server to start. `test_camera_restart.py`.
- **Camera thread waited for the database.** Each frame's last-seen update and event rows were written on the camera thread, so a remote database cut the analysed frame rate (the demo camera test failed its 20-frames-in-20-seconds budget on TiDB). Last-seen updates are now coalesced by a background heartbeat writer, and event rows by an ordered background writer with pre-assigned IDs and back-pressure. `test_heartbeat.py`, `test_event_writes.py`.
- **Deadlock between the heartbeat and event writes (MySQL error 1213).** Both transactions locked the same session and sighting rows in different orders. They now share one write lock per camera, and transactions that lose a race are retried (`is_retryable_error`). `test_heartbeat_waits_for_the_cameras_event_writes`, `test_deadlock_in_the_middle_of_a_batch_is_retried_without_orphans_or_duplicates`.
- **One failed write broke every later event of the track (foreign-key error 1452).** After a rollback the logger carried on, so later events referenced rows that were never saved. A failed batch is now saved item by item, and rows that could not be written are never referenced. `test_a_permanent_failure_keeps_the_other_events_and_never_links_to_rolled_back_rows`, `test_queued_events_never_reference_a_row_that_could_not_be_written`.
- **Evidence errors were swallowed.** A database error while storing an evidence crop was logged and ignored, leaving the transaction unusable. It is now passed to the caller, which retries. `test_evidence_storage_passes_database_errors_to_the_caller`.
- **Demo seed took about 7 minutes on TiDB.** It wrote about 1,000 rows one at a time. It now writes them in 8 batched statements. `test_seed_batching.py`.
- **System status did not say which database is in use.** It now reports the type, server version and round-trip time, and the System page shows them.
- **Guard test depended on the environment.** `test_external_database_is_ignored_outside_production` failed under the TiDB runner, which allows external databases; the test now sets that option explicitly.
- **Test runner could leave schemas behind.** `run_against_mysql.py` now drops its throwaway schema when it is terminated (SIGTERM/SIGHUP) as well as on normal exit. A SIGKILL cannot be caught, so after one the `rtvis_ci_*` schema must be dropped by hand.
- **A failed start-up hid its reason.** The first published deployment of these changes stopped about one second after start-up because the `RTVIS_MASTER_KEY` secret was shorter than the required 32 characters. The reason was the last line of a long lifespan traceback, and the hosting log viewer cut that line off. The container now runs `app.cli check-config` first: it names the problem on one line (`RTVIS cannot start: ...`), exits with code 78 and never prints secret values, their lengths or database host names. The lifespan also logs that line before the traceback. The image no longer sets a default `DATABASE_URL`, so it cannot shadow the database supplied by the host. `test_check_config.py` (7 tests).

### 14.3 Limits

The hosted site runs one instance that sleeps when idle, so the first request after a pause can take 10 s or more. Uploaded video files live on the instance's temporary disk and are gone after a restart; everything derived from them (events, sightings, face records, evidence crops and reports) is in the database and stays. Recognition and weapon-class results are advisory and need human review.

## 15. Live weapon detection on the browser camera (2026-12-01)

On **Use my camera**, the operator can see whether the weapon detector has actually analysed frames. Orange boxes and named *Possible …* notices are provisional object detections; a repeated detection can create a separate advisory for human review. The camera panel distinguishes disabled, unavailable, reduced coverage and interrupted analysis, and links to this camera’s alert history. A persistent viewer now resets its frame cursor when Stop → Start creates a new worker.

- A recorded knife photo and a car control went through the authenticated browser-camera ingest and stream sockets with the real models. The knife produced a confirmed overlay and one persisted advisory with no person, sighting or person-track link. Car frames produced no weapon box. This is a functional test, not a measurement of real-world accuracy.
- `backend/tests/test_live_weapon_status.py`: checks runtime states after re-enabling detection, including fallback or missing weights, and immediate delivery of the restarted worker’s first frame. `backend/tests/test_vision_integration.py` exercises the real camera data path. To reproduce from `backend/`, use `RTVIS_ENV=testing .venv/bin/python -m pytest -q tests/test_live_weapon_status.py tests/test_weapons.py tests/test_vision_integration.py -k 'weapon or restarted_camera or detector_status'` with project models installed and an isolated test DB.
- The hosted site's served version and encryption-key preflight were checked separately. At the start of this change the site served `eaa8de2`, not the newer camera code; production preflight rejected the configured master key. No personal camera or live deployment data was used to test detections.
- Chromium fake camera, real inference, temporary SQLite: **Possible knife** appeared on `/camera`; the evidence-backed, object-only event was available for review; capture and the worker stopped; no browser or HTTP errors. [Browser transcript](evidence/live_weapon_camera_2026-12-01.txt) · [Reproduce](../scripts/test_live_weapon_camera.py).

## 16. Brief and angled objects on the personal camera (2026-12-03 UTC)

Same authenticated camera ingest/viewer sockets, same bundled knife photograph digitally tilted 18–38°, same car before and after, 8 JPEGs/s, temporary SQLite, real models and CPU affinity 0–2. Five measured trials per duration/build after warm-up. Stock settings: interval 3 → 2; unchanged detector confidence and two-hit confirmation. Baseline: `5a82d656c7564bae777dc24e43b2f49fa3709e4f`.

| Appearance | First warning: old → new | Median time to first warning | Saved alerts: old → new | Median time to confirmed overlay |
| --- | --- | --- | --- | --- |
| 750 ms (six frames) | 4/5 → 5/5 | 1,152 → 972 ms | 0/5 → 5/5 | none → 1,545 ms |
| 2 seconds (16 frames) | 5/5 → 5/5 | 1,096 → 1,090 ms | 5/5 → 5/5 | 2,000 → 1,742 ms |

Times are from sending the first positive frame to receiving viewer metadata, not hardware capture, screen paint or database-write latency. Medians exclude misses (counts shown separately). All warnings on the 750 ms presentations arrived **after removal**. No negative pre-roll raised a warning. Repeated uses of one photo are not independent examples or an accuracy guarantee. The engineering trials that only changed sampling without keeping an adjacent capture did not produce any short-presentation saved alerts. [Per-trial measurements and implementation fingerprints](evidence/weapon_relay_2026-12-03.json). To reproduce, run `backend/.venv/bin/python scripts/benchmark_weapon_relay.py --checkout /path/to/worktree --output /tmp/rtvis-run.json` against each version with the same weights, dependencies and affinity.

In a separate photo comparison, localized annotations on rotated views went from 32/108 to 36/108; upright coverage stayed at 59/108. The total number of positive views with a localization did not change. These are image rotations, not physical 3-D viewpoints. [Model tradeoffs and caveats](MODELS.md#december-3-angle-coverage-with-the-existing-weights) · [angle evidence](evidence/weapon_orientation_2026-12-03.json).

[234 backend tests passed](evidence/pytest_weapon_release_2026-12-03.txt), including unseen/unknown face recognition, combined camera overlays, uploads and evidence access. The React typecheck and production build passed. [Chromium verification](evidence/live_weapon_camera_2026-12-03.txt): cold camera start showed Possible knife and saved an object-only event, restart with a car stayed clear, both photo controls passed, and a completed uploaded video reported knife and handgun with evidence. A first check had read the face-frame counter before its acknowledgement; the successful harness waited for both it and the independent weapon warning. No physical webcam, physical weapon handling or production records were used.
