# SSP Defense v6.0 (Zero Trust Edition)

This repository contains the Terraform configuration and Workflow definitions for **SSP Defense v6.0**, a robust, zero-trust infrastructure on Google Cloud Platform.

## 🌟 Key Features

### 1. Zero Trust Security (Separation of Duties)
- **Split Identities:** Replaces the single "God-mode" Service Account with two distinct identities:
    - **Dispatcher (`ssp-dispatcher-sa`)**: Can ONLY enqueue tasks and trigger workflows.
    - **Worker (`ssp-worker-sa`)**: Can ONLY access Storage, AI Platform, and Firestore.
- **VPC Service Controls:** Explicit Ingress Rules allow the Dispatcher to trigger the Worker, maintaining a secure perimeter.

### 2. Reliable Alerting
- **Fixed Math:** Uses `ALIGN_SUM` for Cloud Monitoring alerts to ensure critical failures (Task > 5 errors) are accurately detected.

### 3. Self-Healing Operations
- **Zombie Task Cleanup:** The Dispatcher workflow includes logic to identify and handle stale "PROCESSING" tasks ("Dead Letter" logic).

### 4. Cost Control
- **Budget Alerts:** A strict budget of **$20 USD** is enforced, with email alerts triggered at 50%, 90%, and 100% consumption.

---

## 📂 Repository Structure

```text
ssp-defense-v6/
├── main.tf          # Core resources (SAs, IAM, Alerting, Storage)
├── security.tf      # VPC Service Controls & Ingress Policies
├── dr.tf            # Disaster Recovery (Secondary Region) resources
├── budget.tf        # Billing Budget & Threshold Rules
├── variables.tf     # Input variable definitions
├── dispatcher.yaml  # Workflow definition for the Orchestrator
└── worker.yaml      # Workflow definition for the Worker
```

---

## 🚀 Deployment Guide

### Prerequisites
1.  **Terraform:** v1.0+ installed.
2.  **GCP Project:** An active Google Cloud Project.
3.  **Billing Account:** You must have the Billing Account ID available for budget creation.
4.  **Access Policy:** Organization-level Access Policy ID for VPC Service Controls (optional - only if project is in an organization).

### 1. Pre-Deployment Setup

Before running Terraform, ensure your project is properly configured:

```bash
# Authenticate with GCP
gcloud auth login
gcloud auth application-default login

# Set your project
gcloud config set project YOUR_PROJECT_ID

# Link billing account to project (required)
gcloud billing projects link YOUR_PROJECT_ID --billing-account=YOUR_BILLING_ACCOUNT_ID

# Enable required APIs that Terraform needs before it can enable others
gcloud services enable cloudresourcemanager.googleapis.com iam.googleapis.com --project=YOUR_PROJECT_ID

# (Optional) Set quota project for ADC - required if using budget.tf
gcloud auth application-default set-quota-project YOUR_PROJECT_ID
gcloud services enable billingbudgets.googleapis.com --project=YOUR_PROJECT_ID
```

### 2. Initialize Terraform
```bash
terraform init
```

### 3. Apply Configuration
Run `terraform apply` with the required variables. You can pass them inline or via a `terraform.tfvars` file.

**Required Variables:**
- `project_id`: Your GCP Project ID.
- `billing_account`: Your GCP Billing Account ID (Required for Budget).
- `access_policy_id`: Access Policy ID for VPC SC.
- `bucket_name`: Unique base name for the GCS bucket.
- `alert_email`: Email address for Ops alerts.

**Example Command:**
```bash
terraform apply \
  -var="project_id=my-gcp-project" \
  -var="billing_account=012345-6789AB-CDEF01" \
  -var="access_policy_id=123456789" \
  -var="bucket_name=ssp-data-store" \
  -var="alert_email=ops@example.com"
```

### 4. Verify Deployment
- Check **GCP Console > Workflows** to see `ssp-dispatcher-primary` and `ssp-worker-primary`.
- Check **GCP Console > Monitoring > Alerting** to see the "SSP Critical Failure Alert v6" policy.
- Check **GCP Console > Billing > Budgets** to confirm the $20 budget is active.

---

## ⚠️ Important Notes

### VPC Service Controls
- **Requires Organization:** `security.tf` configures VPC Service Controls which require the project to be part of a GCP Organization.
- **Projects without Organization:** If your project is standalone (not in an organization), rename or remove `security.tf`:
  ```bash
  mv security.tf security.tf.disabled
  ```
- The `access_policy_id` variable is optional and defaults to empty when VPC SC is disabled.

### Budget Configuration
- **ADC Quota Project:** The billing budget API requires a quota project when using Application Default Credentials.
- **If budget creation fails:** Either set the quota project (see Pre-Deployment Setup) or disable the budget:
  ```bash
  mv budget.tf budget.tf.disabled
  ```

### Other Notes
- **Placeholder Files:** `worker.yaml` is currently a skeletal placeholder and should be updated with actual business logic (e.g., Vertex AI calls).
- **Destructive Changes:** v6.0 introduces split Service Accounts. Applying this on top of v5.x will **destroy** the old Service Account and recreate bindings. Ensure no workflows are running during the apply.
- **API Propagation:** After enabling APIs, you may need to wait 1-2 minutes before Terraform can use them. If you encounter "API not enabled" errors, simply re-run `terraform apply`.
