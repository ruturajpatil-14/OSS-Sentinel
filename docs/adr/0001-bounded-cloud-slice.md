# ADR 0001 — Bounded cloud session

Use Kinesis for real transport and Lambda for S3 landing. Start Databricks from managed-volume files using AvailableNow. This keeps temporary infrastructure small and allows the project to validate Free Edition permissions before relying on direct connections or automated transfer.

Use a single card-free Railway service with a recoverable queue and Neon PostgreSQL. The original Render Free path required card verification during rollout. Use Cloudflare Pages to serve the React build. Spark and model training run in Databricks. The serving path imports versioned live scoring output through an operator command.

Use the existing repository modules and retain the previously validated local workflow as a development baseline. The cloud workflow is designed to run in Codespaces and on managed services. Its acceptance evidence will be recorded separately in the root implementation tracker.
