data "archive_file" "handlers" {
  type        = "zip"
  source_file = "${path.module}/lambda/stream_handlers.py"
  output_path = "${path.module}/.terraform/stream_handlers.zip"
}

resource "aws_kinesis_stream" "live" {
  count            = local.live ? 1 : 0
  name             = local.stream_name
  shard_count      = 1
  retention_period = 24
  encryption_type  = "KMS"
  kms_key_id       = "alias/aws/kinesis"
  stream_mode_details {
    stream_mode = "PROVISIONED"
  }
  tags = { ExpiresAt = local.session.delete_after, Session = local.session.id }

  depends_on = [
    terraform_data.session,
    aws_budgets_budget.project,
    aws_cloudwatch_event_target.expire,
    aws_sns_topic_subscription.budget_stop
  ]
}

locals {
  handlers = {
    for name, handler in {
      produce = {
        timeout = 85
        environment = {
          COLLECT_UNTIL = local.session.collect_until
          WATCHLIST     = jsonencode(local.watchlist)
        }
        policies = [
          { Effect = "Allow", Action = ["kinesis:PutRecords"], Resource = local.stream_arn },
          { Effect = "Allow", Action = ["s3:GetObject"], Resource = "${aws_s3_bucket.artifacts.arn}/control/budget-stop.json" },
          {
            Effect = "Allow", Action = ["s3:PutObject"], Resource = [
              "${aws_s3_bucket.artifacts.arn}/control/ticks/${local.session.id}/*",
              "${aws_s3_bucket.artifacts.arn}/control/publishes/${local.session.id}/*",
              "${aws_s3_bucket.artifacts.arn}/quarantine/publish/${local.session.id}/*"
            ]
          },
          { Effect = "Allow", Action = ["s3:ListBucket"], Resource = aws_s3_bucket.artifacts.arn }
        ]
      }
      consume = {
        timeout     = 35
        environment = { EXPECTED_STREAM = local.stream_arn }
        policies = [
          {
            Effect = "Allow", Action = ["kinesis:DescribeStream", "kinesis:DescribeStreamSummary", "kinesis:GetRecords", "kinesis:GetShardIterator", "kinesis:ListShards"], Resource = local.stream_arn
          },
          {
            Effect = "Allow", Action = ["s3:PutObject"], Resource = [
              "${aws_s3_bucket.artifacts.arn}/events/${local.session.id}/*",
              "${aws_s3_bucket.artifacts.arn}/quarantine/stream/*",
              "${aws_s3_bucket.artifacts.arn}/aws/lambda/*"
            ]
            Condition = { StringEquals = { "s3:ResourceAccount" = local.account } }
          },
          { Effect = "Allow", Action = ["s3:ListBucket"], Resource = aws_s3_bucket.artifacts.arn }
        ]
      }
      expire = {
        timeout     = 30
        environment = { DELETE_AFTER = local.session.delete_after }
        policies = [
          { Effect = "Allow", Action = ["kinesis:DeleteStream"], Resource = local.stream_arn },
          {
            Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject"], Resource = "${aws_s3_bucket.artifacts.arn}/control/budget-stop.json"
          },
          { Effect = "Allow", Action = ["s3:ListBucket"], Resource = aws_s3_bucket.artifacts.arn }
        ]
      }
    } : name => handler if local.live
  }
}

resource "aws_cloudwatch_log_group" "handler" {
  for_each          = local.handlers
  name              = "/aws/lambda/${local.stream_name}-${each.key}"
  retention_in_days = 7
}

resource "aws_iam_role" "handler" {
  for_each = local.handlers
  name     = "${local.stream_name}-${each.key}"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow", Principal = { Service = "lambda.amazonaws.com" }, Action = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy" "handler" {
  for_each = local.handlers
  role     = aws_iam_role.handler[each.key].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat([for statement in each.value.policies : statement], [{
      Effect   = "Allow"
      Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
      Resource = "${aws_cloudwatch_log_group.handler[each.key].arn}:*"
    }])
  })
}

resource "aws_lambda_function" "handler" {
  for_each                       = local.handlers
  function_name                  = "${local.stream_name}-${each.key}"
  role                           = aws_iam_role.handler[each.key].arn
  filename                       = data.archive_file.handlers.output_path
  source_code_hash               = data.archive_file.handlers.output_base64sha256
  handler                        = "stream_handlers.${each.key}"
  runtime                        = "python3.13"
  memory_size                    = 256
  timeout                        = each.value.timeout
  reserved_concurrent_executions = 1

  environment {
    variables = merge(each.value.environment, {
      BUCKET     = aws_s3_bucket.artifacts.id
      STREAM     = local.stream_name
      SESSION_ID = local.session.id
    })
  }

  tags = { ExpiresAt = local.session.delete_after, Session = local.session.id }

  depends_on = [aws_iam_role_policy.handler]
}

resource "aws_lambda_event_source_mapping" "live" {
  count                              = local.live ? 1 : 0
  event_source_arn                   = aws_kinesis_stream.live[0].arn
  function_name                      = aws_lambda_function.handler["consume"].arn
  starting_position                  = "TRIM_HORIZON"
  batch_size                         = 10
  maximum_batching_window_in_seconds = 5
  maximum_retry_attempts             = 3
  maximum_record_age_in_seconds      = 600
  bisect_batch_on_function_error     = true

  destination_config {
    on_failure {
      destination_arn = aws_s3_bucket.artifacts.arn
    }
  }
}

resource "aws_cloudwatch_event_rule" "handler" {
  for_each            = local.live ? { produce = "rate(15 minutes)", expire = "rate(5 minutes)" } : {}
  name                = "${local.stream_name}-${each.key}"
  schedule_expression = each.value
}

resource "aws_cloudwatch_event_target" "expire" {
  count = local.live ? 1 : 0
  rule  = aws_cloudwatch_event_rule.handler["expire"].name
  arn   = aws_lambda_function.handler["expire"].arn

  retry_policy {
    maximum_event_age_in_seconds = 60
    maximum_retry_attempts       = 0
  }

  depends_on = [aws_lambda_permission.scheduled]
}

resource "aws_cloudwatch_event_target" "produce" {
  count = local.live ? 1 : 0
  rule  = aws_cloudwatch_event_rule.handler["produce"].name
  arn   = aws_lambda_function.handler["produce"].arn

  retry_policy {
    maximum_event_age_in_seconds = 60
    maximum_retry_attempts       = 0
  }

  depends_on = [aws_lambda_event_source_mapping.live, aws_lambda_permission.scheduled]
}

resource "aws_lambda_permission" "scheduled" {
  for_each      = aws_cloudwatch_event_rule.handler
  statement_id  = "AllowSessionSchedule"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.handler[each.key].function_name
  principal     = "events.amazonaws.com"
  source_arn    = each.value.arn
}

resource "aws_lambda_permission" "budget_stop" {
  count         = local.live ? 1 : 0
  statement_id  = "AllowProjectBudgetStop"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.handler["expire"].function_name
  principal     = "sns.amazonaws.com"
  source_arn    = aws_sns_topic.budget_stop.arn
}

resource "aws_sns_topic_subscription" "budget_stop" {
  count     = local.live ? 1 : 0
  topic_arn = aws_sns_topic.budget_stop.arn
  protocol  = "lambda"
  endpoint  = aws_lambda_function.handler["expire"].arn

  depends_on = [aws_lambda_permission.budget_stop]
}
