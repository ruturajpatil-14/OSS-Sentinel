resource "aws_ecr_repository" "images" {
  for_each             = toset(["backend", "analytics"])
  name                 = "${local.name}/${each.key}"
  image_tag_mutability = "IMMUTABLE"
  image_scanning_configuration { scan_on_push = true }
  encryption_configuration { encryption_type = "AES256" }
}

resource "aws_cloudwatch_log_group" "app" {
  name              = "/ecs/${local.name}"
  retention_in_days = 30
}

resource "aws_ecs_cluster" "main" { name = local.name }

resource "aws_iam_role" "ecs" {
  for_each = toset(["execution", "task"])
  name     = "${local.name}-${each.key}"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17",
    Statement = [{ Effect = "Allow", Principal = { Service = "ecs-tasks.amazonaws.com" }, Action = "sts:AssumeRole" }]
  })
}

resource "aws_iam_role_policy_attachment" "ecs_execution" {
  role       = aws_iam_role.ecs["execution"].name
  policy_arn = "arn:${local.arn}:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

resource "aws_iam_role_policy" "ecs_secret" {
  role = aws_iam_role.ecs["execution"].id
  policy = jsonencode({
    Version   = "2012-10-17",
    Statement = [{ Effect = "Allow", Action = ["secretsmanager:GetSecretValue"], Resource = [var.db_url_secret_arn, var.db_migration_secret_arn] }]
  })
}

resource "aws_iam_role_policy" "app_runtime" {
  role = aws_iam_role.ecs["task"].id
  policy = jsonencode({
    Version = "2012-10-17",
    Statement = concat([
      { Effect = "Allow", Action = ["kinesis:DescribeStreamSummary", "kinesis:ListShards", "kinesis:GetShardIterator",
      "kinesis:GetRecords", "kinesis:PutRecord", "kinesis:PutRecords"], Resource = aws_kinesis_stream.observations.arn },
      { Effect = "Allow", Action = ["s3:PutObject"], Resource = "${aws_s3_bucket.storage["lake"].arn}/events/*" }
      ], var.bedrock_model_arn == "" ? [] : [{
        Effect = "Allow", Action = ["bedrock:InvokeModel"], Resource = var.bedrock_model_arn
    }])
  })
}

resource "aws_lb" "app" {
  name                       = local.name
  load_balancer_type         = "application"
  internal                   = false
  security_groups            = [aws_security_group.load_balancer.id]
  subnets                    = aws_subnet.public[*].id
  drop_invalid_header_fields = true
  idle_timeout               = 60
}

resource "aws_lb_target_group" "api" {
  name        = "${local.name}-api"
  protocol    = "HTTP"
  port        = 8000
  target_type = "ip"
  vpc_id      = aws_vpc.main.id
  health_check {
    path     = "/ready"
    matcher  = "200"
    interval = 20
  }
}

resource "aws_lb_listener" "https" {
  load_balancer_arn = aws_lb.app.arn
  protocol          = "HTTPS"
  port              = 443
  ssl_policy        = "ELBSecurityPolicy-TLS13-1-2-2021-06"
  certificate_arn   = var.certificate_arn
  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.api.arn
  }
}

locals {
  components = var.image_uri != "" ? toset(["api", "worker", "migrate", "collect"]) : toset([])
  commands = {
    api     = ["uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
    worker  = ["python", "-m", "backend.app.worker"]
    migrate = ["sh", "-c", "alembic upgrade head && python -m backend.app.cli checkpoint-init"]
    collect = concat(["python", "-m", "backend.app.cli", "ingest"], var.package_names)
  }
}

resource "aws_ecs_task_definition" "app" {
  for_each                 = local.components
  family                   = "${local.name}-${each.key}"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  execution_role_arn       = aws_iam_role.ecs["execution"].arn
  task_role_arn            = aws_iam_role.ecs["task"].arn
  cpu                      = 512
  memory                   = 1024
  container_definitions = jsonencode([{
    name         = each.key, image = var.image_uri, essential = true, command = local.commands[each.key],
    portMappings = each.key == "api" ? [{ containerPort = 8000, protocol = "tcp" }] : [],
    environment = [
      { name = "ALLOW_REGISTRATION", value = "false" },
      { name = "GRAPH_CHECKPOINTS", value = "true" },
      { name = "SENTINEL_RATE_LIMIT_STORE", value = "database" },
      { name = "FORWARDED_ALLOW_IPS", value = join(",", aws_subnet.public[*].cidr_block) },
      { name = "LLM_PROVIDER", value = var.bedrock_model_id == "" ? "" : "bedrock" },
      { name = "LLM_MODEL", value = var.bedrock_model_id },
      { name = "SENTINEL_LANDING_BUCKET", value = aws_s3_bucket.storage["lake"].id },
      { name = "AWS_REGION", value = var.region }
    ],
    secrets = [{ name = "DATABASE_URL", valueFrom = each.key == "migrate" ? var.db_migration_secret_arn : var.db_url_secret_arn }],
    logConfiguration = {
      logDriver = "awslogs",
      options   = { awslogs-group = aws_cloudwatch_log_group.app.name, awslogs-region = var.region, awslogs-stream-prefix = each.key }
    }
  }])
}

resource "aws_ecs_service" "api" {
  count                             = var.enable_services && contains(local.components, "api") ? 1 : 0
  name                              = "${local.name}-api"
  cluster                           = aws_ecs_cluster.main.id
  task_definition                   = aws_ecs_task_definition.app["api"].arn
  desired_count                     = 1
  launch_type                       = "FARGATE"
  health_check_grace_period_seconds = 45
  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }
  network_configuration {
    subnets          = aws_subnet.public[*].id
    assign_public_ip = true
    security_groups  = [aws_security_group.task.id]
  }
  load_balancer {
    target_group_arn = aws_lb_target_group.api.arn
    container_name   = "api"
    container_port   = 8000
  }
  depends_on = [aws_lb_listener.https]
}

resource "aws_ecs_service" "worker" {
  count           = var.enable_services && contains(local.components, "worker") ? 1 : 0
  name            = "${local.name}-worker"
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.app["worker"].arn
  desired_count   = 1
  launch_type     = "FARGATE"
  network_configuration {
    subnets          = aws_subnet.public[*].id
    assign_public_ip = true
    security_groups  = [aws_security_group.task.id]
  }
}

resource "aws_cloudwatch_event_rule" "collect" {
  count               = var.enable_services && var.collection_schedule != "" && contains(local.components, "collect") ? 1 : 0
  name                = "${local.name}-collect"
  schedule_expression = var.collection_schedule
}

resource "aws_iam_role" "eventbridge" {
  name = "${local.name}-events"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17",
    Statement = [{ Effect = "Allow", Principal = { Service = "events.amazonaws.com" }, Action = "sts:AssumeRole" }]
  })
}

resource "aws_iam_role_policy" "eventbridge" {
  count = length(aws_cloudwatch_event_rule.collect)
  role  = aws_iam_role.eventbridge.id
  policy = jsonencode({
    Version = "2012-10-17",
    Statement = [
      { Effect = "Allow", Action = "ecs:RunTask", Resource = aws_ecs_task_definition.app["collect"].arn,
      Condition = { ArnEquals = { "ecs:cluster" = aws_ecs_cluster.main.arn } } },
      { Effect = "Allow", Action = "iam:PassRole", Resource = [for role in aws_iam_role.ecs : role.arn],
      Condition = { StringEquals = { "iam:PassedToService" = "ecs-tasks.amazonaws.com" } } }
    ]
  })
}

resource "aws_cloudwatch_event_target" "collect" {
  count    = length(aws_cloudwatch_event_rule.collect)
  rule     = aws_cloudwatch_event_rule.collect[0].name
  arn      = aws_ecs_cluster.main.arn
  role_arn = aws_iam_role.eventbridge.arn
  ecs_target {
    task_definition_arn = aws_ecs_task_definition.app["collect"].arn
    launch_type         = "FARGATE"
    task_count          = 1
    network_configuration {
      assign_public_ip = true
      subnets          = aws_subnet.public[*].id
      security_groups  = [aws_security_group.task.id]
    }
  }
  depends_on = [aws_iam_role_policy.eventbridge]
}
