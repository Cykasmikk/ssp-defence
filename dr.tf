resource "google_cloud_tasks_queue" "dr_queue" {
  name     = "ssp-queue-dr-v2"
  location = var.dr_region
  rate_limits { max_dispatches_per_second = 1 }
}

resource "google_workflows_workflow" "worker_dr" {
  name                = "ssp-worker-dr"
  region              = var.dr_region
  deletion_protection = false
  service_account     = google_service_account.sa_worker.id # Worker SA
  source_contents     = templatefile("${path.module}/worker.yaml", {
    bucket       = google_storage_bucket.ssp_bucket.name
    template_url = var.template_url
    model_id     = var.model_id
  })
}

resource "google_workflows_workflow" "dispatcher_dr" {
  name                = "ssp-dispatcher-dr"
  region              = var.dr_region
  deletion_protection = false
  service_account     = google_service_account.sa_dispatcher.id # Dispatcher SA
  source_contents     = templatefile("${path.module}/dispatcher.yaml", {
    project = var.project_id,
    region  = var.dr_region,
    queue   = google_cloud_tasks_queue.dr_queue.name,
    worker  = google_workflows_workflow.worker_dr.id,
    oidc_sa_email = google_service_account.sa_dispatcher.email
  })
}
