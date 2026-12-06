# Cloud implementation status

The 5 December 2026 cloud brief extends the previously verified local application. Existing local evidence is recorded in [the local validation report](docs/TEST_REPORT.md). This tracker records the newer cloud acceptance criteria.

| Phase | Status | Evidence or remaining acceptance |
| --- | --- | --- |
| 0. Feasibility | IN_PROGRESS | The AWS Free account rejected Kinesis access and has 10 unreserved Lambda executions. A standby Terraform plan was generated for review. Authenticated transfer into Databricks managed volumes succeeded. |
| 1. Cloud foundation | IMPLEMENTED | Codespaces configuration, scoped AWS Terraform, deployment entry points and cost controls. The first live design runs Spark in Databricks. Temporary EC2 and GitHub OIDC setup remain open. |
| 2. Public ingestion | IN_PROGRESS | Railway collected three public npm packages and stored seven evidence records with seven indexed chunks in Neon. Databricks validated 108 public source observations. Scheduled AWS ingestion and larger cloud watchlists remain open. |
| 3. Streaming | IMPLEMENTED | One provisioned shard, scheduled producer, S3 consumer, duplicate protection and failure evidence. Managed execution and benchmarks are pending. |
| 4. Databricks | IN_PROGRESS | Free Edition job and notebooks deployed. A 51-event historical batch loaded through the Files API and completed Bronze, Silver and Gold processing. Managed delivery from Kinesis remains blocked. |
| 5. Machine learning | IN_PROGRESS | Databricks trained an Isolation Forest on nine public snapshot rows and evaluated three holdout rows. Trusted-label accuracy and broader behavioral features remain open. |
| 6. MLOps | IN_PROGRESS | MLflow run `29ad81d80d984fe088cc0d19acb9ae17` finished. The checksum-verified validation export contains three scores and 27 supporting events. Managed registry promotion, live serving import and drift checks remain open. |
| 7. Semantic code intelligence | NOT_STARTED | Existing evidence embeddings continue to serve retrieval. Code-specific embedding evaluation remains open. |
| 8. Dependency intelligence | IMPLEMENTED | Owner-scoped scan history, CycloneDX import and export, npm and complete CycloneDX paths, hash-locked Python requirements and exact-version upgrade comparisons. Python lockfile graphs remain open. |
| 9. PostgreSQL and pgvector | VERIFIED | Alembic reached `0005`, pgvector `0.8.7` exposes `vector(384)`, and hosted LangGraph checkpoint tables and worker heartbeat are present. Railway `/api/v1/ready` reports database connectivity over verified TLS. |
| 10. RAG | IN_PROGRESS | Signed-in retrieval returned a cited minimist advisory. Ingestion now records fixed-version boundaries from the matching OSV interval. Hosted refresh and broader evaluation remain open. |
| 11. LLM providers | IN_PROGRESS | Groq Free uses a sealed API key and persisted daily reservations. The signed-in assistant returned a provider-sourced quote from a real advisory. Optional Bedrock verification remains open. |
| 12. LangGraph | IN_PROGRESS | Persistent investigations show validated findings. Requesting more evidence refreshes OSV for the monitored public version and keeps the saved report sources available if OSV fails. Browser CI verified approval. |
| 13. FastAPI | IN_PROGRESS | Hosted startup, CORS, dependency export and impact endpoints. Expanded cloud telemetry and replay endpoints remain open. |
| 14. Frontend | IN_PROGRESS | Cloudflare Pages, analyst sign-in, the package catalogue and the exact API CSP were verified. SBOM download and reverse-path results are implemented. Broader operations screens remain open. |
| 15. Historical replay | IN_PROGRESS | A direct GH Archive transfer produced 51 Bronze observations, 51 Silver observations, zero quarantined rows and three Gold groups. Kinesis replay transport and pre-disclosure evaluation remain open. |
| 16. LLMOps | IN_PROGRESS | Existing citation evaluation and aggregate provider diagnostics. A representative hosted evaluation remains open. |
| 17. Observability | IN_PROGRESS | Structured lifecycle logs and managed service metrics. Cross-service traces and dashboard integration remain open. |
| 18. Security | IN_PROGRESS | Scoped AWS permissions, identity checks, collision handling, TLS and private data paths. Hosted security and failure exercises remain open. |
| 19. Testing | IN_PROGRESS | Hosted readiness, sign-in, package catalogue and a cited provider answer were verified. The API rejects unauthorized package requests and public registration and accepts CORS from the Pages origin. |
| 20. CI/CD | VERIFIED | GitHub Actions verified the Railway API deployment and publishes Cloudflare Pages after successful `main` Quality runs. Deployment credentials are stored as scoped Actions secrets. |
| 21. Public deployment | IN_PROGRESS | Cloudflare Pages and the card-free Railway API are live. Analyst sign-in was verified and temporary setup variables were removed. The AWS live session needs Kinesis access, sufficient Lambda quota and exact-plan approval. |
| 22. Benchmarks | NOT_STARTED | Cloud event latency, capacity, cost and recovery measurements require a real run. |
| 23. Documentation | IN_PROGRESS | Cloud design, live URLs and measured application and Databricks results are recorded. The live-stream benchmark and final AWS cost report remain pending. |

Neon and Railway use card-free resources. No AWS resources were provisioned. The managed historical and snapshot validation runs use direct file transfer and produce no Kinesis delivery evidence.
