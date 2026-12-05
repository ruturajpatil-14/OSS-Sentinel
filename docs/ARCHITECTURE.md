# Architecture

```mermaid
flowchart LR
  npm[npm / PyPI] --> collectors
  gh[GitHub / GH Archive] --> collectors
  osv[OSV / NVD] --> collectors
  collectors --> bronze[Delta Bronze]
  bronze --> silver[Delta Silver]
  silver --> gold[Point-in-time Delta Gold]
  collectors --> pg[(PostgreSQL / pgvector)]
  gold --> model[Isolation Forest / MLflow]
  model --> pg
  pg --> api[FastAPI]
  api --> ui[React]
  pg --> worker[Job worker]
  worker --> graph[LangGraph]
  graph --> pg
  worker --> osv
```

PostgreSQL is the application database. A short SQLite-backed test path covers logic without service provisioning. The original MongoDB volume is left available for manual export. Source evidence carries its publication and first-observation timestamps. The serving store holds a bounded subset of registry evidence and current package state. Delta holds analytical history with explicit cutoffs. No public package content is installed or executed.

Risk policy is deterministic and exposes missing evidence. Model output is a ranking signal. Investigation steps use read-only evidence and store human decisions. Scans treat exact versions, unresolved ranges, and provider failures distinctly. A configured LLM may select evidence excerpts under a bounded interface. Scores and review decisions are owned by application code.

## Serving relationships

```mermaid
erDiagram
  USER ||--o{ SESSION : owns
  USER ||--o{ WATCH : owns
  PACKAGE ||--o{ WATCH : tracked_by
  PACKAGE ||--o{ PACKAGE_VERSION : publishes
  PACKAGE ||--o{ EVIDENCE : supported_by
  PACKAGE ||--o{ SCORE : assessed_by
  SCORE ||--o{ ALERT : raises
  PACKAGE ||--o{ INVESTIGATION : reviewed_in
  INVESTIGATION ||--o{ STEP : has
  INVESTIGATION ||--o{ REVIEW : records
  USER ||--o{ SCAN : owns
```

## Analyst workflow

```mermaid
flowchart TD
  score[Deterministic score] --> trigger[Threshold and cooldown]
  analyst[Analyst requests investigation] --> queue[(Leased job)]
  trigger --> queue
  queue --> research[Read collected evidence]
  research --> assessment[Read stored score]
  assessment --> draft[Prepare cited report]
  draft --> verify[Validate citations and timestamps]
  verify --> review[Persist pending analyst review]
  verify -->|bounded retry| queue
  review --> decision{Analyst decision}
  decision -->|request more| queue
  decision -->|approve or dismiss| finalized[(Decision and audit record)]
```

The worker records public execution milestones while LangGraph stores durable state when PostgreSQL checkpoints are enabled. The lease guards writes from stale workers. Analysts can cancel queued or running jobs and resume a review from the persisted report. Per-job checkpoint identity allows a fresh graph after a request for more evidence.
