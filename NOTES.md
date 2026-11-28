# RTVIS working notes (context preservation)

## Inputs
- User request: /home/ubuntu/upload/pasted_content.txt (full-stack RTVIS build; 10 pages; real AI; demo mode labelled; tests; screenshots; docs; Docker).
- Build pack extracted to /home/ubuntu/reference/real_time_visual_intelligence_manus_pack/ (MANUS_MASTER_PROMPT.md, docs/*.md, DATABASE_SCHEMA.sql, ACCEPTANCE_TESTS.md, config/.env.example, data/samples/people_template.csv with DEMO0001/DEMO0002). The 51-page report itself is NOT in the ZIP.
- Plan: /home/ubuntu/rtvis/plan.md ; TODO: /home/ubuntu/rtvis/TODO.md

## Environment
- Webdev project: /home/ubuntu/rtvis (flexible template, server feature on). Preview port 3000 (runtime.port). Declare dev server with webdev.config PUT runtime/dev-commands. Must serve /manus-routes.json. No X-Frame-Options DENY. Relative URLs. Bearer token auth (sessionStorage) instead of cookies.
- Project env includes MANUS_API_URL / MANUS_API_KEY (runtime presign GET `$MANUS_API_URL/v1/storage/presign/get?path=<key>` with Bearer) -> use from a dev-command env to download generated images.
- Python venv: /home/ubuntu/rtvis/backend/.venv (Python 3.12): fastapi 0.165, SQLAlchemy 2.1.9, alembic 1.20.1, ultralytics 8.4.216, insightface 2.1, onnxruntime 1.32.0 (CPU), torch 2.15 cpu, opencv-python-headless 5.1, reportlab 5.1, cryptography 50, pytest 9.2, lap installed.
- Models downloaded: backend/models/yolov8n.pt ; backend/models/insightface/models/buffalo_l/*.onnx (det_10g, w600k_r50 etc.). Code uses FaceAnalysis(root=models/insightface, allowed_modules detection+recognition).
- InsightFace 2.1: FaceAnalysis.get(img) uses det_model.detect(img, max_num, metric); SCRFD.detect(img, input_size=None, max_num=0, metric, det_thresh). Face class in insightface.app.common.
- InsightFace pretrained models (buffalo_l) are non-commercial research only (https://www.insightface.ai/ , https://pypi.org/project/insightface/). Ultralytics YOLO is AGPL-3.0 (https://docs.ultralytics.com/). Tracking docs: https://docs.ultralytics.com/modes/track (ByteTrack config bytetrack.yaml: track_buffer 30, etc.)
- OpenCV sample pedestrian video: https://github.com/opencv/opencv/raw/master/samples/data/vtest.avi (for person detection/tracking test).

## Generated synthetic test images (Managed Storage, async)
- /manus-storage/async-images/iBHbFOOcmL9mUcA3ggd641/image-1.webp = synthetic_person_a_enroll (fictional South Asian man, ID photo)
- /manus-storage/async-images/iBHbFOOcmL9mUcA3ggd641/image-2.webp = synthetic_person_b_enroll (fictional East Asian woman)
- /manus-storage/async-images/iBHbFOOcmL9mUcA3ggd641/image-3.webp = synthetic_person_c_unknown (fictional middle-aged man, unknown test)
- /manus-storage/async-images/iBHbFOOcmL9mUcA3ggd641/image-4.webp = synthetic_corridor_scene (CCTV corridor with backpack, laptop, phone)
Target local dir: /home/ubuntu/rtvis/data/samples/synthetic/

## Backend files written so far
app/config.py, database.py, models.py (AdminUser, AdminSession, Person, FaceEnrollment, Camera, TrackingSession, Sighting, DetectionEvent, FaceRecognitionRecord, IncidentReport, AuditLog, SystemSetting), security.py (scrypt, Fernet, mask/redact), settings_store.py, audit.py (record_audit, LOG_BUFFER, LOGIN_LIMITER), deps.py (Bearer sessions, require_role, TICKETS for WS), schemas.py, vision/{types,detector,face,tracker,demo,registry}.py, services/{evidence (BUS + encrypted evidence), camera_sources, serializers, event_service (TraceLogger), camera_manager (CAMERAS), query_service, report_service, retention (enroll_images etc.), seed}.py, api/auth.py, api/people.py.
Remaining: api/cameras.py, api/events.py, api/reports.py, api/admin.py, api/ws.py, main.py, cli.py, alembic, tests, frontend (client/), docs, Docker, scripts.
Known fix needed: report_service.compile_report identity param -> `None if include_unknown else "known"`.
Python LSP shows unresolved imports (env config issue) — verify with real imports/pyright CLI instead.

## Progress update (2026-11-23 17:12)
- Written & import-verified: api/cameras.py, events.py, reports.py, admin.py, ws.py, main.py (lifespan, middleware 500 handler, SPA serving, /api/health), migrations.py, bootstrap.py (no default pw; BOOTSTRAP_ADMIN_USERNAME/PASSWORD env), cli.py (migrate, create-admin, reset-password, seed-demo, clear-demo, download-models, check-models, add-video-camera, retention).
- Alembic: backend/alembic.ini, alembic/env.py, script.py.mako, versions/0001_initial.py; upgrade/check/downgrade/upgrade verified.
- IMPORTANT: sandbox shell exports APP_ENV=PROD. Config reads RTVIS_ENV first. Use RTVIS_ENV=development locally + in dev command.
- Fixed: AuditOut explicit build (ORM .metadata collision); 500 handling in middleware; compile_report identity; RetentionScheduler; stop_all alive only; enroll via run_in_threadpool; enrollment clash check (face matching another person rejected); people_template.csv copied to data/samples (seed => 8 people DEMO0001-0008, 3 demo cams).
- scripts/smoke_api.py passes (temp DB /tmp/smoke; admin/Admin123456x op1/Operator12345 view1/Viewer123456; server 127.0.0.1:8811).
- Local assets: data/samples/synthetic/synthetic_person_{a,b,c}.jpg, synthetic_corridor.jpg, synthetic_person_{a,b}_alt.png (AI variations of same fictional identities). data/samples/video/vtest.avi from https://raw.githubusercontent.com/opencv/opencv/4.x/samples/data/vtest.avi (795 frames 10fps 768x576; /master/ URL returns HTML).
- Real InsightFace buffalo_l measurements (cosine): A-Aalt 0.909, B-Balt 0.819, impostor pairs 0.094-0.201; darkened A (lum 15) raw 0.91 / CLAHE 0.888; quality det A .873 B .858 C .903 Aalt .868 Balt .712.
- Dev command "web" port 3000 is a TEMP fetch command -> replace with real app command. Delete scripts/_fetch_generated_assets.py before delivery.

## Progress update (2026-11-23 17:29)
- Backend tests written: backend/tests/{conftest,test_auth,test_people,test_cameras,test_tracker,test_search_reports,test_system,test_vision_integration}.py + backend/pytest.ini. RESULT: 74 passed in 75s (full suite incl. real models). pypdf installed in venv (add to requirements-dev).
- Integration measured (docs/_integration_run.log): A_alt->A 0.909, B_alt->B 0.819, C best 0.168 (Unknown); low-light A_alt brightness 23.2 -> CLAHE enhanced, similarity 0.805 matched; walkthrough video pipeline: events=18 {track_entered 7, track_exited 7, face_recognized 3, face_unknown 1}, sightings 7, face_records 14 (1 enhanced), no object_detected in corridor segment (small objects w/ yolov8n).
- scripts/make_sample_video.py -> data/samples/video/synthetic_walkthrough.mp4 (727 frames, 48.5s, 15fps, 1280x720).
- Smoke server job killed.
- Client: /home/ubuntu/rtvis/client (pnpm 11.25 pinned, pnpm-workspace.yaml allowBuilds esbuild/@tailwindcss/oxide; vite 8.3.8, react 19.3, react-router-dom 7.18, recharts 3.11, tailwind 4.3.5 via @tailwindcss/vite, sonner, lucide-react 1.78, fontsource inter/manrope/ibm-plex-mono, TS 5.9.3). Written: package.json, vite.config.ts (proxy /api,/ws -> :8000), tsconfig.json, index.html, public/favicon.svg, public/manus-routes.json, src/index.css (theme tokens ink/signal/warn/fault), src/lib/types.ts.
- Change build script to "tsc --noEmit && vite build" (no project refs).
- System status running_cameras items = {camera_id,camera_code,mode, running,state,message,fps,latency_ms,frames_processed,active_tracks,started_at,counts}.
- BUS messages: {type:'event',data:EventOut} {type:'camera_status',camera_id,data:snapshot} {type:'settings',data:values} hello/ping.
- Audit actions: sighting.reviewed, event.reviewed, export.trace_csv, export.events_csv, export.report_download, report.generated, camera.*, person.*, enrollment.*, settings.updated, demo.seeded/cleared, auth.login/logout/login_failed.

## Frontend progress (2026-11-23 17:46)
Written in client/src: main.tsx, App.tsx (lazy pages), lib/{api.ts (+uploadWithProgress, downloadFile, fetchBlobUrl, wsUrl), format.ts (naive ts = UTC), hooks.ts, types.ts}, auth/AuthProvider.tsx, realtime/EventStream.tsx, components/{ui.tsx, domain.tsx, Layout.tsx (useSystem ctx, kill switch, LIVE/DEMO indicator, RequireRole), RecordDrawers.tsx (EventDrawer, SightingDrawer w/ review), charts.tsx, LiveViewer.tsx (canvas overlays), BrowserRelay.tsx, PersonForm.tsx}, pages/{Login, NotFound, Dashboard, LiveMonitoring, People, PersonProfile, Sightings, Trace, Reports, Cameras}.tsx.
REMAINING: pages/Settings.tsx (tabs: processing, retention, admins, audit, logs, system(models/demo), account(password)) -> then pnpm build & fix.
Admin API facts: PATCH /api/settings admin; GET /api/system/logs admin; retention/run admin returns stats; demo seed/clear admin (403 if DEMO_MODE false); models/load admin returns {ok, errors, vision}; /api/admins admin; PATCH admins blocks self-demote; audit operator, action prefix filter (like action%), actor exact.
## 17:59 dev command 'web' now runs uvicorn on :3000 (fresh DB). Credentials in .secrets/dev-credentials.txt. Settings.tsx + pages/settings/* written; tsc + vite build pass. Added LinkButton to ui.tsx.

## 18:06 progress
- Settings page done (pages/Settings.tsx + pages/settings/{SettingsForm,ProcessingTab(Processing+Retention),AdminsTab,LogsTab(Audit+Logs),SystemTab(System+Account)}.tsx), lib/coco.ts, LinkButton in ui.tsx (replaced Link>Button nesting in NotFound/Trace/Cameras/LiveMonitoring). tsc exit 0, vite build OK.
- .gitignore created (backend/data, backend/models, .venv, node_modules, client/dist, .secrets, .env).
- Sample alt PNGs converted to JPG 1224x1632 q90; webp dupes + _fetch_generated_assets.py deleted.
- pytest: 74 passed in 72.7s. New measures: A_alt->A 0.912, B_alt->B 0.819, C best 0.168; low-light brightness 23.2 sim 0.817; pipeline events=18 (7 entered, 7 exited, 3 recognized, 1 unknown), sightings=7, face_records=15, enhanced=1.
- Dev command 'web' = uvicorn :3000 serving client/dist (verified /api/health, /manus-routes.json 200 JSON).
- Accounts: admin/operator/viewer, passwords in .secrets/dev-credentials.txt (admin 5WT5R3Nm11i9um5g, operator TIyVOwwWahBtg5hX, viewer Rr8GoQUQeVordgEt).
- scripts/setup_sample_env.py (idempotent; enrolls SYN-A001/SYN-B001, cameras SAMPLE-WALK, SAMPLE-PEDS, BROWSER-01, --with-demo-data) ran OK; demo seed: people 8, cameras 3, sightings 225, events 767.
- Live run SAMPLE-WALK (operator): face_recognized SYN-A001 sim 0.906/0.757/0.907, SYN-B001 0.8225, face_unknown 1 (person C); fps ~5.7-8.5, latency ~104-151ms on CPU. Viewer gets 403 on stop-all and PATCH settings.
- scripts/capture_screenshots.py (system python3 + /usr/bin/chromium) -> docs/screenshots/01..14 png; no console/page/5xx errors.
- TODO fix: LiveMonitoring "Recent events" empty on load (only WS buffer) -> preload from /api/events?camera_id.

## 2026-11-24 11:12 progress (session 3)
- UI fixes: ui.tsx controlClasses() (w-full unless caller passes w-*), SettingsForm/SystemTab card bodies p-5, LiveMonitoring preloads /api/events?camera_id (merge with WS, dedupe). tsc 0, build OK.
- audit.py: alembic.runtime.plugins/migration loggers -> WARNING.
- config: ALLOW_GENERATED_KEYS (prod only w/ SQLite inside DATA_DIR), uses_local_sqlite, absolute sqlite path mkdir fix (bug: sqlite://// paths didn't create parent dir).
- security._load_or_create_local_secret honours that; tests/test_security_config.py (3).
- cli bootstrap-admin (idempotent; env BOOTSTRAP_* or generated pw printed + DATA_DIR/.secrets/initial-admin-password 600); bootstrap.discard_initial_password called from auth password change, admin PATCH reset, cli reset-password. tests/test_bootstrap.py (3).
- admin PATCH /api/admins uses Depends(require_admin).
- New files: backend/requirements.txt, requirements-dev.txt, Dockerfile (node22 web -> pydeps venv CPU torch, opencv headless swap -> runtime non-root rtvis, tini, models baked DOWNLOAD_MODELS), docker/entrypoint.sh (migrate, bootstrap-admin, SEED_DEMO, uvicorn $PORT), docker-compose.yml (postgres16 + app, keys required), .env.example, .dockerignore, scripts/gen_api_docs.py -> docs/API_ENDPOINTS.md (66 ops) + docs/openapi.json.
- Docker: installed docker.io + docker-buildx in sandbox; dockerd started via `sudo dockerd &`; build needs `--network=host` (no iptables raw table). Build log /tmp/docker_build.log (BUILD_EXIT line at end). Image tag rtvis:test.
- Facts: tables admin_users, admin_sessions, people, face_enrollments, cameras, tracking_sessions, sightings, detection_events, face_recognition_records, incident_reports, audit_logs, system_settings. Low-light: CLAHE LAB + gamma when brightness < low_light_brightness_threshold. Enrollment checks: consent/notice/authorized, single face, brightness<40 too dark, blur, min size; quality_score composite (not model output).
- Build-pack defaults differ: FACE_RECOGNITION_THRESHOLD 0.75 & yolov8s; we use 0.45 (measured same 0.76-0.91 / diff 0.17) and yolov8n (CPU) -> document.
- Remaining: docs (README, ARCHITECTURE, API, MODELS, SAMPLE_DATA, PRIVACY, TROUBLESHOOTING, DEMO_WORKFLOW, MANUAL_TEST_GUIDE, TEST_RESULTS, DATABASE), full pytest, recapture screenshots, validation agent, TODO update, logoUrl, deploy config, commit/push, zip.

## 2026-11-24 11:40 progress (session 3, cont.)
- Docker image rtvis:test built OK (BUILD_EXIT=0). After `download-models --prune` (new CLI flag, keeps only ONNX files the analyzer loaded: det_10g.onnx + w600k_r50.onnx; deletes zip; 418 MB freed) image = 3.18 GB (was 4.02 GB), models dir 189 MB. Runs as uid 10001 rtvis; DATA_DIR/.secrets 700, files 600.
- scripts/container_smoke.py (new): health, SPA, deep-link fallback, manus-routes (10), 401 unauth, login, models/load, SYN-A001 enrolled, start SAMPLE-WALK, runtime polling, events source_mode live, sighting for SYN-A001, report PDF/CSV, logout -> 401. Run after setup_sample_env.py.
  - SQLite container: PASS. fps 6.9-9.8, latency 83-128 ms; 16 events {track_entered 6, track_exited 6, face_recognized 3, face_unknown 1}; SYN-A001 cosine 0.907/0.774 (earlier run 0.908/0.793).
  - (First run while dev worker competed for CPU: ~1.9 fps/500 ms -> CPU contention note for docs.)
  - PostgreSQL 16 (postgres:16-alpine, host net port 5433): alembic migrated 12 tables + alembic_version; BOOTSTRAP_ADMIN env admin created; smoke PASS; 20 events; SYN-A001 0.912/0.763; embeddings stored as Fernet text (gAAAAA..., 512-d) in face_enrollments.embedding_ciphertext; audit actions: camera.created, export.report_download, person.created, enrollment.created, auth.login, camera.video_uploaded, auth.logout, report.generated, camera.started/stopped, system.models_loaded, admin.created. Demo seed -> 403 when DEMO_MODE=false (image default).
  - Key policy: Postgres without SECRET_KEY -> "ConfigurationError: SECRET_KEY must be provided through the environment in production. (ALLOW_GENERATED_KEYS=true is only honoured for the bundled SQLite database inside DATA_DIR.)" startup fails.
- Full pytest: 82 passed in 77.8 s (before new tests). New tests since: tests/test_cli_prune.py (2), test_browser_camera_relay_over_websocket (PASS: sent 363, processed 363, events track_entered 6, track_exited 6, face_recognized 3, face_unknown 1; viewer ticket on ingest -> close 4401), test_logs_redact_stream_credentials (PASS). Need full re-run -> expect 85.
- Vision measured (pytest -s): A_alt->A 0.912, B_alt->B 0.819, C best 0.168; low-light brightness 23.2 sim 0.817; pipeline events=16 {face_recognized 3, track_exited 6, track_entered 6, face_unknown 1} sightings=6 face_records=15 enhanced=1.
- Evidence copied to docs/evidence/ (pytest_full.txt, vision_integration_measured.txt, container_smoke_sqlite.txt, container_smoke_postgres.txt, docker_build_summary.txt).
- UI polish: People filters w-48 + labels "Real and demo / Real records only / Demo records only"; demo people use <ModeBadge mode="demo"/> (DEMO) instead of "Synthetic"; PersonProfile notice title "DEMO record"; Live camera card stacks controls above KeyValue (Source break-all). Screenshots recaptured (no console errors).
- Facts for docs: settings defaults recognition_threshold 0.45 (0.1-0.95), detection_confidence 0.35, frame_skip 3, max_processing_fps 10, min_track_frames 3, track_ttl_seconds 5, identity_cache_seconds 20, sighting_dedupe_seconds 10, face_min_size 36, low_light_enhancement true, low_light_brightness_threshold 80, object_classes [person, backpack, handbag, suitcase, laptop, cell phone, book, bottle], store_evidence true, retention_days 30, processing_enabled true. Password policy >=10 chars letters+digits; scrypt. Sliding inactivity session expiry ACCESS_TOKEN_MINUTES (30). Login rate limit 5 / 900 s. WS ticket single-use 45 s. /api/docs, /api/redoc, /api/openapi.json. Vite dev server :5173 proxies /api,/ws to VITE_BACKEND (default http://127.0.0.1:8000). Storage DATA_DIR/{uploads,evidence,reports,.secrets}. Sample video 727 frames @15fps 1280x720 (A alt walk, B alt, C unknown, A low light, corridor objects). MAX_FACES_PER_FRAME 3, stream max width 960, frames resized to max width 1280.
- data/samples/README.md does not exist yet (referenced by tests) -> create.

## 2026-11-24 11:58 progress (docs phase)
- DONE docs: README.md (root), docs/ARCHITECTURE.md (verified vs code), docs/API.md (verified), docs/DATABASE.md (verified), docs/MODELS.md (verified), diagrams/architecture.(mmd|png), diagrams/pipeline.(mmd|png).
- TODO docs: SAMPLE_DATA.md + data/samples/README.md, PRIVACY_SECURITY.md, DEPLOYMENT.md, TROUBLESHOOTING.md, DEMO_WORKFLOW.md, TEST_RESULTS.md (acceptance checklist from pack docs/ACCEPTANCE_TESTS.md + 4-category feature status), delete/replace docs/_integration_run.log (and its .gitignore exception).
- NEW code this phase: backend/app/vision/device.py (INFERENCE_DEVICE auto|cpu|cuda; onnx_providers, torch_device), FaceAnalyzer(device=) + .providers/.runtime, YoloTracker(device=), registry status adds inference_device + detector.device; config.inference_device; .env.example INFERENCE_DEVICE; SystemTab shows Device; types.ts detector.device?; detector error hint fixed to `download-models`. tests/test_device.py (7 tests). scripts/calibrate_threshold.py (--samples | --dataset DIR, FMR/FNMR table, gap). setup_sample_env docstring fixed (C not registered). YOLO test prints stats.
- Full pytest (before device tests): 84 passed in 134 s -> docs/evidence/pytest_full.txt + pytest_junit.xml. Per file: auth 22, bootstrap 3, cameras 8, cli_prune 2, people 9, search_reports 11, security_config 3, system 8, tracker 10, vision_integration 8. Now +7 device = 91 expected. 7 warnings = insightface FutureWarning (third-party).
- Vision re-run (15 passed): A_alt 0.912, B_alt 0.819, C 0.168, low-light 23.2 -> 0.817; relay sent 363 processed 363 {entered 6, exited 6, recognized 3, unknown 1}; full pipeline events=18 {entered 7, exited 7, recognized 3, unknown 1} sightings 7 face_records 15 enhanced 1; vtest 40 frames: max persons/frame 5, unique IDs 6, persistent 3. Saved docs/evidence/vision_integration_measured.txt.
- docs/evidence/live_similarity_distribution.txt: 3461 live face records: A matched 486 (0.753-0.913, 242 low-light), B matched 244 (0.803-0.828), unknown 2731 (0.167-0.219).
- docs/evidence/threshold_calibration_samples.txt: 2 genuine (0.819-0.912), 8 impostor (0.092-0.197).
- No app.config.ts exists in this project (custom FastAPI project) -> skip logoUrl step unless webdev skill says otherwise.
- Pending after docs: rebuild client (pnpm build), restart dev server, full pytest (expect 91), regenerate API docs (gen_api_docs.py), validation subagent, TODO.md checkboxes, webdev deploy config, git commit+push, source zip, final reply.
- 12:08 DONE: SAMPLE_DATA.md, data/samples/README.md, PRIVACY_SECURITY.md, DEPLOYMENT.md, TROUBLESHOOTING.md (all fact-checked). Dockerfile comment fixed (~195 MB models). NEXT: DEMO_WORKFLOW.md, TEST_RESULTS.md, remove _integration_run.log.
- 12:11 DONE DEMO_WORKFLOW.md (verified labels). NEXT: TEST_RESULTS.md
- 12:16 Added tests: test_stream_failure_and_reconnect_keep_api_responsive (cameras), test_registry_changes_are_audited (people), enrollment.created audit assert in vision fixture. Full run 92 passed (before people audit test) -> expect 93. Client rebuilt.
- 12:18 deploy config set (Dockerfile, /api/health) rev4; dev server restarted (health ok); app.config.ts logoUrl created (docs/brand/rtvis-logo-512.png)
- 12:19 UI smoke re-run: 13 screenshots re-captured (01-login not listed as saved? check), "No console errors, page errors or server errors." EXIT=0 -> docs/evidence/ui_smoke.txt. Chromium /usr/bin/chromium 156.
- Evidence facts for TEST_RESULTS.md:
  * Full pytest 92 passed / 130.8 s (before test_registry_changes_are_audited) -> docs/evidence/pytest_full.txt + junit. Re-run final full to get 93 and overwrite evidence.
  * Container SQLite smoke: ALL CHECKS PASSED; 16 events {entered 6, exited 6, recognized 3, unknown 1}; SYN-A001 sightings 2 sims [0.907, 0.774]; fps 6.89-9.31, latency 93.6-127.6 ms (first frame 2415 ms warm-up); PDF 5758 B, CSV 4624 B; env production, db sqlite.
  * Container Postgres smoke: ALL CHECKS PASSED; 20 events {entered 8, exited 8, recognized 3, unknown 1}; sims [0.912, 0.763]; db postgresql.
  * Docker build BUILD_EXIT=0; pruned 418 MB InsightFace files, kept det_10g.onnx + w600k_r50.onnx; image rtvis:test 3.18 GB.
  * Acceptance mapping (pack ACCEPTANCE_TESTS.md) -> tests: setup(container build/start, health, ui_smoke no console errors, test_migrations_upgrade_and_downgrade + container start on empty volumes, demo: test_demo_camera_pipeline_records_labelled_events/test_seed_creates_labelled_demo_data); auth(test_login_me_logout, test_wrong_password_is_generic_and_audited, test_login_rate_limit, test_role_based_access, test_protected_routes_require_token, test_session_expiry, test_tokens_are_stored_hashed, ws ticket tests); registry(test_create_list_get_update_delete, test_duplicate_roll_number_rejected, test_enrollment_blocked_until_authorized, people enrollments no 'embedding' keys (test_people l.110), test_revoking_authorization_revokes_templates, test_embeddings_encrypted_at_rest); video(test_demo_camera..., webcam BLOCKED no hardware, test_invalid_stream_url_and_duplicates + test_unreachable_stream_test_fails_cleanly, test_stream_failure_and_reconnect_keep_api_responsive, test_events_filters_and_detail (objects backpack/laptop/cell phone), tracker key "CAM-1:run:1" in test_track_entered..., unknown: test_recognition_on_unseen_photos C 0.168 + full pipeline face_unknown, threshold: test_matcher_threshold_and_best_template + calibrate script); search(test_trace_by_roll_number_is_chronological only DEMO0001 + sorted, test_trace_filters_by_name_date_and_camera, empty state = UI EmptyState (not automated), test_movement_history_timeline, test_trace_csv_export, test_report_generation_pdf_and_csv asserts 'Human verification required','DEMO DATA','Generated'); privacy(test_registry_changes_are_audited, enrollment.created assert in vision fixture, export.trace_csv, report.generated/export.report_download, auth.login/logout; test_logs_redact_stream_credentials, test_rtsp_credentials_are_masked_and_encrypted; test_retention_purges_only_old_records; test_kill_switch_blocks_starts).
  * Track key format {camera_code}:{run_id}:{track_id} (vision/tracker.py:74).
- NEXT: TEST_RESULTS.md, remove docs/_integration_run.log (+.gitignore), regenerate API docs, final full pytest (93), validation subagent, TODO.md ticks, commit+push, zip, final reply.
- 12:37 SESSION PROGRESS (after compaction #2):
  * Final full pytest 93 passed (130.19 s, EXIT=0) -> docs/evidence/pytest_full.txt/junit. Per file: auth 22, bootstrap 3, cameras 9, cli_prune 2, device 7, people 10, search_reports 11, security_config 3, system 8, tracker 10, vision_integration 8 (112 s). AFTER that run I strengthened 3 tests (pass individually): test_trace_csv_export (rows == search results exactly, combined roll+camera filter, Filters preamble), test_report_generation_pdf_and_csv (+ "Gate audit","Filter criteria","Time window (UTC)","All cameras"), test_revoking_authorization_revokes_templates (VISION matcher matches before revoke, unknown/no_templates after). => MUST re-run full pytest before commit.
  * scripts/capture_screenshots.py: added empty-state check (/trace roll NO-SUCH-ROLL-000 -> "No sightings found" + "Check the roll number spelling", 0 rows). ui_smoke.txt re-run EXIT=0, models loaded (11-settings-system shows Device cpu, Loaded, Templates 2).
  * docs/_integration_run.log deleted + .gitignore whitelist removed. API docs regenerated (66 operations).
  * frontend_build.txt: TYPECHECK_EXIT=0, BUILD_EXIT=0, 2568 modules.
  * native_fresh_install.txt (/home/ubuntu/fresh_install.sh, clean copy of 171 git-shippable files via git ls-files|tar, unset APP_ENV): pip ~2m12s, migrate, download-models --prune (418 MB freed), check-models OK, bootstrap-admin (pw redacted, verified 0 occurrences), pnpm install --frozen-lockfile + build, uvicorn :3100 health ok, setup_sample_env, container_smoke ALL PASSED: 20 events {entered 8, exited 8, recognized 3, unknown 1}, sims [0.915, 0.765], steady fps 6.94-9.25, latency 89.4-127.2 ms. EXIT=0.
  * compose_smoke.txt (/home/ubuntu/compose_smoke.sh + sandbox-only override /home/ubuntu/compose.sandbox.yml: host networking since sandbox kernel lacks iptables raw table -> bridge fails; app PORT 3200, db -p 5434). docker-compose-v2 2.40.3 installed via apt. Pre-check: unfilled .env.example -> "required variable ... is missing a value". up --build OK, db healthy then app, "Database migrated to head.", "Created administrator 'admin' from BOOTSTRAP_ADMIN_*", smoke ALL PASSED 18 events {7,7,3,1} sims [0.912,0.765], fps 6.51-9.59, latency 89.2-139.7; restart both -> SYN-A001 still present enrollment_count 1, database postgresql, env production. down -v cleanup, env file removed. EXIT=0.
  * Other e2e: SQLite container 16 events sims [0.907,0.774] fps 6.89-9.31 lat 93.6-127.6 first 2415 ms; PG container 20 events [0.912,0.763] fps 6.34-9.49 lat 75.8-132.0.
  * RTSP: scripts/rtsp_smoke.py (new) + scripts/mediamtx-test.yml (user rtvis/streampw, paths all_others). MediaMTX v1.21.4 container rtvis-rtsp (--network host, :8554) running; ffmpeg 6.1.1 libx264 publisher. First attempt failed (path not configured) -> fixed config. Re-run job_65JkWtr1 -> docs/evidence/rtsp_smoke.txt (check result).
  * NEXT IDEA: browser webcam e2e via Chromium --use-fake-device-for-media-stream --use-fake-ui-for-media-stream --use-file-for-fake-video-capture=<mjpeg>; UI: Live monitoring, BROWSER-01 camera, button "Share this device's camera", badge "Relaying · N sent · M processed" (components/BrowserRelay.tsx, SEND_FPS 8, WS /ws/cameras/{id}/ingest).
  * Then: write docs/TEST_RESULTS.md (structure: env, summary of runs, suite per file, real-model measurements, e2e table, calibration, acceptance checklist 34 rows, brief test areas, feature status 4 categories, limitations, reproduce), final pytest, validation subagent, TODO ticks, commit/push (Co-authored-by trailer NOT required: git-attribution applies only to device_only tasks), zip, final reply.
- 13:03 PROGRESS (session 3):
  * RTSP smoke PASSED (docs/evidence/rtsp_smoke.txt): test conn 2853 ms ok; wrong pw fails 1486 ms w/o echo; outage detected 26 s -> reconnecting; recovered 4 s after stream back; 40 events {exit 18, enter 18, recognized 3, unknown 1}; sightings 18; namespaces RTSP-070554:6adf0b -> 6adf0brc3. MediaMTX container removed. Image used: bluenviron/mediamtx:latest (= v1.21.4).
  * NEW scripts/browser_camera_smoke.py (system python3 + playwright; Chromium fake capture MJPEG 30 fps of synthetic_walkthrough). PASSED: 411 sent / 410 received / 260 analysed (= runtime 260); Stop relaying stops camera; camera "Stop" button also ends relay; no console errors; 23 events {9,9,4 recognized,1 unknown}; SYN-A001 sims 0.886/0.598/0.89; SYN-B001 0.797. Screenshot docs/screenshots/15-live-browser-camera.png. Evidence docs/evidence/browser_camera_smoke.txt.
  * FIX: ws ingest ack now every 10 frames {"frames": accepted, "analysed": worker.stats.frames_processed}; BrowserRelay badge "Relaying · N sent · R received · A analysed" (was misleading "processed"); BrowserRelay tears down on server {"type":"status","state":"stopped"} + toast. Docs API.md/ARCHITECTURE.md/DEMO_WORKFLOW.md updated; README limitation updated (RTSP + browser tested; USB webcam not).
  * NEW scripts/verify_native_install.sh, scripts/verify_compose.sh (DOCKER, COMPOSE_OVERRIDE, RTVIS_PORT env), scripts/compose.host-network.yml. README Tests section lists them.
  * Tests: added assertions test_full_pipeline (events API camera_code, class, confidence 0-1, bbox, track_id SYN-VID-1:<run>:<n> unique) and relay test (meta camera_code + detection class/confidence); fixed Optional type diags. Both pass.
  * Background job job_46qRH95j (/tmp/final_runs.sh): pytest full -> vision measured (-s) -> verify_compose (sudo docker, host-network override, port 3200) -> verify_native_install (port 3100). Results overwrite docs/evidence/{pytest_full,pytest_junit,vision_integration_measured,compose_smoke,native_fresh_install}.txt.
  * docs/TEST_RESULTS.md DRAFTED with placeholders ⟨PYTEST⟩ ⟨VISION⟩ ⟨FRONTEND⟩ ⟨UISMOKE⟩ ⟨NATIVE⟩ ⟨COMPOSE⟩ ⟨SUITE_TABLE⟩ ⟨VISION_TABLE⟩ ⟨E2E_TABLE⟩ ⟨R1⟩ -> fill after runs. Fix the reproduce line: MediaMTX image bluenviron/mediamtx (latest resolved to 1.21.4).
  * NEW scripts/a11y_audit.py (axe-core 4.10.2, WCAG 2.0/2.1 A+AA, fails on serious+). First run FAILED: color-contrast on all pages (ink-400 #6b747b = 3.6-4.08:1) + aria-conditional-attr (audit table tr aria-expanded). FIXED: ink-400 -> #868f96 (5.2-5.9:1), LogsTab row expand now a <button aria-expanded aria-label>. NEXT: rebuild client, re-run a11y audit -> docs/evidence/a11y_audit.txt, re-run UI smoke + screenshots (colors changed), frontend_build evidence, then browser_camera_smoke again (screenshot 15).
  * After that: fill TEST_RESULTS, update feature status (a11y automated audit now tested; manual screen-reader review not), validation subagent, TODO ticks, NOTES, commit+push, zip, final reply.
- 13:13 FINAL RUNS (all EXIT=0): pytest 93 passed (128.9 s); vision -s 15 passed (A 0.912, B 0.819, C 0.168, low light 0.817; full pipeline 16 events, 6 sightings, 13 face records); Compose PG (18 events, SYN-A001 0.91/0.771, persistence after restart); native fresh install (16 events, 0.912/0.784). a11y re-run after fixes: 0 violations on 13 views (docs/evidence/a11y_audit.txt). Frontend build + UI smoke re-run (screenshots 01-14 refreshed). Browser camera smoke re-run: 410 sent/400 received/288 analysed (server 294), 26 events, SYN-A001 0.877/0.637/0.888/0.881. TEST_RESULTS.md filled (no placeholders). README (a11y command), DEPLOYMENT (verify_compose), TROUBLESHOOTING (bridge network / host-network override) updated. API_ENDPOINTS.md regenerated: unchanged. Secret scan of docs/scripts/evidence: clean. TODO.md: all 11 ticked with evidence. Validation subagent job_oGXmjPUW running (read-only).
- 13:22 VALIDATION (job_oGXmjPUW, read-only): 3 confirmed doc issues, all fixed: (1) TEST_RESULTS claimed a fresh DB per test -> corrected (one session DB built by Alembic at startup; separate migration up/down test); (2) a11y "13 signed-in views" -> "login + 12 signed-in"; (3) API.md said uploads are verified by decoding -> made it TRUE: new camera_sources.probe_video_file(); POST /api/cameras/{id}/video now returns 422 "could not be decoded as video..." and deletes the file; source_display + audit include resolution. Regression assertion added to test_upload_validation. Live check on dev server: garbage .mp4 -> 422, has_video stays false; vtest.avi -> 200 "(7.8 MB, 768x576)". Full pytest re-run: 93 passed (124.3 s) -> evidence regenerated. API_ENDPOINTS.md regenerated: unchanged. Dev server restarted.

## REQUEST 2026-11-24 13:42 (user): demo access without signing in + role switcher + onboarding + demo playground + how to run tests
User words: "provide an 'without signing' and 'other option'... admin operator viewer put in the navbar... to view the entire application. Also tell me how to run a test... Provide me a demo mode where I could just play around... Explain to me how to use the application. Whenever I open the application show me an explanatory thing... Provide me demo things to use the application."
Credentials already given to user (dev): admin / operator / viewer in .secrets/dev-credentials.txt. Checkpoint before this work: 85f1c5c (pushed; auto_publish false).
PLAN:
 B1 config: DEMO_ACCESS setting (env DEMO_ACCESS; default on in development/testing? -> on when environment != production; production only if DEMO_ACCESS=true explicitly, warn in log).
 B2 GET /api/auth/demo (public) -> {enabled, roles:[{role,username,description}]}; POST /api/auth/demo-login {role} -> same shape as /api/auth/login; ensures demo users demo-admin/demo-operator/demo-viewer (unusable random password, flag is_demo or username prefix), audit auth.demo_login; 404/403 when disabled.
 B3 demo sessions cannot: create/update/delete administrators, change/reset passwords (403 "Not available in a demo session"). Everything else per role.
 B4 tests: test_demo_access.py (disabled -> 403; enabled -> token for each role; viewer still 403 on writes; demo user cannot manage admins; switching role; audit; password login impossible for demo users).
 F1 Login page: "Explore without signing in" panel with 3 role cards (Admin / Operator / Viewer) when enabled.
 F2 Top bar: DEMO SESSION pill + "Viewing as <role>" switcher (calls demo-login with other role, swaps token) + Exit demo; visible only for demo users.
 F3 Welcome tour modal on first open (localStorage rtvis.tour.v1 per username), steps per page with Go-to links; reopen via "Guide" (?) button in top bar.
 F4 New page /guide "Guide & demo playground": what it is, how it works (pipeline), page-by-page how-to, role matrix, hands-on demo tasks with deep links (start SAMPLE-WALK, DEMO-CAM-01, search SYN-A001, review a sighting, generate report, switch to viewer, browser camera, enroll person), how to run tests (commands), FAQ/limits. Add to nav + manus-routes.json (11 pages).
 F5 Sample data loader if fresh instance lacks samples (check what seed/cli exists: seed.py, setup_sample_env.py) -> maybe admin button "Load sample data" on guide.
 S: update capture_screenshots.py / a11y_audit.py / browser_camera_smoke.py to pre-dismiss tour (add_init_script localStorage) ; add guide to audits.
 D: README (Demo access + how to run tests), DEMO_WORKFLOW, API.md, SECURITY doc, TEST_RESULTS, API_ENDPOINTS regen.
 Then: pytest, build, UI smoke, a11y, commit+push, reply with how to use + how to run tests.
PROGRESS 13:50 — BACKEND DONE (not committed): models.AdminUser.is_demo + alembic 0002_demo_users (up/down verified); config demo_access (None=on unless production) + demo_access_enabled; GET/POST /api/auth/demo (DEMO_ROLES, DEMO_LIMITER 60/15min/IP, role switch revokes previous demo session, audit auth.demo_login {role,switched_from}); password login refuses is_demo; deps.forbid_demo_session on create/update/delete admins + /auth/password; bootstrap/cli/last-admin checks exclude is_demo; startup warning in prod. tests/test_demo_access.py 13 tests pass (38 with auth+bootstrap).
VERIFIED ROLE MATRIX (from code): VIEWER read everything (dashboard, live view WS stream, people list, search, history, sightings, reports list/download, settings GET). OPERATOR + camera start/stop/test/reconnect/stop-all/resume, browser-camera ingest WS, review events/sightings, generate reports, audit log read. ADMIN + cameras create/edit/delete/upload video, people create/edit/delete/enroll/revoke (enroll+authorize are ADMIN only), settings PATCH, model load, retention run, demo seed/clear, delete reports, accounts (blocked for demo).

PROGRESS 16:20 — FRONTEND AND DOCS IN PROGRESS (not committed). AuthProvider has `enterDemo`; login fetches public demo access and renders three role cards. Navbar `DEMO SESSION`, Viewing as selector, Exit, Guide link and reopenable Tour launcher. `WelcomeTour.tsx` first-open per username+role; `Guide.tsx` role matrix, page map, safe checklist, Admin demo-seed button, test commands. `/guide` route and 11-route manifest; `container_smoke.py` updated. Tour suppression/localStorage in screenshot, axe and browser-camera automation. README/.env.example/API.md/DEMO_WORKFLOW/PRIVACY_SECURITY updated; OpenAPI + API_ENDPOINTS regenerated. `pnpm typecheck && pnpm build` PASS; py_compile scripts PASS. Backend targeted tests 38 pass; full pytest running as job_Pw4uv9vZ. Need re-read/update TODO completion, TEST_RESULTS with actual run result/evidence; run UI and a11y; optionally browser smoke; check route manifest; inspect frontend accessibility; finish API tests; git commit/push, rebuild zip.
FULL BACKEND TEST RESULT (2026-11-25 16:21): `RTVIS_ENV=testing .venv/bin/python -m pytest -v -p no:cacheprovider` → 106 passed, 0 failed, 0 skipped; 139.62s; 7 third-party InsightFace FutureWarnings. Raw output saved `docs/evidence/pytest_full_demo_access.txt`.
PROGRESS 16:26 — Full pytest 106/106 pass (139.62s, 7 third-party warnings); UI smoke 15 images over 14 routes+tablet, no console/page/server errors; axe on 14 views first identified focusable scroll region on /guide, fixed test `<pre>` blocks with tabIndex=0, rerun 0 violations. New `scripts/demo_access_smoke.py` PASS: password-free role entry, Viewer tour, navbar switch to Operator, per-role tour, exit; raw output in docs/evidence/demo_access_smoke.txt. Guide test commands and README updated; TODO completion evidence updated. Next: final build/typecheck after edits, inspect diff and config, commit/push with checkpoint receipt, rebuild source archive.
MOBILE RESPONSIVE GAP FIX 16:34 — Read-only validation agent noted hidden navbar demo role control under sm breakpoint. Made role select and tour launcher visible on mobile; compact DEMO badge. Expanded `demo_access_smoke.py` to 390×844, checking role selector visibility, role switch, tour reopen, and Exit. Final smoke passes all checks; final frontend typecheck/build passes; axe desktop audit 14 views 0 violations.

## 2026-11-26 — Weapon-class detection (in progress)

### External facts (sources)
- Ultralytics publishes YOLOv8 n/s/m/l/x weights pretrained on Open Images V7 (601 classes): https://docs.ultralytics.com/datasets/detect/open-images-v7
  mAP50-95 (val, all classes): n 18.4, s 27.7, m 33.6. Dataset YAML is AGPL-3.0. Citation: Kuznetsova et al., IJCV 2020.
- Weights: https://github.com/ultralytics/assets/releases/download/v8.3.0/yolov8n-oiv7.pt (7,226,939 bytes,
  sha256 3851dfbf39ed2a076b1f39215cc22dba64eb5646f282bf964703785b0bed6a41) and yolov8s-oiv7.pt (22,986,811 bytes,
  sha256 4663086e1b8edbc4202a9ec589b03195ed149ef8aa8beeb4b503e0e35ff1731a). Local copies: /home/ubuntu/weapon_eval/weights/.
- OIV7 weapon-relevant class ids: Axe 14, Baseball bat 26, Bomb 53, Bow and arrow 59, Cannon 87, Chainsaw 103, Dagger 150,
  Hammer 234, Handgun 238, Kitchen knife 292, Knife 296, Missile 336, Rifle 423, Scissors 438, Shotgun 457, Sword 512,
  Tank 519, Weapon 580. COCO yolov8n.pt only has baseball bat 34, knife 43, scissors 76 (no firearms).
- Open Images download page: https://storage.googleapis.com/openimages/web/download_v7.html — validation images are
  served from https://s3.amazonaws.com/open-images-dataset/validation/<id>.jpg; box CSV has IsGroupOf/IsDepiction flags.
- Held-out evaluation set built by scripts/weapon_eval.py (cache /home/ubuntu/weapon_eval): 323 positive validation images,
  600 negatives (seed 20261126, half with people), all CC BY 2.0. Validation box counts: Handgun 24, Rifle 135, Shotgun 54,
  Weapon 333, Knife 80, Kitchen knife 32, Dagger 50, Sword 27, Baseball bat 22, Bow and arrow 29, Axe 0, Scissors 1, Hammer 1.
- Reports: /home/ubuntu/weapon_eval/report_640.txt + report_640.json (copy to docs/evidence/weapon_model_eval.txt).

### Design decisions
- Second-stage "weapon-class detector" (`app/vision/weapons.py`): shared Ultralytics YOLO predict (lock-guarded, lazy in
  VISION registry), restricted to catalog classes. Falls back to the COCO weights (knife/scissors/baseball bat only) when
  the OIV7 file is missing; status reports "reduced coverage". Env: WEAPON_MODEL_PATH, ENABLE_WEAPON_DETECTION.
- Catalog (canonical lower-case labels). Default on: knife, kitchen knife, dagger, sword, axe, handgun, rifle, shotgun,
  weapon (generic). Optional: baseball bat, scissors, hammer, chainsaw, bow and arrow.
- Pure-logic `WeaponTracker`: IoU association between weapon-stage frames, alert after `weapon_min_hits` consecutive
  hits, per-camera per-class cooldown, TTL. One `weapon_detected` event per confirmed candidate with encrypted evidence.
- Runtime settings: weapon_detection_enabled, weapon_confidence, weapon_classes, weapon_frame_interval, weapon_min_hits,
  weapon_alert_cooldown_seconds (audited via existing settings.updated).
- New event type `weapon_detected` (event_type is String(32), no DB constraint -> no migration). detection_class = label,
  track_id = `<cam>:<run>:w<n>`, metadata: model, family, hits, source (oiv7|coco|demo-script), advisory text. No person
  association, no "suspect" wording. Review: verified = reviewer confirmed, rejected = false alarm.
- API: events filter works as is; add `/api/alerts/weapons/summary`; dashboard gets window.weapon_alerts, series.weapons,
  recent_weapon_alerts; `/api/events/classes?event_type=`; reports get weapon section + summary; system status gets
  vision.weapon; CLI download-models fetches the weapon weights with sha256 check.
- Demo: DemoScene occasionally draws a labelled prop ("knife") -> demo weapon alerts; seed adds a few synthetic alerts.
- Frontend: red overlay + label "Possible <class> · verify", global alert bar + toast, dashboard card, Sightings
  "Weapon alerts" tab, drawer advisory + review labels, Settings section, System status row, Guide/tour copy.
- Tests: tests/test_weapons.py (tracker logic, settings, persistence, API, reports, RBAC) and a real-model test on
  attributed CC BY sample images in data/samples/weapons/ plus an uploaded-video end-to-end run.

### Code map (for implementation)
- camera_manager.CameraWorker.run(): live -> VISION.new_tracker(); _process_frame(frame, tracker, settings) builds events via
  TrackManager.update / apply_face, then logger.handle(events, frame, settings); stats.counts by kind; _publish_frame meta
  `detections: tracks.overlay(...)`.
- event_service.TraceLogger.handle(): one SessionLocal per batch, `_event()` builds DetectionEvent, BUS.publish({"type":"event"}).
- settings_store.SettingSpec kinds bool/float/int/list (list forces "person", max 40); describe() feeds the UI form.
- query_service.dashboard_stats(): window.counts all/live/demo, object_classes, hourly series keys persons/recognized/unknown/objects.
- Frontend: lib/format.ts (EVENT_LABELS, CLASS_LABELS), components/domain.tsx (EventTypeBadge), LiveViewer.tsx (COLORS),
  Layout.tsx (header, useSystem), pages Dashboard/LiveMonitoring/Sightings, RecordDrawers.tsx (ReviewPanel),
  settings/ProcessingTab.tsx + SettingsForm.tsx (ClassPicker uses COCO_CLASSES), SystemTab.tsx, Guide.tsx, WelcomeTour.tsx.

### Measured evaluation (2026-11-26, report_640.txt / report_960.txt in /home/ubuntu/weapon_eval; copy to docs/evidence)
Default alert classes (axe, dagger, handgun, kitchen knife, knife, rifle, shotgun, sword, weapon); 323 positive / 600 negative
Open Images V7 validation photos; "alert" = >=1 box >= conf; "localised" = IoU>=0.5 with a GT box.
- yolov8s-oiv7 @640: CPU median 114.5 ms (p95 172.1). conf 0.25: 114/323 (35.3%) images alerted, 113 localised,
  0/600 false alerts, box precision 0.986. conf 0.35: 101/323 (31.3%), 0/600. conf 0.10: 151/323 (46.7%), 1/600.
  Per class @0.35 images: knife 35/59 59.3%, kitchen knife 13/25 52%, dagger 23/40 57.5%, sword 3/24 12.5%,
  handgun 13/17 76.5%, rifle 55/86 64%, shotgun 19/39 48.7%, weapon 11/135 8.1%. Tools off (baseball bat 0/18 w/o tool set;
  with tool set at 0.35 baseball bat 8/18, bow and arrow 4/12).
  By size @0.35 boxes: small <1% 0/103, medium 1-10% 15/196 (7.7%), large >10% 170/396 (42.9%).
  Family agreement: bladed 86/88, firearm 89/92.
- yolov8n-oiv7 @640: median 65.2 ms. conf 0.25: 69/323 (21.4%), 0/600. conf 0.35: 51/323 (15.8%). knife only 14/59.
- yolov8n COCO @640 (knife only): median 42.5 ms; conf 0.35: 28/323 (8.7%), 2/600 false alerts; no firearm class (rifle 0/86).
  With tools (knife/scissors/baseball bat) @0.35: 67/323, 3/600 false alerts (knife x3, baseball bat x1).
- 960 px: yolov8s-oiv7 median 205.5 ms; conf 0.35: 89/323 (27.6%) — WORSE than 640 (101/323) and 1/600 false alert;
  small 1/103. yolov8n-oiv7 @960 conf 0.35: 45/323. => keep imgsz 640.
Decision: default model yolov8s-oiv7.pt @640, weapon_confidence 0.25, frame interval 3, min hits 2, cooldown 30 s.
Fallback: COCO yolov8n.pt (knife/scissors/baseball bat). Key limitation: small objects (<1% of frame) essentially never detected.

### Implementation progress (2026-11-26)
- Done: app/vision/weapons.py (catalogue, WeaponDetector, WeaponTracker, overlay), config.py (ENABLE_WEAPON_DETECTION,
  WEAPON_MODEL_PATH=models/yolov8s-oiv7.pt, WEAPON_CONFIDENCE=0.25, WEAPON_IMGSZ=640, weapon_model_file),
  settings_store.py (weapon_* specs, kind weapon_list with options), registry.py (weapon_detector(), weapon_status(),
  record_weapon_inference(), status()["weapon"]).
- Next: evidence.save_context_evidence, demo prop (DemoScene.weapon_truth, DemoSource.weapon_truth), camera_manager
  weapon stage, event_service weapon_detected, query/dashboard/report/events API, cli download, seed, frontend, tests, docs.

### Progress 2026-11-27 (session 3)
- GitHub: project connected via webdev canonical transfer -> https://github.com/tnex0734-ops/rtvis (PRIVATE), origin now GitHub.
  Every checkpoint push to origin/main syncs GitHub. NOTE: publishing.auto_publish is TRUE (user setting) -> each checkpoint publishes.
- New user scope (2026-11-27): weapon detection + "allow me to put input of a video" + make interface easy to understand
  (how things work, how to show a demo, add data, register faces). Plan: Start-here home, Analyze page (video + photo), guided
  enrollment, per-page "How this page works" help, simpler nav.
- Backend done this session: evidence.save_context_evidence; demo prop (PROP_WINDOW 6-15 s/cycle, knife even / handgun odd cycles);
  DemoSource.weapon_truth; event_service.TraceLogger.handle_weapons (weapon_detected, publishes "event" + "weapon_alert");
  services/weapon_stage.py (WeaponStage, own thread in live, inline in demo, drops frames when busy);
  camera_manager integration (snapshot weapon/progress/counts, meta detections + weapon + progress);
  camera_sources OpenCVSource.progress(); schemas CameraRuntime counts/progress/weapon, ReportCreate.include_weapons;
  query_service dashboard weapon_alerts/series.weapons/window.weapon_classes; events /events/classes?event_type=,
  /events/weapon-summary; admin models/load loads weapon; report_service weapon section; api/analyze.py
  (POST /api/analyze/video admin, GET /api/analyze/videos, GET /api/analyze/videos/{id}, POST /api/analyze/photo operator);
  services/photo_analysis.py; cameras.store_video helper. Weights copied to backend/models/yolov8s-oiv7.pt (sha ok).
- Existing 106 tests pass after weapon stage integration (before analyze/report edits).
- TODO next: seed weapon events, CLI download/check weapon weights, tests/test_weapons.py + test_analyze.py, frontend, docs.
- Session 3 cont.: seed adds 1-2 DEMO weapon alerts per demo camera; CLI download-models fetches OIV7 weights with sha256 (--skip-weapon),
  check-models loads weapon detector; .env.example + Dockerfile WEAPON_MODEL_PATH. Samples: data/samples/weapons/ (3 CC BY 2.0 Open Images
  photos, ATTRIBUTION.csv) + data/samples/video/weapon_photo_sample.mp4 (scripts/make_weapon_sample_video.py; real model: knife 0.84-0.90,
  handgun 0.87-0.94, car none). New endpoints: GET /api/analyze/samples, GET /api/analyze/samples/{key}/file, POST /api/analyze/sample {key}.
  Tests: tests/test_weapons.py (14) + tests/test_analyze.py (10) -> full suite 130 passed (164 s).
- Frontend: types/format/api (fetchFile) done; components/PageHelp.tsx; pages/Home.tsx (Start here). Subagents: job_48mRGUuW
  (LiveViewer, LiveMonitoring, Sightings weapons tab, RecordDrawers, domain) and job_1fVQZAtI (SettingsForm/ProcessingTab, SystemTab,
  Dashboard, Reports, Settings). Me: Analyze page, RegisterFaceWizard, Layout nav/alert bar, App routes (/ = Home, /dashboard), Guide,
  WelcomeTour, People ?register=1, manus-routes.json.
- Session 3 (UI integration, 17:35): subagents done (typecheck ok). Wrote pages/Analyze.tsx, components/RegisterFaceWizard.tsx
  (409 -> "Add photos to this person"; re-reads person after enroll; duplicate photo => "already registered"), People (?register=1,
  guided button, PageHelp), Layout (nav groups Start/Watch & analyse/Review & records/Set up/Help; WeaponAlertBar hidden on "/";
  toast on weapon_alert throttled 15 s), App routes (/ Home, /dashboard, /analyze), Guide + WelcomeTour (key v2, "Welcome to RTVIS"),
  manus-routes.json, label renames. index.css: added signal-200/700/900/950 + fault-200 (previously referenced but undefined;
  found by NEW scripts/check_color_tokens.py). Legend palette: lime=match, white=unknown, cyan=object, red=weapon.
- NEW scripts/live_analyze_check.py -> docs/evidence/live_analyze_check.txt: 33 PASS (knife 0.85, handgun 0.94 alerts, live, no person,
  evidence; car none; Person C unknown; ~9.3 fps; COCO also reported cell phone x2 + suitcase x1 on the clip).
- NEW scripts/ux_walkthrough.py (demo admin, no password) -> docs/screenshots/ux-01..15 + docs/evidence/ux_walkthrough.txt: all 10 steps
  PASS; Person A alt photo -> AI match SYN-A001 sim 0.91 vs 0.45. Updated capture_screenshots.py / a11y_audit.py (18 routes, tour v2),
  demo_access_smoke.py (Welcome to RTVIS + 6 task cards).
- TODO now: photo result scrollIntoView; check duplicate "Demo Person 04" on two demo tracks (vision/demo.py); rerun walkthrough,
  demo smoke, screenshots, a11y (need RTVIS_ADMIN_PASSWORD from .secrets/dev-credentials.txt), full pytest; docs; commit+push.
- Session 3 (18:00): FIXED demo.py duplicate identity (_dedupe_identities; tests/test_demo_scene.py 3); FIXED camera_manager snapshot
  running=false for TERMINAL_STATES (assert in test_analyze end_to_end; proven to fail w/o fix); weapon_event fixture uses own camera
  (test-order pollution). Analyze: idleMessage on LiveViewer, weapon count col-span-2, contrast ink-500->ink-400; Settings "People & faces".
  Accuracy text corrected to 0.25 default (knife 66%, handgun 77%, rifle 70%, sword 17%; 114/323; 0/103 small; 0/600 FA).
- Evidence: pytest_full_2026-11-27.txt 133 passed; ux_walkthrough 10/10; demo_access_smoke_2026-11-27; ui_smoke_2026-11-27 (18 routes);
  a11y_audit_2026-11-27 0 violations; frontend_build_2026-11-27; weapon_model_eval_640/960 txt+json; RELEASE_FACTS_2026-11-27.md.
- Docs done: README, TEST_RESULTS (sections 12/13), subagent did MODELS/PRIVACY/SAMPLE_DATA/data README/DEMO_WORKFLOW/ARCH/TROUBLESHOOTING.
- REMAINING: TODO.md ([x] + fix 02-dashboard ref), plan.md (outcome; endpoint is /api/events/weapon-summary), regen API docs,
  delete stale screenshots (02-dashboard,03-live-monitoring,04-registered-individuals,05-individual-profile,06-sighting-history,
  07-search-trace,08-reports,09-camera-management,10-settings-processing,11-settings-system,12-settings-audit,13-settings-admins,14-usage-guide),
  restart web, health, commit + push, final reply.
- Session 3 wrap-up (18:05): TODO.md weapon items [x] with outcomes + video/photo input and first-time-user UI items; plan.md endpoint
  fixed (/api/events/weapon-summary) + Outcome section; gen_api_docs.py now includes the analyze router (76 operations, was 69);
  13 stale screenshots removed (no references left); link check 180 relative links / anchors, 0 problems. Committed and pushed.

## Session 4 (2026-11-28) — user: "allow me to put a input video from my side ... register faces ... recognise when a camera sees them"
FINDINGS (verified):
- Published site https://rtvis-fzjarozz.manus.space (deploy eaa8de2, hosting on_demand) : /api/auth/demo -> enabled:false (prod).
  Prod logs (manus-webdev-logs; field 'message'): instance restarts every ~30-60 s idle; every start prints
  "RTVIS first start: created administrator 'admin'" + random password -> new empty SQLite each time. Models never finish preload.
  => user cannot sign in and nothing persists. ROOT CAUSE of request.
- Gateway body limit: 20 MB POST reaches app (401); 40 MB -> 413 "Request Entity Too Large" (Cloud-Run-like 32 MiB). => chunked upload required.
- Enabled managed DB (features.database true, one-way, revision 5). DSN shape: mysql://<user>:<password>@<TiDB Cloud gateway, us-east-1>:4000/<db>?ssl={"rejectUnauthorized":true} (Node-style ssl option; RTVIS drops it and uses DATABASE_TLS=auto).
  TiDB v8.5.3 serverless: FK enforced (tidb_enable_foreign_key=1), CHECK ignored, sql_mode ONLY_FULL_GROUP_BY+STRICT, utf8mb4_bin,
  pessimistic txn, CREATE DATABASE allowed (use rtvis_ci_* schema for tests, then DROP), GET_LOCK works. Prod schema empty.
- Dev command now pins DATABASE_URL=sqlite:///./data/rtvis.db, RTVIS_MASTER_KEY= RTVIS_ADMIN_PASSWORD= (never point dev/tests at prod DB).
  /tmp/.dsn (600) holds DSN copy for CI-schema tests only; delete at end.
- Platform guidance: app signing secret must be an app-specific protected secret (not MANUS_JWT_SECRET). Secrets via webdev.request_secrets card.
  Declared secrets are required for publish (409 required_secret_missing) -> request before push.
- Container FS ephemeral; files to move to DB: evidence (save_/load_/delete_evidence in services/evidence.py), reports (report_service.reports_dir,
  api/reports.py download+delete, retention.py), keys (.secrets), initial admin password. Uploaded videos stay ephemeral (handle has_video=false).
PLAN: A) PyMySQL+certifi; config: mysql->mysql+pymysql, strip ssl query, TLS ctx, pool_recycle 240; guard: non-prod ignores external DB unless
  ALLOW_EXTERNAL_DATABASE=true; RTVIS_MASTER_KEY (HKDF -> secret_key + Fernet); key-check canary; RTVIS_ADMIN_USERNAME/PASSWORD bootstrap with
  marker (reset only when marker exists and env pw changed); @compiles mysql Text->MEDIUMTEXT, DateTime->DATETIME(6), LargeBinary->LONGBLOB;
  stored_files table (kind,name,chunk) chunked 4 MB; migration 0003; GET_LOCK around alembic on mysql.
  B) chunked video upload API (/api/analyze/uploads, 8 MB chunks) + client; C) /camera "Use my camera" page (get-or-create personal browser camera,
  operator+), recognition toasts, "in view now"; webcam capture in RegisterFaceWizard; Home card; Guide. D) tests (SQLite + TiDB CI schema), docs,
  request secrets card (RTVIS_ADMIN_PASSWORD, RTVIS_MASTER_KEY), push, verify published.
PROGRESS (session 4, 18:18):
- DONE backend: config (mysql norm, ALLOW_EXTERNAL_DATABASE guard, DATABASE_TLS, RTVIS_MASTER_KEY, RTVIS_ADMIN_USERNAME/PASSWORD aliases,
  populate_by_name), database.py (@compiles Text/DateTime/LargeBinary/Float for mysql, mysql_tls_enabled, pool_recycle),
  models.StoredFile + alembic 0003_stored_files, services/blobstore.py, evidence/reports/retention -> blobstore (db=db passed),
  security HKDF derive_key/key_source, bootstrap env admin with marker + verify_encryption_key canary, migrations.py advisory locks
  (GET_LOCK) + startup_lock, env.py reuses connection, main._bootstrap, cli bootstrap-admin env mode, requirements PyMySQL/certifi,
  cameras.attach_uploaded_file/check_video_name, services/upload_sessions.py + /api/analyze/uploads (create/PUT chunk/GET/DELETE/finish),
  POST /api/cameras/personal (MYCAM-xxxxxx, operator+), start of upload cam w/o file -> 409 message, CORS PUT.
- scripts/run_against_mysql.py (--url-file /tmp/.dsn) creates rtvis_ci_* schema, runs cmd, drops it.
- Tests: tests/test_persistence.py + tests/test_uploads_and_personal_camera.py (19 pass). Full SQLite 133 passed before upload refactor.
  TiDB full run started -> /tmp/pytest_tidb.log (job_TSwsFsXm).
- NEXT frontend: lib/api chunked upload helper; Analyze.tsx use chunks+progress; Cameras.tsx upload; /camera page (MyCamera.tsx) with
  BrowserRelay+LiveViewer+"In view now"; Home card; Layout nav + recognition toasts; RegisterFaceWizard webcam capture; Guide; manus-routes.json.
PROGRESS (session 4, 18:39):
- DONE frontend: lib/upload.ts (chunkedUpload: retries 4, 409 resync, 404 "server restarted" msg, abort, formatBytes);
  components/UploadProgress.tsx (UploadProgressBar + useLeaveWarning); Analyze.tsx VideoStart uses chunkedUpload+cancel;
  results page: has_video=false -> Notice + "Upload the video again" (chunkedUpload cameraId, start:true);
  Cameras.tsx VideoUpload -> chunkedUpload(cameraId,start:false); BrowserRelay props startLabel/stopLabel/stopOnLeave/onActiveChange;
  pages/MyCamera.tsx (/camera: POST /api/cameras/personal, relay+LiveViewer, In view now, Recognised on this camera, registered-count);
  Layout: nav "Use my camera" (ScanFace) + RecognitionToasts (face_recognized, live only, 60s/person, 5s global, skip /camera);
  App.tsx route, manus-routes.json (/camera), Home card task-camera (#5; review=6, search=7), Guide/WelcomeTour texts;
  components/WebcamCapture.tsx used in RegisterFaceWizard step 2 + PersonProfile EnrollmentPanel ("Take a photo with my camera").
  typecheck+build OK, web restarted, health ok.
- scripts/e2e_register_and_recognise.py (fake cam = still of person C; register via webcam, /camera match, stop, stop-on-leave,
  20MB chunked upload; screenshots 16/17/18). Running job_drEPaoHo -> /tmp/e2e_rr.log. ffmpeg needs -nostdin in bg jobs.
- TiDB pytest job_TSwsFsXm still running (1 F at ~test 41).
- TODO next: docs (README/DEPLOYMENT/TEST_RESULTS/TODO/plan), full sqlite pytest, gen_api_docs, secrets card, commit/push, verify prod.
PROGRESS (session 4, 18:58):
- FIXED camera Stop->Start bug: CameraManager.start reused a stopping worker (stop_event set, thread alive) -> now joins
  (STOP_WAIT_SECONDS=8) then new worker, else RuntimeError "still stopping" (409). BrowserRelay always POSTs /start
  (prop `running` removed; callers LiveMonitoring/MyCamera updated). MyCamera header badge data-testid=camera-state
  (Analysing / Starting / Loading AI models / Off). Roll-number space fix in In view row. tests/test_camera_restart.py (3).
- e2e scripts/e2e_register_and_recognise.py ALL PASSED (23 checks) -> docs/evidence/e2e_register_and_recognise.txt;
  big_video now -stream_loop 3, CBR 8M, 22.7MB (3 chunks). Screenshots 16/17/18 refreshed.
- ux_walkthrough.py updated for 7 task cards (task-camera); rerun ALL 10 STEPS PASSED (ux-02 refreshed).
- TiDB perf finding: sandbox->TiDB us-east-1 RTT 223ms; heartbeat did ~12 RTT inline every 2s -> camera thread stalled
  (test_browser_camera_relay crawled 15+ min). FIX: event_service heartbeat -> HeartbeatSnapshot + background coalescing
  writer (PK UPDATEs, last_seen_at only forward), TraceLogger.flush() called in worker finally. tests/test_heartbeat.py (2).
- TiDB failures found: test_persistence::test_external_database_is_ignored_outside_production (runner exports
  ALLOW_EXTERNAL_DATABASE=true -> test now passes allow_external_database=False explicitly);
  test_cameras::test_demo_camera_pipeline_records_labelled_events (rerunning in job_T699sgRw -> /tmp/pytest_tidb2.log).
- run_against_mysql.py: SIGTERM/SIGHUP -> terminate child + drop schema. Leftover rtvis_ci_73be4707 dropped manually.
- system status: "database" now settings.database_dialect (was 'sqlite' for mysql - bug), + database_version,
  database_latency_ms (min of 3 SELECT 1); SystemTab shows version + "N ms per query" badge (warn >50ms). test_system updated.
- Docs done: README (gallery rows 16/17, 7 steps, config rows, tests, limitations), DEPLOYMENT (section 11 hosted), .env.example.
- Running: job_T699sgRw TiDB subset (/tmp/pytest_tidb2.log), job_qawWE5vS full sqlite (/tmp/pytest_sqlite.log; started
  before test_system edit -> rerun test_system after).
- TODO: TEST_RESULTS section 14 + summary rows + env row (TiDB); TODO.md/plan.md; gen_api_docs; secrets card; commit/push; verify prod.
PROGRESS (session 4, 19:21):
- TiDB found real bugs: (1) heartbeat writer thread vs camera-thread event txn DEADLOCK (1213) — FK parent lock vs
  UPDATE order; (2) save_evidence swallowed SQLAlchemy errors -> dead session; (3) handle() rollback-and-continue ->
  later events FK 1452 to rolled-back rows. FIX: database.is_retryable_error; TraceLogger._write_lock shared by events,
  weapons, heartbeat; _transaction() retries transient (3 attempts) + _state_restorer; per-item fallback + _lost_ids;
  evidence re-raises SQLAlchemyError. tests/test_event_writes.py.
- Camera thread no longer writes events: TraceLogger.submit() preassigns session/sighting UUIDs, snapshots track
  (copy.copy), ordered background writer (_drain_events, MAX_PENDING_BATCHES=32 backpressure); flush() drains events then
  heartbeat; camera_manager: submit in _process_frame/_close_tracks; on video end flush(FINAL_WRITE_SECONDS=120) before
  "completed".
- seed_demo batched: 8 statements (was ~1000 single-row round trips) via Core insert(table) executemany; tests/test_seed_batching.py.
- test_cameras demo test still 20s budget (not changed; edit was rejected) - rerun on TiDB after async writer.
- plan.md + TODO.md updated. README/DEPLOYMENT "resumable" wording corrected (chunk retry, no resume after reload).
- Running: job_uTKE6NOd full sqlite -> /tmp/pytest_sqlite_final.log. Next: TiDB subset run, docs section 14, secrets, push.

### 2026-11-28 22:32 IST - verification before push
- Full SQLite suite 175 passed (172 s) -> docs/evidence/pytest_full_2026-11-28.txt.
- TiDB subset (10 files) 81 passed (757 s), demo camera 20 s budget now met with the async writer (no test change);
  schema rtvis_ci_2d73cddd dropped -> docs/evidence/pytest_tidb_2026-11-28.txt.
- Frontend typecheck/build OK, 0 unknown colour tokens -> docs/evidence/frontend_build_2026-11-28.txt.
- ARCHITECTURE step 7 (async ordered writer, write lock, retries, evidence in DB), 13 tables; TEST_RESULTS sections 1/2/3/9/11 + new 14.
- README status: 175 tests, 81 DB-sensitive tests on TiDB. NOTES: DB hostname redacted.
- User filled RTVIS_ADMIN_PASSWORD + RTVIS_MASTER_KEY via secrets card. Next: e2e + ux rerun on final code, commit, push, verify prod.

### 2026-11-28 23:20 IST - deployment of 868e332 failed at start-up (investigation)
- Pushed 868e332 (eaa8de2..868e332) 22:35 IST; platform rollout 17:12 UTC: "Database migrated to head." ->
  "Administrator 'admin' is set up with the configured password" -> uvicorn "Waiting for application startup"
  -> lifespan traceback within ~1 s. The report is newest-first and truncated; FastAPI's nested
  merged_lifespan frames (one per include_router) filled it, so the exception message itself was cut off.
- manus-webdev-logs: "cloudrun service not found"; webdev.config GET logs: owner_unavailable. No more logs.
- Reproduced production start-up (RTVIS_ENV=production, random keys) against a throwaway TiDB schema
  (/tmp/repro_prod.sh via run_against_mysql.py) and against SQLite: both start fine. A master key shorter
  than 32 chars fails immediately with ConfigurationError "RTVIS_MASTER_KEY must contain at least 32
  characters." (consistent with the ~1 s failure; get_secret_key() is the first lifespan step and the CLI
  steps migrate/bootstrap-admin never touch the keys).
- Production TiDB schema (the managed DSN) still has 0 tables -> the published container did NOT migrate it;
  it likely ran on the image default DATABASE_URL=sqlite:////app/backend/data/rtvis.db (platform docs say dev
  and published share the same DB). Unconfirmed: whether DATABASE_URL reaches the published container.
- Plan: `python -m app.cli check-config` first in docker/entrypoint.sh (one-line summary: env, database
  dialect, key source; clear "RTVIS cannot start: ..." and exit 78; never prints values); concise critical
  log line in lifespan; redeploy to get a definitive answer; then ask for a >=32-char key only if reported.

### 2026-11-28 23:30 IST - root cause found; start-up check added
- Root cause: the `RTVIS_MASTER_KEY` secret entered by the user is shorter than the required 32 characters
  (checked as a boolean only; value and length never printed). derive_key() raised ConfigurationError at
  the first lifespan step, ~1 s after uvicorn started. RTVIS_ADMIN_PASSWORD passes the password policy.
- Replacing the key is safe: the published app never got past key derivation, the managed database has
  0 tables (nothing encrypted), and the earlier container disk is gone.
- Added `python -m app.cli check-config` (first entrypoint step, exit 78, one-line reasons, no values,
  lengths or host names), a one-line `RTVIS cannot start:` critical log in the lifespan, a clearer
  master-key message, tests/test_check_config.py (7 tests). Full suite 182 passed (179.83 s).
- Dockerfile no longer sets `DATABASE_URL` (could shadow the host-injected DSN; the default resolves
  to the same /app/backend/data/rtvis.db). The check-config line in the next deploy log shows the database.
- Next: user replaces RTVIS_MASTER_KEY via the secure card (>= 32 chars), then push -> auto-publish.
