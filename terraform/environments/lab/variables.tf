variable "region" {
  type    = string
  default = "us-east-1"
}

variable "name" {
  description = "Prefix for every resource. Lab tooling refuses to act on clusters not named this."
  type        = string
  default     = "gpu-lab"
}

variable "owner" {
  type    = string
  default = "lee"
}

variable "expires_at" {
  description = "RFC3339 UTC timestamp after which the reaper deletes node groups + cluster. Set by scripts/up.sh."
  type        = string
  validation {
    condition     = can(regex("^\\d{4}-\\d{2}-\\d{2}T\\d{2}:\\d{2}:\\d{2}Z$", var.expires_at))
    error_message = "expires_at must look like 2026-12-02T06:00:00Z."
  }
}

variable "admin_cidrs" {
  description = "CIDRs allowed to reach the public EKS API endpoint (your IP /32)."
  type        = list(string)
}

variable "vpc_cidr" {
  type    = string
  default = "10.42.0.0/16" # distinct from other projects' ranges
}

variable "kubernetes_version" {
  type    = string
  default = "1.35"
}

variable "worker_instance_type" {
  type    = string
  default = "t3.large"
}

variable "worker_count" {
  type    = number
  default = 2
}

variable "capacity_type" {
  description = "ON_DEMAND (default, no interruptions mid-incident) or SPOT."
  type        = string
  default     = "ON_DEMAND"
}

variable "enable_audit_logs" {
  type    = bool
  default = false
}

variable "budget_email" {
  description = "E-mail for AWS Budget alerts. Empty = no budget created. Keep it in terraform.tfvars (gitignored)."
  type        = string
  default     = ""
}

variable "budget_limit_usd" {
  type    = number
  default = 20
}

variable "reaper_dry_run" {
  type    = bool
  default = false
}
