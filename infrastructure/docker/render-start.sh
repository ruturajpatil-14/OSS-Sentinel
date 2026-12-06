#!/usr/bin/env bash
set -Eeuo pipefail

python -m backend.app.hosted
unset SENTINEL_USER_PASSWORD SENTINEL_BOOTSTRAP_ANALYST_EMAIL
python -m backend.app.worker &
worker=$!
uvicorn backend.app.main:app --host 0.0.0.0 --port "${PORT:-10000}" --no-access-log &
api=$!

terminate() {
  kill "$worker" "$api" 2>/dev/null || true
  wait "$worker" "$api" 2>/dev/null || true
}
trap terminate EXIT
trap 'exit 143' TERM
trap 'exit 130' INT
wait -n "$worker" "$api"
exit 1
