resource "aws_s3_bucket" "artifacts" {
  bucket        = "${local.name}-${local.account}-${local.region}"
  force_destroy = false
}

resource "aws_s3_bucket_public_access_block" "artifacts" {
  bucket                  = aws_s3_bucket.artifacts.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "artifacts" {
  bucket = aws_s3_bucket.artifacts.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "artifacts" {
  bucket = aws_s3_bucket.artifacts.id
  dynamic "rule" {
    for_each = toset([
      "events/", "quarantine/", "aws/lambda/", "control/ticks/", "control/publishes/", "control/replay/"
    ])
    content {
      id     = replace(trimsuffix(rule.value, "/"), "/", "-")
      status = "Enabled"
      filter {
        prefix = rule.value
      }
      expiration {
        days = 14
      }
      abort_incomplete_multipart_upload {
        days_after_initiation = 1
      }
    }
  }
}

resource "aws_s3_bucket_policy" "artifacts" {
  bucket = aws_s3_bucket.artifacts.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource  = [aws_s3_bucket.artifacts.arn, "${aws_s3_bucket.artifacts.arn}/*"]
      Condition = {
        Bool = { "aws:SecureTransport" = "false", "aws:PrincipalIsAWSService" = "false" }
      }
    }]
  })
  depends_on = [aws_s3_bucket_public_access_block.artifacts]
}

resource "aws_sns_topic" "budget_stop" {
  name = "${local.name}-budget-stop"
}

resource "aws_sns_topic_policy" "budget_stop" {
  arn = aws_sns_topic.budget_stop.arn
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect    = "Allow"
        Principal = { AWS = "arn:${local.partition}:iam::${local.account}:root" }
        Action    = ["SNS:GetTopicAttributes", "SNS:SetTopicAttributes", "SNS:DeleteTopic", "SNS:Subscribe", "SNS:ListSubscriptionsByTopic"]
        Resource  = aws_sns_topic.budget_stop.arn
      },
      {
        Effect    = "Allow"
        Principal = { Service = "budgets.amazonaws.com" }
        Action    = "SNS:Publish"
        Resource  = aws_sns_topic.budget_stop.arn
        Condition = {
          StringEquals = { "aws:SourceAccount" = local.account }
          ArnLike      = { "aws:SourceArn" = "arn:${local.partition}:budgets::${local.account}:budget/*" }
        }
      }
    ]
  })
}

resource "aws_budgets_budget" "project" {
  count        = var.budget_tag_active ? 1 : 0
  name         = local.name
  budget_type  = "COST"
  limit_amount = "20"
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  cost_filter {
    name   = "TagKeyValue"
    values = ["user:Project$oss-sentinel-cloud"]
  }

  cost_types {
    include_credit = false
    include_refund = false
  }

  dynamic "notification" {
    for_each = { five = [5, "ACTUAL"], ten = [10, "ACTUAL"], fifteen = [15, "ACTUAL"], forecast = [15, "FORECASTED"] }
    content {
      comparison_operator        = "GREATER_THAN"
      threshold                  = tonumber(notification.value[0])
      threshold_type             = "ABSOLUTE_VALUE"
      notification_type          = notification.value[1]
      subscriber_email_addresses = [var.budget_email]
      subscriber_sns_topic_arns  = notification.key == "fifteen" ? [aws_sns_topic.budget_stop.arn] : []
    }
  }

  depends_on = [aws_sns_topic_policy.budget_stop]
}

output "artifact_bucket" {
  value = aws_s3_bucket.artifacts.id
}

output "stream_name" {
  value = local.live ? aws_kinesis_stream.live[0].name : null
}
