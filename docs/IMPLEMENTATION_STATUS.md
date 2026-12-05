# Implementation status

| Phase | Status | Evidence or remaining work |
| --- | --- | --- |
| 0. Foundation | Implemented | Monorepo, pinned Python and npm locks, Alembic, Compose demo and native startup verified. Docker dependency downloads are cached and retried |
| 1. Source collection | Verified on bounded public data | npm, PyPI, GitHub, OSV, NVD and checksum-verified npm artifacts exercised. GH Archive collected 51 matching events in an allowlisted hour |
| 2. Spark and Delta | Verified locally | 633 Bronze observations, Silver datasets and 21 Gold rows from real npm and PyPI data |
| 3. ML and scoring | Verified for heuristic and Isolation Forest | MLflow registered Isolation Forest and 21 public packages were scored. XGBoost trained and registered with 64 labeled synthetic rows. Real-world supervised evaluation awaits verified labels |
| 4. API and worker | Verified locally | FastAPI, auth, roles, scanner, jobs, alerts, watchlists, SSE, analyst review, shared PostgreSQL throttling and expired worker lease recovery |
| 5. Evidence and RAG | Verified for retrieval and degraded mode | Native PostgreSQL 16.16 with pgvector 0.8.7, live local Ollama generation, MiniLM embeddings, and lexical/extractive fallback tested |
| 6. Investigations | Implemented and locally exercised | LangGraph ran and a browser review was persisted. Native PostgreSQL checkpoint recovery and a separate database restore verified |
| 7. React frontend | Browser-verified | Two automated Playwright scenarios covered fixture and public-advisory workflows on Compose, including a grounded Ollama response and analyst approval |
| 8. Streaming | Kafka path verified | Native Kafka replay and Redpanda-to-Spark continuous scoring verified. Kinesis checkpoint and quarantine behavior verified with SDK stubs |
| 9. Ecosystems and research | Partially verified | PyPI and three-case replay executed with conservative cutoffs and repository archive context. No eligible pre-disclosure package snapshots were available |
| 10. Cloud and hardening | Configuration validated | Three mocked Terraform plans, Compose runtime, local PostgreSQL restore and service checks passed. Actual AWS deployment and hosted CI require user-supplied prerequisites |
| 11. Final validation | Local acceptance completed where available | Local stack, public ingest, ML, streaming, browser, recovery and local generation verified. Real AWS, hosted providers and trusted-label accuracy remain open |
