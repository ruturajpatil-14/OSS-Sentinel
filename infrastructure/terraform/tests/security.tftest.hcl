mock_provider "aws" {
  mock_data "aws_availability_zones" {
    defaults = { names = ["us-east-1a", "us-east-1b"] }
  }
  mock_data "aws_caller_identity" {
    defaults = { account_id = "111122223333" }
  }
  mock_data "aws_partition" {
    defaults = { partition = "aws" }
  }
}

variables {
  api_hostname            = "api.example.invalid"
  certificate_arn         = "arn:aws:acm:us-east-1:111122223333:certificate/11111111-1111-4111-8111-111111111111"
  db_url_secret_arn       = "arn:aws:secretsmanager:us-east-1:111122223333:secret:runtime-test"
  db_migration_secret_arn = "arn:aws:secretsmanager:us-east-1:111122223333:secret:migration-test"
  alert_email             = "test@example.invalid"
}

run "protected_base_plan" {
  command = plan

  assert {
    condition     = !aws_db_instance.postgres.publicly_accessible && aws_db_instance.postgres.storage_encrypted
    error_message = "PostgreSQL must remain private and encrypted."
  }

  assert {
    condition     = aws_db_instance.postgres.deletion_protection && aws_db_instance.postgres.backup_retention_period >= 7
    error_message = "The default database must retain backups and deletion protection."
  }

  assert {
    condition     = alltrue([for bucket in aws_s3_bucket_public_access_block.storage : bucket.block_public_acls && bucket.block_public_policy && bucket.restrict_public_buckets])
    error_message = "The web and lake buckets must reject public access."
  }

  assert {
    condition     = length(aws_ecs_service.api) == 0 && length(aws_cloudwatch_event_rule.collect) == 0
    error_message = "Services and collection must require explicit configuration."
  }
}

run "activated_services_plan" {
  command = plan

  override_resource {
    target          = aws_s3_bucket.storage["lake"]
    override_during = plan
    values          = { id = "sentinel-test-lake" }
  }

  variables {
    image_uri           = "111122223333.dkr.ecr.us-east-1.amazonaws.com/oss-sentinel@sha256:1111111111111111111111111111111111111111111111111111111111111111"
    enable_services     = true
    collection_schedule = "rate(1 day)"
  }

  assert {
    condition     = length(aws_ecs_service.api) == 1 && length(aws_ecs_service.worker) == 1 && length(aws_cloudwatch_event_rule.collect) == 1
    error_message = "The explicitly activated topology must include the API, worker and scheduled collector."
  }

  assert {
    condition     = jsondecode(aws_ecs_task_definition.app["migrate"].container_definitions)[0].secrets[0].valueFrom == var.db_migration_secret_arn && jsondecode(aws_ecs_task_definition.app["api"].container_definitions)[0].secrets[0].valueFrom == var.db_url_secret_arn
    error_message = "The migrator and API must receive separately scoped credentials."
  }
}

run "reject_mutable_backend_image" {
  command = plan

  variables {
    image_uri = "example.invalid/oss-sentinel:latest"
  }

  expect_failures = [var.image_uri]
}
