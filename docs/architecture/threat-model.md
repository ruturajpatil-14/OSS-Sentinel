# Cloud threat model

```mermaid
flowchart LR
    U[Analyst browser] -->|Authentication and CORS| API[Public API]
    API -->|TLS and scoped database identity| DB[(Private data and jobs)]
    EX[Untrusted package sources] -->|HTTPS allowlist and bounded parsing| ING[Collector]
    ING -->|Prefix-scoped IAM| S3[(Private artifacts)]
    S3 -->|Operator-approved transfer| LAKE[Managed workspace]
    LAKE -->|Checksum and mode validation| DB
    R[Evidence text] -->|Treat as data and validate quotes| L[LLM provider]
```

| Threat | Control and review |
| --- | --- |
| Hostile registry, GitHub or advisory content | Fixed HTTPS source routes, no redirects, bounded reads, checksums and schema guards. Treat source strings as untrusted text. The cloud slice does not download or execute package code. |
| Prompt injection or unsupported risk claims | Bounded evidence excerpts, validated citation text and deterministic scoring. Keep LLM execution outside infrastructure control. |
| Cross-user scan and SBOM access | Use the existing authenticated owner check for scan results, export and reverse dependency lookup. |
| Repeat delivery or stale data | Conditional object writes, Delta checkpoint and MERGE keys, transactional serving import with a run identifier and observed-time checks. |
| Public cloud spend or leaked credentials | No infrastructure endpoint in the API. Secrets stay in provider settings. AWS stream creation is handled by a reviewed plan, scoped IAM and a single session allowance. |
| Persistent spend after failure | Independent deadline process, subscriber stop marker, bounded S3/log retention and operator cleanup verification. Review provider billing independently after the session. |
| Private artifact exposure | S3 public access blocks, TLS enforcement, encryption, account-scoped Lambda writes and separate read/write roles. Scope the Databricks transfer credential to the selected volume. |
