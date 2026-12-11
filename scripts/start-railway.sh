#!/usr/bin/env bash
set -eu

if [[ -n "${RAILWAY_PUBLIC_DOMAIN:-}" ]]; then
  export FRONTEND_ORIGIN="${FRONTEND_ORIGIN:-https://${RAILWAY_PUBLIC_DOMAIN}}"
  export SECURE_COOKIE="${SECURE_COOKIE:-true}"
fi

python -m alembic upgrade head
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8001 --no-access-log &
backend_pid=$!
node /app/frontend/node_modules/next/dist/bin/next start /app/frontend --hostname 0.0.0.0 --port 8000 &
frontend_pid=$!

stop() {
  kill "$backend_pid" "$frontend_pid" 2>/dev/null || true
  wait "$backend_pid" "$frontend_pid" 2>/dev/null || true
}
trap 'stop; exit 143' TERM INT
status=0
wait -n "$backend_pid" "$frontend_pid" || status=$?
stop
# Either process stopping unexpectedly makes the whole service unavailable.
exit "$(( status == 0 ? 1 : status ))"
