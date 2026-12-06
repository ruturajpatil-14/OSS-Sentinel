# Data flow and compatibility

```mermaid
flowchart LR
    A[Scheduled watchlist] --> B[Bounded npm, PyPI, GitHub and OSV polls]
    B --> C[Versioned envelopes with timestamps and payload hashes]
    C --> D[Kinesis partitioned by package identity]
    D --> E[Conditional S3 writes]
    E --> F[Session manifest with SHA-256 per object]
    D --> Q[Failed delivery destination in private S3]
```

Each event distinguishes source event time, observed time and Kinesis arrival time. A scheduled tick and package identity link observations. The consumer handles duplicate delivery by writing a stable object identity per event and tick. It quarantines malformed records and uses a private S3 destination for exhausted Lambda delivery attempts. Partial registry coverage is labelled and is excluded from model training.

```mermaid
flowchart LR
    A[Private S3 session prefix] --> B[Bounded Codespaces transfer]
    B --> V[Managed volume events directory]
    A --> C[Cloud artifact download]
    C --> H[Browser upload fallback]
    H --> V
    V --> D[Auto Loader AvailableNow]
    D --> E[Bronze Delta and durable checkpoint]
    E --> F[Validated Silver MERGE]
    F --> G[Gold features]
```

| Integration | Basis and remaining check |
| --- | --- |
| AWS access and eligibility | Read-only STS access was attempted. The AWS connection requires reauthentication. Credit balance, expiry, exclusions, quotas and account eligibility still require account evidence. |
| Kinesis and Spark | The implemented path lands through Lambda and S3, then uses Auto Loader. The Kinesis-to-Spark session and latency still require measurement. |
| Databricks Free Edition | Serverless compute, restricted outbound networking and workspace limitations guided the design. Run the managed volume bootstrap and Files API probe before selecting the transfer route. [Free Edition limitations](https://docs.databricks.com/aws/en/getting-started/free-edition-limitations) |
| Unity Catalog and Lakeflow Jobs | Uses managed schema, volume, Delta tables and a task graph with one concurrent run. Verify workspace permissions and supported compute on the selected account. [Serverless streaming](https://docs.databricks.com/aws/en/compute/serverless/streaming) |
| Files API | The transfer client uses the workspace Files API, validates each uploaded file and enforces a 32 MiB session limit. Account permissions and transfer billing still require verification. [Files API](https://docs.databricks.com/aws/en/volumes/files-api) |
| Model export | The notebook logs the model and calibration and exports scored evidence. Verify the managed MLflow run, artifact download and serving import before publishing results. |
| Neon | Neon documents pgvector support. Verify migrations, TLS, checkpoint storage and free-plan quotas in the chosen project. [Neon pgvector](https://neon.com/docs/extensions/pgvector) |
| Railway and Cloudflare | Live readiness, Pages deep links and the exact CORS origin are verified. Measure cold starts and authenticated SSE after analyst setup. [Railway Free plan](https://docs.railway.com/pricing/free-plan) · [Cloudflare Pages limits](https://developers.cloudflare.com/pages/platform/limits/) |
| Groq and Bedrock | Groq uses an OpenAI-compatible response with an app-side quota and exact citation checks. Confirm the chosen model on the free account. Bedrock remains optional and disabled in the rollout. [Groq compatibility](https://console.groq.com/docs/openai) |

The production route adds transfer and job scheduling latency after the near-real-time landing step. Measure those intervals separately. Browser import can use the same event objects and hash manifest when workspace token access is unavailable.
