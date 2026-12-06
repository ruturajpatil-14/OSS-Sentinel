# Cloud rollout

## Accounts and access

1. Use the owner-approved public OSS-Sentinel GitHub repository. Confirm Codespaces and Actions quotas and configure GitHub to block spending beyond the included quota. Start with a two-core Codespace and stop it when idle. [Codespaces billing](https://docs.github.com/en/billing/concepts/product-billing/github-codespaces)
2. Use the approved Cloudflare, Railway, Neon, Databricks and Groq accounts. Keep credentials in the relevant host's protected settings.
3. Reauthenticate AWS. Verify the billing account, remaining eligible credits, expiry and exclusions, the selected region, and gross spend. Set the operator email for budget notices and record the approval. Cloud account IDs and spending evidence belong in the private operator record.
   The live plan needs at least three reservable Lambda concurrency units beyond the AWS unreserved allowance. Check the account quota before applying. [Lambda reserved concurrency](https://docs.aws.amazon.com/lambda/latest/dg/configuration-concurrency.html)
4. Keep Terraform state and binary plans in an approved restricted workspace. Retain an encrypted cloud backup of state, or initialize an approved remote state backend before applying. Plan files can contain sensitive values.

The Quality workflow runs on GitHub pushes. The Databricks Files API accepted a checksum-verified public sample. The AWS account still requires Kinesis eligibility and exact-plan approval.

## Application

1. Neon Free hosts the production database on Alembic `0005` with pgvector. Seal `DATABASE_URL` with the direct Neon endpoint, `postgresql+psycopg` and `sslmode=verify-full&sslrootcert=system`. The container explicitly uses its OS CA bundle. Preserve secure query parameters and URL encoding.
2. Railway hosts the API and worker. The **Deploy API to Railway** workflow deploys from `main` using the repository's production-scoped secret. The service readiness check is [the public readiness endpoint](https://oss-sentinel-api-production.up.railway.app/api/v1/ready). Render required card verification during setup. Railway's card-free trial and recurring Free plan have compute limits that can pause the service. [Railway Free plan](https://docs.railway.com/pricing/free-plan)
3. Cloudflare Pages publishes `frontend/dist` after a successful `main` Quality run. The frontend CSP permits the exact Railway API origin and the API CORS allowlist permits the exact Pages origin. [Hosted dashboard](https://oss-sentinel.pages.dev)
4. In the Railway service's Variables tab, set `SENTINEL_BOOTSTRAP_ANALYST_EMAIL` and a `SENTINEL_USER_PASSWORD` of 12–128 characters. Deploy, sign in once, then remove the two temporary variables. Startup creates the new analyst after migrations. Restarts preserve an existing analyst's password, role and sessions. An operator with secure database access may also use `.venv/bin/python -m backend.app.cli user <email>` from the authorized Codespace. That CLI command resets an existing user's password and revokes its sessions.
5. The Groq Free deployment uses `openai/gpt-oss-20b`, a sealed API key and database-backed limits of 20 requests and 120,000 reserved tokens per UTC day. Provider limits apply independently. Authenticated citation and fallback behavior should be verified through the dashboard after analyst setup.
6. After analyst setup, exercise authenticated SSE, worker recovery, analyst review and a manifest scan. Monitor Railway utilization within its free allowance.

In `SENTINEL_SCAN_REMOTE=opt_in` mode, the hosted scanner uses cached public advisories until the analyst selects OSV lookup for that scan or comparison. The service sends OSV the ecosystem, package name and exact version when that lookup is selected.

## Databricks feasibility and data transfer

1. Import the lakehouse notebook into the Free workspace. Run with `bootstrap_only=true` and the name of the existing Unity Catalog catalog. Verify creation of the schema and managed volume.
2. If the workspace permits authenticated Files API access and the data transfer terms are acceptable, authenticate using its supported OAuth or scoped workspace token. Supply `DATABRICKS_HOST` and `DATABRICKS_TOKEN` through the Codespace environment and run:

   ```sh
   .venv/bin/python -m data_platform.databricks.stage probe \
     --volume /Volumes/workspace/oss_sentinel/sentinel
   ```

   Record the round-trip result. For an approved live session, run `stage sync --session <id> --volume <volume>` with the approved account and bucket in `SENTINEL_AWS_ACCOUNT` and `SENTINEL_ARTIFACT_BUCKET`. Save the returned SHA-256 manifest. If transfer access is unavailable, run `stage download --session <id> --output .state/session-events` in the Codespace, hash-check the files, and upload them through Catalog Explorer into the managed volume's `events` folder using the browser.
3. Create the two notebook tasks in the workspace UI or deploy the supplied bundle after confirming support. Run the lakehouse task with `bootstrap_only=false`, then run training and export. Inspect table counts, model metrics and the managed MLflow artifact. Re-run the lakehouse task with the same files to verify checkpointing and stable Silver counts.
4. Download the export through the browser into the authorized cloud workspace or retrieve it using an approved workspace token. Verify its hash and run `.venv/bin/python -m data_platform.databricks.publish <export> --sha256 <hash>`. Review the returned counts and database-backed results. Reapply the same artifact to verify idempotency.

The **Collect Databricks validation data** workflow captures four bounded public snapshots. Verify its artifact checksum, upload the file into `/Volumes/workspace/oss_sentinel_validation/sentinel/events`, and run the bundle's `validation` target. This uses isolated tables and `validation` event provenance. The serving importer accepts only `live` event provenance.

## AWS plan and cleanup

1. Prepare standby first. Set `TF_VAR_budget_email` and `SENTINEL_AWS_ACCOUNT`. Leave `live_session` unset. Run `make cloud-plan`, review `.state/cloud.tfplan` using Terraform show, and present its SHA-256 together with the cost estimate. Apply only that approved file through `.venv/bin/python scripts/cloud_session.py apply-approved .state/cloud.tfplan --approved-sha <hash> --verified-gross-usd <amount>`.
2. Activate the `Project` cost allocation tag in Billing and confirm it is active. Set `TF_VAR_budget_tag_active=true`. For a first live session set `TF_VAR_live_session` to JSON with the ID and UTC `collect_until` and `delete_after` timestamps. The deletion time must be within two hours of planning, with a minimum 15-minute drain period. Obtain fresh approval of the exact live plan and apply through the same guarded command. The S3 allowance permits one approved launch. An interrupted launch requires inventory and an explicit new decision before resetting the allowance.
3. Follow `make cloud-status SESSION=<id>`. Check landing counts, publication results, failure artifacts and the Kinesis CloudWatch iterator-age metric before declaring the stream drained. Compare source, landing, Spark and serving timestamps for the benchmark.
4. For an emergency stop, create the `control/budget-stop.json` marker in the project's artifact bucket through an approved operator identity. This stops new polling and lets the independently scheduled expiry Lambda request stream deletion after the drain interval. If the scheduled route fails, preserve pending records and disable collection in the AWS console, then remove the stream and verify the result directly.
5. Unset `TF_VAR_live_session`, retain the other standby variables, and use a reviewed standby plan to remove remaining schedules, mappings, functions, roles and log groups. Preserve the artifact bucket and budget. Run `make verify-cleanup SESSION=<id>` and verify IAM, CloudWatch logs and SNS subscriptions in the active region. Record final project charges and remaining standby resources in the cost ledger.

The AWS delivery-failure prefix is private. Review it before teardown when the publish result or Lambda metrics show gaps. A partial delivery or an expired record remains a gap in the validation report until reconciled.

## Historical replay

With the same approved session and scoped permission to write its stream and replay receipt prefixes, collect a bounded GH Archive sample using `ingestion.archive`. Select up to 100 observations within one MiB, verify the file hash, and run `.venv/bin/python -m data_platform.databricks.replay <file> --sha256 <hash> --session <id>` before the collection cutoff. The command permits one replay batch per live session and keeps failures in a separate quarantine prefix. Transfer the replay prefix using `stage sync --mode replay`, then inspect `gold_replay_activity`. Live scoring and serving import exclude replay events.
