# Test results

Everything on this page was produced by running the listed commands against this repository. Raw, unedited output for every run is in [`docs/evidence/`](evidence/). No item is marked **PASS** unless it was executed. Items that could not be executed in the validation environment are marked **BLOCKED**, with the reason.

## 1. Validation environment

| Item | Value |
| --- | --- |
| Host | Manus cloud sandbox, Ubuntu 24.04, 6 vCPU, 23 GB RAM, **no GPU**, no camera hardware |
| Backend | Python 3.12.3, FastAPI, SQLAlchemy 2 + Alembic, pytest 9.2 |
| Frontend | Node v22.23.4, pnpm 11.25.0, React 19 + TypeScript + Vite |
| Browser for UI tests | Chromium 156.0.8078.73 (Playwright); axe-core 4.10.2 for the accessibility audit |
| Models | `yolov8n.pt` (Ultralytics) + ByteTrack (Ultralytics) on PyTorch CPU; InsightFace `buffalo_l` (`det_10g.onnx` + `w600k_r50.onnx`) on ONNX Runtime `CPUExecutionProvider` |
| Databases | SQLite (development, tests, single container); PostgreSQL 16 (Docker Compose, `postgres:16-alpine`) |
| Containers | Docker with Compose v2.40.3. This sandbox's kernel has no iptables `raw` table, so Docker bridge networks cannot be created here. Compose was therefore run with the optional host-network override [`scripts/compose.host-network.yml`](../scripts/compose.host-network.yml); the shipped `docker-compose.yml` is unchanged. |
| Stream server for RTSP tests | MediaMTX v1.21.4 ([`scripts/mediamtx-test.yml`](../scripts/mediamtx-test.yml)), ffmpeg 6.1.1 publishing H.264 over RTSP/TCP |
| Test data | Fictional, AI-generated identities `SYN-A001`, `SYN-B001` (enrolled) and `SYN-C001` (not enrolled), the rendered walkthrough video and OpenCV's `vtest.avi` ([SAMPLE_DATA.md](SAMPLE_DATA.md)) |

## 2. Summary of runs

| Check | What was run | Result | Evidence |
| --- | --- | --- | --- |
| Backend test suite | `RTVIS_ENV=testing .venv/bin/python -m pytest -v -p no:cacheprovider` (all 12 files, real models included) | PASS: 106 passed, 0 failed, 0 skipped (139.62 s) | [pytest_full_demo_access.txt](evidence/pytest_full_demo_access.txt) |
| Real-model measurements | `pytest -v -s tests/test_vision_integration.py tests/test_device.py` | PASS: 15 passed; values in section 4 | [vision_integration_measured.txt](evidence/vision_integration_measured.txt) |
| Frontend typecheck and build | `pnpm typecheck && pnpm build` | PASS (`TYPECHECK_EXIT=0`, `BUILD_EXIT=0`; includes /guide and demo onboarding) | [frontend_build_demo_access.txt](evidence/frontend_build_demo_access.txt) |
| UI smoke | [`scripts/capture_screenshots.py`](../scripts/capture_screenshots.py): real login form, every page, tablet viewport, guided empty state, console/page/5xx errors | PASS: 15 screenshots (14 routes including /guide plus tablet), empty state confirmed, no console, page or server errors | [ui_smoke_demo_access.txt](evidence/ui_smoke_demo_access.txt), [screenshots](screenshots/) |
| Accessibility audit | [`scripts/a11y_audit.py`](../scripts/a11y_audit.py): axe-core 4.10.2 with the WCAG 2.0/2.1 A and AA rules on 14 page views (login plus 13 signed-in views, including /guide) | PASS: 0 violations. An initial guide-command horizontal-scroll finding was fixed by making the blocks keyboard-focusable; this final run has no violations | [a11y_audit_demo_access.txt](evidence/a11y_audit_demo_access.txt) |
| Password-free demo UI flow | [`scripts/demo_access_smoke.py`](../scripts/demo_access_smoke.py): login-page role cards → Viewer demo → first-open tour → mobile navbar switch to Operator → role tour → reopen tour → exit at 390px viewport | PASS, all checks | [demo_access_smoke.txt](evidence/demo_access_smoke.txt) |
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

Run with `cd backend && RTVIS_ENV=testing .venv/bin/python -m pytest -v -p no:cacheprovider`. The suite runs against one temporary SQLite database. It is created from empty by the application's real Alembic migrations at start-up (`upgrade_database()` in the FastAPI lifespan) and deleted when the run ends. Tests share that database and use unique codes and roll numbers instead of relying on a clean state. `test_migrations_upgrade_and_downgrade` additionally migrates a separate empty database up, down and up again. The `integration` tests load the real YOLOv8n and InsightFace models and are skipped automatically only when the weights are not downloaded. In this run they were not skipped. The current 106-test run includes the sign-in-free demo access tests.

| File | Tests | Result | What it covers |
| --- | ---: | --- | --- |
| `test_auth.py` | 22 | 22 passed | Public health check, token-protected routes, login / `/me` / logout, generic wrong-password message with audit, rate limiting (HTTP 429 + `Retry-After`), session expiry, hashed session tokens, 11 role/endpoint permission cases, password change revoking other sessions, last-admin and self-removal protection, single-use WebSocket tickets |
| `test_bootstrap.py` | 3 | 3 passed | `bootstrap-admin` is idempotent; the one-time initial-password file is removed once that account changes its password and kept for other accounts |
| `test_cameras.py` | 9 | 9 passed | RTSP credentials masked in every response and encrypted at rest, invalid URLs and duplicate codes, upload validation (wrong type, wrong camera type, undecodable file), real video upload with connection test, unreachable stream failing cleanly, demo pipeline with labelled DEMO events, kill switch, delete, stream failure and reconnect with the API still responsive |
| `test_cli_prune.py` | 2 | 2 passed | Model pruning keeps the files that are actually loaded and is skipped when that is unknown |
| `test_device.py` | 7 | 7 passed | CPU/GPU selection for PyTorch and ONNX Runtime (mocked GPU), warnings when CUDA is requested without one, and the real providers on this host |
| `test_demo_access.py` | 13 | 13 passed | Demo access defaults, public advertisement and disabled behavior; role-scoped demo logins, viewer/operator write limits, demo account/password restrictions, password-login refusal, role-switch revocation and audit, disabled demo users, rate limit, and bootstrap isolation |
| `test_people.py` | 10 | 10 passed | Registry CRUD, duplicate roll numbers (HTTP 409, case-insensitive), validation messages, notice and consent required for authorization, enrollment blocked until authorized and without files, revocation removing live templates, encrypted embeddings, departments and filters, audit of registry changes |
| `test_search_reports.py` | 11 | 11 passed | Trace by roll number (chronological) and by name with date and camera filters, CSV export equal to the search results, movement-history timeline, event filters and detail, audited human review, dashboard counts, PDF and CSV reports with criteria and disclaimer, report validation, audit-log filters, labelled demo seed data |
| `test_security_config.py` | 3 | 3 passed | Production refuses to start without `SECRET_KEY` and `DATA_ENCRYPTION_KEY`; generated keys are allowed only for a local SQLite database |
| `test_system.py` | 8 | 8 passed | Settings validation and audit, retention purging only expired records, JSON error responses, security headers, system status and logs, redaction of stream credentials in logs, persistence across sessions, Alembic upgrade and downgrade |
| `test_tracker.py` | 10 | 10 passed | Entry after a minimum number of frames and exit only after a timeout (brief loss tolerated), one-frame flickers never logged, objects and untracked detections, class change closing the previous track, identity association and cache expiry, identity cleared on exit, Unknown logged once after two checks, frames with no face, unchecked faces prioritised, threshold below/above with best-template selection |
| `test_vision_integration.py` | 8 | 8 passed | Real YOLOv8n, ByteTrack and InsightFace: enrollment quality checks, refusal of another person's face, recognition on unseen photos, low light, cross-identity similarity, pedestrian tracking, browser relay over WebSocket, full pipeline on an uploaded video |
| **Total** | **106** | **106 passed, 0 failed, 0 skipped** | 139.62 s on 6 vCPU; 7 upstream InsightFace FutureWarnings; [raw output](evidence/pytest_full_demo_access.txt) |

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
| 3 | Frontend starts and loads without console errors | PASS | UI smoke over all 14 routes including /guide plus tablet: "No console errors, page errors or server errors" ([ui_smoke_demo_access.txt](evidence/ui_smoke_demo_access.txt)); browser-camera run likewise |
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
| 21 | Person and object detections show confidence and camera ID | PASS | `test_vision_integration.py::test_full_pipeline_on_uploaded_video` (every stored detection has class, 0–1 confidence, box and camera code) and `test_browser_camera_relay_over_websocket` (live overlay metadata names the camera and gives class + confidence per box); visible in [03-live-monitoring.png](screenshots/03-live-monitoring.png) |
| 22 | Track IDs are namespaced by camera/session | PASS | `test_tracker.py::test_track_entered_after_min_frames_and_exit_after_ttl` (`CAM-1:run:1`); `test_full_pipeline_on_uploaded_video` (`SYN-VID-1:<run>:<n>`, unique per entry); new namespace after an RTSP reconnect |
| 23 | Unknown face remains Unknown | PASS | `test_vision_integration.py::test_recognition_on_unseen_photos` (SYN-C001 best 0.168 → Unknown), `test_full_pipeline_on_uploaded_video` (face_unknown recorded, no unexpected identity), `test_tracker.py::test_unknown_logged_once_after_two_checks` |
| 24 | Threshold below/above behaviour is tested with controlled samples | PASS | `test_tracker.py::test_matcher_threshold_and_best_template`; calibration on the sample set (section 6) |
| **Search and reports** | | | |
| 25 | Search by roll number returns matching records only | PASS | `test_search_reports.py::test_trace_by_roll_number_is_chronological` (every row has the searched roll number) |
| 26 | Date and camera filters work together | PASS | `test_search_reports.py::test_trace_filters_by_name_date_and_camera`; combined roll number + camera CSV export in `test_trace_csv_export` |
| 27 | Empty results show a useful empty state | PASS | UI smoke: unknown roll number → "No sightings found" with spelling guidance and zero rows ([ui_smoke_demo_access.txt](evidence/ui_smoke_demo_access.txt)) |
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
| Movement history | `test_movement_history_timeline` (ordered steps with camera code), [05-individual-profile.png](screenshots/05-individual-profile.png) |
| Report generation | `test_report_generation_pdf_and_csv`, `test_report_validation`; PDF and CSV downloaded in every end-to-end run |
| Database persistence | `test_system.py::test_data_persists_across_sessions`; Compose restart of both services with the data still present |
| API responses and error handling | `test_system.py::test_error_responses_are_json`, `test_security_headers`, `test_settings_patch_validation_and_audit`, `test_people.py::test_validation_messages`, `test_report_validation` |
| Low-light conditions | `test_low_light_recognition_with_enhancement` (mean brightness 23 → enhanced → matched); 242 low-light-enhanced live matches in the stored distribution |
| Unknown-person handling | `test_recognition_on_unseen_photos`, `test_unknown_logged_once_after_two_checks`, `test_no_face_does_not_count_as_check`; Unknown recorded in every end-to-end run |

## 9. Feature status

**Implemented and tested.** Authentication with roles, session expiry, rate limiting, bootstrap admin and no default password. Dashboard with real counts, FPS/latency and the LIVE/DEMO indicator. Camera management for RTSP/HTTP, uploaded video, browser camera and the demo generator: start, stop, reconnect, connection test, masked credentials and the kill switch. YOLOv8 + ByteTrack detection and tracking. InsightFace enrollment with quality checks, duplicate-face prevention and encrypted templates. Recognition with a configurable threshold and Unknown fallback. Low-light enhancement. Sightings, face records and events. Search and trace with filters, pagination, thumbnails and CSV export. Movement history. Reports in PDF and CSV. Human review. Audit log. Retention. Settings. All 11 application routes plus sign-in, including the Guide and password-free demo onboarding; axe-core WCAG A/AA audit shows no violations across 14 views. Migrations on SQLite and PostgreSQL. Docker image. Docker Compose. Native install.

**Implemented but not tested.**
- Local USB webcam source (`webcam`, device index): no camera hardware in the validation host (see item 18).
- CUDA execution: device selection is unit-tested with mocks (`test_device.py`), but no GPU was available for a real run.
- The systemd unit and nginx/TLS examples in [DEPLOYMENT.md](DEPLOYMENT.md).
- The Vite development proxy (`pnpm dev`). Validation used the production build served by FastAPI.
- Manual accessibility review. The automated axe-core WCAG 2.0/2.1 A and AA audit passes on every page ([a11y_audit_demo_access.txt](evidence/a11y_audit_demo_access.txt)), but automated rules cover only part of WCAG. No screen-reader session or full keyboard-only walkthrough was recorded.

**Partially implemented.**
- *Cross-camera identity continuity.* Movement history lists each camera's independent face matches in time order, and the UI states that track IDs are scoped to a camera and session. There is no appearance-based re-identification across cameras, and none is claimed.
- *Horizontal scaling.* Camera workers run inside the API process, so one deployment scales vertically. Split cameras across instances for more streams.

**Blocked.**
- Physical USB webcam and real CCTV hardware. RTSP was exercised with a real RTSP server and H.264 stream instead.
- GPU throughput measurements.
- Publication to a public URL. This is a user-controlled step, and published containers have temporary disks: use PostgreSQL for durable data.

## 10. Known limitations found during testing

- **CPU throughput.** One 1280×720 stream runs at about 5–10 analysed frames/s (75–230 ms per frame) on 6 vCPU with YOLOv8n plus face analysis. Several simultaneous cameras share the CPU.
- **Small objects** such as phones and books at a distance are often missed by `yolov8n`. `yolov8s.pt` or larger improves this at higher cost ([MODELS.md](MODELS.md)).
- **Calibration data is small and synthetic.** The default threshold must be validated on the deployment's own authorized data.
- **Licences.** Ultralytics YOLOv8 is AGPL-3.0, and the InsightFace pretrained models are for non-commercial research only. Commercial deployments must substitute licensed models.
- **No multi-factor authentication.** Place RTVIS behind an identity-aware proxy if MFA is required.
- **Sandbox-only workarounds** (not part of the product): the sandbox exports `APP_ENV=PROD`, so commands set `RTVIS_ENV` explicitly; Compose used the host-network override because the sandbox cannot create bridge networks.

## 11. Reproducing these results

```bash
# backend suite (about 2.5 minutes on 6 vCPU, real models included)
cd backend && RTVIS_ENV=testing .venv/bin/python -m pytest -v -p no:cacheprovider
# frontend
cd client && pnpm typecheck && pnpm build
# against a running instance (default http://127.0.0.1:3000)
python3 scripts/demo_access_smoke.py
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

## 9. Password-free demo and onboarding verification

| Requirement | Result | Evidence |
| --- | --- | --- |
| Public entry advertises Admin, Operator and Viewer roles without credentials | PASS | `GET /api/auth/demo` returned enabled and all three roles; [demo_access_smoke.txt](evidence/demo_access_smoke.txt) exercises the login-page role card. |
| Demo sessions are properly role-scoped and account/password administration is blocked | PASS | 13 dedicated backend tests in `test_demo_access.py`, included in the 106-test full run ([pytest_full_demo_access.txt](evidence/pytest_full_demo_access.txt)). |
| Role switcher and demo exit work in the navbar | PASS | Browser smoke switches Viewer → Operator and exits to the login page ([demo_access_smoke.txt](evidence/demo_access_smoke.txt)). |
| First-open tour is shown per role, dismissible and reopenable; Guide route is present | PASS | Browser smoke confirms the first-open tour for Viewer and Operator; UI smoke and axe audit include `/guide`. The navbar launcher is implemented in `Layout.tsx`. |
| Demo access defaults off in production unless explicitly enabled; explicit enablement warns | PASS | `test_demo_access.py` covers production defaults and explicit enablement; runtime configuration and warning are in `backend/app/config.py` and startup. |
| In-app test commands and demo exercise limitations are documented | PASS | Guide page verified in the UI and audited; README and `docs/DEMO_WORKFLOW.md` updated. |
