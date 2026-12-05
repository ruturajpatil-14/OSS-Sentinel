terraform {
  required_version = ">= 1.10, < 2.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "6.43.0"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "2.7.1"
    }
  }
}

provider "aws" {
  region = "us-east-1"
  default_tags {
    tags = { Project = "oss-sentinel-cloud", ManagedBy = "Terraform" }
  }
}

data "aws_caller_identity" "current" {}
data "aws_partition" "current" {}

variable "budget_email" {
  type        = string
  description = "Verified operator address for gross cost notifications."
  validation {
    condition     = can(regex("^[^@ ]+@[^@ ]+[.][^@ ]+$", var.budget_email))
    error_message = "Supply an operator email address."
  }
}

variable "live_session" {
  type = object({
    id            = string
    collect_until = string
    delete_after  = string
  })
  default = null
  validation {
    condition = var.live_session == null ? true : (
      can(regex("^[a-z0-9][a-z0-9-]{0,23}$", var.live_session.id)) &&
      can(formatdate("YYYY-MM-DD", var.live_session.collect_until)) &&
      can(formatdate("YYYY-MM-DD", var.live_session.delete_after))
    )
    error_message = "Use a slash-free session ID and RFC 3339 UTC timestamps."
  }
}

variable "budget_tag_active" {
  type        = bool
  default     = false
  description = "Set only after confirming the Project cost allocation tag is active in Billing."
}

locals {
  live        = var.live_session != null
  session     = local.live ? var.live_session : { id = "standby", collect_until = "", delete_after = "" }
  name        = "oss-sentinel-cloud"
  account     = data.aws_caller_identity.current.account_id
  partition   = data.aws_partition.current.partition
  region      = "us-east-1"
  stream_name = "${local.name}-${local.session.id}"
  stream_arn  = "arn:${local.partition}:kinesis:${local.region}:${local.account}:stream/${local.stream_name}"
  watchlist   = [["npm", "express"], ["npm", "react"], ["PyPI", "flask"], ["PyPI", "requests"]]
}

resource "terraform_data" "session" {
  count = local.live ? 1 : 0
  input = local.session

  lifecycle {
    precondition {
      condition     = var.budget_tag_active
      error_message = "Activate the Project cost allocation tag before enabling any live resources."
    }

    precondition {
      condition = (
        timecmp(local.session.collect_until, plantimestamp()) == 1 &&
        timecmp(local.session.delete_after, timeadd(plantimestamp(), "2h")) <= 0 &&
        timecmp(local.session.delete_after, timeadd(local.session.collect_until, "15m")) >= 0
      )
      error_message = "The live window must end within two hours and leave at least 15 minutes for draining."
    }
  }
}
