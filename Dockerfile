# syntax=docker/dockerfile:1.7
#
# RTVIS production image: React SPA (built with Node) served by the FastAPI backend.
#
#   docker build -t rtvis .
#   docker run -p 3000:3000 -v rtvis-data:/app/backend/data rtvis
#
# Build args
#   DOWNLOAD_MODELS=true   bake YOLOv8n + InsightFace buffalo_l (pruned, ~195 MB) and the
#                          weapon-class model YOLOv8s Open Images V7 (~22 MB, SHA-256 checked)
#                          into the image.
#                          Set to false for a slim image and mount ./backend/models instead.
#   YOLO_WEIGHTS=yolov8n.pt  any Ultralytics detection checkpoint name (e.g. yolov8s.pt).

# ----------------------------------------------------------------------------- 1. frontend
FROM node:22-bookworm-slim AS web
WORKDIR /src/client
ENV PNPM_HOME=/pnpm PATH=/pnpm:$PATH CI=true
RUN corepack enable && corepack prepare pnpm@11.25.0 --activate
COPY client/package.json client/pnpm-lock.yaml client/pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile
COPY client/ ./
RUN pnpm build

# ----------------------------------------------------------------------------- 2. python deps
FROM python:3.12-slim-bookworm AS pydeps
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN apt-get update \
 && apt-get install -y --no-install-recommends build-essential \
 && rm -rf /var/lib/apt/lists/*
RUN python -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH
COPY backend/requirements.txt /tmp/requirements.txt
# CPU-only PyTorch keeps the image ~2 GB smaller than the default CUDA build.
RUN pip install --extra-index-url https://download.pytorch.org/whl/cpu -r /tmp/requirements.txt \
 && pip uninstall -y opencv-python opencv-contrib-python || true
# ultralytics/insightface declare opencv-python; RTVIS uses the headless build only.
RUN pip install --force-reinstall --no-deps "opencv-python-headless>=4.9" \
 && python -c "import cv2, fastapi, insightface, onnxruntime, ultralytics; print('cv2', cv2.__version__)"

# ----------------------------------------------------------------------------- 3. runtime
FROM python:3.12-slim-bookworm AS runtime
ARG DOWNLOAD_MODELS=true
ARG YOLO_WEIGHTS=yolov8n.pt
# DATABASE_URL is deliberately not set here: the host (or docker run -e / compose) supplies it at
# runtime, and an image default could shadow it. Without it RTVIS uses the SQLite file
# /app/backend/data/rtvis.db inside DATA_DIR. 'check-config' prints which database is in use.
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOME=/home/rtvis \
    YOLO_CONFIG_DIR=/tmp/ultralytics \
    MPLCONFIGDIR=/tmp/matplotlib \
    RTVIS_ENV=production \
    REQUIRE_AUTH=true \
    ALLOW_GENERATED_KEYS=true \
    DATA_DIR=/app/backend/data \
    MODEL_DIR=/app/backend/models \
    YOLO_MODEL_PATH=/app/backend/models/${YOLO_WEIGHTS} \
    WEAPON_MODEL_PATH=/app/backend/models/yolov8s-oiv7.pt \
    SERVE_FRONTEND=true \
    DEMO_MODE=false \
    ENABLE_VISION=true \
    PRELOAD_MODELS=true \
    PORT=3000

# libgomp: OpenMP runtime used by onnxruntime/torch. libglib2.0-0: OpenCV headless.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libgomp1 libglib2.0-0 tini \
 && rm -rf /var/lib/apt/lists/* \
 && groupadd --system --gid 10001 rtvis \
 && useradd --system --uid 10001 --gid rtvis --home-dir /home/rtvis --create-home rtvis

COPY --from=pydeps /opt/venv /opt/venv
WORKDIR /app
COPY backend/app ./backend/app
COPY backend/alembic ./backend/alembic
COPY backend/alembic.ini ./backend/alembic.ini
COPY scripts ./scripts
COPY data/samples ./data/samples
COPY docker/entrypoint.sh /usr/local/bin/rtvis-entrypoint
COPY --from=web /src/client/dist ./client/dist

# Models are downloaded from their official sources (Ultralytics GitHub releases and the
# InsightFace model zoo). A failed download does not fail the build: the System page then
# reports the missing weights and `python -m app.cli download-models` can be run later.
RUN mkdir -p backend/data backend/models \
 && if [ "$DOWNLOAD_MODELS" = "true" ]; then \
      cd backend && RTVIS_ENV=development DATA_DIR=/tmp/rtvis-build python -m app.cli download-models --prune \
        || echo "WARNING: model download failed; vision stays unavailable until models are provided."; \
    fi \
 && rm -rf /tmp/rtvis-build /home/rtvis/.insightface \
 && chmod 0755 /usr/local/bin/rtvis-entrypoint \
 && chown -R rtvis:rtvis /app/backend/data /home/rtvis

USER rtvis
WORKDIR /app/backend
VOLUME ["/app/backend/data"]
EXPOSE 3000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
  CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"3000\")}/api/health', timeout=4)" || exit 1
ENTRYPOINT ["/usr/bin/tini", "--", "rtvis-entrypoint"]
