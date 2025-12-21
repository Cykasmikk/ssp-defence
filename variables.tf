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

variable "template_url" {
  description = "URL for the ASD SSP Template"
  type        = string
  default     = "https://www.cyber.gov.au/sites/default/files/2023-03/PROTECTED_System_Security_Plan_Template.docx"
}

variable "model_id" {
  description = "Vertex AI Model ID"
  type        = string
  default     = "gemini-3.0-pro-002"
}
