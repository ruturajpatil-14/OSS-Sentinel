# Decisions

- Preserve the npm collector and FastAPI entry points. Replace their MongoDB dependency with a SQLAlchemy serving store because PostgreSQL is required by the project.
- Use a local PostgreSQL job queue with lease recovery to run scans and investigations outside HTTP requests. Keep large-scale ingestion and model jobs explicit.
- Start with exact pgvector retrieval and combine rankings with lexical search.
- Capture source observation time to support point-in-time filtering. A modern snapshot of a historical record is not evidence of when the platform would first have observed it.
- Start with package and advisory metadata. Store sanitized evidence excerpts in analyst views and keep raw source snapshots separate.

- The hosted AWS path defaults to shared PostgreSQL rate limits. The standalone demo retains its process-local window. Both use a common route policy, with secrets scoped separately from database migration credentials.
- The streaming scorer is opt-in and scores only public observations already represented in the serving store. Its batch cutoff comes from the latest valid observation in the batch, so processing the same batch produces the same cutoff.
- Historical archive windows provide retrospective context. They do not replace locally observed package-version features or shift the start of a detection window backward.
