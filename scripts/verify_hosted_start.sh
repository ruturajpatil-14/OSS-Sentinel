#!/usr/bin/env bash
set -Eeuo pipefail

image=${1:?Specify the built OSS Sentinel backend image}
fixture=$(mktemp -d)
network="sentinel-hosted-ci-$$"
database="$network-db"
service="$network-api"
origin=https://sentinel-ui.example.invalid
password=sentinel-hosted-fixture-only

cleanup() {
  local result=$?
  if (( result != 0 )); then
    docker logs --tail 100 "$service" >&2 || true
    docker logs --tail 40 "$database" >&2 || true
  fi
  docker rm -f "$service" "$database" > /dev/null 2>&1 || true
  docker network rm "$network" > /dev/null 2>&1 || true
  rm -rf "$fixture"
}
trap cleanup EXIT

openssl req -x509 -newkey rsa:2048 -noenc -days 1 \
  -subj "/CN=$database" -addext "subjectAltName=DNS:$database" \
  -keyout "$fixture/server.key" -out "$fixture/server.crt" 2>/dev/null

docker network create "$network" > /dev/null
docker run --detach --name "$database" --network "$network" \
  --volume "$fixture:/fixtures:ro" \
  --env POSTGRES_DB=sentinel --env POSTGRES_USER=sentinel --env "POSTGRES_PASSWORD=$password" \
  pgvector/pgvector:0.8.7-pg16 bash -ec '
    install -o postgres -g postgres -m 0600 /fixtures/server.key /tmp/server.key
    install -o postgres -g postgres -m 0644 /fixtures/server.crt /tmp/server.crt
    exec docker-entrypoint.sh postgres -c ssl=on -c ssl_cert_file=/tmp/server.crt -c ssl_key_file=/tmp/server.key
  ' > /dev/null
for attempt in {1..30}; do
  if docker exec "$database" pg_isready -h 127.0.0.1 -U sentinel -d sentinel > /dev/null 2>&1; then
    break
  fi
  sleep 1
done
docker exec "$database" pg_isready -h 127.0.0.1 -U sentinel -d sentinel

docker run --detach --name "$service" --network "$network" --publish 127.0.0.1::10000 \
  --volume "$fixture/server.crt:/tmp/sentinel-ci.crt:ro" \
  --env "DATABASE_URL=postgresql+psycopg://sentinel:$password@$database:5432/sentinel?sslmode=verify-full&sslrootcert=/tmp/sentinel-ci.crt" \
  --env "CORS_ORIGINS=$origin" --env PORT=10000 --env ALLOW_REGISTRATION=false \
  --env GRAPH_CHECKPOINTS=true --env SENTINEL_RATE_LIMIT_STORE=database \
  --env SENTINEL_RATE_LIMIT_SECRET=sentinel-hosted-rate-limit-fixture \
  --env SENTINEL_SCAN_REMOTE=false \
  --env SENTINEL_BOOTSTRAP_ANALYST_EMAIL=hosted-ci@example.invalid \
  --env "SENTINEL_USER_PASSWORD=$password" \
  "$image" bash infrastructure/docker/render-start.sh > /dev/null

api="http://$(docker port "$service" 10000/tcp)/api/v1"
curl --fail --silent --show-error --retry 45 --retry-delay 1 --retry-all-errors \
  --retry-max-time 90 --max-time 4 --output "$fixture/ready.json" "$api/ready"
python3 - "$fixture/ready.json" <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as fixture:
    assert json.load(fixture) == {"status": "ready", "database": "connected"}
PY

curl --fail --silent --show-error --dump-header "$fixture/cors" --output /dev/null \
  -X OPTIONS -H "Origin: $origin" -H 'Access-Control-Request-Method: POST' "$api/auth/login"
tr -d '\r' < "$fixture/cors" | grep -iFx "access-control-allow-origin: $origin"
blocked=$(curl --silent --show-error --output /dev/null --write-out '%{http_code}' \
  -X OPTIONS -H 'Origin: https://untrusted.example.invalid' \
  -H 'Access-Control-Request-Method: POST' "$api/auth/login")
[[ "$blocked" == 400 ]]

closed=$(curl --silent --show-error --output /dev/null --write-out '%{http_code}' \
  -H "Origin: $origin" -H 'Content-Type: application/json' \
  --data '{"email":"hosted-ci@example.invalid","password":"sentinel-hosted-fixture-only"}' "$api/auth/register")
[[ "$closed" == 403 ]]

docker exec --env SENTINEL_USER_PASSWORD=different-ci-bootstrap-password "$service" \
  python -c 'from backend.app.cli import user_command; user_command("hosted-ci@example.invalid", "viewer", create_only=True)'
curl --fail --silent --show-error -H "Origin: $origin" -H 'Content-Type: application/json' \
  --data '{"email":"hosted-ci@example.invalid","password":"sentinel-hosted-fixture-only"}' \
  "$api/auth/login" > "$fixture/login.json"
token=$(python3 -c 'import json,sys; print(json.load(sys.stdin)["access_token"])' < "$fixture/login.json")
curl --fail --silent --show-error -H "Origin: $origin" -H "Authorization: Bearer $token" \
  "$api/auth/me" > "$fixture/user.json"
python3 - "$fixture/user.json" <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as fixture:
    user = json.load(fixture)
assert user["email"] == "hosted-ci@example.invalid" and user["role"] == "analyst"
PY
printf '%s\n' 'Hosted startup, verified database TLS, cross-origin policy and analyst login passed.'
