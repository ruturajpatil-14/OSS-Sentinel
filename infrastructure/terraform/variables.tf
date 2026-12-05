variable "region" {
  type    = string
  default = "us-east-1"
}

variable "environment" {
  type    = string
  default = "dev"
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{0,10}$", var.environment))
    error_message = "Use a short lowercase environment name."
  }
}

variable "certificate_arn" {
  type        = string
  description = "ACM certificate in the deployment region for the API hostname."
}

variable "api_hostname" {
  type        = string
  description = "DNS hostname with an externally managed alias to the application load balancer."
}

variable "db_url_secret_arn" {
  type        = string
  description = "ARN of a secret containing a TLS-enabled SQLAlchemy URL for the restricted application role."
}

variable "image_uri" {
  type        = string
  description = "Backend image by digest. Leave empty to provision the ECR repositories before first image promotion."
  default     = ""
  validation {
    condition     = var.image_uri == "" || can(regex("@sha256:[0-9a-f]{64}$", var.image_uri))
    error_message = "Use an immutable image digest."
  }
}

variable "alert_email" {
  type        = string
  description = "Operations email address for budget and CloudWatch alerts."
}

variable "budget_usd" {
  type    = number
  default = 75
}

variable "postgres_version" {
  type    = string
  default = "16.14"
}

variable "protect_database" {
  type    = bool
  default = true
}

variable "bedrock_model_arn" {
  type    = string
  default = ""
}

variable "collection_schedule" {
  type        = string
  description = "Optional EventBridge rule expression. Enable after verifying source and target permissions."
  default     = ""
}

variable "package_names" {
  type    = list(string)
  default = ["express", "react", "lodash", "semver"]
}

variable "db_migration_secret_arn" {
  type        = string
  description = "ARN of an operator-managed secret containing the migration role's TLS-enabled SQLAlchemy URL."
}

variable "enable_services" {
  type        = bool
  description = "Start services after one-shot migration and restricted role grants succeed."
  default     = false
}

variable "bedrock_model_id" {
  type        = string
  description = "Optional Bedrock model ID. Configure the corresponding invocation ARN before enabling."
  default     = ""

  validation {
    condition     = var.bedrock_model_id == "" || var.bedrock_model_arn != ""
    error_message = "Supply a scoped Bedrock invocation ARN when a model ID is configured."
  }
}
