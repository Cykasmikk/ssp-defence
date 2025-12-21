provider "google" {
  project = var.project_id
  region  = var.primary_region
}

data "google_project" "project" {
  project_id = var.project_id
}

# 1. Enable APIs
resource "google_project_service" "apis" {
  for_each = toset([
    "workflows.googleapis.com", "workflowexecutions.googleapis.com",
    "cloudtasks.googleapis.com", "aiplatform.googleapis.com",
    "storage.googleapis.com", "firestore.googleapis.com", 
    "accesscontextmanager.googleapis.com", "monitoring.googleapis.com"
  ])
  service = each.key
  disable_on_destroy = false
}

# 2. SEPARATION OF DUTIES (v6)
# Identity 1: The Orchestrator (Can queue tasks, can trigger workflows)
resource "google_service_account" "sa_dispatcher" {
  account_id   = "ssp-dispatcher-sa"
  display_name = "SSP Dispatcher Identity"
}

# Identity 2: The Worker (Can read data, can call AI, can write storage)
resource "google_service_account" "sa_worker" {
  account_id   = "ssp-worker-sa"
  display_name = "SSP Worker Identity"
}

# 3. IAM Grants (Scoped)
# Dispatcher needs to enqueue tasks and invoke workflows (via Cloud Tasks)
resource "google_project_iam_member" "dispatcher_perms" {
  for_each = toset(["roles/cloudtasks.enqueuer", "roles/workflows.invoker"])
  project  = var.project_id
  role     = each.key
  member   = "serviceAccount:${google_service_account.sa_dispatcher.email}"
}

# Worker needs access to AI, DB, and Logging
resource "google_project_iam_member" "worker_perms" {
  for_each = toset(["roles/aiplatform.user", "roles/datastore.user", "roles/logging.logWriter"])
  project  = var.project_id
  role     = each.key
  member   = "serviceAccount:${google_service_account.sa_worker.email}"
}

resource "google_storage_bucket_iam_member" "storage" {
  bucket = google_storage_bucket.ssp_bucket.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.sa_worker.email}"
}

# 4. Storage & DB
resource "google_firestore_database" "db" {
  name        = "(default)"
  location_id = var.primary_region
  type        = "FIRESTORE_NATIVE"
}

resource "google_storage_bucket" "ssp_bucket" {
  name          = "${var.bucket_name}-${random_id.suffix.hex}"
  location      = "US"
  force_destroy = true
  uniform_bucket_level_access = true
  versioning { enabled = true }
}
resource "random_id" "suffix" { byte_length = 4 }

# 5. Primary Queue
resource "google_cloud_tasks_queue" "primary_queue" {
  name     = "ssp-queue-primary"
  location = var.primary_region
  rate_limits { 
    max_dispatches_per_second = var.gemini_qpm / 60 
    max_concurrent_dispatches = 20
  }
  retry_config { 
    max_attempts = 10 
    min_backoff  = "1s"
    max_backoff  = "60s"
  }
}

# 6. Workflows (Updated SAs)
resource "google_workflows_workflow" "worker_primary" {
  name                = "ssp-worker-primary"
  region              = var.primary_region
  deletion_protection = false
  service_account     = google_service_account.sa_worker.id # Runs as Worker
  source_contents     = templatefile("${path.module}/worker.yaml", {
    bucket       = google_storage_bucket.ssp_bucket.name
    template_url = var.template_url
    model_id     = var.model_id
  })
}

resource "google_workflows_workflow" "dispatcher_primary" {
  name                = "ssp-dispatcher-primary"
  region              = var.primary_region
  deletion_protection = false
  service_account     = google_service_account.sa_dispatcher.id # Runs as Dispatcher
  source_contents     = templatefile("${path.module}/dispatcher.yaml", {
    project = var.project_id,
    region  = var.primary_region,
    queue   = google_cloud_tasks_queue.primary_queue.name,
    worker  = google_workflows_workflow.worker_primary.name,
    # Injecting the Dispatcher Email for OIDC Token generation
    oidc_sa_email = google_service_account.sa_dispatcher.email
  })
}

# 7. ALERTING FIX v6 (Math Corrected)
resource "google_monitoring_alert_policy" "dlq_alert" {
  display_name = "SSP Critical Failure Alert v6"
  combiner     = "OR"
  conditions {
    display_name = "Tasks Failed > 5 Total"
    condition_threshold {
      filter     = "resource.type=\"cloud_tasks_queue\" AND metric.type=\"cloudtasks.googleapis.com/queue/task_attempt_count\" AND metric.label.response_code!=\"OK\" AND resource.label.queue_id=\"${google_cloud_tasks_queue.primary_queue.name}\""
      comparison = "COMPARISON_GT"
      threshold_value = 5
      duration   = "60s"
      aggregations {
        alignment_period   = "60s"
        per_series_aligner = "ALIGN_SUM" # FIX: Sums total errors (was ALIGN_RATE)
      }
    }
  }
  notification_channels = [google_monitoring_notification_channel.email.id]
}

resource "google_monitoring_notification_channel" "email" {
  display_name = "Ops Team"
  type         = "email"
  labels = { email_address = var.alert_email }
}
