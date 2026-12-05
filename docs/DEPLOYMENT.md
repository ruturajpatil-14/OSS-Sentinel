# AWS deployment

The Terraform root is `infrastructure/terraform`. AWS deployment requires an approved account, an explicit spend authorization, an ACM certificate in the selected region, a DNS name for the API, and two Secrets Manager entries for TLS-enabled SQLAlchemy URLs. The configurations passed local validation and three mocked plan tests covering the protected baseline, explicitly activated topology and rejection of mutable image tags.

```sh
terraform -chdir=infrastructure/terraform init -backend=false
terraform -chdir=infrastructure/terraform fmt -check
terraform -chdir=infrastructure/terraform validate
terraform -chdir=infrastructure/terraform test
```

## Deployment sequence after approval

1. Configure remote encrypted Terraform state in your approved environment. Use separate state and names for each environment. Copy the example tfvars to an ignored file and supply your certificate, hostname, database secret ARNs and operations email.
2. Review an initial plan with `image_uri=""`, `enable_services=false`, and scheduled collection disabled. Provision the VPC, private RDS, data services, ECR, CloudFront and logging only after plan approval.
3. Build and push the backend image to ECR. Reference its digest in `image_uri`. Set up the API hostname alias to the ALB and validate its certificate. Leave services disabled while you migrate.
4. From an authorized VPC task, bootstrap the database roles with separate secrets. Grant schema creation and extension management to the operator, least-privilege data access to the application role, and the ability to run the migration task only to the operator. Use a verification-enabled TLS connection and trusted RDS CA bundle. Run the resulting migration task, then verify the Alembic head, graph checkpoint tables and vector extension.
5. Provision an analyst through a one-shot task that reads its password from a separately managed secret. Enable the API and worker, confirm the target health, upload the frontend build to the private web bucket, and invalidate the CloudFront index after upload.
6. Run an explicit bounded collection job. It lands batch observations to the lake bucket under `events/`. The configured EMR release includes its own Spark and Delta runtime. Upload the Spark entrypoint to `jobs/`, supply the managed Delta jars/configuration, set `SENTINEL_USE_MANAGED_DELTA=1` with the managed runtime, and submit an EMR Serverless job with its supplied Spark master, S3 locations and execution role.
7. Review observed source volume and cost before enabling the EventBridge collection rule. Set both `bedrock_model_id` and `bedrock_model_arn` to enable Bedrock. Verify provider, Kinesis and MLflow integrations separately in the approved environment.

The development configuration has two AZs, one small RDS instance, one Kinesis shard, bounded EMR capacity, one API and one worker task. Fargate uses public egress IPs to avoid NAT gateway costs, with task ingress restricted to the ALB security group and database ingress restricted to the task security group. The ALB terminates TLS and communicates with targets inside the VPC. CloudWatch retention is 30 days. A budget notification is an alert, with deployment and shutdown controlled by operators.

Before teardown, export required evidence, database backups and ML artifacts. Disable collection schedules, scale services down, verify backup restoration, disable RDS deletion protection only when authorized, then review a destroy plan. Versioned buckets and the final RDS snapshot require explicit retention decisions.

Release compatibility references are available in the [RDS engine and extension release notes](https://docs.aws.amazon.com/AmazonRDS/latest/PostgreSQLReleaseNotes/postgresql-versions.html) and the [EMR Serverless release notes](https://docs.aws.amazon.com/emr/latest/EMR-Serverless-UserGuide/release-version-emr-spark-8.2.0.html). Check region and account availability before an authorized plan.
