# API

FastAPI publishes OpenAPI at `/openapi.json` and Swagger UI at `/docs`. Application endpoints are under `/api/v1`.

| Area | Behavior |
| --- | --- |
| Auth | Register a viewer, sign in, rotate a refresh token, revoke the session, read or update preferences |
| Packages | Paginated search, sorting, priority and ecosystem filters, release versions, dependency declarations, evidence, advisories, activity and assessments |
| Risk | Read the latest explanation or trends. Analysts can request a deterministic reassessment |
| Scans | Submit a manifest as the raw body with `X-Filename`, list your recent scans, poll status, read results or the graph, import and export CycloneDX, and compare exact versions |
| Assistant | Search indexed evidence or request cited excerpts. Package, ecosystem and point-in-time filters are supported |
| Investigations | Queue a job, read steps and the report, refresh public OSV evidence for the monitored version, approve, dismiss, record false positives or cancel |
| Alerts and watchlists | Stream changes, list and acknowledge alerts, and manage a private watchlist |
| Analytics and system | Summary counts, release and risk trends, model runs, source status, ingestion history, liveness and readiness |

Send `Authorization: Bearer <access_token>`. Each access token expires after 20 minutes. Rotate the opaque refresh token through `POST /auth/refresh`; each refresh token is single use. Scans are owner scoped. Viewers can request scans and read shared evidence, and analysts can review findings and acknowledge alerts.

Success from `POST /scans` and `POST /investigations` is HTTP 202. Scan results return HTTP 409 while work is pending. The API returns HTTP 413 for uploads over 1 MiB, HTTP 422 for unsupported manifest contents, and HTTP 429 with `Retry-After` when a local rate limit is reached. Errors carry an `X-Request-ID`.

`GET /scans/capabilities` reports `auto`, `opt_in` or `cached` under `advisory_lookup`. Pass `?advisory_lookup=true` on manifest upload to request an OSV lookup. Pass the `advisory_lookup` JSON field for exact-version comparison or `POST /scans/{id}/simulate-upgrade`. The latter takes a zero-based `component` index and an exact `candidate` version. Its graph represents the uploaded scan, and its advisory changes compare the two versions. The cached mode uses stored data even when a request asks for a lookup.

Use a `.cdx.json`, `bom.json` or `cyclonedx.json` filename for CycloneDX uploads. Supported npm and PyPI package URLs identify the components. For complete graphs, `GET /scans/{id}/impact?component=0` returns a shortest application-to-component path. Mixed or incomplete CycloneDX graphs provide component inventory coverage.

```sh
curl -X POST http://127.0.0.1:8000/api/v1/scans \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -H 'Content-Type: application/octet-stream' \
  -H 'X-Filename: package.json' \
  --data-binary @datasets/fixtures/package.json
```

SSE endpoints are `/alerts/stream` and `/investigation-stream` under the versioned prefix. They emit a revision signal and periodic heartbeats. Clients fetch authorized data after receiving a change signal and reconnect after a bounded session.
