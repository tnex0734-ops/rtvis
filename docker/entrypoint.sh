#!/bin/sh
# RTVIS container entrypoint.
#  1. validate keys and database settings; one clear "RTVIS cannot start: ..." line and exit 78
#     instead of a long traceback that log viewers may truncate (app.cli check-config)
#  2. apply database migrations (idempotent)
#  3. create the first administrator if none exists (idempotent; see app.cli bootstrap-admin)
#  4. optionally seed clearly labelled DEMO records (SEED_DEMO=true and DEMO_MODE=true)
#  5. run a single uvicorn worker on $PORT (camera workers live in-process, so one
#     process per deployment; scale vertically or split cameras across deployments)
set -eu

cd /app/backend

python -m app.cli check-config

python -m app.cli migrate

if ! python -m app.cli bootstrap-admin --username "${INITIAL_ADMIN_USERNAME:-admin}"; then
  echo "WARNING: administrator bootstrap failed; create one with 'python -m app.cli create-admin'." >&2
fi

if [ "${SEED_DEMO:-false}" = "true" ] && [ "${DEMO_MODE:-false}" = "true" ]; then
  python -m app.cli seed-demo || echo "WARNING: demo seeding failed (continuing)." >&2
fi

exec uvicorn app.main:app \
  --host 0.0.0.0 \
  --port "${PORT:-3000}" \
  --proxy-headers \
  --forwarded-allow-ips "${FORWARDED_ALLOW_IPS:-*}" \
  --log-level "$(echo "${LOG_LEVEL:-info}" | tr '[:upper:]' '[:lower:]')"
