# Troubleshooting

Start with three checks. They answer most questions:

```bash
curl -s http://127.0.0.1:3000/api/health          # {"status":"ok","database":"ok"}
cd backend && python -m app.cli check-models      # loads YOLO + InsightFace, prints status, exit 1 on failure
docker logs rtvis --tail 100                      # or: journalctl -u rtvis -n 100
```

In the UI, **Settings → System & models** shows the model state, inference device and runtime, the camera workers and the processing FPS. **Settings → Server logs** (admin) shows recent server log records with credentials redacted.

## Start-up and configuration

| Symptom | Cause and fix |
| --- | --- |
| A deployment fails at start-up and the log shows only part of a long traceback | Search the log for `RTVIS cannot start:` (printed by `app.cli check-config` before migrations, and by the application before its traceback) and `RTVIS configuration:` (which database, key source and admin password source are in use). The same check can be run by hand: `python -m app.cli check-config` (exit code 78 = configuration error). |
| `RTVIS_MASTER_KEY must contain at least 32 characters; the configured value is shorter.` | For a **new, empty target database**, [generate and save one valid key](DEPLOYMENT.md#recover-a-rejected-master-key). If encrypted data exists or you're not sure, recover the **original** key instead. A failed start says nothing about what previous releases wrote. |
| `Invalid setting: …` or `DATABASE_URL could not be used` | Correct the named environment field, or check the database URL syntax, driver and storage path, then rerun `python -m app.cli check-config --strict` from `backend` in the deployment environment. These checks do not connect to the database or test the encryption check value. Never post an unredacted URL or secret in a support request. |
| `SECRET_KEY must be provided through the environment in production. (ALLOW_GENERATED_KEYS=true is only honoured for the bundled SQLite database inside DATA_DIR.)` | Production mode with no keys. Set `SECRET_KEY` and `DATA_ENCRYPTION_KEY` (commands in [PRIVACY_SECURITY.md](PRIVACY_SECURITY.md#key-management)). With PostgreSQL, generated keys are refused on purpose. |
| `SECRET_KEY must contain at least 32 characters.` | Generate one with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. |
| `DATA_ENCRYPTION_KEY must be a valid Fernet key.` | It must be 32 url-safe base64 bytes: `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. |
| `Encrypted data could not be decrypted with the configured key.` | The key changed after data was written, for example after a new volume or restoring a DB without its `.secrets`. Restore the original `DATA_ENCRYPTION_KEY`. Without it, templates, evidence and camera URIs cannot be recovered. Re-enroll people and re-enter camera URLs. |
| The app behaves as production during local development (keys refused) | `RTVIS_ENV` falls back to `APP_ENV`, and `prod`/`production` count as production. Some hosts export `APP_ENV=PROD` globally. Set `RTVIS_ENV=development` explicitly. |
| Forgotten admin password | `python -m app.cli reset-password --username admin` (in Docker: `docker exec -it rtvis python -m app.cli reset-password --username admin`). It generates and prints a new password (or pass `--password`) and revokes all existing sessions of that user. |
| No "first start" line in the logs | An administrator already exists in this database or volume. `bootstrap-admin` is idempotent. Use `reset-password`, or `create-admin --username <name>`. |
| `sqlite3.OperationalError: database is locked` | SQLite runs in WAL mode with `busy_timeout=10000`. Locks usually mean several processes share one DB file. Run **one** Uvicorn worker, and do not run a second server against the same file. For multi-process access, use PostgreSQL. |
| `connection refused` / `password authentication failed` (PostgreSQL) | Check `DATABASE_URL` (the `postgres://` and `postgresql://` forms both work). In compose, the app waits for `db` to be healthy. Changing `POSTGRES_PASSWORD` after the first start has no effect on the existing `pgdata` volume, so change it inside Postgres or recreate the volume. |
| Port 3000 already in use | Set `PORT` (container/native) or `RTVIS_PORT` (compose host port). |
| `docker compose up` fails with `failed to create network …` and an iptables error (for example ``can't initialize iptables table `raw'``) | The host kernel or sandbox does not let Docker create bridge networks. Enable Docker's iptables support on the host if you can. On restricted hosts such as some CI runners and sandboxes, use the optional host-network override instead: `docker compose -f docker-compose.yml -f scripts/compose.host-network.yml up -d --build`. The app is then served on port 3200 and PostgreSQL listens on 127.0.0.1:5434. `scripts/verify_compose.sh` accepts `COMPOSE_OVERRIDE=scripts/compose.host-network.yml RTVIS_PORT=3200`. |

## Models and installation

| Symptom | Cause and fix |
| --- | --- |
| `YOLO weights not found at .../yolov8n.pt. Run python -m app.cli download-models.` | Run `python -m app.cli download-models --prune`, or mount pre-downloaded weights at `MODEL_DIR` (`/app/backend/models` in Docker). If the image was built with `DOWNLOAD_MODELS=false`, the image contains no weights. |
| Weapon model missing (`yolov8s-oiv7.pt`) | The weapon stage falls back to the COCO YOLOv8n model, with reduced coverage limited to knife, scissors and baseball bat. Download the primary file with `python -m app.cli download-models` (use `--skip-weapon` only when intentionally omitting it), then run `python -m app.cli check-models`. **Settings → System & models** shows `oiv7` or `coco-fallback`. |
| `InsightFace model 'buffalo_l' could not be loaded` | The `buffalo_l` pack is missing from `MODEL_DIR/insightface/models/buffalo_l` or is corrupted. Re-run `download-models` (add `--skip-face` to fetch only YOLO). Behind a proxy, set `HTTPS_PROXY`. |
| `Real inference is disabled (ENABLE_VISION=false).` | Set `ENABLE_VISION=true`. With it disabled, the API, search and reports still work, but cameras cannot process and enrollment returns 503. |
| Enrollment returns **503** `Face model unavailable` | Same as above. Load the models with **Settings → System & models → Load & validate**, or run `check-models`. |
| `ImportError: libGL.so.1` or a crash on `import cv2` | `ultralytics`/`insightface` pulled in the GUI build `opencv-python` alongside the headless build. Fix with `pip uninstall -y opencv-python opencv-contrib-python && pip install --force-reinstall --no-deps opencv-python-headless`. |
| `pip install insightface` fails with `g++` / `Python.h` errors | InsightFace compiles a small extension. Install `build-essential` and `python3-dev`. |
| Huge download / disk usage from PyTorch | Use the CPU wheel index: `pip install --extra-index-url https://download.pytorch.org/whl/cpu -r requirements.txt`. |
| The detector device shows `cpu` although a GPU exists | `INFERENCE_DEVICE=auto` falls back to the CPU, with a warning in the log, when CUDA PyTorch or `onnxruntime-gpu` is not installed. See [MODELS.md](MODELS.md#gpu). |

## Cameras and live view

| Symptom | Cause and fix |
| --- | --- |
| **Test connection** reports `Could not open stream. Check the device/URL, permissions and network access.` | Verify the URL with `ffprobe -rtsp_transport tcp "<url>"` from the same host or container. RTVIS forces RTSP over TCP with a 6 s timeout. Check credentials, the stream path (vendor-specific, e.g. `/Streaming/Channels/101`), firewall rules, and that the container can reach the camera network. |
| `Source opened but returned no frames.` | The codec is unsupported by the bundled FFmpeg (e.g. H.265 on some builds), or the stream needs a sub-stream URL. Try the camera's H.264 sub-stream. |
| The camera status cycles through **reconnecting** | The stream drops. RTVIS retries every `CAMERA_RECONNECT_SECONDS` (default 5) and shows the last error on the Cameras page. Persistent drops usually mean Wi-Fi or bandwidth issues; lower the camera bitrate or resolution. |
| `No video file has been uploaded for this camera.` | Upload a video on the Cameras page (formats `.mp4 .avi .mov .mkv .webm .m4v .mpg .mpeg`, up to `MAX_UPLOAD_MB`). |
| Upload fails with 413, or stops at about 1 MB behind a proxy | Raise the proxy body limit (`client_max_body_size` in nginx, `request_body max_size` in Caddy). |
| A webcam (`source_type=webcam`, index 0) cannot be opened | Docker: pass the device (`--device /dev/video0`). Native: add the service user to the `video` group. Only one process can hold a V4L2 device, so close other apps using it. |
| Browser camera: *"This browser does not expose camera access (a secure HTTPS context is required)."*, or no permission prompt | `getUserMedia` only works on HTTPS or `http://localhost`. Put RTVIS behind TLS ([DEPLOYMENT.md](DEPLOYMENT.md#4-reverse-proxy-and-tls)) and allow the camera in the browser's site settings. |
| `Camera processing is disabled by the global kill switch.` | Someone used **Stop all processing**. An operator or admin can resume from the top bar (audited as `camera.processing_resumed`). |
| The live view is black or frozen, but the status is *running* | The live WebSocket was closed by a proxy. Make sure `/ws/` is proxied with `Upgrade`/`Connection` headers and a long `proxy_read_timeout`. |
| An uploaded video is stuck, or the Analyse page says **Analyse again** | Check the video row's status and last error, confirm the file is a supported format and within `MAX_UPLOAD_MB`, and inspect the server log. Stop the failed upload camera, then use **Analyse again** or delete it and upload the sample/file again. Uploaded-video processing uses the same worker pipeline as a camera. |
| WebSocket closes with **4401 Unauthorized** | The session expired (`ACCESS_TOKEN_MINUTES`, default 30) or the single-use ticket was reused or is older than 45 s. Sign in again. The SPA requests a fresh ticket on every reconnect. |
| WebSocket closes with **4404** on ingest | The camera is not a `browser` source. Create a camera with source type *Browser camera (operator's device)*. |
| Low FPS | CPU-only inference reaches about 7–10 fps per 720p stream on 6 vCPU. Raise `frame_skip`, lower `max_processing_fps`, use YOLOv8n rather than `s`, reduce the number of simultaneous cameras, or use a GPU. Other heavy processes on the host reduce throughput sharply (about 1.9 fps was measured under contention). |
| The first frames are slow | Model warm-up takes about 2.4 s on the first frame. Keep `PRELOAD_MODELS=true` so the models load at start-up. |

## Recognition and detection quality

| Symptom | Cause and fix |
| --- | --- |
| An enrolled person shows as **Unknown** | Check the similarity in the event drawer. Typical causes are a face that is too small (`face_min_size`, default 36 px), a strong profile pose, motion blur, or poor light. Enroll 2–3 more photos in different lighting. Lower `recognition_threshold` only after calibrating with `scripts/calibrate_threshold.py`. |
| The wrong person is matched | Raise `recognition_threshold`, review the enrollment photos, and re-run the calibration on representative data. Mark the event *Rejected by reviewer*. Matches are advisory. |
| Enrollment rejected with *"Image is too dark"* / *"over-exposed"* / *"too blurry"* / *"Face is too small (… need at least 80px)"* / *"More than one face detected"* / *"Face detection confidence too low"* | Each image is checked individually and the reason is shown. Use a sharp, evenly lit, frontal photo with only that person, the face at least 80 px wide and the image ≤ 8 MB. |
| *"This face already matches another enrolled person (ROLL, similarity …)"* | The new photo is very similar to another identity. This is a safety check: verify the identity before enrolling. |
| *"Enrollment is blocked: the person's authorization status must be 'authorized'…"* (403) | Record the privacy notice and a consent reference on the person first, then set the status to *authorized*. |
| Dark scenes produce no faces | Keep `low_light_enhancement` on. It applies when crop brightness is below `low_light_brightness_threshold` (80). Measured result: a 23/255-brightness frame was still recognized at 0.817. Very dark or IR-only footage needs better lighting. |
| Small objects (phone, laptop) are missed | YOLOv8n has limited small-object recall at 640 px. Use `YOLO_WEIGHTS=yolov8s.pt` or a larger `YOLO_IMGSZ`, and lower `detection_confidence` carefully. |
| No weapon-class alerts appear on CCTV | CCTV objects are often smaller and blurrier than the close-up evaluation photos; objects smaller than 1% of the frame were found 0/103 times in that evaluation. Raise the camera resolution or move the camera closer where appropriate. Lower `weapon_confidence` carefully, because this can increase false alarms; confirm that the weapon model is `oiv7` rather than `coco-fallback` and that the class is enabled. |
| Too many weapon-class false alarms | Raise `weapon_confidence`, remove optional/common-use classes from `weapon_classes`, and review the alerts as **False alarm**. Phones, toys and kitchen tools can look like weapon-class objects; keep a human in the review loop. |
| The Photo check says **no face** | Use one clear face with at least **80 px** face width, good light and a sharp image. The photo check is a single observation and does not store the uploaded image. |
| Registration says **This image is already enrolled.** | Choose a different photo. The guided wizard rejects duplicate enrollment images rather than storing the duplicate. |
| Registering a person returns **409 roll number exists** | Use **Add photos to this person** to continue the existing record instead of creating a second person with the same roll number. |
| Too many short tracks or duplicate sightings | Increase `min_track_frames`, `track_ttl_seconds` or `sighting_dedupe_seconds` in **Settings → Recognition & processing**. |

## Sign-in, search and reports

| Symptom | Cause and fix |
| --- | --- |
| **429** after several failed sign-ins | `LOGIN_RATE_LIMIT` failed attempts (default 5) per `LOGIN_RATE_WINDOW_SECONDS` (900) per IP and per username. Wait for `Retry-After`, or restart the server to clear the process-local limiter. All clients appear as one IP behind a misconfigured proxy, so set `FORWARDED_ALLOW_IPS` correctly. |
| Signed out unexpectedly | Sessions expire after `ACCESS_TOKEN_MINUTES`. A password change also signs out the user's other sessions. |
| **403** on an action | The role is insufficient; see the RBAC matrix in [PRIVACY_SECURITY.md](PRIVACY_SECURITY.md#3-access-control-rbac). |
| Report generation returns **422** | The window is longer than 366 days, or the end is not after the start. |
| Search finds nothing for a roll number | Roll numbers are stored upper-case and the roll-number filter is a case-insensitive **exact** match. Use the free-text search for partial names. Check the date range and camera filters, and whether retention has already removed older records. |
| Dashboard shows a **DEMO** badge | Labelled synthetic records exist. Remove them in **Settings → System & models → Remove demo data** (admin). Loading demo data requires `DEMO_MODE=true`; removing it is always allowed. |

## Development

| Symptom | Cause and fix |
| --- | --- |
| `pnpm dev` shows network errors | Vite (:5173) proxies `/api` and `/ws` to `VITE_BACKEND` (default `http://127.0.0.1:8000`). Start the backend on that port, or set `VITE_BACKEND`. |
| The backend serves an old UI | Rebuild with `cd client && pnpm build` and hard-refresh the browser. The backend serves `client/dist`. |
| Integration tests are skipped | They need the downloaded models and sample media. Run `python -m app.cli download-models`, or run only the fast suite with `pytest -m "not integration"`. |
