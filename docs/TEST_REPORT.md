# Validation report

Local verification date: 29 November 2026. The operating system was macOS on arm64. Python 3.11.12 was used for the clean application test runtime. Python 3.12, Java 21, Spark 4.0.1 and Delta 4.0.1 were used for analytical verification.

## Verified outcomes

| Check | Result |
| --- | --- |
| Fresh Python lock and Pytest | 13 passing tests with the PostgreSQL-compatible integration cases enabled. Covered Alembic, auth, role and owner boundaries, exact versions, manifest and archive validation, source URL restrictions, RAG validation, mock provider failure, worker, alert and analyst review |
| PostgreSQL protocol and pgvector | Alembic migrations and checkpoint initialization executed on PGlite. pgvector 0.8.7 indexed 22 fixture chunks and returned relevant hybrid results. A separate two-package public sample indexed four chunks and returned two public advisory citations. A checkpointed graph persisted six checkpoints and a completed report was recovered without rerunning its nodes |
| Frontend | Clean npm install, TypeScript check and Vite production build passed. The in-app browser verified login, dashboard, package search, package details, extractive citations, investigation milestones, review approval, manifest upload with live OSV lookup and alert acknowledgement |
| Playwright | The test is checked in. Standalone macOS Chrome and headless Chromium could not start in the local shell because the process environment denied Mach port registration. The application workflows were exercised separately in the in-app browser |
| Local startup | The no-Docker demo script loaded 18 synthetic packages, started FastAPI and the worker, and served the Vite dashboard and readiness endpoint |
| Spark and Delta | Real input produced 633 Bronze observations, seven Silver datasets and 21 Gold rows in 18.392 seconds. The local Delta directory occupied approximately 19.4 MiB on disk |
| MLflow | MLflow 3.18 tracked run `ac2ab6d96a9b4d1b8fcc2f8afaaf7761`, trained on 17 public rows and held out four. Registered model version 1 was loaded and scored all 21 public packages. The MLflow experiment was also inspected via its local tracking API |
| GH Archive | Collected 51 relevant historical events in one allowlisted hour, producing 415,083 bytes. Rerunning the same hour and repository scope skipped the completed checkpoint |
| Kafka | Native Apache Kafka 4.0.1 and Spark Structured Streaming landed 51 replay events and 18 fixture observations. The checkpoint resumed without duplication. Republishing the 51 replay events processed 51 input rows and left 69 unique Bronze rows. Median-window alerting and Redpanda-specific deployment behavior were outside this test |
| Observability and infrastructure | Ruff, format checking, targeted mypy, Compose configuration, Terraform formatting and Terraform validation passed. AWS provider 6.43.0 was initialized without AWS resource operations |

## Public source measurements

| Batch | Packages | Releases | GitHub repositories and commits | Raw observation bytes | Elapsed |
| --- | --- | --- | --- | --- | --- |
| npm | 18 | 10,790 | 16 repositories, 480 commit records | 82,190,712 | 27.925 s |
| PyPI | 3 | 504 | 3 repositories, 90 commit records | 1,387,087 | 3.811 s |
| Targeted npm artifact and NVD check | 2 previously covered packages | 136 | GitHub omitted for this run | 528,818 | 15.703 s |

The npm batch reported two advisory groups for the explicitly selected historical `minimist` version and one source coverage gap. The targeted run linked two NVD records and inspected two npm archives with registry checksum verification. Counts refer to retrieved records and version metadata in bounded datasets.

## Evaluation boundary

The Isolation Forest evaluation had 17 training rows and 4 held-out rows. Its uncalibrated holdout score range was approximately −0.1380 to 0.0161. There were no trustworthy labels for measuring precision, recall, calibration or lift. The event-stream, ua-parser-js and XZ Utils replays all returned insufficient pre-disclosure evidence, with no detection lead time assigned.

The fallback evidence assistant, metadata collectors, analyst workflow and public scan lookup worked without an LLM provider. Provider transport tests used explicit fixtures. Live hosted generation, local model generation, genuine historical baseline evaluation, Docker image builds, native Docker PostgreSQL, Kinesis, MinIO and AWS runtime were outside local verification. Terraform validation checked the configuration and provider schema. It did not make a plan or provision infrastructure.

## Completion verification

The follow-up run on 29 November closed the earlier local Docker and standalone browser gaps. Docker ran PostgreSQL 16.16 with pgvector 0.8.7, FastAPI, the worker, nginx, Redpanda, MinIO, Spark and MLflow. The migration and checkpoint setup completed. Restoring a native PostgreSQL dump into a separate database recovered 18 packages, 22 indexed chunks and 36 graph checkpoints.

| Area | Verified result |
| --- | --- |
| Backend | 16 passing Pytest cases against native PostgreSQL. Included concurrent shared rate limiting, expired worker lease recovery, and Kinesis checkpoint and quarantine checks through botocore stubs |
| Browser | Standalone Playwright passed the automated analyst workflow against Docker and a real Chrome executable |
| Live local RAG | Ollama 0.40.18, Qwen 2.5 0.5B and MiniLM 384-dimensional embeddings answered four of four positive fixture cases with validated source spans and abstained on the out-of-time control. The lexical/hash run retrieved the expected source in two of four positive cases. The PostgreSQL search and extractive response remained available during a simulated Ollama outage |
| HTTP smoke workload | 160 successful package-list requests at concurrency eight, p50 53.67 ms and p95 103.67 ms on this machine. A separate authenticated HTTP assistant request returned a provider-generated citation that matched the stored excerpt |
| Docker analytics | Containerized Spark produced 18 Bronze fixture records and 18 Gold rows in 13.938 seconds. MLflow registered `sentinel-xgboost-fixture` version 1 from 64 synthetic label rows as run `3a51a8f51b3d4be1988e3d3c2b6f5aa6`. The genuine supervised path still requires verified labels |
| Redpanda | Eight public observation records for three npm packages arrived through Redpanda. The final browser demonstration also ingested 272 registry versions, 60 GitHub commits and two advisory groups for its three-package public sample. Spark refreshed the Gold table and applied registered Isolation Forest version 1 to those three packages. Restarting from the checkpoint produced no second batch or scoring event |
| Object store | MinIO accepted an S3-compatible write and returned the identical 32 bytes |
| AWS IaC | Terraform validation and all three mocked plan tests passed. The plans covered the protected database and buckets, service activation and image immutability. The Kinesis checks used SDK stubs |
| Historical replay | Three bounded pre-disclosure archive windows contained no events for the selected repositories. A larger XZ archive exceeded the configured input cap. Historical package-level feature rows remained unavailable for an early-detection result |

At idle the primary app containers together used approximately 242 MiB in the local Docker VM, excluding Docker daemon overhead. Redpanda used about 485 MiB and MinIO about 70 MiB. These figures are local measurements rather than deployment sizing guarantees.

## Docker build recovery

After a PyPI wheel download timed out, a fresh `make demo` build installed 66 hash-checked packages with the pinned uv installer. Docker reused the dependency layer for the other backend services. The API reported readiness through nginx, the dashboard HTML was served on port 8080, and PostgreSQL contained 18 demo packages and 22 indexed evidence chunks. The running backend passed `pip check`.

## Cloud checkpoint on 5 December 2026

Ruff lint and format checks passed on the source tree. Terraform formatting passed, and HashiCorp-signed provider checksums were captured for Linux on x86-64 and Arm64. The frontend TypeScript check passed. The shell scripts, Pages builder, and JSON and YAML configuration passed static parsing.

The first GitHub Actions run passed the Python, frontend, Playwright and infrastructure jobs. The security audit identified a vulnerable `semver` pin. The dependency now uses the patched 3.1.3 release in the runtime, development and analytics lockfiles. The workflow records the final result for each commit.

The regression cases cover Kinesis delivery deduplication and quarantine, npm lockfile dependency paths and persisted Groq quotas. The [cloud tracker](../IMPLEMENTATION_STATUS.md) lists remaining acceptance criteria.

| Hosted check | Observed result |
| --- | --- |
| Cloudflare Pages | `/packages` returned the SPA and its CSP permits the precise Railway API origin. [Deploy and smoke test](https://github.com/ruturajpatil-14/OSS-Sentinel/actions/runs/47618066650) |
| Railway and Neon | `/api/v1/ready` returned HTTP 200 with a connected database. A recent worker heartbeat and LangGraph checkpoint tables were present. Neon reported Alembic `0005` and pgvector `0.8.7`. [API deployment](https://github.com/ruturajpatil-14/OSS-Sentinel/actions/runs/47617843055) |
| Hosted access | The Pages origin received a successful CORS preflight. An unrelated origin received HTTP 400. Anonymous package requests received HTTP 401 and public registration received HTTP 403. |
| Databricks history | 51 checksum-verified GH Archive observations entered the managed volume directly. Bronze and Silver contained 51 observations each, with zero quarantined rows and three Gold groups. SQL returned zero Kinesis sequences. [Databricks run](https://dbc-91a8450f-c2ba.cloud.databricks.com/jobs/663544716944905/runs/1029558881897436?o=7474659824869927) |
| Databricks snapshot validation | The same input processed twice left 108 Bronze rows, 108 Silver rows, zero quarantined rows and 16 Gold feature rows. MLflow recorded nine training rows and three holdout rows. The managed export contained three scores and 27 evidence events with `validation` provenance. [Validation run](https://dbc-91a8450f-c2ba.cloud.databricks.com/jobs/1081397026377037/runs/1114948127515773?o=7474659824869927) |
| Hosted public evidence | The initial ingestion stored `lodash@4.17.21`, `minimist@0.0.8` and `yaml@2.9.1`, seven evidence records, seven indexed chunks and three scores in Neon. |
| Python requirements scanning | The parser accepted all 69 exact pins in the repository's hash-locked `requirements.txt`. The scan API accepted a continued requirement with a hash and the worker returned results. Include and index directives are rejected with their line number. |
| Advisory lookup and upgrade checking | Integration tests verified that opt-in mode queries OSV only when requested, cached mode suppresses the request, malformed upstream results are rejected, and upgrade comparisons describe changes without changing the scan. A separate owner-scope check rejects access to another user's simulation. |
| Dependency graph and OSV remediation | Tests verified CycloneDX export and re-import with the same dependency path, inventory coverage for incomplete graphs, and owner-scoped scan history. The OSV check returned two advisories for `minimist@0.0.8` and zero for `1.2.8`. Fixed-version evidence is restricted to the matching package and affected interval. |
| Investigation evidence refresh | The API and worker test submitted `request_more`, verified a new OSV lookup for the monitored public version, and produced a new report with the updated advisory and a recorded refresh step. |
| Groq Free | `openai/gpt-oss-20b` returned valid JSON with the exact quoted public excerpt in the Playground. Authenticated app inference still requires analyst setup. |
