resource "aws_sns_topic" "operations" { name = "${local.name}-operations" }

resource "aws_sns_topic_subscription" "email" {
  topic_arn = aws_sns_topic.operations.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

resource "aws_budgets_budget" "monthly" {
  name         = "${local.name}-monthly"
  budget_type  = "COST"
  limit_amount = tostring(var.budget_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"
  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 80
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = [var.alert_email]
  }
}

resource "aws_cloudwatch_metric_alarm" "api_errors" {
  alarm_name          = "${local.name}-api-5xx"
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = 10
  evaluation_periods  = 2
  metric_name         = "HTTPCode_Target_5XX_Count"
  namespace           = "AWS/ApplicationELB"
  period              = 300
  statistic           = "Sum"
  dimensions          = { LoadBalancer = aws_lb.app.arn_suffix }
  alarm_actions       = [aws_sns_topic.operations.arn]
  treat_missing_data  = "notBreaching"
}

output "frontend_bucket" { value = aws_s3_bucket.storage["web"].id }
output "lake_bucket" { value = aws_s3_bucket.storage["lake"].id }
output "dashboard_hostname" { value = aws_cloudfront_distribution.web.domain_name }
output "api_load_balancer" { value = aws_lb.app.dns_name }
output "database_endpoint" { value = aws_db_instance.postgres.endpoint }
output "database_owner_secret" { value = aws_db_instance.postgres.master_user_secret[0].secret_arn }
output "backend_ecr" { value = aws_ecr_repository.images["backend"].repository_url }
output "spark_application" { value = aws_emrserverless_application.spark.id }
output "spark_role" { value = aws_iam_role.spark.arn }
output "stream_name" { value = aws_kinesis_stream.observations.name }
