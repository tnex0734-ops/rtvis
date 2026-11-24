#!/usr/bin/env bash
# Docker Compose check: follows README "Option 2: Docker Compose (PostgreSQL 16)".
# The env file is the documented .env.example with the required values filled in with fresh random
# secrets. It is passed with --env-file (identical to a .env in the project root), so the repository
# stays clean, and it is deleted afterwards together with the containers and volumes (down -v).
#
# Usage: scripts/verify_compose.sh
#   RTVIS_PORT=3000            published app port (default 3000)
#   DOCKER="sudo docker"       docker command, if your user is not in the docker group
#   COMPOSE_OVERRIDE=file.yml  extra compose file, e.g. scripts/compose.host-network.yml on hosts
#                              where Docker cannot create bridge networks (set RTVIS_PORT=3200 then)
# Needs: Docker with the compose plugin, curl, python3 (with "cryptography" for the Fernet key;
# backend/.venv/bin/python is used when present).
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$ROOT"
PORT=${RTVIS_PORT:-3000}
DOCKER=${DOCKER:-docker}
PY=python3; [ -x backend/.venv/bin/python ] && PY=backend/.venv/bin/python
ENV_FILE=$(mktemp -t rtvis-compose-env-XXXXXX)
ADMIN_PW=$("$PY" -c "import secrets; print(secrets.token_urlsafe(18))")
cp .env.example "$ENV_FILE"
"$PY" - "$ENV_FILE" "$ADMIN_PW" "$PORT" <<'EOF'
import re, secrets, sys
from cryptography.fernet import Fernet
path, admin_pw, port = sys.argv[1:4]
text = open(path).read()
values = {
    "POSTGRES_PASSWORD": secrets.token_urlsafe(24),
    "SECRET_KEY": secrets.token_urlsafe(48),
    "DATA_ENCRYPTION_KEY": Fernet.generate_key().decode(),
    "BOOTSTRAP_ADMIN_USERNAME": "admin",
    "BOOTSTRAP_ADMIN_PASSWORD": admin_pw,
}
for key, value in values.items():
    text, n = re.subn(rf"^{key}=.*$", f"{key}={value}", text, flags=re.M)
    assert n == 1, key
text += f"\nRTVIS_PORT={port}\n"
open(path, "w").write(text)
print("env file: .env.example with POSTGRES_PASSWORD, SECRET_KEY, DATA_ENCRYPTION_KEY and BOOTSTRAP_ADMIN_* filled (values not printed)")
EOF
FILES=(-f docker-compose.yml)
[ -n "${COMPOSE_OVERRIDE:-}" ] && FILES+=(-f "$COMPOSE_OVERRIDE")
DC() { $DOCKER compose "${FILES[@]}" --env-file "$ENV_FILE" "$@"; }
cleanup() { DC down -v --remove-orphans > /dev/null 2>&1 || true; rm -f "$ENV_FILE"; }
trap cleanup EXIT
echo "### $(date -u +%T) docker compose up -d --build"
DC up -d --build 2>&1 | grep -E "Built|Created|Started|Healthy|Running|ERROR|error" | tail -15
for _ in $(seq 1 120); do curl -sf "http://127.0.0.1:$PORT/api/health" > /dev/null && break; sleep 2; done
echo "### $(date -u +%T) docker compose ps"
DC ps --format 'table {{.Service}}\t{{.Image}}\t{{.Status}}'
echo "health: $(curl -s "http://127.0.0.1:$PORT/api/health")"
echo "### app startup log (first lines)"
DC logs app 2>&1 | grep -E "migrat|administrator|Uvicorn running|Application startup|Loaded|ERROR" | cut -c1-200 | head -10
echo "### $(date -u +%T) scripts/setup_sample_env.py"
RTVIS_ADMIN_PASSWORD="$ADMIN_PW" "$PY" scripts/setup_sample_env.py --base "http://127.0.0.1:$PORT" 2>&1 | cut -c1-160 | tail -10
echo "### $(date -u +%T) scripts/container_smoke.py"
RTVIS_ADMIN_PASSWORD="$ADMIN_PW" "$PY" scripts/container_smoke.py --base "http://127.0.0.1:$PORT" --seconds 40 2>&1 | cut -c1-200
echo "### persistence across a restart of both services"
DC restart > /dev/null 2>&1
for _ in $(seq 1 120); do curl -sf "http://127.0.0.1:$PORT/api/health" > /dev/null && break; sleep 2; done
TOKEN=$(curl -s -X POST "http://127.0.0.1:$PORT/api/auth/login" -H 'content-type: application/json' \
  -d "{\"username\":\"admin\",\"password\":\"$ADMIN_PW\"}" | python3 -c "import sys,json; print(json.load(sys.stdin)['token'])")
curl -s "http://127.0.0.1:$PORT/api/people?q=SYN-A001" -H "Authorization: Bearer $TOKEN" \
  | python3 -c "import sys,json; d=json.load(sys.stdin); p=d['items'][0]; print('after restart: SYN-A001 present, enrollment_count', p['enrollment_count'])"
curl -s "http://127.0.0.1:$PORT/api/system/status" -H "Authorization: Bearer $TOKEN" \
  | python3 -c "import sys,json; d=json.load(sys.stdin); print('database:', d['database'], '| environment:', d['environment'])"
echo; echo "COMPOSE SMOKE: COMPLETED"
