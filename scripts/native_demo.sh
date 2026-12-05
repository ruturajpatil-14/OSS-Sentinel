#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")/.."
export DATABASE_URL="${DATABASE_URL:-sqlite:///$(pwd)/.state/native-demo.db}"
export SENTINEL_API_URL="${SENTINEL_API_URL:-http://127.0.0.1:${SENTINEL_API_PORT:-8000}}"
sentinel_venv="${SENTINEL_VENV:-.venv}"
export ALLOW_REGISTRATION="${ALLOW_REGISTRATION:-true}"
mkdir -p .state
"$sentinel_venv/bin"/alembic upgrade head
"$sentinel_venv/bin"/python scripts/create_fixtures.py
"$sentinel_venv/bin"/python -m backend.app.cli ingest --fixture .state/fixtures.json
if [ -n "${SENTINEL_USER_PASSWORD:-}" ]; then
    "$sentinel_venv/bin"/python -m backend.app.cli user "${SENTINEL_USER_EMAIL:-analyst@local.test}"
fi
"$sentinel_venv/bin"/python -m backend.app.worker &
worker=$!
"$sentinel_venv/bin"/python -m uvicorn backend.app.main:app --host 127.0.0.1 --port "${SENTINEL_API_PORT:-8000}" --no-access-log &
api=$!
trap 'kill "$worker" "$api" 2>/dev/null || true' EXIT HUP INT TERM
npm --prefix frontend run dev -- --port "${SENTINEL_DEV_WEB_PORT:-5173}" --strictPort
