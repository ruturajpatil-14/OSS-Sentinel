# Cloud rollout

## Accounts and access

1. Pick the owner-approved private GitHub repository and grant access. Confirm Codespaces and Actions quotas and configure GitHub to block spending beyond the included quota. Start with a two-core Codespace. Stop it when idle and delete it after exporting user-owned work. [Codespaces billing](https://docs.github.com/en/billing/concepts/product-billing/github-codespaces)
2. Connect approved Free Edition accounts for Databricks, Neon, Render, Cloudflare and optionally Groq. Store database credentials, OAuth tokens and API keys in the relevant host's secret settings.
3. Reauthenticate AWS. Verify the billing account, remaining eligible credits, expiry and exclusions, the selected region, and gross spend. Set the operator email for budget notices and record the approval. Cloud account IDs and spending evidence belong in the private operator record.
   The live plan needs at least three reservable Lambda concurrency units beyond the AWS unreserved allowance. Check the account quota before applying. [Lambda reserved concurrency](https://docs.aws.amazon.com/lambda/latest/dg/configuration-concurrency.html)
4. Keep Terraform state and binary plans in an approved restricted workspace. Retain an encrypted cloud backup of state, or initialize an approved remote state backend before applying. Plan files can contain sensitive values.

The public GitHub repository is connected and Quality checks run on push. Cloud accounts, account-specific Databricks Files API permission and approval of the AWS plan are pending. Use Codespaces for development and Actions for runtime checks.

## Application

1. Create a Neon Free project and obtain a direct PostgreSQL connection URL. For the API and the operator's Codespace, set `DATABASE_URL` to `postgresql+psycopg` with `sslmode=verify-full&sslrootcert=system` and the Neon hostname. Preserve existing secure query parameters and URL encoding. Use a migration-capable role for the initial deployment.
2. Provision the Render web service from `render.yaml` and verify its **Free** plan. Configure `DATABASE_URL`, and set `CORS_ORIGINS` to the exact Cloudflare Pages HTTPS origin. Render starts the bounded web and worker processes after migration and LangGraph checkpoint setup.
3. Create the Pages project using the connected repository. Set root directory `frontend`, build command `npm ci && node scripts/build-pages.mjs`, output directory `dist`, Node version `22`, and `VITE_API_ORIGIN` to the exact Render HTTPS origin. Confirm the CSP allows that origin and a deep link returns the SPA. [Cloudflare Pages serving behavior](https://developers.cloudflare.com/pages/configuration/serving-pages/)
4. To create the first analyst on Render Free, set `SENTINEL_BOOTSTRAP_ANALYST_EMAIL` and a `SENTINEL_USER_PASSWORD` of 12–128 characters in the service's protected environment. Startup creates the analyst after the migrations. Repeated starts preserve that email's existing password, role and sessions. Remove both temporary values from the Render environment after verifying login. An operator with secure database access may also use `.venv/bin/python -m backend.app.cli user <email>` from the authorized Codespace. The CLI command resets an existing user's password and revokes its sessions.
5. Set `LLM_PROVIDER=groq`, `GROQ_API_KEY` and `LLM_MODEL` only after verifying the model is available to the Free account. The default request and reserved-token limits are 20 and 120,000 per UTC day. The database records reservations across restarts. Free plan model and usage limits apply independently. Bedrock stays off.
6. Verify the public frontend, `/api/v1/ready`, registration restrictions, cross-origin API calls, authenticated SSE, worker recovery, analyst review and a manifest scan. The Free service may idle and restart. Keep-alive traffic is unnecessary. [Render Free](https://render.com/docs/free)

The Render configuration disables remote scan lookups by default. Cached public advisories remain available. Enable `SENTINEL_SCAN_REMOTE` only after reviewing the approved users and outbound quota.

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

## AWS plan and cleanup

1. Prepare standby first. Set `TF_VAR_budget_email` and `SENTINEL_AWS_ACCOUNT`. Leave `live_session` unset. Run `make cloud-plan`, review `.state/cloud.tfplan` using Terraform show, and present its SHA-256 together with the cost estimate. Apply only that approved file through `.venv/bin/python scripts/cloud_session.py apply-approved .state/cloud.tfplan --approved-sha <hash> --verified-gross-usd <amount>`.
2. Activate the `Project` cost allocation tag in Billing and confirm it is active. Set `TF_VAR_budget_tag_active=true`. For a first live session set `TF_VAR_live_session` to JSON with the ID and UTC `collect_until` and `delete_after` timestamps. The deletion time must be within two hours of planning, with a minimum 15-minute drain period. Obtain fresh approval of the exact live plan and apply through the same guarded command. The S3 allowance permits one approved launch. An interrupted launch requires inventory and an explicit new decision before resetting the allowance.
3. Follow `make cloud-status SESSION=<id>`. Check landing counts, publication results, failure artifacts and the Kinesis CloudWatch iterator-age metric before declaring the stream drained. Compare source, landing, Spark and serving timestamps for the benchmark.
4. For an emergency stop, create the `control/budget-stop.json` marker in the project's artifact bucket through an approved operator identity. This stops new polling and lets the independently scheduled expiry Lambda request stream deletion after the drain interval. If the scheduled route fails, preserve pending records and disable collection in the AWS console, then remove the stream and verify the result directly.
5. Unset `TF_VAR_live_session`, retain the other standby variables, and use a reviewed standby plan to remove remaining schedules, mappings, functions, roles and log groups. Preserve the artifact bucket and budget. Run `make verify-cleanup SESSION=<id>` and verify IAM, CloudWatch logs and SNS subscriptions in the active region. Record final project charges and remaining standby resources in the cost ledger.

The AWS delivery-failure prefix is private. Review it before teardown when the publish result or Lambda metrics show gaps. A partial delivery or an expired record remains a gap in the validation report until reconciled.

## Historical replay

With the same approved session and scoped permission to write its stream and replay receipt prefixes, collect a bounded GH Archive sample using `ingestion.archive`. Select up to 100 observations within one MiB, verify the file hash, and run `.venv/bin/python -m data_platform.databricks.replay <file> --sha256 <hash> --session <id>` before the collection cutoff. The command permits one replay batch per live session and keeps failures in a separate quarantine prefix. Transfer the replay prefix using `stage sync --mode replay`, then inspect `gold_replay_activity`. Live scoring and serving import exclude replay events.
