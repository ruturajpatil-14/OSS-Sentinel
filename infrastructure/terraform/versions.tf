terraform {
  required_version = ">= 1.10, < 2.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "6.43.0"
    }
  }
}

provider "aws" {
  region = var.region
  default_tags {
    tags = { Project = "OSS Sentinel", Environment = var.environment, ManagedBy = "Terraform" }
  }
}

data "aws_caller_identity" "current" {}
data "aws_availability_zones" "available" { state = "available" }
data "aws_partition" "current" {}

locals {
  name = "oss-sentinel-${var.environment}"
  zone = slice(data.aws_availability_zones.available.names, 0, 2)
  id   = data.aws_caller_identity.current.account_id
  arn  = data.aws_partition.current.partition
}
