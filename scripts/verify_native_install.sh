#!/usr/bin/env bash
# Native fresh-install check: follows README "Option 3: native" on a clean copy of the files git
# would ship (no .venv, node_modules, dist, database, models or secrets), then runs the sample
# environment setup and the end-to-end smoke test against the freshly installed server.
#
# Usage: scripts/verify_native_install.sh            (copy goes to a new temp dir, server on :3100)
#        RTVIS_VERIFY_DIR=/tmp/x PORT=3100 scripts/verify_native_install.sh
# Needs: python3 (3.11+), pnpm, git, curl, network access for pip/pnpm and the model downloads.
# The generated administrator password is never printed.
set -euo pipefail
SRC=$(cd "$(dirname "$0")/.." && pwd)
DST=${RTVIS_VERIFY_DIR:-$(mktemp -d -t rtvis-fresh-XXXXXX)}
PORT=${PORT:-3100}
step() { echo; echo "### $(date -u +%T) $*"; }
rm -rf "$DST"; mkdir -p "$DST"
cd "$SRC" && git ls-files -z --cached --others --exclude-standard | tar --null -T - -cf - | tar -xf - -C "$DST"
cd "$DST"
echo "clean copy: $(find . -type f | wc -l) files, $(du -sh . | cut -f1)"
for p in backend/.venv client/node_modules client/dist backend/data/rtvis.db backend/models .secrets; do
  [ -e "$p" ] && { echo "unexpected leftover: $p"; exit 1; }
done
echo "no .venv, node_modules, dist, database, models or secrets in the copy"
# Some hosts export APP_ENV for their own tooling; RTVIS reads it as an alias of RTVIS_ENV.
unset APP_ENV RTVIS_ENV
step "backend: venv + requirements"
cd backend
python3 -m venv .venv && . .venv/bin/activate
python --version
pip install -q --extra-index-url https://download.pytorch.org/whl/cpu -r requirements-dev.txt
pip uninstall -y -q opencv-python && pip install -q --force-reinstall --no-deps opencv-python-headless
step "python -m app.cli migrate"
python -m app.cli migrate
step "python -m app.cli download-models --prune"
python -m app.cli download-models --prune
step "python -m app.cli check-models"
python -m app.cli check-models
step "python -m app.cli bootstrap-admin"
BOOTSTRAP_LOG="$DST/.bootstrap.txt"
python -m app.cli bootstrap-admin > "$BOOTSTRAP_LOG"
sed -E 's/(password[^:]*: *)[^ ]+/\1<redacted>/I' "$BOOTSTRAP_LOG"
ADMIN_PW=$(grep -ioE 'password[^:]*: *[^ ]+' "$BOOTSTRAP_LOG" | head -1 | awk '{print $NF}')
rm -f "$BOOTSTRAP_LOG"
[ -n "$ADMIN_PW" ] || { echo "could not read generated password"; exit 1; }
step "client: pnpm install && pnpm build"
cd ../client
pnpm install --frozen-lockfile 2>&1 | tail -4
pnpm build 2>&1 | tail -5
step "run: uvicorn app.main:app --port $PORT"
cd ../backend
uvicorn app.main:app --host 127.0.0.1 --port "$PORT" > "$DST/server.log" 2>&1 &
SERVER=$!
trap 'kill $SERVER 2>/dev/null || true' EXIT
for _ in $(seq 1 60); do curl -sf "http://127.0.0.1:$PORT/api/health" >/dev/null && break; sleep 1; done
echo "health: $(curl -s "http://127.0.0.1:$PORT/api/health")"
echo "index.html: HTTP $(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$PORT/")"
step "scripts/setup_sample_env.py"
RTVIS_ADMIN_PASSWORD="$ADMIN_PW" python ../scripts/setup_sample_env.py --base "http://127.0.0.1:$PORT" 2>&1 | tail -12
step "scripts/container_smoke.py (end-to-end against the native install)"
RTVIS_ADMIN_PASSWORD="$ADMIN_PW" python ../scripts/container_smoke.py --base "http://127.0.0.1:$PORT" --seconds 40 2>&1 | cut -c1-200
echo; echo "NATIVE FRESH INSTALL: COMPLETED (copy left in $DST; delete it when done)"
