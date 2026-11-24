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
