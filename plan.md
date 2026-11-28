# RTVIS implementation plan

The user has instructed end-to-end execution using the supplied build specification. The ZIP contains twelve specification/configuration files, not the referenced 51-page report. These twelve files and pasted_content.txt define the implementation baseline.

## Implementation
React + TypeScript + Vite + Tailwind and Recharts provide the browser UI. FastAPI provides REST, authenticated WebSockets and protected frame/evidence endpoints. SQLAlchemy with Alembic supports local SQLite and PostgreSQL. Database-backed revocable administrator sessions, scrypt password hashes, authorization roles and audit records protect all surveillance endpoints. Fernet encrypts embeddings and camera source credentials. No production default password.

Camera workers run outside API request handlers. Each worker owns its YOLO tracker, camera/session namespaced IDs, explicit identity cache TTL and frame buffer. OpenCV reads webcam, RTSP and uploaded video. InsightFace enrollment checks authorization and image quality. Cosine similarity is advisory, not an identity probability; Unknown is the safe fallback. Real model failures must surface as errors. Demo workers produce procedural synthetic footage and deterministic sample events labelled DEMO DATA; they never pretend to be model output. Start demo stopped until an authenticated operator starts it.

REST supports registry, camera lifecycle/upload/test, filtered events, event human review, movement timelines, CSV/PDF reports, settings, administrators, audit and retention purge. WebSocket broadcasts database events and frame/status changes. No public unauthenticated camera stream. Evidence is protected. Deletion cleans face templates, associated sightings/evidence and camera uploads. Data retention is applied in the server lifecycle and can be run manually; deployment is single API process with one camera worker owner. Durable production operation requires PostgreSQL and persistent private storage, rather than ephemeral hosted SQLite.

Frontend pages: login, overview, monitoring, people, profile, sighting history, trace search, reports, cameras, settings. Every action uses actual API responses. Seeded identities and records visibly display synthetic status. Use sessionStorage bearer token for REST and a short-lived one-time WebSocket ticket, avoiding cross-site-cookie dependence and tokens in stream URLs. Browser webcam is an explicit permission-controlled frame upload workflow; server webcam is documented separately.

## Structure
- `backend/app/api`: auth, registry, camera, event/report and administration routes.
- `backend/app/vision`: detector, tracker and face analysis/matching.
- `backend/app/services`: worker lifecycle, event logging, reports, retention and seed data.
- `backend/app`: settings, encrypted storage, ORM schema and application startup.
- `backend/alembic`: versioned migration and environment.
- `backend/tests`: auth, CRUD, filters, reporting and vision boundary tests.
- `client/src`: shared API/session layer, shell, functional page modules, dashboard visuals.
- `scripts`: bootstrap/model setup and run commands.
- `docs`: API, architecture, privacy, troubleshooting and actual QA results.
- `data`, `models`: private ignored local runtime artifacts; Docker volumes preserve them locally.

## Design exploration
1. Instrument-panel modernism, dark slate and electric lime, probability 0.07 (selected).
2. Swiss typographic light operations desk, probability 0.04.
3. Deep-blue aerospace telemetry, probability 0.03.

### Selected design
Design movement: precise industrial instrument panels with editorial SaaS typography.
Core principles: strong data hierarchy; restrained color; generous page gutters; unambiguous real/demo and health status.
Color philosophy: charcoal creates focus, soft white is readable, acid-lime highlights active controls and healthy streams, amber marks demo/advisory states, red only denotes faults.
Layout: fixed slim left navigation, wide working canvas, asymmetric overview with camera wall and narrower event rail; dense tables on query pages.
Signature elements: viewfinder-corner mark, thin telemetry rules, compact monospaced camera identifiers.
Interactions: contextual actions, confirmations for destructive changes, explicit loading and toast feedback, errors remain actionable.
Animation: 160ms transitions, subtle status pulse, no decorative motion; respect reduced motion.
Typography: Manrope headings, Inter body, IBM Plex Mono for IDs and telemetry; sans fallbacks.
Brand essence: RTVIS turns authorized footage into reviewable evidence, with transparent model boundaries. Precise, accountable, composed.
Voice: short operational statements, e.g. 'Your workspace, in focus.' and 'Unknown is a valid result.'
Wordmark: lowercase geometric rtvis paired with four-corner viewfinder glyph.
Signature color: signal lime #c5f277.

## Delivery
Install, run, exercise major workflows and repair defects. Provide source archive, setup/model instructions, migrations, Docker Compose, API docs, architecture, screenshots and honest tested/untested status. No real biometric enrollment or live CCTV is connected without supplied authorization. No hardware-level or low-light accuracy claims without measurements.

## Weapon-class detection (added 2026-11-26)

**Request.** "Add a feature of detecting harmful weapons such as knife, etc."

**What it is.** A second detection stage that looks for weapon-class objects in the same frames the person/object
detector already analyses, raises a clearly marked alert for human review, and keeps encrypted visual evidence. It is an
object detector: it reports "an object that looks like a knife is in this frame". It does not judge intent, does not tie
the object to a person, and never labels anyone.

**Model.** Official Ultralytics YOLOv8 weights pretrained on Open Images V7 (601 classes), restricted at inference time to
the weapon classes. The shipped COCO model has only `knife`, `scissors` and `baseball bat`, with no firearm class, so it
is used only as an automatic fallback when the Open Images weights are missing (status shows "reduced coverage"). Model
size and the default confidence are chosen from a measured evaluation on held-out Open Images validation photographs
(`scripts/weapon_eval.py`), and the measured misses and false alerts are documented.

**Classes.** Default: knife, kitchen knife, dagger, sword, axe, handgun, rifle, shotgun, weapon (unspecified). Optional
(off by default because they are everyday tools or sports equipment): baseball bat, scissors, hammer, chainsaw, bow and arrow.

**Pipeline.**
- `backend/app/vision/weapons.py` — class catalogue, `WeaponDetector` (Ultralytics `predict`, shared and lock-guarded) and
  `WeaponTracker` (pure logic: IoU association between analysed frames, alert only after N consecutive hits, per-class
  cooldown per camera, expiry). No ByteTrack state, so one model serves every camera.
- `camera_manager` — runs the stage on every Nth processed frame of LIVE cameras, adds red overlay boxes to the stream,
  hands confirmed alerts to the event logger. DEMO cameras use a scripted, labelled prop instead of a model.
- `event_service` — stores `weapon_detected` events (class, confidence, box, camera, model, hits, encrypted evidence
  crop with context) and pushes them over the existing WebSocket bus.
- `settings_store` — `weapon_detection_enabled`, `weapon_confidence`, `weapon_classes`, `weapon_frame_interval`,
  `weapon_min_hits`, `weapon_alert_cooldown_seconds`; changes are audited like every other setting.
- `config` / `cli` / `registry` — `WEAPON_MODEL_PATH`, `ENABLE_WEAPON_DETECTION`; `download-models` fetches the weights
  from the official release and verifies the SHA-256; system status reports the weapon model state and coverage.
- API — `/api/events` filters work for the new type; `/api/events/weapon-summary` feeds the global alert bar; the
  dashboard, `/api/events/classes`, CSV export and PDF/CSV reports include weapon alerts.

**Interface.** Red is reserved for this alert type. Live view: red box labelled "Possible <class> · verify". A global
alert bar and a toast appear when an unreviewed alert exists, linking to the review queue. Dashboard: alert card and
chart series. Sighting history: "Weapon alerts" tab. Event drawer: advisory notice, evidence, and review actions
"Confirm weapon present" / "False alarm". Settings: a "Weapon-class detection" section. Guide and tour: how it works and
its limits.

**Wording rules.** "Possible", "weapon-class object", "needs human verification". Never "threat", "suspect",
"armed person" or any statement about a person. Demo alerts are labelled DEMO and are never presented as model output.

**No schema change.** `detection_events.event_type` is a free `String(32)` without a check constraint.

## Outcome (2026-11-27)

Delivered as planned, plus video/photo input and a beginner-friendly interface:

- **Weapon-class detection**: `yolov8s-oiv7` at 640 px, confidence 0.25, 2 confirming hits, 30 s per-family cooldown. Measured on Open Images V7 validation photos: 114/323 photos with a weapon raised an alert (knife 66%, handgun 77%, rifle 70%, sword 17%), objects under 1% of the frame 0/103, false alerts 0/600. `yolov8n-oiv7` reached only 21.4%, and 960 px gave no gain at about twice the cost. Details: `docs/MODELS.md`, `docs/TEST_RESULTS.md` section 13.
- **Video / photo input**: `/api/analyze/*` and the *Analyse video / photo* page (upload or bundled sample, progress, results, photo check with drawn boxes).
- **Interface**: *Start here* page (Dashboard moved to `/dashboard`), task-grouped navigation, per-page *How this page works*, plain-language tour (v2), guided face registration, header weapon-alert bar, rewritten Guide.
- **Defects fixed along the way**: duplicate DEMO identity on simultaneous tracks; finished videos reported `running=true`; a test-order dependency in the weapon fixture; undefined colour tokens; two contrast failures.
- **Verification**: 133 backend tests passed; UX walkthrough 10/10; UI smoke 18 routes; axe 0 violations; live analyse check 33 PASS.

## Hosted persistence, large uploads and live camera recognition (2026-11-28)

**Problem on the published site.** Nobody could sign in (demo access is off in production and the generated admin password was only written to the server log), all data was lost whenever the hosting instance restarted (SQLite on an ephemeral disk), any upload over the gateway's ~32 MiB request limit failed, and recognising people with a camera was buried inside *Live monitoring*.

**Design.**
- **Database**: the managed MySQL-compatible database (TiDB Cloud Serverless) through `DATABASE_URL`, guarded by `ALLOW_EXTERNAL_DATABASE` outside production; TLS with the `certifi` CA bundle; Alembic migrations serialised by an advisory lock. Evidence crops and reports move into the database (`stored_files`, encrypted) because the disk is not durable. All keys derive from one `RTVIS_MASTER_KEY` (HKDF) with a key canary that refuses to start with the wrong key instead of silently writing unreadable data.
- **Sign-in**: `RTVIS_ADMIN_PASSWORD` creates (or, when changed, resets) the `admin` account at start-up; the password is never logged.
- **Uploads**: the browser sends 8 MiB chunks to `/api/analyze/uploads` (used by *Analyse video* and by upload cameras); the server assembles and validates the file, attaches it to a new or existing upload camera and starts the same pipeline. Limit stays `MAX_UPLOAD_MB` (500).
- **Camera**: a top-level *Use my camera* page (`/camera`) creates the caller's personal browser camera (`POST /api/cameras/personal`), relays frames over the existing WebSocket, and shows who is in view; webcam capture added to face registration.
- **Latency budget**: a hosted database can be 100-250 ms away. Heartbeats are written by a background coalescing writer; the demo seed uses three batched INSERTs; the status page reports the measured database round trip.

**Outcome.** Implemented with tests (`test_persistence.py`, `test_uploads_and_personal_camera.py`, `test_camera_restart.py`, `test_heartbeat.py`, `test_seed_batching.py`), a browser end-to-end check (`scripts/e2e_register_and_recognise.py`) and a run of the affected suites against TiDB. Results: `docs/TEST_RESULTS.md` section 14.
