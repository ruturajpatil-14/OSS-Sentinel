mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = {
      account_id = "123456789012"
      arn        = "arn:aws:iam::123456789012:role/test-runner"
      user_id    = "TEST"
    }
  }

  mock_data "aws_partition" {
    defaults = {
      partition  = "aws"
      dns_suffix = "amazonaws.com"
    }
  }
}

variables {
  budget_email = "budget@example.invalid"
}

run "standby_has_no_active_streaming_resources" {
  command = plan

  variables {
    live_session      = null
    budget_tag_active = false
  }

  assert {
    condition = (
      length(aws_kinesis_stream.live) == 0 &&
      length(aws_lambda_function.handler) == 0 &&
      length(aws_cloudwatch_event_rule.handler) == 0 &&
      length(aws_lambda_event_source_mapping.live) == 0
    )
    error_message = "Standby must leave streaming, schedules and handlers absent."
  }

  assert {
    condition = (
      aws_s3_bucket_public_access_block.artifacts.block_public_acls &&
      aws_s3_bucket_public_access_block.artifacts.block_public_policy &&
      aws_s3_bucket_public_access_block.artifacts.ignore_public_acls &&
      aws_s3_bucket_public_access_block.artifacts.restrict_public_buckets &&
      !aws_s3_bucket.artifacts.force_destroy
    )
    error_message = "The artifact bucket must prohibit public access and forced deletion."
  }
}

run "live_stream_has_bounded_capacity_and_expiry" {
  command = plan

  variables {
    budget_tag_active = true
  }

  assert {
    condition = (
      length(aws_kinesis_stream.live) == 1 &&
      aws_kinesis_stream.live[0].shard_count == 1 &&
      aws_kinesis_stream.live[0].retention_period == 24 &&
      aws_kinesis_stream.live[0].encryption_type == "KMS" &&
      aws_kinesis_stream.live[0].tags["ExpiresAt"] == var.live_session.delete_after &&
      aws_cloudwatch_event_rule.handler["expire"].schedule_expression == "rate(5 minutes)"
    )
    error_message = "Live must use one encrypted, expiring shard with scheduled cleanup."
  }

  assert {
    condition = (
      aws_budgets_budget.project[0].limit_amount == "20" &&
      contains([for notice in aws_budgets_budget.project[0].notification : notice.threshold], 15) &&
      length(aws_sns_topic_subscription.budget_stop) == 1
    )
    error_message = "Live must have a twenty-dollar budget and a subscribed stop action."
  }
}

run "live_requires_activated_budget_tag" {
  command = plan

  variables {
    budget_tag_active = false
  }

  expect_failures = [terraform_data.session]
}

run "live_rejects_a_future_unbounded_window" {
  command = plan

  variables {
    budget_tag_active = true
    live_session = {
      id            = "invalid-ci-window"
      collect_until = "2099-01-01T00:00:00Z"
      delete_after  = "2099-01-02T00:00:00Z"
    }
  }

  expect_failures = [terraform_data.session]
}
