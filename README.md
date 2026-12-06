# OSS Sentinel

A supply-chain radar for open-source software. OSS Sentinel ingests package and repository metadata, matches exact versions against public advisories, ranks behavioral signals, and routes relevant evidence to analysts. The dashboard shows source coverage and distinguishes public observations, demo fixtures, and historical replay.

## Cloud deployment

Open the [hosted OSS Sentinel dashboard](https://oss-sentinel.pages.dev). It uses Cloudflare Pages, a card-free Railway API and Neon PostgreSQL. Analyst access requires an account created by the project owner. The [cloud implementation tracker](IMPLEMENTATION_STATUS.md) and [rollout instructions](docs/deployment/prerequisites.md) cover Databricks Free Edition, GitHub Actions and the pending bounded AWS session.

## Get started locally

Install Docker Engine or Docker Desktop with Compose v2. From the repository root run:

```sh
make demo
```

Open [the dashboard](http://127.0.0.1:8080). Register a local viewer to browse evidence and scan manifests. Provision an analyst to approve investigations and acknowledge alerts:

```sh
read -rs "SENTINEL_USER_PASSWORD?Analyst password: "
export SENTINEL_USER_PASSWORD
make user EMAIL=analyst@local.test
unset SENTINEL_USER_PASSWORD
```

Use at least 12 characters. The `read` example uses zsh. The analyst may sign in on the same dashboard. The lightweight profile runs PostgreSQL with pgvector, a migration task, the API, a worker, and the frontend. `make status` lists the services. `make down` stops them and retains their data.

### Start without Docker

Install Python 3.11+ and Node 22. Run `make setup` followed by `./scripts/native_demo.sh`. Open [the native demo](http://127.0.0.1:5173). The script defaults to a local SQLite fixture store and launches the real API, queue and frontend. For analyst access, export `SENTINEL_USER_PASSWORD` and optionally `SENTINEL_USER_EMAIL` before launching. A PostgreSQL URL can be supplied through `DATABASE_URL`; initialize graph checkpoints separately with `python -m backend.app.cli checkpoint-init` and set `GRAPH_CHECKPOINTS=true` when using that mode. The script expects available ports 8000 and 5173.

### Collect public data and train a model

```sh
make up
make ingest PACKAGES='express react lodash minimist@0.0.8 yaml fastify axios dayjs zod'
make index
make features
make train
make score MODEL_VERSION=1
```

Open [MLflow](http://127.0.0.1:5000) after `make features`. If the port is occupied, set `SENTINEL_MLFLOW_PORT` and open the configured port. The `minimist` example deliberately inspects a historical version with published advisories. Ingest chooses the registry's latest version when no version is supplied. Start with a small explicit list and check source failures in **System health**. The curated default includes 18 npm packages. Larger lists enable the 100, 1,000, 10,000 or 50,000 package limits under the demo, development, research and large profiles.

For a verified local provider, run Ollama, pull a chat model and `all-minilm:l6-v2`, then configure the runtime and rebuild the index. Keep the indexed model's digest in the revision setting so embeddings from different models stay separate.

```sh
export LLM_PROVIDER=ollama LLM_MODEL=qwen2.5:0.5b
export OLLAMA_EMBED_MODEL=all-minilm:l6-v2 OLLAMA_EMBED_REVISION=1b226e2802db
make up
make index
docker compose exec -T api python -m knowledge.evaluation
```

`OLLAMA_URL` defaults to the Docker host on port 11434 in Compose and loopback in the native runtime. Semantic search can fall back to lexical results if the local endpoint is unavailable.

The analytics profile uses Java and the locked Spark 4.0.1 and Delta 4.0.1 runtime. For an existing native Spark installation, run local jobs with `env -u SPARK_HOME -u HADOOP_CONF_DIR` when those variables point to another stack. As a starting allocation, reserve 4 GiB for the lightweight profile and 8 GiB for the analytics profile. Verification measured input and Delta sizes, not peak RAM.

### Walk through an investigation

1. Search for a monitored package and inspect its assessment, release history and advisories.
2. Ask the assistant for advisory evidence. With no provider configured, it returns cited excerpts and the current score independently.
3. Start or open an investigation as an analyst and inspect its execution milestones.
4. Add review notes and approve or dismiss the report. Acknowledge a related alert from the Alerts center.
5. Upload `datasets/fixtures/package.json` in the scanner. It contains one exact version and one unresolved version range. Use **Compare versions** to check two exact versions.
6. Inspect the registered anomaly model in MLflow and review measured ingestion results in **System health**.

### Additional collection and streaming

```sh
docker compose --profile real-data run --rm ingest python -m backend.app.cli ingest \
  --ecosystem PyPI packaging httpx fastapi
docker compose --profile real-data run --rm ingest python -m backend.app.cli ingest \
  --nvd --artifacts --dependency-advisories minimist@0.0.8
docker compose --profile streaming up -d redpanda
docker compose --profile streaming exec redpanda rpk topic create sentinel-observations
docker compose --profile streaming run --rm streaming python -m data_platform.streaming \
  publish .state/events/BATCH_FILE.jsonl
docker compose --profile streaming run --rm streaming python -m data_platform.streaming consume --once --features
```

Repeated collection uses `--poll-interval` with a bounded list. GH Archive collection accepts a UTC-aligned range up to 24 hours and an explicit repository allowlist. Kafka or Kinesis publish takes landed observation records with a separate replay switch. Kinesis consumers can use `land-kinesis` to write records for the Spark batch pipeline. Redpanda and object storage use optional Compose profiles. Set `SENTINEL_STREAM_SCORE_VERSION=champion` while MLflow is running to score public Spark batches against the promoted model. The serving database needs the corresponding package versions already ingested through the collector. The local default writes Delta to the shared filesystem. MinIO requires a precreated bucket and the Spark-compatible Hadoop S3A connector.

### Configuration

| Variable | Use |
| --- | --- |
| `DATABASE_URL`, `POSTGRES_PASSWORD` | Runtime SQLAlchemy DSN and the Compose development password |
| `ALLOW_REGISTRATION`, `SENTINEL_USER_PASSWORD` | Viewer enrollment and one-shot analyst provisioning |
| `GITHUB_TOKEN`, `NVD_API_KEY` | Optional source credentials for higher rate limits |
| `SENTINEL_SCAN_REMOTE`, `SENTINEL_GITHUB_ENRICHMENT` | Public scan lookup toggle and optional GitHub releases/contributors collection |
| `LLM_PROVIDER`, `LLM_MODEL` | Set provider to `openai`, `anthropic`, `bedrock` or `ollama` and supply its model identifier |
| `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `OLLAMA_URL`, `AWS_REGION` | Provider-specific settings. Bedrock uses the available AWS credential chain |
| `LLM_PRICE_INPUT_PER_MILLION`, `LLM_PRICE_OUTPUT_PER_MILLION` | Optional USD rates for structured cost estimates |
| `OLLAMA_EMBED_MODEL`, `OLLAMA_EMBED_REVISION` | Optional Ollama 384-dimensional embedding model and digest |
| `SENTINEL_RATE_LIMIT_STORE`, `SENTINEL_RATE_LIMIT_SECRET` | Select a shared database-backed rate window and an optional shared host-key secret |
| `SENTENCE_MODEL_PATH`, `SENTENCE_MODEL_REVISION` | Optional local 384-dimensional Sentence Transformers model. Install the encoder separately in the indexing environment |
| `SENTINEL_EVENTS`, `SENTINEL_LAKE`, `MLFLOW_TRACKING_URI` | Locations for source observations, Delta tables and MLflow tracking |
| `GRAPH_CHECKPOINTS`, `CORS_ORIGINS`, `RISK_POLICY` | Durable PostgreSQL graph storage, allowed browser origins and JSON rule overrides |
| `SENTINEL_SPARK_JARS`, `KAFKA_BOOTSTRAP_SERVERS`, `KINESIS_STREAM` | Optional analytics and streaming settings |

See [API and uploads](docs/API.md), [architecture](docs/ARCHITECTURE.md), [data dictionary](docs/DATA_DICTIONARY.md), [risk model](docs/MODEL_CARD.md), [security](docs/SECURITY.md), [AWS deployment](docs/DEPLOYMENT.md), [verification](docs/TEST_REPORT.md), and [implementation status](docs/IMPLEMENTATION_STATUS.md).

For a service that fails readiness, check that the migration has finished and that the database URL points to the intended service. A GitHub rate limit or unavailable advisory source is visible in the package's source coverage. Check worker liveness and job state if a scan or investigation remains queued.

If a package download times out during the Docker build, rerun `make demo`. The build retries downloads and reuses completed Python downloads from its build cache.
