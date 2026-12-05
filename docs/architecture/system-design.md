# Cloud architecture

The cloud deployment serves the existing FastAPI and React application from Render Free and Cloudflare Pages. Neon holds package evidence, pgvector embeddings, model run identifiers, jobs and review decisions. GitHub Codespaces and GitHub Actions provide development and validation.

```mermaid
flowchart LR
    S[Public registries, GitHub and OSV] --> P[Scheduled Lambda]
    P --> K[Kinesis provisioned shard]
    K --> C[Landing Lambda]
    C --> B[Private S3]
    B --> V[Unity Catalog managed volume]
    V --> D[Databricks Spark and Delta]
    D --> M[MLflow training run and scored export]
    M --> N[(Neon PostgreSQL and pgvector)]
    N --> A[FastAPI and LangGraph on Render]
    A --> F[React on Cloudflare Pages]
    A --> G[Optional Groq Free]
```

During standby the hosting services retain their data and the AWS stream and event schedules are absent. Live mode is one explicitly approved session with a two-hour reservation and a 15-minute drain window. Historical records use a separate mode and serving imports accept only live records. The existing historical evaluator remains available for its documented bounded datasets.

## Model and serving workflow

```mermaid
flowchart LR
    B[Bronze source records] --> S[Silver verified observations]
    S --> G[Gold observed-time features]
    G --> T[Temporal split and Isolation Forest]
    T --> M[MLflow run and calibration artifact]
    M --> E[Scored holdout export]
    E --> P[Trusted import with checksum]
    P --> R[Deterministic risk policy]
    R --> Q[Package score, alert and review queue]
```

The first model measures deviation in bounded commit samples, dependency declarations and observed advisory counts. The notebook requires source coverage, variation and separate observation times before training. It records sample counts and a score summary. Trusted-label accuracy and historical lead time require suitable external datasets.

## Retrieval and review

```mermaid
flowchart LR
    C[Registry, advisory and commit evidence] --> I[Chunking and embedding]
    I --> V[(pgvector and lexical index)]
    Q[Analyst question] --> V
    V --> L[Optional Groq evidence selection]
    L --> E[Validate quote and evidence ID]
    V --> X[Extractive fallback]
    E --> A[Answer with citations]
    X --> A
```

```mermaid
flowchart LR
    S[Score or analyst] --> J[Durable investigation queue]
    J --> R[Research and collect citations]
    R --> P[Deterministic risk assessment]
    P --> N[Report and validation]
    N --> H[Analyst review]
    H --> A[Decision and audit log]
```

```mermaid
erDiagram
    PACKAGE ||--o{ VERSION : has
    PACKAGE ||--o{ EVIDENCE : has
    EVIDENCE ||--o{ EVIDENCE_CHUNK : indexed_as
    PACKAGE ||--o{ SCORE : assessed_by
    PACKAGE ||--o{ INVESTIGATION : investigated_by
    USER ||--o{ SCAN : owns
    USER ||--o{ AUDIT : records
```

```mermaid
flowchart LR
    L[npm lockfile] --> D[Resolved package paths]
    D --> C[CycloneDX components and edges]
    C --> R[Reverse traversal from selected component]
    R --> A[Reachable dependents and application]
```
