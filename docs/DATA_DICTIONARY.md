# Data dictionary

| Object | Key and purpose |
| --- | --- |
| Bronze observations | Hash of source, entity, PURL and payload. Preserves the original JSON serialization, source URL, mode, first observation, event timestamp and batch |
| Bronze quarantine | Records failing timestamp, identity or schema checks. Streaming has a separate quarantine |
| Silver packages | Registry observation and selected version keyed by mode and record |
| Silver versions | Version, timestamp, declared dependency count, package size and deprecation metadata when collected |
| Silver dependencies | Declared npm dependency and specifier per version and observation |
| Silver maintainers | Registry-declared maintainer names where present. Commit authors are independent |
| Silver repositories | Registry declaration checked against GitHub repository identity. Confidence is recorded as declared |
| Silver events | GitHub commit and archive activity with source identity, event timestamp and optional actor and repository IDs |
| Silver advisories | OSV and NVD records with distinct provenance and aliases |
| Gold package features | One assessment feature row per PURL, data mode and cutoff when a qualifying registry snapshot exists |
| PostgreSQL package and versions | Current selected version, snapshots, observed source health, bounded GitHub activity and dependency declarations |
| PostgreSQL repository mappings and affected versions | Source URL, confidence, version match, evidence reference and advisory group relationship |
| PostgreSQL evidence and chunks | Content fingerprint, title, URL, source form, package identity, publication and observation timestamps, chunk text and embedding model |
| PostgreSQL scores and alerts | Historical policy outputs, coverage, dimensions, supporting factors and acknowledged scoring events |
| PostgreSQL users, sessions and watchlists | Accounts, opaque session token hashes, roles, preferences and owned watches |
| PostgreSQL scans, investigations, reviews and jobs | User-scoped scan results, shared review workflow, execution steps, lease and audit history |
| PostgreSQL model runs, ingestion and heartbeats | Serving metrics, actual source counts, model training, and liveness state |

Package identity uses PURL. npm scopes are preserved and PyPI names are normalized with PEP 503 semantics. Advisory matches apply to a concrete package version. Advisory alias groups retain individual OSV/NVD provenance. Operational JSON columns hold bounded serving projections. Silver tables hold relational analytical forms.

`public` indicates source collection performed by OSS Sentinel, `fixture` indicates synthetic demo data, and `replay` identifies historical records delivered through an explicit replay run. Observation and event times serve independent purposes. Historical qualification requires observation at or before the cutoff, plus event time at or before that cutoff when known.
