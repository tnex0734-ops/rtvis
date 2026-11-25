# Privacy, security and responsible use

RTVIS processes camera footage and **biometric face templates**. Those are special-category personal data in most jurisdictions. The controls below are built into the software. They do **not** replace a legal basis, institutional authorization, a data-protection impact assessment (DPIA), signage or a published privacy notice. Those remain the deploying organisation's responsibility.

> The system produces **advisory AI matches**. A similarity score is not a probability of identity, and nothing in RTVIS infers intent, guilt, criminality or "suspicious" behaviour. Every consequential decision needs a human to verify the evidence first.

## 1. Consent and enrollment workflow

Every person record carries `authorization_status` (`pending` | `authorized` | `revoked`), `notice_provided`, `consent_reference`, `consent_recorded_at` and `consent_recorded_by`.

| Step | Enforced by |
| --- | --- |
| A person can only be marked **authorized** if `notice_provided=true` *and* a `consent_reference` is recorded. Otherwise the request fails with 422. | `api/people.py` (create and update) |
| Recording a consent reference stamps `consent_recorded_at` and the administrator who recorded it | `api/people.py` |
| Face enrollment is an explicit **admin** action through `POST /api/people/{id}/enroll` (1–10 images). Faces are **never** enrolled automatically from a camera stream. | `services/retention.enroll_images` |
| Enrollment is refused with 403 (audited as `enrollment.blocked`) unless the person is `authorized`, notice and consent are recorded, and the record is active | same |
| Quality gates reject unusable or ambiguous images, each with a stated reason. An image must have a minimum side of 112 px, a face width of at least 80 px, `det_score` ≥ 0.6, brightness between 40 and 235 and sharpness ≥ 15. Images with more than one significant face, images already enrolled (SHA-256 duplicate) and faces that clash with *another* enrolled person at similarity ≥ max(threshold, 0.5) are also rejected. | `vision/face.py`, `services/retention.py` |
| Setting a person to **revoked** immediately deactivates all their templates, removing them from matching. `POST /api/people/{id}/enrollments/revoke` does the same without changing the status. | `api/people.py` |

## 2. Protection of biometric and sensitive data

| Data | Protection |
| --- | --- |
| Enrollment photos | Up to 10 images per request, 8 MB each. **Not stored.** Raw image bytes are discarded once the template has been computed; only the SHA-256 is kept, for duplicate detection. |
| Face templates (512-d ArcFace embeddings) | Encrypted at rest with **Fernet** (AES-128-CBC + HMAC-SHA256) using `DATA_ENCRYPTION_KEY`. They are decrypted only in memory to build the matcher and are **never** returned by any API. |
| Evidence crops (sighting and event thumbnails) | JPEG crops of the detection box only (not full frames), Fernet-encrypted on disk under `DATA_DIR/evidence`. They are served only to authenticated users, through `/api/.../evidence`. |
| Camera source URIs (RTSP credentials, file paths) | Fernet-encrypted in `cameras.source_uri_encrypted`. The API returns only a masked form (`rtsp://user:***@host/...`). Credentials are redacted from application logs and system-log records (`security.redact_text`). |
| Passwords | `scrypt` (N=2^14, r=8, p=1, 16-byte salt). At least 10 characters with letters and digits. A constant-time dummy hash is used for unknown usernames to avoid user enumeration. |
| Session tokens | Random 256-bit tokens (`secrets.token_urlsafe(32)`). Only an HMAC-SHA256 (keyed with `SECRET_KEY`) is stored. Sessions expire after `ACCESS_TOKEN_MINUTES` (default 30). Logout revokes the session, and a password change revokes all other sessions of that user. |
| WebSockets | Bearer tokens never appear in URLs. Clients exchange their token for a **single-use ticket valid for 45 s** (`POST /api/auth/ws-ticket`), and the socket re-checks the role. Browser ingest requires at least the operator role. |

### Key management

`SECRET_KEY` and `DATA_ENCRYPTION_KEY` come from the environment. In production (`RTVIS_ENV=production`) the application **refuses to start** without them. The one exception is `ALLOW_GENERATED_KEYS=true` combined with the bundled SQLite database inside `DATA_DIR`, which is the single-container default. Keys are then generated once into `DATA_DIR/.secrets/` (directory 0700, files 0600) and a warning is logged. Back those files up, and set the keys explicitly before moving to an external database; with PostgreSQL the flag is ignored. Losing `DATA_ENCRYPTION_KEY` makes all templates, evidence and camera URIs unreadable, by design. Generate keys with:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"                                  # SECRET_KEY
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"     # DATA_ENCRYPTION_KEY
```

There is no default production password. The first administrator is created by `python -m app.cli bootstrap-admin`, which the container entrypoint runs automatically. If `BOOTSTRAP_ADMIN_USERNAME` and `BOOTSTRAP_ADMIN_PASSWORD` are set, those are used. Otherwise a strong password is generated, printed once and kept in `DATA_DIR/.secrets/initial-admin-password`, and that file is deleted automatically when the password is changed. `create-admin` and `reset-password` cover the remaining cases.

## 3. Access control (RBAC)

There are three roles, ranked `viewer` < `operator` < `admin`, and every endpoint declares its minimum role. The UI hides controls the user cannot use, but enforcement is server-side.

| Capability | Viewer | Operator | Admin |
| --- | :-: | :-: | :-: |
| Dashboard, live view, people list and profile, cameras list and status, events, sightings, trace and timeline, evidence images, reports list, system status, read settings | yes | yes | yes |
| Start, stop and reconnect cameras, test a connection, **global kill switch** and resume | – | yes | yes |
| Human review of events and sightings (verify / reject) | – | yes | yes |
| Generate reports, download CSV/PDF, export trace and events CSV | – | yes | yes |
| Browser-camera ingest (`/ws/cameras/{id}/ingest`) | – | yes | yes |
| View the audit log | – | yes | yes |
| Create, edit and delete people; record consent; enroll and revoke templates | – | – | yes |
| Create, edit and delete cameras; upload video | – | – | yes |
| Change thresholds, retention and other settings; load models; run retention; system logs | – | – | yes |
| Manage administrator accounts; seed or clear demo data; delete reports | – | – | yes |

An administrator cannot delete, demote or deactivate their own account, so at least one active real admin always remains. Built-in `is_demo` accounts do not satisfy the real-admin bootstrap requirement.

### Password-free demo access

When `DEMO_ACCESS` is enabled, anyone who can reach the login page can open a demo Admin, Operator or Viewer session without credentials. These sessions carry `is_demo=true`, are explicitly badged in the UI and use the same server-side role checks as real accounts. They cannot create, edit, delete or reset user accounts or change passwords. Demo sessions are audited as `auth.demo_login`; role switching revokes the previous demo session. Demo access defaults off in production. Enabling it in production emits a startup warning and should be limited to an isolated evaluation instance; set `DEMO_ACCESS=false` for normal deployments. This switch is independent from `DEMO_MODE`, which permits labelled synthetic records and camera output.

## 4. Brute-force and transport protection

- Failed logins are rate-limited per IP **and** per username: `LOGIN_RATE_LIMIT` failures (default 5) per `LOGIN_RATE_WINDOW_SECONDS` (default 900), in a sliding window. Further attempts get `429` with `Retry-After` and are audited as `auth.login_rate_limited`. Failed logins are audited as `auth.login_failed`.
- Response headers: `X-Content-Type-Options: nosniff` and `Referrer-Policy: no-referrer`, plus `Cache-Control: no-store` on `/api`. `X-Frame-Options` is intentionally not set so the UI can be embedded where permitted. Add `frame-ancestors` at your proxy if you need to forbid embedding.
- **Terminate TLS** in front of RTVIS (see [DEPLOYMENT.md](DEPLOYMENT.md)). Browser cameras (`getUserMedia`) only work over HTTPS or on `localhost`.
- Upload limits: `MAX_UPLOAD_MB` (default 500) for videos, and an extension allow-list.

## 5. Retention and deletion

- `retention_days` (default 30, set in Settings → Retention) is applied by a background thread every 6 hours, and on demand with `POST /api/system/retention/run` or `python -m app.cli retention`. It deletes detection events, face-recognition records, sightings, ended tracking sessions, generated reports and their evidence files older than the cutoff, and audits the run as `retention.purged`.
- Deleting a person (`DELETE /api/people/{id}`, with `delete_history=true` by default) removes the person, their templates, sightings, events, recognition records and evidence files. With `delete_history=false`, history is kept but anonymised (foreign keys are set to NULL).
- Clearing demo data removes only rows marked `source_mode=demo` or `is_synthetic=true`.
- The **audit log is not purged** by retention, so the deletions themselves stay accountable. Export or archive it under your own policy.
- Backups contain encrypted templates. Protect them with the same controls and apply the same retention period.

## 6. Audit trail

Every security-relevant action is written to `audit_logs` with the actor, IP, target and redacted metadata. Operators and admins can browse it in Settings → Audit. The recorded actions are:

`auth.login`, `auth.login_failed`, `auth.login_rate_limited`, `auth.logout`, `auth.password_changed`, `person.created/updated/deleted`, `enrollment.created/blocked/revoked/deleted`, `camera.created/updated/deleted/video_uploaded/tested/started/stopped/reconnected`, `camera.kill_switch`, `camera.processing_resumed`, `event.reviewed`, `sighting.reviewed`, `report.generated/deleted`, `export.trace_csv`, `export.events_csv`, `export.report_download`, `settings.updated`, `system.models_loaded`, `retention.purged`, `demo.seeded/cleared`, `admin.created/updated/deleted`.

## 7. Human oversight and wording

- Matches are labelled **"AI match"** with the raw cosine similarity, and the badge tooltip shows the threshold. Non-matches are labelled **"Unknown"**. Every event and sighting starts as **"Needs review"** until an operator marks it **"Human verified"** or *Rejected by reviewer*. Reviews are audited as `event.reviewed` and `sighting.reviewed`.
- PDF and CSV reports include the filter criteria, the generation time and this notice: *"AI detections and face matches are advisory. Similarity scores are not probabilities of identity. Every record in this report must be verified by an authorized human before any decision or action. This report makes no determination of intent, guilt or wrongdoing."* Reports that contain demo records carry a **DEMO DATA** banner.
- Movement history is presented as a **per-camera sequence of sightings**. RTVIS does not claim GPS positions, cross-camera re-identification of unknown people, or object ownership.
- The UI never uses words such as "suspicious", "criminal" or "thief".
- **Kill switch:** *Stop all processing* in the top bar of every page (operator or admin) stops every worker and blocks new starts until processing is resumed. Both actions are audited as `camera.kill_switch` and `camera.processing_resumed`. Each camera can also be stopped or disabled on its own.

## 8. Known limitations and residual risks

- Recognition accuracy depends on camera placement, lighting, pose, occlusion, masks, blur and demographic fit of the model. The shipped threshold (0.45) was calibrated on a **small synthetic set** ([MODELS.md](MODELS.md)). Re-calibrate with `scripts/calibrate_threshold.py` on an authorized validation set, and document false-match and false-non-match rates before production use.
- The InsightFace `buffalo_l` weights are licensed for **non-commercial research** only, and Ultralytics YOLOv8 is AGPL-3.0. Commercial deployments need suitably licensed models.
- RTVIS is a single-node application. Database encryption at rest (disk or volume encryption), network segmentation of cameras, and log shipping are deployment concerns.
- There is no multi-factor authentication. Put RTVIS behind an SSO or VPN-protected proxy in sensitive environments.

## 9. Pre-deployment checklist

- [ ] Legal basis, institutional authorization and DPIA completed; signage and privacy notice published.
- [ ] `SECRET_KEY`, `DATA_ENCRYPTION_KEY` and database password set from a secret store; `ALLOW_GENERATED_KEYS=false`; `DEMO_ACCESS=false` unless an isolated evaluation server is intentionally public-demo-enabled.
- [ ] TLS in front of the app; cameras on an isolated network; RTSP credentials scoped to read-only.
- [ ] Threshold calibrated on representative, consented data; results recorded.
- [ ] Retention period agreed and configured; backup encryption and retention aligned.
- [ ] Roles assigned on least privilege; bootstrap password changed (Settings → My account).
- [ ] Operators trained on human verification and the kill switch.
