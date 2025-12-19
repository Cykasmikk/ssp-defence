variable "project_id" {
  description = "The GCP project ID"
  type        = string
}

variable "primary_region" {
  description = "Primary GCP region for resources"
  type        = string
  default     = "us-central1"
}

variable "access_policy_id" {
  description = "The Access Policy ID for VPC Service Controls (optional - requires org)"
  type        = string
  default     = ""
}

variable "bucket_name" {
  description = "Base name for the storage bucket"
  type        = string
}

variable "gemini_qpm" {
  description = "Queries per minute limit for Gemini"
  type        = number
  default     = 60
}

variable "dr_region" {
  description = "Disaster Recovery region"
  type        = string
  default     = "us-east1"
}

variable "alert_email" {
  description = "Email address for alerting notifications"
  type        = string
}

variable "billing_account" {
  description = "The Billing Account ID to associate the budget with"
  type        = string
}
