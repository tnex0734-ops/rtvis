# Deployment guide

RTVIS ships as **one process** (FastAPI + Uvicorn) that serves the compiled React SPA, the REST API and the WebSockets on a single origin and port. Camera workers run as threads inside that process. With SQLite, persistent state lives in two places: the database and `DATA_DIR` (encrypted evidence crops, uploaded videos, generated reports and, optionally, generated keys). With an external database (PostgreSQL, MySQL or TiDB), evidence crops and reports are stored **in the database** (encrypted, table `stored_files`), so only uploaded video files remain on local disk.

| Option | Database | Best for |
| --- | --- | --- |
| [Single container](#1-single-container-sqlite) | SQLite in a volume | Evaluation, single site, quick start |
| [Docker Compose](#2-docker-compose-postgresql-16) | PostgreSQL 16 | Production-style deployments |
| [Native + systemd](#3-native-install-systemd) | either | Hosts with USB/CSI cameras or GPUs, no Docker |
| [Hosted platform](#11-hosted-platform-with-a-managed-mysql-or-tidb-database) | managed MySQL 8 / TiDB | Platforms with an ephemeral disk and a managed database (the published Manus site) |

All options need the same [reverse proxy / TLS](#4-reverse-proxy-and-tls) in front when exposed beyond localhost.

## 1. Single container (SQLite)

```bash
docker build -t rtvis .                                   # ~3.2 GB, models baked in
docker run -d --name rtvis --restart unless-stopped \
  -p 3000:3000 -v rtvis-data:/app/backend/data rtvis
docker logs rtvis 2>&1 | grep -A4 "first start"           # one-time admin password
curl -s localhost:3000/api/health                         # {"status":"ok","database":"ok"}
```

The image runs as uid 10001 under `tini` and defines a `HEALTHCHECK` on `/api/health`. The entrypoint checks the configuration (`app.cli check-config`, see [section 11](#11-hosted-platform-with-a-managed-mysql-or-tidb-database)), applies migrations, bootstraps the first admin and starts a single Uvicorn worker with `--proxy-headers`.

The production image sets `REQUIRE_AUTH=true`: viewing cameras, their alerts and evidence requires sign-in, and starting a browser camera requires an operator or administrator. The local development prototype can still open without a login. Do not expose the no-login prototype to an untrusted network.

| Build arg | Default | Effect |
| --- | --- | --- |
| `DOWNLOAD_MODELS` | `true` | Downloads YOLOv8n and InsightFace `buffalo_l` (pruned to the detector and recogniser, ~195 MB) from their official sources at build time. With `false` you get a slim image; mount weights at `/app/backend/models`. |
| `YOLO_WEIGHTS` | `yolov8n.pt` | Any Ultralytics detection checkpoint name, e.g. `yolov8s.pt` for better small-object recall at about 3× the cost. |

Because `ALLOW_GENERATED_KEYS=true` is the image default **and** the database is the bundled SQLite file, the secret and encryption keys are generated once into `/app/backend/data/.secrets/`. Back up that volume as a whole; see [Backups](#7-backups-and-restore). To supply your own keys, pass `-e SECRET_KEY=... -e DATA_ENCRYPTION_KEY=...`.

Useful runtime variables: `DEMO_MODE=true` (enables the labelled demo seed/clear endpoints), `SEED_DEMO=true` (seeds demo data on start; requires `DEMO_MODE=true`), `INITIAL_ADMIN_USERNAME`, `RTVIS_ADMIN_PASSWORD` (alias `BOOTSTRAP_ADMIN_PASSWORD`; see [section 11](#11-hosted-platform-with-a-managed-mysql-or-tidb-database)), `FACE_RECOGNITION_THRESHOLD`, `RETENTION_DAYS`, `INFERENCE_DEVICE`, `LOG_LEVEL`, `PORT`. [`.env.example`](../.env.example) documents every variable.

## 2. Docker Compose (PostgreSQL 16)

```bash
cp .env.example .env
python -c "import secrets; print('SECRET_KEY=' + secrets.token_urlsafe(48))" >> .env
python -c "from cryptography.fernet import Fernet; print('DATA_ENCRYPTION_KEY=' + Fernet.generate_key().decode())" >> .env
python -c "import secrets; print('POSTGRES_PASSWORD=' + secrets.token_urlsafe(24))" >> .env
# remove the empty SECRET_KEY= / DATA_ENCRYPTION_KEY= / POSTGRES_PASSWORD= lines that came from .env.example
docker compose up -d --build
docker compose logs app | grep -A4 "first start"
```

[`docker-compose.yml`](../docker-compose.yml) starts `postgres:16-alpine` with a health check, and the app only starts once the database is healthy. Compose **refuses to start** if `SECRET_KEY`, `DATA_ENCRYPTION_KEY` or `POSTGRES_PASSWORD` are missing, and it sets `ALLOW_GENERATED_KEYS=false`. With an external database the application never generates keys, because they could be lost independently of the data they protect. Volumes are `pgdata` (database) and `rtvis-data` (evidence, uploads, reports). Change the host port with `RTVIS_PORT`.

To check a Compose deployment end to end, run [`scripts/verify_compose.sh`](../scripts/verify_compose.sh). It fills a temporary env file from `.env.example`, builds and starts the stack, enrols the sample people, runs the live pipeline smoke test, restarts both services to confirm the data persists, and finally removes the stack and its volumes with `down -v`. On hosts where Docker cannot create bridge networks, add `COMPOSE_OVERRIDE=scripts/compose.host-network.yml RTVIS_PORT=3200` ([Troubleshooting](TROUBLESHOOTING.md)).

`postgres://` and `postgresql://` URLs are rewritten to the `postgresql+psycopg://` driver automatically. A managed PostgreSQL service works the same way: set `DATABASE_URL` and drop the `db` service.

## 3. Native install (systemd)

The prerequisites are Python 3.11+ (3.12 tested), Node 20+ with pnpm (22 / pnpm 11 tested), `libgomp1` and `libglib2.0-0`.

```bash
sudo useradd --system --create-home --home-dir /opt/rtvis rtvis
sudo -u rtvis git clone <repo> /opt/rtvis/app && cd /opt/rtvis/app
cd backend && python3 -m venv .venv
.venv/bin/pip install --extra-index-url https://download.pytorch.org/whl/cpu -r requirements.txt
.venv/bin/pip uninstall -y opencv-python && .venv/bin/pip install --force-reinstall --no-deps opencv-python-headless
cd ../client && pnpm install --frozen-lockfile && pnpm build && cd ../backend
sudo install -d -o rtvis -m 0750 /etc/rtvis && sudo -u rtvis cp ../.env.example /etc/rtvis/rtvis.env   # fill in keys
set -a; . /etc/rtvis/rtvis.env; set +a
.venv/bin/python -m app.cli migrate
.venv/bin/python -m app.cli download-models --prune
.venv/bin/python -m app.cli check-models
.venv/bin/python -m app.cli bootstrap-admin
```

`/etc/systemd/system/rtvis.service`:

```ini
[Unit]
Description=RTVIS - Real-Time Visual Intelligence System
After=network-online.target postgresql.service
Wants=network-online.target

[Service]
User=rtvis
Group=rtvis
SupplementaryGroups=video
WorkingDirectory=/opt/rtvis/app/backend
EnvironmentFile=/etc/rtvis/rtvis.env
Environment=RTVIS_ENV=production
ExecStart=/opt/rtvis/app/backend/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 3000 --proxy-headers --forwarded-allow-ips 127.0.0.1
Restart=on-failure
RestartSec=5
NoNewPrivileges=true
ProtectSystem=strict
ReadWritePaths=/opt/rtvis/app/backend/data
PrivateTmp=true

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload && sudo systemctl enable --now rtvis
journalctl -u rtvis -f
```

`SupplementaryGroups=video` gives the service access to `/dev/video*` for the `webcam` source type. The `data/` and `models/` paths are relative to `backend/` unless `DATA_DIR` or `MODEL_DIR` are set. With `ProtectSystem=strict`, keep `MODEL_DIR` read-only and `DATA_DIR` in `ReadWritePaths`.

## 4. Reverse proxy and TLS

TLS is required for anything beyond localhost. Browsers also only allow the **browser camera** (`getUserMedia`, used by *Use my camera* and by webcam face photos) on HTTPS origins or `localhost`. The proxy must forward WebSocket upgrades for `/ws/*`. The web app sends videos in 8 MB chunks (`PUT /api/analyze/uploads/{id}/chunks/{n}`), so a body limit of about 10 MB is enough for it; the larger limits below are only needed for API clients that use the single-request upload endpoints (`/api/cameras/{id}/video`, `/api/analyze/video`).

**nginx**

```nginx
map $http_upgrade $connection_upgrade { default upgrade; '' close; }

server {
    listen 443 ssl http2;
    server_name rtvis.example.org;
    ssl_certificate     /etc/letsencrypt/live/rtvis.example.org/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/rtvis.example.org/privkey.pem;
    add_header Strict-Transport-Security "max-age=31536000" always;
    client_max_body_size 512m;

    location /ws/ {
        proxy_pass http://127.0.0.1:3000;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection $connection_upgrade;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 3600s;
    }
    location / {
        proxy_pass http://127.0.0.1:3000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_request_buffering off;      # stream large video uploads
    }
}
```

**Caddy** (automatic certificates; WebSockets work out of the box):

```
rtvis.example.org {
    request_body { max_size 512MB }
    reverse_proxy 127.0.0.1:3000
}
```

The login rate limiter keys on the client IP. Uvicorn takes it from `X-Forwarded-For` only for proxies listed in `--forwarded-allow-ips`. The container default is `*`, which suits a private Docker network. Set `FORWARDED_ALLOW_IPS` to your proxy's address when the container port is reachable directly.

## 5. Process model and sizing

- Run **exactly one Uvicorn worker per deployment.** Camera workers, the live-event bus and the WebSocket ticket store are in-process. Several workers would each start their own camera threads and split WebSocket subscribers. Scale vertically, or split cameras across separate deployments with separate databases.
- **CPU** (measured on 6 vCPU, no GPU): 6.9–9.8 processed fps for one 1280×720 stream with YOLOv8n plus face recognition (83–128 ms per frame), and about 1.9 fps under heavy CPU contention. Use `FRAME_SKIP` to trade temporal resolution for more cameras, and measure your own load on **Settings → System & models** before adding streams.
- **Memory**: about 850 MB resident was measured for the server process with both models loaded. Leave headroom for frame buffers per active camera; 2–4 GB is a comfortable host size.
- **Disk**: evidence crops measured 4–48 KB each (25 KB on average over 400 files). Retention (default 30 days) bounds growth. Uploaded videos are kept until their camera is deleted or the video is replaced. An upload in progress needs up to `MAX_UPLOAD_MB` of free space under `DATA_DIR/uploads/incoming` (an upload with no activity for an hour is abandoned and its partial file removed).

## 6. Cameras on the host

| Source | Notes |
| --- | --- |
| USB / V4L2 webcam (`webcam`, index `0`) | Docker: uncomment `devices: ["/dev/video0:/dev/video0"]` in compose, or use `docker run --device /dev/video0`. Native: the service user must be in the `video` group. |
| RTSP/RTSPS/RTMP/HTTP(S) stream (`rtsp`) | The RTSP URL is stored encrypted and shown masked. OpenCV/FFmpeg uses RTSP over TCP. Put cameras on an isolated VLAN and give RTVIS read-only credentials. Reconnects happen every `CAMERA_RECONNECT_SECONDS` (default 5). |
| Uploaded video (`upload`) | `.mp4 .avi .mov .mkv .webm .m4v .mpg .mpeg`, up to `MAX_UPLOAD_MB`, sent in 8 MB chunks (a failed chunk is retried), stored under `DATA_DIR/uploads`, optionally looped. |
| Browser camera (`browser`) | The operator's browser sends JPEG frames over `/ws/cameras/{id}/ingest`. This requires HTTPS (or localhost) and the operator role. *Use my camera* creates one personal browser camera per user (`MYCAM-…`, `POST /api/cameras/personal`). |

## 7. Backups and restore

Back up the **database**, **`DATA_DIR`** and the **keys** together. Without `DATA_ENCRYPTION_KEY`, templates, evidence and camera URIs cannot be decrypted.

```bash
# SQLite (online, consistent copy)
sqlite3 /app/backend/data/rtvis.db ".backup '/backups/rtvis-$(date +%F).db'"
# or from the host:
docker run --rm -v rtvis-data:/data -v "$PWD":/backup alpine tar czf /backup/rtvis-data-$(date +%F).tgz -C /data .

# PostgreSQL (compose)
docker compose exec -T db pg_dump -U rtvis -Fc rtvis > rtvis-$(date +%F).dump
docker run --rm -v rtvis_rtvis-data:/data -v "$PWD":/backup alpine tar czf /backup/rtvis-files-$(date +%F).tgz -C /data .

# Restore PostgreSQL
docker compose exec -T db pg_restore -U rtvis -d rtvis --clean --if-exists < rtvis-YYYY-MM-DD.dump
```

Backups contain biometric templates (encrypted). Encrypt the backup medium, restrict access and apply the same retention period.

## 8. Upgrades and migrations

```bash
git pull
docker compose build app && docker compose up -d app       # entrypoint runs `app.cli migrate`
# native:
.venv/bin/pip install -r requirements.txt && (cd ../client && pnpm install && pnpm build)
.venv/bin/python -m app.cli migrate && sudo systemctl restart rtvis
```

Migrations are Alembic revisions in `backend/alembic/versions`. `migrate` (`alembic upgrade head`) is idempotent; see [DATABASE.md](DATABASE.md#migrations). Take a backup before upgrading. Changing the face model (`FACE_MODEL_NAME`) requires re-enrolling people, because templates are tied to the model.

## 9. GPU

GPU inference is implemented through `INFERENCE_DEVICE` (`auto` | `cpu` | `cuda`). Install CUDA builds of PyTorch and `onnxruntime-gpu`, use an NVIDIA CUDA base image with `--gpus all`, and confirm on **Settings → System & models**. The steps are in [MODELS.md](MODELS.md#gpu). GPU execution was not validated on real hardware.

## 10. Monitoring and operations

| Check | How |
| --- | --- |
| Liveness / DB | `GET /api/health` (no auth) returns `{"status":"ok","database":"ok"}`, or `"degraded"` if the DB is unreachable. |
| Models, cameras, FPS | `GET /api/system/status` (viewer role or higher); also **Settings → System & models** and the dashboard. |
| Logs | stdout (Docker/journald), with credentials redacted. Recent INFO+ records are also kept in an in-memory buffer shown in **Settings → Server logs** (admin; `GET /api/system/logs?level=&limit=`). |
| Audit | **Settings → Audit log**, `GET /api/audit` |
| Emergency stop | **Stop all processing** in the top bar (operator or admin), or `POST /api/cameras/stop-all` |
| End-to-end smoke | `RTVIS_ADMIN_PASSWORD=... python scripts/container_smoke.py --base https://rtvis.example.org [--camera SAMPLE-WALK --seconds 45]` |
| Account recovery | `python -m app.cli reset-password --username admin` (inside the container: `docker exec -it rtvis python -m app.cli reset-password --username admin`). Where you have no shell (hosted platforms), change the `RTVIS_ADMIN_PASSWORD` secret; the next start resets that administrator's password and revokes their sessions. |

Problems and fixes are listed in [TROUBLESHOOTING.md](TROUBLESHOOTING.md).

## 11. Hosted platform with a managed MySQL or TiDB database

Some platforms (including the Manus hosting used for the published demo) run the image on an instance whose disk is **temporary**: it is recreated on every deploy and may be recreated when the instance sleeps and wakes. They supply a managed MySQL-compatible database through `DATABASE_URL` and keep secrets in a secret store. RTVIS supports this as follows.

| Concern | How it is handled |
| --- | --- |
| Database | `DATABASE_URL=mysql://user:pass@host:4000/db` (MySQL 8 or TiDB) is rewritten to `mysql+pymysql://`. Options written for other clients (for example Node's `ssl={...}`) are dropped and TLS is set up by `DATABASE_TLS=auto`, which verifies the server certificate against the `certifi` bundle for every non-local host. Migrations run at start-up under a database advisory lock, so two instances starting together do not race. |
| Files | Evidence crops and generated reports are stored encrypted in the `stored_files` table instead of `DATA_DIR`, so they survive a new disk. |
| Keys | Set `RTVIS_MASTER_KEY` (any random text, at least 32 characters). `SECRET_KEY` and `DATA_ENCRYPTION_KEY` are derived from it with HKDF-SHA256. A small encrypted check value is stored in the database; if the key ever changes the app refuses to start with an explanation instead of silently writing data that the old data cannot be read with. **Never change this secret once data exists.** |
| First administrator | Set `RTVIS_ADMIN_PASSWORD` (at least 10 characters, letters and digits). On start, the administrator `admin` (or `RTVIS_ADMIN_USERNAME`) is created if no administrator exists. Only a salted hash of the configured value is kept, so changing the secret later is detected and resets that administrator's password on the next start, revoking their sessions (audited as `admin.password_reset`). The password is never written to the logs. |
| Uploads | The platform gateway limits a single request to about 32 MB, so the web app uploads videos in 8 MB chunks with retries and a progress bar. Upload sessions live in the server process; if the instance restarts during an upload, the page asks you to choose the file again. |
| Uploaded video files | Kept on the temporary disk while the instance runs. After a restart the analysis results (sightings, alerts, evidence, counts) are still there, the camera reports that its video file is gone, and the results page offers **Upload the video again**. Starting such a camera returns HTTP 409 with that explanation instead of failing silently. |
| Running cameras | Camera workers are threads in the single process. When the instance sleeps or restarts, cameras stop; start them again (the browser camera on *Use my camera* stops when you leave the page anyway). |
| Demo access | Off in production by default (`DEMO_ACCESS` unset). Enable it only on an isolated demo instance. |
| Development shells | The platform also injects the production `DATABASE_URL` into development sandboxes. Outside `RTVIS_ENV=production` an external `DATABASE_URL` is therefore **ignored** (local SQLite is used, with a logged warning) unless `ALLOW_EXTERNAL_DATABASE=true`. Tests, scripts and the dev server cannot write to the production database by accident. |

### Recover a rejected master key

First identify the **target database**. If it has ever held encrypted evidence, face templates, camera credentials or an RTVIS encryption check, restore the **exact original key** from your password manager or backup. The length check alone does not prove the database is empty. Do not delete the encryption check, reset the database, or change working keys on another deployment.

For a **new, empty target**, create one independent key:

1. Open PowerShell in your RTVIS checkout on a trusted Windows computer. Turn off clipboard history, clipboard sync and other clipboard managers first. Run `.\scripts\New-RtvisMasterKey.ps1`. It generates 48 random bytes locally and copies the encoded key without displaying it. A password manager's generator set to 64 random alphanumeric characters is an alternative.
2. Save that value in your password manager. In the project's **Secrets**, paste the same value into **`RTVIS_MASTER_KEY`** for the environment being deployed. Do not use your admin password, an entire `NAME=value` line, a shell command, quotes, or surrounding whitespace. Do not paste it in chat. After saving, replace the clipboard contents with harmless text. A production-specific value takes precedence over one saved for all environments.
3. **Publish** the GitHub checkpoint from the project Dashboard so a fresh application process receives the value. Saving a secret or pushing source code is not proof of a successful release. Look for `keys=master-key` **without** a subsequent `RTVIS cannot start:` error, then confirm the serving commit matches the published checkpoint and `/api/health` reports a healthy database.

Future deployments need the *same* key. The helper does not update a secret store, rotate a key, or recover previously encrypted data.

**Start-up check.** The container runs `python -m app.cli check-config` before anything else and prints one line, for example `RTVIS configuration: env=production; database=MySQL/TiDB server (TLS verified); keys=master-key; admin password=from RTVIS_ADMIN_PASSWORD`. Secret values, their lengths and database host names are never printed. When RTVIS cannot start (for example `RTVIS_MASTER_KEY` shorter than 32 characters, or no keys with an external database) it prints `RTVIS cannot start: <reason>` and exits with code 78 before migrations run. In production on a SQLite file inside the container it warns that the data is lost on restart. **When a deployment fails, look for these lines first**: hosting log viewers often truncate a Python traceback and hide its last line, which holds the reason. If the application itself fails later in start-up, it logs `RTVIS cannot start: ...` before the traceback. The image sets no `DATABASE_URL`, so the value supplied by the host is always used; without one RTVIS uses `/app/backend/data/rtvis.db`.

To test the persistence layer against a real MySQL/TiDB server without touching existing data, `scripts/run_against_mysql.py` creates a throwaway schema (`rtvis_ci_<random>`), points the given command at it and drops it afterwards:

```bash
cd backend
RTVIS_ENV=testing .venv/bin/python ../scripts/run_against_mysql.py --url-file /path/to/dsn.txt -- \
  .venv/bin/python -m pytest -q -p no:cacheprovider
```

The DSN is read from a file (or the `RTVIS_CI_MYSQL_URL` environment variable) so it never appears in the process list or shell history. The account needs `CREATE`/`DROP` on schemas with that prefix.
