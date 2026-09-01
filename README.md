# From Syllabus to Startup: Your Capstone Project Proposal

## 0. Reality check on the syllabus

Your uploaded flyer is the **C-DAC PG Certificate in Big Data Analytics**. Its actual modules:

`Linux & Cloud Computing · Python & R · Java · Advanced Analytics/Statistics · Data Collection & DBMS · Big Data Technologies (Hadoop, PySpark) · Data Visualization (Tableau) · Practical Machine Learning · Project`

That's a **solid, real Big Data + ML foundation** — but it does not literally include Deep Learning, LLMs, GenAI, Databricks, Kubernetes, or AI Agents. Those are things you explicitly asked for on top, because they're what makes a 2026 portfolio stand out. So here's the honest split:

- **From your syllabus (must be load-bearing, not decorative):** Python, Java, Hadoop, PySpark, DBMS, Cloud, Tableau, ML, Statistics.
- **Natural, justified extensions (industry evolution of the same stack):** Databricks + Delta Lake (the modern successor to raw Hadoop), AWS, streaming (Kafka/Kinesis), a vector DB, and a GenAI/agent layer.
- **Not forced in:** Kubernetes (justified only if you reach the production phase), Deep Learning (used narrowly, where it actually beats classical ML — not everywhere).

---

## 1. Brainstorm — 10 concepts, scored 1–10

| # | Idea | Original. | Real use | Tech complexity | GenAI | ML/DL | Big Data | Databricks | Cloud | Agents | Resume | Scale | Startup? | Real data | Solo feasible |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | **OSS Sentinel** — supply-chain risk intelligence on open-source packages (commits, CVEs, GH Archive) | 8 | 9 | 9 | 9 | 8 | 9 | 9 | 8 | 9 | 10 | 9 | 8 | 10 | 8 |
| 2 | Wildfire/flood risk early-warning from satellite + weather streams | 8 | 9 | 8 | 6 | 8 | 8 | 8 | 8 | 5 | 8 | 8 | 6 | 6 | 5 |
| 3 | Personal-finance "financial twin" with transaction ML + LLM advisor | 5 | 7 | 6 | 8 | 6 | 5 | 5 | 6 | 6 | 6 | 5 | 7 | 7 | 8 |
| 4 | Hospital readmission risk + clinical-note RAG | 6 | 9 | 8 | 8 | 8 | 6 | 6 | 7 | 7 | 8 | 6 | 5 | 4 (privacy) | 5 |
| 5 | Legal-contract intelligence platform (clause risk + RAG) | 6 | 8 | 7 | 9 | 6 | 5 | 4 | 6 | 7 | 8 | 5 | 8 | 6 | 7 |
| 6 | Smart-city traffic + air-quality digital twin | 7 | 8 | 8 | 6 | 7 | 8 | 7 | 8 | 6 | 7 | 8 | 6 | 6 | 5 |
| 7 | Manufacturing predictive maintenance (IoT sensor streams) | 6 | 8 | 8 | 5 | 8 | 8 | 7 | 8 | 5 | 7 | 8 | 6 | 3 (needs hardware) | 4 |
| 8 | E-commerce fraud + returns-abuse detection with agentic investigation | 6 | 8 | 8 | 7 | 8 | 7 | 6 | 7 | 8 | 8 | 8 | 7 | 5 (synthetic) | 7 |
| 9 | Research-paper trend & citation-graph intelligence (arXiv) | 7 | 7 | 7 | 8 | 6 | 7 | 6 | 6 | 7 | 7 | 7 | 5 | 9 | 8 |
| 10 | Energy-grid demand forecasting + anomaly detection | 6 | 9 | 8 | 5 | 8 | 8 | 7 | 8 | 5 | 7 | 8 | 6 | 7 | 6 |

**Top 3 shortlist:** #1 OSS Sentinel, #9 Research-trend intelligence, #5 Legal-contract intelligence.

**Winner: #1 — OSS Sentinel.** It's the only idea where *every layer* of the stack you want (Big Data at true billions-of-events scale, real streaming, ML, GenAI, agents, security) has a genuine, non-forced reason to exist, the data is 100% real and free forever (GH Archive, OSV, NVD), it lives in the highest-demand domain (cybersecurity + developer tooling), and it's realistically buildable and demoable by one person.

---

## 2. The Winning Project

### 1. Project Name
**OSS Sentinel** — *"A supply-chain radar for open-source software."*

### 2. One-line Pitch
OSS Sentinel continuously watches the open-source ecosystem, uses ML to flag anomalous package behavior in real time, and uses a team of LLM agents to investigate, explain, and report software supply-chain risk before it reaches your production dependencies.

### 3. Problem Statement
Modern software is 70–90% open-source dependencies. Attacks like the `event-stream`, `xz-utils`, and `ua-parser-js` compromises show that malicious code can sit undetected in trusted packages for months. Security teams can't manually review millions of daily package/commit events; existing tools (Dependabot, Snyk) mostly match against *known* CVE databases — they miss novel, zero-day supply-chain attacks that don't match a signature yet.

### 4. Why This Is Different
It's not "CVE lookup + chatbot." It fuses three intelligence layers that most student projects never combine: (a) **behavioral ML** on raw commit/publish telemetry to catch *unknown* anomalies before a CVE exists, (b) **GenAI reasoning** that reads the actual diff/code and advisory text to explain *why* something is suspicious, and (c) **autonomous agents** that cross-reference multiple sources and produce an analyst-grade report — with humans approving any action, never an LLM auto-blocking a package.

### 5. Core Features
- Live feed of GitHub / npm / PyPI package events, scored for anomaly risk in near-real-time
- "Explain this package" natural-language search over code, changelogs, and advisories (RAG)
- Dependency risk score for any repo's `requirements.txt` / `package.json`
- Agent-generated investigation reports with evidence citations
- Historical trend dashboards (Tableau) — risk over time, by ecosystem, by maintainer
- Slack/webhook alerting with human-in-the-loop approval before any "block" action
- What-if simulator: "if I upgrade X to version Y, what's my new risk surface?"

### 6. User Personas
- **Security engineer** at a mid-size company doing dependency triage
- **Open-source maintainer** wanting to know if their own project looks compromised
- **Individual developer** vetting a new package before `pip install`
- **You, in an interview**, demoing all of the above live

---

### 7. System Architecture

```
GitHub Events API / GH Archive (batch)   npm/PyPI registries    NVD/OSV/GHSA advisories
        │ (streaming)                         │ (batch)                │ (batch)
        ▼                                      ▼                        ▼
   AWS Kinesis  ─────────────────────►  Bronze Layer (S3, raw JSON, Delta Lake)
        │ (Spark Structured Streaming)                  │ (Databricks batch ETL / PySpark)
        ▼                                                ▼
  Silver Layer (Delta) — cleaned events, resolved package identities, joined metadata
        │
        ▼
  Gold Layer (Delta) — feature tables: commit velocity, maintainer churn, dependency-graph deltas
        │
   ┌────┴─────────────────────────┐
   ▼                               ▼
Feature Store (Databricks)   Embedding pipeline (code+advisory chunks)
   │                               │
   ▼                               ▼
ML models (anomaly + risk    Vector DB (pgvector/OpenSearch) ── Knowledge Graph (Neo4j: pkg→maintainer→CVE)
scoring, MLflow registry)          │
   │                               ▼
   │                          RAG retrieval + reranking
   └───────────────┬───────────────┘
                    ▼
            LLM reasoning layer (Bedrock/Claude API)
                    ▼
     ┌────────────────────────────────────┐
     │  Agent orchestration (LangGraph)     │
     │  Research Agent │ Risk Agent │       │
     │  Report Agent   │ Monitoring Agent   │
     └────────────────────────────────────┘
                    ▼
        FastAPI microservices (scoring, search, agent-run APIs)
                    ▼
     React dashboard (real-time risk feed, chat, Tableau embeds)
                    ▼
     CloudWatch / Prometheus+Grafana observability, drift monitors
```

---

### 8. Technology Mapping

| Technology | Where used | Why | Importance |
|---|---|---|---|
| Python | ETL scripts, ML, agents, FastAPI | Glue language across the whole stack | Essential |
| Java | Optional Kafka producer / high-throughput ingestion connector | Shows JVM competency from syllabus; Kafka's native client is Java | Optional |
| PySpark | Batch processing of GH Archive (TB-scale), feature engineering | Single-node pandas can't touch billions of events | Essential |
| Hadoop concepts (HDFS/YARN mental model) → applied via S3 + Spark | Storage layer design | Modern equivalent of HDFS is S3; teaches the *same* distributed-storage principles your syllabus covers | Essential (conceptually) |
| DBMS (Postgres) | App metadata, user accounts, audit logs | Transactional data needs ACID, not a lakehouse | Essential |
| Tableau | Historical risk trend dashboards for stakeholders | Non-technical audience needs a BI view, not just an API | Essential |
| Statistics/ML | Anomaly detection (Isolation Forest, XGBoost classifier) | Behavioral anomalies are structured/tabular — classical ML outperforms DL here and is explainable | Essential |
| Deep Learning (small) | Code-diff embedding model (CodeBERT-class) for semantic diff comparison | Needed only for semantic code similarity, not for the tabular anomaly task | Optional |
| Databricks + Delta Lake | Medallion pipeline, MLflow experiment/model registry | Genuinely valuable: handles late-arriving streaming data, ACID upserts on package metadata, unified batch+ML platform | Essential |
| Kafka/Kinesis | GitHub event stream ingestion | Real near-real-time signal (a malicious push should be flagged in minutes, not next day's batch) | Essential |
| Vector DB (pgvector or OpenSearch) | Semantic search over code/advisory text | "Explain this package" needs retrieval, not keyword search | Essential |
| Knowledge Graph (Neo4j) | Maintainer↔package↔CVE relationships | Supply-chain risk is fundamentally a graph problem (transitive dependencies) | Essential |
| LLM (Claude via Bedrock/API) | Report writing, code-diff explanation, agent reasoning | Needs to *reason* over retrieved evidence in natural language, something no classifier does | Essential |
| AI Agents (LangGraph) | Research, Risk-scoring, Report, Monitoring agents | Investigation is multi-step and tool-using — a single LLM call can't query 3 data sources and iterate | Essential |
| AWS S3/Kinesis/Glue/EMR or Databricks-on-AWS | Storage + processing backbone | Cheapest, most standard, matches your syllabus's "Cloud" module | Essential |
| AWS Bedrock or direct Anthropic API | Hosted LLM inference | Avoids managing GPU infra yourself | Essential |
| Docker | Local dev, all services containerized | Reproducibility | Essential |
| Kubernetes/EKS | **Not used until Phase 10 (optional)** | A single ECS/Fargate deployment is enough at this scale; K8s would be resume-padding, not necessity | **Should NOT be used early** |
| CI/CD (GitHub Actions) | Test + deploy pipeline | Standard engineering hygiene | Essential |
| MLflow | Model + prompt experiment tracking | You will retrain/re-prompt many times; need reproducibility | Essential |

---

### 9. Data Architecture (Medallion)
- **Sources:** GH Archive (hourly JSON dumps, free, public, ~terabytes/year), GitHub REST/GraphQL API (live), npm/PyPI registry APIs, OSV.dev + NVD + GitHub Security Advisories (CVE/vuln feeds — all free, no license issues).
- **Bronze (raw):** Append-only Delta tables of raw JSON events in S3 — nothing dropped, full audit trail.
- **Silver (cleaned):** Deduplicated, schema-enforced, package identities resolved across ecosystems (npm name ≠ GitHub repo name — needs a resolution table).
- **Gold (curated):** Aggregated features — commits/day, contributor churn, dependency-graph diffs, advisory-linked risk labels.
- **Feature layer:** Databricks Feature Store tables used by both the ML model and the agents' retrieval context.
- **Analytics layer:** Tableau extracts from Gold tables, refreshed daily.
- **AI/LLM layer:** Embeddings of code diffs + advisory text stored in the vector DB, chunked at function/commit-message granularity.

**Volume reality:** GH Archive alone is ~3–5 GB/hour compressed (~30–40M events/day across all of GitHub). For a solo project, you don't ingest *all* of GitHub — you scope to a defined universe (e.g., top 50k npm/PyPI packages and their GitHub repos), which is still **tens of millions of events** — genuinely big-data scale, genuinely realistic for one person to collect over the project.

---

### 10. ML/DL Architecture
- **Input:** Gold-layer feature vectors per package-version-event (commit frequency delta, maintainer-count change, new-file-type ratio, sudden permission/postinstall-script changes, etc.)
- **Baseline vs. advanced comparison (do both, report the trade-off):**
  - *Isolation Forest / One-Class SVM* — unsupervised anomaly detection, no labels needed, fast, explainable via feature contribution — good first pass.
  - *XGBoost classifier* — once you have historical CVE-labeled "was later found malicious" examples, a supervised model beats unsupervised in precision.
  - *Small transformer/DL model* — only for the code-diff embedding step (semantic similarity of a diff to known-malicious diff patterns); not used for the core tabular anomaly task because DL doesn't beat gradient-boosted trees on small structured tables.
- **Evaluation:** Precision/recall against a held-out set of *known* historical supply-chain incidents (a handful of documented real cases you can label), plus manual review of top-flagged anomalies (since true positives for *novel* attacks are rare by definition — this is an honest limitation to state in interviews).
- **Deployment:** MLflow model registry → batch scoring job in Databricks (hourly) + a lightweight real-time scoring endpoint for streaming events.
- **Monitoring/retraining:** Data drift on feature distributions (Evidently AI or Databricks lakehouse monitoring); scheduled retrain when drift crosses a threshold.

---

### 11. GenAI Architecture
- **LLM:** Claude (via Anthropic API or Bedrock) for reasoning/report generation.
- **Embedding model:** A code/text embedding model (e.g., `voyage-code` or open-source `bge`) for diffs, README text, and advisory descriptions.
- **Vector DB:** pgvector (cheapest, runs alongside your Postgres) or OpenSearch if you want managed AWS.
- **Chunking:** Function/commit-level for code, paragraph-level for advisories — never whole-file, to keep retrieval precise.
- **Retrieval + reranking:** Hybrid (BM25 keyword + vector similarity), reranked with a cross-encoder before hitting the LLM, since supply-chain evidence needs both exact-term matches (a CVE ID) and semantic matches.
- **Prompt construction:** Structured context blocks (package metadata → retrieved evidence → prior agent notes), never a single giant blob.
- **Generation:** Structured JSON output (risk verdict, confidence, citations) validated against a schema before being shown or acted on.
- **Evaluation:** A held-out set of "known good" and "known bad" packages used to check the LLM's verdicts against ground truth; track hallucination rate (citations that don't actually exist in retrieved context).
- **Guardrails:** The LLM can only *recommend*, never auto-block a dependency; every "high risk" verdict requires a human click to act.

---

### 12. Agentic Architecture

| Agent | Job | Tools | Notes |
|---|---|---|---|
| **Research Agent** | Gathers evidence about a package (advisories, maintainer history, related CVEs) | Vector search, GitHub API, OSV API | Read-only |
| **Risk Agent** | Combines ML score + retrieved evidence into a structured risk verdict | ML scoring endpoint, KG queries | Read-only, deterministic scoring rules as guardrail |
| **Report Agent** | Writes the human-readable investigation report with citations | LLM only, no external calls | Output is schema-validated |
| **Monitoring Agent** | Watches the live stream, decides when to trigger the other agents | Kafka consumer, threshold rules | Only agent with a "trigger" action — everything else stays read-only until a human approves |

**Coordination:** Simple supervisor pattern (LangGraph) — Monitoring Agent triggers Research → Risk → Report in sequence; no free-form agent-to-agent chat, which keeps behavior auditable and prevents runaway loops. **Human-in-the-loop:** every report ends in a queue; a human approves/dismisses before anything (like a Slack alert to a real team) fires. **Hallucination/dangerous-action prevention:** structured output schemas, citation-must-match-retrieved-text validation, and a hard rule that agents never have write access to the analyzed repositories.

---

### 13. Databricks Architecture
- Delta Lake for all three medallion layers (ACID upserts matter here — package metadata changes over time).
- Databricks Jobs for the scheduled batch ETL (GH Archive ingestion, registry syncs).
- Databricks Structured Streaming for the near-real-time GitHub event path.
- Unity Catalog for governing access between raw/curated data (useful talking point on data governance).
- MLflow (built into Databricks) for experiment tracking and the model registry.
- Databricks Feature Store for the ML feature tables shared between training and the agents' retrieval context.

*(Note: Databricks Community Edition is free but limited; for the project you'll mostly develop locally with open-source Spark + Delta Lake OSS, and use a short paid Databricks trial/credits only for the final demo — this is called out explicitly in the cost section below.)*

---

### 14. AWS Architecture

**Practical set (don't use more):** S3 (data lake), Glue (catalog/light ETL), Kinesis (streaming ingestion), EMR *or* Databricks-on-AWS (Spark compute — pick one, not both), RDS Postgres (app DB + pgvector), Lambda (lightweight glue functions, e.g., webhook handlers), ECS Fargate (running your FastAPI/agent services — **not EKS**, Fargate is enough at this scale and far cheaper to operate solo), CloudWatch (logs/metrics), IAM (least-privilege roles), API Gateway (fronting your public APIs), Bedrock (optional managed LLM access).

**Low-cost dev alternative (avoid a surprise bill):**
- Local MinIO instead of S3, local Kafka (Redpanda) instead of Kinesis, local Postgres+pgvector instead of RDS/OpenSearch, local Spark instead of EMR/Databricks, Docker Compose for everything. Only move to real AWS for the final demo/portfolio deployment, and tear it down after — S3+Lambda+RDS-free-tier+small EC2 can realistically run under **$20–40/month** if you're careful, spiking mainly from LLM API calls (budget those separately and cap them).

---

### 15. API Architecture

| Endpoint | Purpose | Input | Output | Tech |
|---|---|---|---|---|
| `POST /score/package` | Get current risk score for a package | package name + ecosystem | risk score, top features | FastAPI + MLflow model |
| `GET /search?q=` | Semantic search over packages/advisories | natural-language query | ranked results + citations | FastAPI + vector DB |
| `POST /agents/investigate` | Kick off a full agent investigation | package name | job ID (async) | FastAPI + LangGraph |
| `GET /agents/report/{id}` | Retrieve a completed investigation report | job ID | structured report JSON | FastAPI + Postgres |
| `POST /dependency-scan` | Score an uploaded requirements.txt/package.json | file | per-dependency risk table | FastAPI + Spark job trigger |
| `GET /stream/alerts` | Live feed of new high-risk events | — | SSE/WebSocket stream | FastAPI + Kafka consumer |

---

### 16. Database Design
- **SQL (Postgres):** users, audit logs, agent job state, structured reports — needs ACID + relations.
- **Vector DB (pgvector, same Postgres instance to start):** embeddings for RAG — avoids running a whole separate OpenSearch cluster early on.
- **Data Lake (S3 + Delta):** all raw/curated event data — too large and schema-flexible for a relational DB.
- **Graph DB (Neo4j):** maintainer/package/CVE relationships — genuinely a graph query problem (transitive dependency paths), not something SQL joins do cleanly.
- **NoSQL:** deliberately **not used** — nothing in this project needs schemaless documents at the app layer; adding DynamoDB here would be unjustified.

---

### 17. Real-Time Pipeline
```
GitHub Events API (webhook/poll) → Kinesis/Kafka → Spark Structured Streaming
   → feature computation → ML scoring endpoint → if anomalous: Monitoring Agent trigger
   → Research/Risk/Report agents run → report queued for human review → approved alerts → dashboard + Slack webhook
```
This is what makes the difference between "a CVE lookup tool" and a genuine early-warning system: a suspicious push can surface to a human within minutes of happening, before any CVE is ever filed.

---

### 18. Deployment Architecture
`Local Docker Compose (all services) → GitHub Actions CI (lint/test/build images) → push to ECR → deploy to ECS Fargate (staging → prod) → CloudWatch dashboards + alarms`. Kubernetes only enters the picture if you later want multi-region or very high concurrency — explicitly deferred, and you should say so in interviews rather than pretend you needed it.

---

### 19. MLOps / LLMOps Lifecycle
Data versioning (Delta Lake time travel) → feature store → training run logged to MLflow → model registered → staged rollout (shadow scoring before it affects alerts) → drift monitoring → scheduled retrain. On the LLM side: prompts version-controlled in git, RAG answers evaluated against a labeled test set (precision of citations, hallucination rate), latency/cost logged per agent run, and a monthly "regression test" rerun of the whole eval set whenever you change a prompt or swap models.

---

### 20. Security Architecture
Relevant real threats here: **prompt injection via malicious README/commit-message text** (a compromised package could plant text designed to manipulate your LLM — treat all ingested content as untrusted, never let it change agent instructions), **RAG poisoning** (a malicious actor submitting crafted text hoping it gets embedded and later retrieved as "evidence"), **API abuse/rate limiting** on public endpoints, **secrets management** (API keys in AWS Secrets Manager, never in code), **RBAC** (only authenticated security-team accounts can trigger real alerts), **audit logging** of every agent action and every human approval/dismissal for accountability.

---

### 21. Development Roadmap

| Phase | Build | Tech | Output | Difficulty | Depends on |
|---|---|---|---|---|---|
| 0 – Research | Scope package universe, get familiar with GH Archive/OSV APIs | — | Data plan doc | Low | — |
| 1 – MVP | Ingest a small batch of GH Archive data, basic Postgres app, simple risk score via one heuristic | Python, Postgres | Working scorer for 100 packages | Low | 0 |
| 2 – Data Engineering | Full medallion pipeline, PySpark batch jobs | PySpark, S3/MinIO, Delta | Bronze/Silver/Gold tables | Medium | 1 |
| 3 – ML | Isolation Forest + XGBoost anomaly models | scikit-learn, XGBoost, MLflow | Scored dataset, registered model | Medium | 2 |
| 4 – DL (narrow) | Code-diff embedding model | HF transformers | Diff similarity feature | Medium-High | 2 |
| 5 – GenAI/RAG | Vector DB, chunking, retrieval, report generation | pgvector, Claude API | "Explain this package" search | Medium | 2,3 |
| 6 – Agents | Research/Risk/Report/Monitoring agents | LangGraph | End-to-end investigation flow | High | 5 |
| 7 – Cloud | Move pipeline to real AWS (or Databricks trial) for demo | S3, Kinesis, ECS | Cloud-hosted demo | Medium | 2–6 |
| 8 – MLOps | Drift monitors, CI/CD, prompt eval suite | GitHub Actions, MLflow | Automated pipeline | Medium-High | 3,5,7 |
| 9 – Security | Guardrails, RBAC, audit logs, injection tests | — | Hardened system | Medium | 6,7 |
| 10 – Productionization | Optional: K8s, multi-tenant, billing | EKS (optional) | Product-ready shell | High (optional) | all |

---

### 22. MVP vs Advanced vs Production

- **MVP:** Batch-only pipeline on a few thousand packages, one ML model, basic RAG search, no agents, local Docker only.
- **Advanced:** Full medallion + streaming pipeline, agentic investigation flow, Tableau dashboards, real AWS deployment.
- **Production-grade:** Multi-tenant auth, drift-triggered retraining, full audit/compliance logging, Kubernetes if scale demands it, SLA-backed alerting.

---

### 23. Estimated Difficulty
Overall: **7.5/10** · ML: 5/10 · DL (narrow use): 6/10 · GenAI/RAG: 6/10 · Agents: 7/10 · Data Engineering: 8/10 (the hardest part — GH Archive volume and schema messiness) · Cloud: 6/10 · DevOps: 6/10.

---

### 24. What You'll Need to Learn (gap analysis + sequence)
1. **PySpark practical patterns** (partitioning, joins at scale) — your syllabus covers this, so start here to reinforce it.
2. **Delta Lake / medallion architecture** — new, but a direct extension of the Hadoop/Spark concepts you already have.
3. **Vector databases + embeddings basics** — new; a few days of focused study.
4. **RAG design (chunking, reranking)** — new; build the simplest version first, then improve.
5. **LLM agent orchestration (LangGraph or similar)** — new; start with a single tool-using agent before building the 4-agent system.
6. **AWS core services (S3, Kinesis, ECS, IAM)** — partially new; your syllabus's "Cloud" module gives you the concepts, this is the AWS-specific implementation.
7. **MLOps tooling (MLflow)** — new but straightforward once ML models exist.

---

### 25. Resume Bullets (write these *after* you've actually built it)
- Built an end-to-end supply-chain risk platform processing millions of GitHub/package-registry events through a PySpark/Delta Lake medallion pipeline on AWS.
- Designed and deployed an unsupervised + supervised anomaly-detection system (Isolation Forest, XGBoost) to flag suspicious open-source package behavior.
- Implemented a hybrid RAG system (vector + keyword retrieval with reranking) over code diffs and vulnerability advisories, reducing manual investigation time for [X] sample cases.
- Built a multi-agent LLM investigation workflow (LangGraph) with human-in-the-loop approval, enforcing structured, citation-validated outputs to prevent hallucinated risk verdicts.
- Deployed the full stack on AWS (S3, Kinesis, ECS Fargate, RDS) with CI/CD, MLflow model tracking, and drift monitoring.

---

### 26. GitHub Repo Structure
```
/frontend          React dashboard, Tableau embeds
/backend           FastAPI services (scoring, search, agents)
/data-engineering  PySpark jobs, Delta Lake schemas, ingestion scripts
/ml                training scripts, feature engineering, MLflow configs
/genai             embedding pipeline, RAG retrieval, prompt templates
/agents            LangGraph agent definitions, tool wrappers
/infrastructure    Terraform/CDK for AWS, Docker Compose, ECS task defs
/mlops             CI/CD workflows, drift monitors, eval suites
/tests             unit + integration + RAG/agent eval tests
/docs              architecture diagrams, ADRs, demo script
```

---

### 27. The Demo (5–10 min)
1. Show the live risk dashboard — a real anomaly flagged from actual GitHub data (30s).
2. Type a natural-language query: "has anything weird happened with `left-pad` recently?" → RAG answer with citations (1 min).
3. Trigger a full agent investigation on a package, narrate the agent trace as it researches, scores, and writes the report (2–3 min).
4. Show the human-approval queue — you approve/dismiss, explaining the guardrail design (1 min).
5. Show the Databricks/Spark job that produced the underlying feature tables, and the MLflow model registry (1–2 min).
6. Close with the architecture diagram and one sentence on what you'd build next for production. (30s)

---

### 28. Interview Questions (with strong answers, condensed)

1. **Why Spark instead of pandas here?** — Data exceeds single-machine memory (tens of millions of events); Spark's distributed DAG execution and lazy evaluation let you process it across a cluster.
2. **Why Delta Lake over plain Parquet?** — ACID upserts, schema enforcement, and time travel — package metadata changes over time and you need to update, not just append.
3. **Why not just use Dependabot/Snyk?** — They match against *known* CVE signatures; this project targets *novel*, pre-CVE anomalies via behavioral ML.
4. **Why Isolation Forest before XGBoost?** — No labels exist for genuinely novel attacks; start unsupervised, layer supervised learning once you have historically labeled incidents.
5. **Why not deep learning for the core anomaly model?** — Structured/tabular data with limited samples; gradient-boosted trees typically outperform DL there and stay explainable.
6. **How do you avoid LLM hallucination in reports?** — Structured JSON output validated against retrieved-citation IDs; any claim without a matching citation is rejected before display.
7. **What is a supervisor agent pattern and why use it over free-form multi-agent chat?** — A single orchestrator calls agents in sequence; keeps behavior deterministic and auditable versus unpredictable emergent agent-to-agent loops.
8. **How do you prevent prompt injection from malicious package READMEs?** — Treat all ingested text as untrusted data, never as instructions; the LLM's system prompt explicitly separates "evidence" from "commands," and agents have no write tools.
9. **Why pgvector instead of a dedicated vector DB?** — At this scale, colocating vectors with your existing Postgres avoids operational overhead of a separate system; you'd migrate to OpenSearch/Pinecone only if you outgrow it.
10. **Why Fargate/ECS instead of Kubernetes?** — At single-team scale, Fargate gives you containers without cluster management overhead; K8s is justified by multi-team/multi-region needs this project doesn't have yet.
11. **How do you evaluate RAG quality?** — A labeled test set of query→expected-evidence pairs; measure retrieval precision/recall and citation accuracy, not just "does it sound good."
12. **How would this scale to all of GitHub, not just 50k packages?** — Wider Kinesis shard count, partitioned Delta tables by ecosystem/date, and likely a move from EMR/single-cluster to auto-scaling Databricks jobs.
13. **What's your data drift strategy?** — Track feature distribution shifts (e.g., PSI/KL divergence) weekly; trigger retraining when a threshold is crossed rather than on a fixed schedule.
14. **How do you handle false positives at scale?** — Human-in-the-loop review queue with feedback captured back into the labeled training set — the system should improve, not just alert forever.
15. **Why Kafka/Kinesis and not just polling the GitHub API?** — Polling misses events between polls and doesn't scale to near-real-time; a stream gives ordered, at-least-once delivery with backpressure handling.
16. **What happens if the LLM API is down?** — Agents degrade gracefully to the ML-only risk score; GenAI explanation is an enhancement layer, not a single point of failure for the core detection.
17. **How do you keep LLM costs bounded?** — Cache embeddings, batch scoring, cap agent iteration depth, and only invoke the full agent chain on ML-flagged anomalies rather than every event.
18. **Why Neo4j for the graph piece instead of SQL joins?** — Transitive dependency-path queries (A depends on B depends on C…) are naturally recursive graph traversals, which relational joins handle poorly at depth.
19. **How do you validate the anomaly model isn't just learning "big vs. small repos"?** — Feature normalization by repo size/activity baseline, and holding out known incidents to check it catches genuine anomalies, not just popularity artifacts.
20. **What's your plan for label scarcity in supervised learning?** — Weak supervision from historical CVE-linked incidents plus semi-supervised techniques bootstrapped from the unsupervised model's high-confidence flags.
21. **How is this different from "just an LLM wrapper"?** — The LLM only reasons over evidence produced by a full data-engineering + ML pipeline; remove the LLM and the ML risk scoring still functions standalone.
22. **What's the medallion architecture and why use it?** — Bronze/Silver/Gold layering separates raw immutability, cleaning, and business-ready aggregation, so bad data never corrupts curated tables and you can always reprocess from raw.
23. **How do you handle schema evolution in streaming data?** — Delta Lake's schema enforcement/evolution features, plus a dead-letter table for events that don't conform, reviewed rather than silently dropped.
24. **What's your Unity Catalog / governance story?** — Column-level access control between raw ingestion and curated/ML-facing tables, since raw data may contain more than you want every consumer to see.
25. **Why not use every AWS AI service (SageMaker, etc.)?** — Kept the service set minimal and justified; SageMaker's managed training wasn't needed at this project's scale versus running MLflow-tracked training directly.
26. **How would you productionize the human-approval workflow?** — Move from a simple queue to a ticketing integration (e.g., Slack/Jira) with SLA tracking and escalation.
27. **What's the hardest engineering problem you hit?** — (Answer honestly once built — likely package-identity resolution across ecosystems, a real, messy data problem.)
28. **How do you test agents?** — Deterministic tool-call assertions (mocking external APIs) plus an eval set checking final report structure and citation validity, not just "did it run."
29. **What would you change for a startup version of this?** — Multi-tenant data isolation, usage-based billing hooks, and likely narrowing scope to one ecosystem first (e.g., npm) to reach product-market fit faster.
30. **What's a limitation you'd be upfront about in an interview?** — True positive validation for *novel* attacks is inherently hard since, by definition, few labeled examples exist — the system's real-world precision can only be proven over time in production, not fully in a student project.

---

## Bottom line
This project is genuinely buildable solo, uses real free data at real scale, and every technology in the mapping table has a job it's actually doing — nothing is there just to pad a resume. Start at Phase 1 (MVP) and let the system grow layer by layer; you'll have something demoable after Phase 3, and something genuinely impressive by Phase 6.
