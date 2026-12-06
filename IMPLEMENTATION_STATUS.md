# Cloud implementation status

The 5 December 2026 cloud brief extends the previously verified local application. Existing local evidence is recorded in [the local validation report](docs/TEST_REPORT.md). This tracker records the newer cloud acceptance criteria.

| Phase | Status | Evidence or remaining acceptance |
| --- | --- | --- |
| 0. Feasibility | IN_PROGRESS | The AWS Free account rejected Kinesis access and has 10 unreserved Lambda executions. A standby Terraform plan was generated for review. Managed volume transfer remains pending. |
| 1. Cloud foundation | IMPLEMENTED | Codespaces configuration, scoped AWS Terraform, deployment entry points and cost controls. The first live design runs Spark in Databricks. Temporary EC2 and GitHub OIDC setup remain open. |
| 2. Public ingestion | IN_PROGRESS | The first Lambda session polls four npm/PyPI packages with GitHub and OSV evidence. Existing collectors cover the larger local path. Remaining connectors and larger cloud watchlists remain open. |
| 3. Streaming | IMPLEMENTED | One provisioned shard, scheduled producer, S3 consumer, duplicate protection and failure evidence. Managed execution and benchmarks are pending. |
| 4. Databricks | IMPLEMENTED | Managed-volume staging, Bronze stream, Silver merge, Gold features and Lakeflow definition for the first slice. Workspace verification and remaining tables are pending. |
| 5. Machine learning | IN_PROGRESS | Temporal Isolation Forest notebook and deterministic score import. Trusted labels and broader behavioral features remain open. |
| 6. MLOps | IN_PROGRESS | MLflow run and calibration artifact logging are wired. Managed registry promotion, artifact deployment and drift checks remain open. |
| 7. Semantic code intelligence | NOT_STARTED | Existing evidence embeddings continue to serve retrieval. Code-specific embedding evaluation remains open. |
| 8. Dependency intelligence | IMPLEMENTED | Owner-scoped CycloneDX and reverse traversal for resolved npm lockfile paths. Additional ecosystems and richer graph visualization remain open. |
| 9. PostgreSQL and pgvector | IN_PROGRESS | The Neon Free production database has Alembic revision `0005`, 23 public tables and pgvector `0.8.7`. The evidence embedding column is `vector(384)`. API connectivity and hosted checkpoint verification remain pending. |
| 10. RAG | IN_PROGRESS | Existing hybrid citation workflow carries over. The first cloud rollout uses its extractive fallback and hash embedding baseline until the semantic provider is verified. |
| 11. LLM providers | IMPLEMENTED | Groq transport and persisted daily reservations. Live free-account and optional Bedrock checks remain pending. |
| 12. LangGraph | IN_PROGRESS | Existing persistent investigations and approval carry over. Additional cloud-specific agent stages and hosted verification remain open. |
| 13. FastAPI | IN_PROGRESS | Hosted startup, CORS, dependency export and impact endpoints. Expanded cloud telemetry and replay endpoints remain open. |
| 14. Frontend | IN_PROGRESS | Pages deployment configuration, SBOM download and reverse-path results. Broader cloud operations and benchmark screens remain open. |
| 15. Historical replay | IN_PROGRESS | Bounded GH Archive publication through Kinesis and separate Databricks replay aggregation are implemented. Managed replay verification and pre-disclosure evaluation remain open. |
| 16. LLMOps | IN_PROGRESS | Existing citation evaluation and aggregate provider diagnostics. A representative hosted evaluation remains open. |
| 17. Observability | IN_PROGRESS | Structured lifecycle logs and managed service metrics. Cross-service traces and dashboard integration remain open. |
| 18. Security | IN_PROGRESS | Scoped AWS permissions, identity checks, collision handling, TLS and private data paths. Hosted security and failure exercises remain open. |
| 19. Testing | IN_PROGRESS | The Actions workflow includes cloud additions and focused regression coverage. Hosted results remain pending. |
| 20. CI/CD | IN_PROGRESS | The public GitHub repository is connected and the Quality workflow runs on push. Deployment automation and service credentials remain pending. |
| 21. Public deployment | IN_PROGRESS | Render requires card verification. A card-free Railway service has an assigned HTTPS domain and sealed Neon configuration. GitHub Actions is configured to deploy the API. Cloudflare Pages and Databricks workspace verification remain open. The AWS live session needs a Kinesis-enabled account with sufficient Lambda quota and exact-plan approval. |
| 22. Benchmarks | NOT_STARTED | Cloud event latency, capacity, cost and recovery measurements require a real run. |
| 23. Documentation | IN_PROGRESS | Cloud design, first rollout, dependency plan and estimate are recorded. Final URLs, data results and the reconciled charge report remain pending. |

The Neon and Railway deployments use free resources. No AWS resources were provisioned. Endpoint readiness and the managed data flow require separate verification.
