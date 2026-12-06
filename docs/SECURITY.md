# Security and threat model

Trust boundaries include the browser, serving API, PostgreSQL, the job worker, external source connectors, Spark storage and the optional model provider.

| Threat | Control |
| --- | --- |
| Account takeover | Argon2id passwords, database-stored session token hashes, expiring access and rotating refresh tokens, rate limits and role checks |
| Cross-user access | Owner checks for scans and watchlists, analyst checks for reviews, policy recalculation and acknowledgement |
| Input and injection | SQLAlchemy and bound SQL parameters, escaped text rendering, bounded uploads, manifest allowlist, restricted origin and bearer authorization |
| Unsafe external content | Fixed source hosts, disabled redirects, bounded requests and retries, independent package/repository identity validation |
| Archive abuse | Bounded compressed and decompressed size, archive member and path checks, checksum verification, and in-memory manifest inspection |
| Prompt injection and poisoned RAG | Bounded excerpts, configured provider only, structured source selection and verbatim citation validation |
| Agent misuse | No shell, arbitrary network discovery, repository write, package installation or dependency-blocking interfaces. The worker reads known evidence and persists reports for review |
| Job corruption | PostgreSQL row locks, expiring leases, terminal-state checks, retries, durable graph checkpoints and review audits |
| Operational disclosure | Public source data only, bounded logs, generated request IDs and explicit local/demonstration provenance |

Advisory lookups send the ecosystem, package name and exact version to OSV. `SENTINEL_SCAN_REMOTE=opt_in` requires a choice on each upload or comparison. `false` uses cached public evidence, and `true` defaults to live lookups. AI provider requests include the question and up to eight bounded evidence excerpts when enabled. API tokens must be handled as secrets. Keep the local Vite and Docker demo listeners on loopback. In externally accessible deployments disable registration, use a private RDS endpoint, give the web and worker role application data privileges, and use a separate migration role.

Read [known limits](KNOWN_LIMITATIONS.md) before deployment. File scanning is metadata oriented. Review priorities are triage signals.
