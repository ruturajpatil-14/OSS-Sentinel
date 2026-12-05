resource "aws_s3_bucket" "storage" {
  for_each = toset(["lake", "web"])
  bucket   = "${local.name}-${local.id}-${var.region}-${each.key}"
}

resource "aws_s3_bucket_public_access_block" "storage" {
  for_each                = aws_s3_bucket.storage
  bucket                  = each.value.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_versioning" "storage" {
  for_each = aws_s3_bucket.storage
  bucket   = each.value.id
  versioning_configuration { status = "Enabled" }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "storage" {
  for_each = aws_s3_bucket.storage
  bucket   = each.value.id
  rule {
    apply_server_side_encryption_by_default { sse_algorithm = "AES256" }
  }
}

resource "aws_kinesis_stream" "observations" {
  name             = "${local.name}-observations"
  shard_count      = 1
  retention_period = 24
  encryption_type  = "KMS"
  kms_key_id       = "alias/aws/kinesis"
}

resource "aws_db_subnet_group" "main" {
  name       = local.name
  subnet_ids = aws_subnet.private[*].id
}

resource "aws_db_parameter_group" "postgres" {
  name   = "${local.name}-pg16"
  family = "postgres16"
  parameter {
    name  = "rds.force_ssl"
    value = "1"
  }
}

resource "aws_db_instance" "postgres" {
  identifier                  = local.name
  engine                      = "postgres"
  engine_version              = var.postgres_version
  instance_class              = "db.t4g.micro"
  allocated_storage           = 20
  max_allocated_storage       = 80
  storage_type                = "gp3"
  storage_encrypted           = true
  db_name                     = "sentinel"
  username                    = "sentinel_owner"
  manage_master_user_password = true
  publicly_accessible         = false
  vpc_security_group_ids      = [aws_security_group.db.id]
  db_subnet_group_name        = aws_db_subnet_group.main.name
  parameter_group_name        = aws_db_parameter_group.postgres.name
  backup_retention_period     = 7
  auto_minor_version_upgrade  = true
  deletion_protection         = var.protect_database
  skip_final_snapshot         = false
  final_snapshot_identifier   = "${local.name}-final"
}

resource "aws_emrserverless_application" "spark" {
  name          = "${local.name}-spark"
  release_label = "emr-spark-8.2.0"
  type          = "SPARK"
  architecture  = "ARM64"
  auto_start_configuration { enabled = true }
  auto_stop_configuration {
    enabled              = true
    idle_timeout_minutes = 5
  }
  maximum_capacity {
    cpu    = "16 vCPU"
    memory = "64 GB"
    disk   = "100 GB"
  }
}

resource "aws_iam_role" "spark" {
  name = "${local.name}-spark"
  assume_role_policy = jsonencode({
    Version = "2012-10-17",
    Statement = [{
      Effect    = "Allow", Action = "sts:AssumeRole",
      Principal = { Service = "emr-serverless.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy" "spark" {
  role = aws_iam_role.spark.id
  policy = jsonencode({
    Version = "2012-10-17",
    Statement = [
      { Effect = "Allow", Action = ["s3:ListBucket"], Resource = aws_s3_bucket.storage["lake"].arn },
      { Effect = "Allow", Action = ["s3:GetObject"], Resource = [
        "${aws_s3_bucket.storage["lake"].arn}/jobs/*", "${aws_s3_bucket.storage["lake"].arn}/events/*"
      ] },
      { Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"], Resource = [
        "${aws_s3_bucket.storage["lake"].arn}/delta/*", "${aws_s3_bucket.storage["lake"].arn}/emr-logs/*"
      ] }
    ]
  })
}
