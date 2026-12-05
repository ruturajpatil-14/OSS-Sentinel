# Deployment topology

```mermaid
flowchart TD
    H[Private GitHub repository] --> CS[Codespaces]
    H --> CI[GitHub Actions quality checks]
    H --> CF[Cloudflare Pages Free]
    CI --> R[Approved Render Free deployment]
    CF -->|HTTPS and bearer token| R
    R -->|TLS with host verification| N[Neon Free]
    R -->|Scoped request and token quota| G[Groq Free]
    CS --> DB[Databricks Free Edition]
    CS --> A[Approved us-east-1 AWS plan]
```

The Render service runs the web process and the existing durable queue worker in one container. They share a hosted database, and operations are recoverable across idle suspension. FastAPI validates the configured CORS origins and runs serialized migrations on startup. Cloudflare builds only the frontend, with a content security policy restricting API requests to the configured Render origin.

The AWS session reserves one shard for at most two hours. Analytics uses Databricks serverless in this milestone. EC2, EBS, public IPv4, NAT and load balancers have zero planned quantity. The existing general-purpose AWS Terraform root is outside this rollout.

```mermaid
flowchart LR
    A[Approved plan] --> P[Single live session allowance recorded]
    P --> S[Start collection and landing]
    B[Budget notification or manual stop marker] --> D[Stop new collection]
    T[Collection cutoff] --> D
    D --> L[Allow 15 minutes for landing and quarantine]
    L --> E[Independent scheduled deletion of stream]
    E --> V[Apply reviewed standby plan]
    V --> I[Query AWS for residual session resources]
```
