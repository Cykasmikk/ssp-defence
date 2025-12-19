# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

SSP Defense v6.0 is a zero-trust GCP infrastructure defined in Terraform. It implements a separation-of-duties security model using two distinct service accounts to prevent single-identity privilege escalation.

## Commands

### Pre-Deployment (Required)
```bash
# Authenticate
gcloud auth login
gcloud auth application-default login

# Link billing to project
gcloud billing projects link <PROJECT_ID> --billing-account=<BILLING_ACCOUNT>

# Enable base APIs (required before Terraform can run)
gcloud services enable cloudresourcemanager.googleapis.com iam.googleapis.com --project=<PROJECT_ID>

# (Optional) For budget.tf - set quota project
gcloud auth application-default set-quota-project <PROJECT_ID>
gcloud services enable billingbudgets.googleapis.com --project=<PROJECT_ID>
```

### Terraform
```bash
terraform init
terraform validate
terraform plan -var="project_id=..." -var="billing_account=..." -var="bucket_name=..." -var="alert_email=..."
terraform apply -var-file="terraform.tfvars"
terraform fmt
```

## Architecture

### Zero Trust Identity Model
- **Dispatcher (`ssp-dispatcher-sa`)**: Orchestration identity with permissions ONLY for Cloud Tasks enqueueing and Workflow invocation
- **Worker (`ssp-worker-sa`)**: Execution identity with permissions ONLY for AI Platform, Firestore, and Storage access

### File Structure
| File | Purpose |
|------|---------|
| `main.tf` | Core resources: service accounts, IAM, Cloud Tasks queue, Workflows, monitoring alerts |
| `security.tf` | VPC Service Controls perimeter (optional - requires GCP Organization) |
| `dr.tf` | Disaster recovery region resources (secondary queue and workflows) |
| `budget.tf` | Billing budget $20 USD (optional - requires ADC quota project setup) |
| `dispatcher.yaml` | Workflow template for task orchestration, includes zombie task cleanup logic |
| `worker.yaml` | Workflow template placeholder for AI/storage operations |

### Workflow Execution Flow
1. Dispatcher workflow receives control IDs as input
2. Runs cleanup query to identify stale "PROCESSING" tasks (self-healing)
3. Initializes Firestore documents for each control with "PENDING" status
4. Enqueues Cloud Tasks that invoke the Worker workflow via OIDC authentication
5. Worker workflow (placeholder) would call Vertex AI and write results to Storage/Firestore

### VPC Service Controls
The perimeter restricts access to Storage, AI Platform, Workflows, Firestore, and Cloud Tasks. An explicit ingress policy allows the Dispatcher SA to invoke workflow executions.

## Required Variables
- `project_id`: GCP project ID
- `billing_account`: GCP Billing Account ID (format: 012345-6789AB-CDEF01)
- `bucket_name`: Base name for GCS bucket (random suffix added automatically)
- `alert_email`: Email for ops notifications
- `access_policy_id`: Organization Access Policy ID (optional, defaults to empty)

## Notes
- `worker.yaml` is a skeletal placeholder requiring business logic implementation
- Applying v6.0 over v5.x destroys old service accounts - ensure no active workflows during migration
- **VPC SC**: Disable `security.tf` if project is not in a GCP Organization (`mv security.tf security.tf.disabled`)
- **Budget**: Disable `budget.tf` if ADC quota project issues occur (`mv budget.tf budget.tf.disabled`)
- **API Propagation**: Re-run `terraform apply` if you encounter "API not enabled" errors after initial run
