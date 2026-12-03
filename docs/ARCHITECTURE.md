# Architecture

RTVIS is a single deployable service: a FastAPI process that serves the REST API, the WebSocket endpoints and the compiled React single-page app on one origin. It also hosts the camera workers that run the computer-vision pipeline. State lives in a relational database (SQLite or PostgreSQL) and a data directory for encrypted evidence, uploaded videos and generated reports.

![Component diagram](diagrams/architecture.png)

Source: [`diagrams/architecture.mmd`](diagrams/architecture.mmd) (Mermaid). Render it with `manus-render-diagram` or any Mermaid tool.

## 1. Components

| Layer | Location | Responsibility |
| --- | --- | --- |
| SPA | `client/src` | React 19 + TypeScript + Vite + Tailwind v4. Ten routed pages, a typed API client (`lib/api.ts`), a session context (`auth/`), WebSocket hooks (`realtime/`), recharts charts and an accessible component kit. |
| HTTP API | `backend/app/api/*.py` | Routers for auth, people/enrollment, cameras, events/sightings/trace, reports, administration and `analyze.py` (uploaded videos and non-stored photo checks). Pydantic schemas validate every request; responses use explicit serializers. |
| WebSockets | `backend/app/api/ws.py` | `/ws/events` (live event feed), `/ws/cameras/{id}/stream` (annotated frames), `/ws/cameras/{id}/ingest` (browser webcam relay). |
| Camera runtime | `backend/app/services/camera_manager.py`, `camera_sources.py` | One `CameraWorker` thread per running camera; source adapters for webcam, RTSP/HTTP, uploaded files, browser relay and the synthetic demo source. |
| Vision | `backend/app/vision/` | `YoloTracker` (Ultralytics YOLOv8 + ByteTrack), `FaceAnalyzer` (InsightFace SCRFD detection + ArcFace embeddings on ONNX Runtime), `FaceMatcher` (cosine similarity against authorized templates), `TrackManager` (track lifecycle and identity), `VisionRegistry` (lazy model loading and template cache), `demo.py` (labelled synthetic source), and the Open Images V7 weapon detector. |
| Event logging | `backend/app/services/event_service.py` | `TraceLogger` converts tracker events into tracking sessions, sightings, detection events and face-recognition records, stores evidence and publishes to the event bus. |
| Domain services | `backend/app/services/` | Query/search (`query_service.py`), CSV/PDF reports (`report_service.py`), encrypted evidence and `EventBus` (`evidence.py`), retention purge (`retention.py`), demo seeding (`seed.py`). |
| Cross-cutting | `security.py`, `audit.py`, `deps.py`, `settings_store.py`, `config.py` | Password hashing, tokens, Fernet encryption, URI masking/log redaction; audit trail; auth dependencies and RBAC; admin-tunable runtime settings; environment configuration. |
| Persistence | `models.py`, `database.py`, `alembic/` | SQLAlchemy 2 ORM with 13 tables ([DATABASE.md](DATABASE.md)) and Alembic migrations; SQLite, PostgreSQL or MySQL/TiDB. |

## 2. Request flow and authentication

1. `POST /api/auth/login` verifies the scrypt hash and returns an opaque random token (`secrets.token_urlsafe(32)`). Only its HMAC-SHA256 digest (keyed with `SECRET_KEY`) is stored in `admin_sessions`, together with expiry, IP and user agent. A leaked database therefore does not yield usable tokens.
2. The SPA keeps the token in `sessionStorage` and sends `Authorization: Bearer <token>`. Every request resolves the session in `deps.get_auth`. Expiry is sliding (`ACCESS_TOKEN_MINUTES` of inactivity), and logout, password change or account deactivation revoke sessions.
3. Role checks use `require_role("viewer" | "operator" | "admin")` with ranks admin > operator > viewer. The per-endpoint roles are listed in [API_ENDPOINTS.md](API_ENDPOINTS.md).
4. WebSockets never carry the bearer token in their URL. The SPA requests a **single-use, 45-second ticket** (`POST /api/auth/ws-ticket`) and connects with `?ticket=`. Invalid, expired, reused or under-privileged tickets close the socket with code `4401`.
5. Errors are always JSON: `{"detail": "…"}`, plus `errors: [{field, message}]` for 422 validation failures. Unhandled exceptions are logged with secrets redacted and returned as a generic 500.

## 3. Camera worker pipeline

Each running camera owns a daemon thread. It opens its source, runs the models and writes results, so a slow or failing camera does not block the API or other cameras.

![Per-frame pipeline](diagrams/pipeline.png)

**States.** `loading_models → connecting → running` (or `waiting_for_browser` for browser cameras), then `reconnecting`, `completed`, `error` or `stopped`. A network or webcam source that drops is retried every `CAMERA_RECONNECT_SECONDS` (5 s). A missing or corrupt uploaded file is a terminal error. A non-looping upload ends as `completed`. The state, last error and last-seen time are persisted on the camera row and shown in the UI.

**Per frame:**

1. **Acquire and pace.** The frame is resized to at most 1280 px wide and the loop is paced to `max_processing_fps` (default 10).
2. **Detect and track.** `YoloTracker.track()` calls Ultralytics `model.track(..., persist=True, tracker="bytetrack.yaml")` with `detection_confidence` and the configured COCO classes. The output is boxes, class names, detector confidences and ByteTrack IDs. Each worker holds its own YOLO instance because ByteTrack state is per stream.
3. **Track lifecycle (`TrackManager`).** A track is *entered* after `min_track_frames` (3) consecutive observations, which suppresses one-frame false positives. It *exits* after `track_ttl_seconds` (5 s) without observations; the grace period absorbs short occlusions and missed detections. A change of class closes the track. Track keys are `<camera_code>:<run_id>:<tracker_id>`, so IDs from different runs never collide.
4. **Face analysis.** For up to 3 confirmed person tracks per frame, every `frame_skip` frames, and only while the identity cache has expired, the head region of the person box is cropped. If its mean luminance is below `low_light_brightness_threshold` (80), CLAHE + gamma enhancement is applied. InsightFace then detects the face, rejects faces narrower than `face_min_size` (36 px) and computes a 512-d L2-normalised ArcFace embedding.
5. **Matching (`FaceMatcher`).** Cosine similarity is computed against every active template of an **authorized** person (revoked enrollments and unauthorized people are excluded at load time). A match is accepted only when the best similarity is ≥ `recognition_threshold` (0.45). The identity is attached to the track and cached for `identity_cache_seconds` (20 s). If a person track has had two unknown checks and was never recognized, one `face_unknown` event is logged for it. The score shown in the UI is this cosine similarity: a genuine model output, labelled as such, not a probability.
6. **Weapon stage (`WeaponStage`).** A dedicated worker checks frames independently of face matching. It keeps one running frame, one latest pending frame, and at most one independently captured neighbour from the next half-second for a possible confirmation; it does not build a FIFO backlog. The browser source has a separate cursor for this worker so a slow face check cannot consume its next frame. Scanning normally samples every `weapon_frame_interval` processed frames (default 2). A new candidate requests a fast follow-up. The first observation can be displayed immediately; only repeated observations can create reviewable evidence. `WeaponTracker` permits up to two missed frames, expires candidates after four seconds unseen, and enforces a per-camera, per-family cooldown. Stop, disable and reconnect invalidate pending results. Confirmed detections stay object-only: they never receive a person, sighting or tracking-session link. A weapon-model failure disables only this stage.
7. **Logging (`TraceLogger`).** The camera thread does not wait for the database. `TraceLogger.submit()` assigns the IDs of new rows, copies each track as it is at that frame and queues the batch; a per-camera background writer saves batches strictly in order, one transaction per batch:
   - `tracking_sessions` (one per confirmed track, with entry/exit, frames seen and identity);
   - `sightings` (one per confirmed person track on a camera, i.e. one visit, with first/last seen, exit, duration, best detection and face-match confidence; upgraded from *unknown* to *recognized* when a match arrives);
   - `detection_events` (`track_entered`, `track_exited`, `face_recognized`, `face_unknown`, `object_detected`; repeated `face_recognized` events for the same person within `sighting_dedupe_seconds` only update the sighting);
   - `face_recognition_records` (every face comparison with its similarity, threshold, detector score, face width, brightness and low-light flag).

   Evidence crops are JPEG-encoded, Fernet-encrypted and stored in the database (`stored_files`) in the same transaction when `store_evidence` is on. Each saved event is then published to the `EventBus` as `{"type":"event","data":<event>}`.

   *Write safety.* Event batches, weapon alerts and the 2-second heartbeat (last-seen updates, coalesced in its own thread) share one write lock per camera, because on MySQL/TiDB concurrent transactions on the same session and sighting rows can deadlock. A transaction that loses a race (deadlock, lock wait timeout, write conflict, dropped connection) is retried up to three times. If a batch still fails, its items are saved one at a time, and an item that cannot be saved is recorded so later events of that track never reference its rows. Up to 32 batches can wait; beyond that the camera thread waits (back-pressure). A finished video reports `completed` only after its queued events are written.
8. **Stream.** The annotated frame (boxes, class, confidence, track ID, identity label or *Unknown*, and possible weapon-class boxes) is downscaled to 960 px and JPEG-encoded, then stored as the worker's latest frame with overlay metadata (fps, latency, tracks and weapon stage state).

**Kill switch.** `POST /api/cameras/stop-all` stops all workers and sets `processing_enabled=false`, which prevents new starts until `POST /api/cameras/resume-processing`. Both are audited.

**Model loading.** `VisionRegistry` loads YOLO and InsightFace lazily on the first camera start, or at boot with `PRELOAD_MODELS=true`, and reports per-model state (`not_loaded`, `loading`, `ready`, `error`) to the System page. Face templates are decrypted into memory. A version counter is bumped whenever enrollments are added, revoked or deleted, a person is deleted, or a person's authorization, active flag, name or roll number changes, so the matcher reloads before the next comparison.

**Retention.** A background thread runs the retention purge every 6 hours (and admins can run it on demand). It deletes events, face records, sightings, tracking sessions, evidence files and generated reports older than `retention_days`, and audits the counts.

**Demo source.** `source_type=demo` cameras run `vision/demo.py`, a synthetic scene generator with labelled synthetic identities. Everything it produces is stored with `source_mode=demo` and badged **DEMO** in the UI. It only works when `DEMO_MODE=true`. Real camera output is always `source_mode=live`, and reports and dashboards can filter by mode.

## 4. Real-time protocol

| Endpoint | Direction | Messages |
| --- | --- | --- |
| `/ws/events?ticket=` | server → client | `{"type":"hello","user":…}` on connect; `{"type":"ping"}` every 20 s when idle; `{"type":"event","data":…}`, `{"type":"weapon_alert","data":…}` and `{"type":"camera_status","camera_id":…,"data":…}`. The SPA uses them to update the dashboard, the live feed, weapon alert bar, camera states and toasts. |
| `/ws/cameras/{id}/stream?ticket=` | server → client | Pairs of a text message `{"type":"frame","seq","camera_id","camera_code","mode","timestamp","width","height","fps","latency_ms","frames_processed","active_tracks","threshold","detections":[…]}` and a binary JPEG (max 960 px wide). When the worker is stopped: `{"type":"status","state":"stopped"}` once per second. When no new frame arrives within 1.5 s: a status snapshot. |
| `/ws/cameras/{id}/ingest?ticket=` | client → server | Binary JPEG frames from the operator's browser (`getUserMedia` → canvas → JPEG). Operator role required (else `4401`); only for `browser` cameras (else `4404`); frames over 3 MB are dropped. The server replies `{"type":"ack","frames":n,"analysed":m}` every 10 accepted frames (`frames` accepted into the latest-frame buffer, `analysed` actually run through the pipeline; the Live page badge shows sent / received / analysed), and `{"type":"status","state":"stopped"}` if the worker is not running. |

The browser relay lets an operator use a laptop camera without exposing the server to the device. Frames are processed by the same pipeline as any other source.

## 5. Concurrency model

- **One uvicorn worker process.** Camera workers, the in-memory WebSocket ticket store, the login rate limiter and the event bus live in-process, so the service must run as a single process. It scales vertically, or by splitting cameras across separate deployments that point at separate databases.
- **Threads.** Each camera worker is a thread. PyTorch and ONNX Runtime release the GIL during inference, so several cameras use several cores. Each frame's events are written in one short-lived database session.
- **Async bridge.** `EventBus.publish()` is thread-safe and fans messages out to per-subscriber `asyncio.Queue(maxsize=500)` via `loop.call_soon_threadsafe`. A full queue drops its oldest message instead of blocking a worker. Frame streaming uses `run_in_threadpool(worker.wait_frame)`, so the event loop never blocks on a condition variable.

## 6. Security design (summary)

Details and rationale are in [PRIVACY_SECURITY.md](PRIVACY_SECURITY.md).

- **No default credentials.** The first administrator comes from `bootstrap-admin` (a generated password printed once; its file is deleted after the first password change), from `create-admin`, or from the `BOOTSTRAP_ADMIN_*` variables.
- **Accounts.** scrypt password hashes; minimum length 10 with letters and digits; login rate limiting (5 attempts per 15 minutes, counted separately per client IP and per username); generic error messages; audit of failures and rate-limit hits.
- **Encryption at rest.** Face templates, camera source URIs (RTSP credentials) and evidence images are encrypted with Fernet (AES-128-CBC + HMAC-SHA256) using `DATA_ENCRYPTION_KEY`. RTSP URLs are masked (`rtsp://user:***@host`) in API responses, the UI and logs.
- **Production key policy.** In production the keys must come from the environment. Generated keys are accepted only with `ALLOW_GENERATED_KEYS=true` and the bundled SQLite database, so keys and data share one volume.
- **Headers.** `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer` and `Cache-Control: no-store` on API responses. Hashed assets are cached immutably. There is deliberately no `X-Frame-Options`, so the app can be embedded in a trusted preview frame; add `frame-ancestors` at your reverse proxy if you need it.
- **Audit.** Logins (success and failure), logouts, account changes, person and enrollment changes, camera changes and starts/stops, settings changes, kill switch, model loads, retention runs, reports, exports and human reviews are all audited, with actor, IP and target.

## 7. Frontend structure

| Path | Purpose |
| --- | --- |
| `App.tsx` | Router. `/login` is public; all other routes are wrapped in `Protected` and `AppLayout` (sidebar, header with LIVE/DEMO indicator and connection status). Pages are code-split with `React.lazy`. |
| `pages/` | `Home.tsx` (Start here), `Dashboard.tsx`, `Analyze.tsx` (Analyse video / photo), `LiveMonitoring`, `People`, `PersonProfile`, `Sightings`, `Trace`, `Reports`, `Cameras` and `Settings` (tabs: Recognition & processing, Data retention, System & models, Administrators, Audit log, Server logs, My account), plus `Guide.tsx`, Login and NotFound. |
| `components/RegisterFaceWizard.tsx` | Three-step guided face registration: details and consent, photo quality checks, and per-photo results/next steps. |
| `components/PageHelp.tsx` | Closable, remembered “How this page works” help panel used across the main pages. |
| `components/Layout.tsx` | App shell, navigation, role switcher and `WeaponAlertBar` under the header for unreviewed weapon-class alerts. |
| `components/LiveViewer.tsx` | Subscribes to the frame stream, renders the JPEG and the overlay metadata, and reconnects with a fresh ticket. |
| `components/BrowserRelay.tsx` | Captures the operator's webcam, encodes JPEG frames at the processing rate and sends them to the ingest socket. |
| `realtime/EventStream.tsx` | Shared `/ws/events` connection with backoff reconnection, plus event subscription hooks. |
| `auth/AuthProvider.tsx` | Session context: login, logout, current user and role helpers. |
| `lib/api.ts`, `lib/types.ts` | Typed fetch wrapper (bearer token, JSON error normalisation, a 401 signs the user out) and API types. |

Role-dependent controls (for example enrollment or settings for viewers) are hidden or disabled in the UI and enforced again by the API.
