# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

SSP Defense v6 is a GCP-native System Security Plan (SSP) generator using Terraform, GCP Workflows, and Vertex AI. It implements a zero-trust architecture with separation of duties between dispatcher and worker identities.

## Commands

### Pre-Deployment
```bash
gcloud auth login
gcloud auth application-default login
gcloud billing projects link <PROJECT_ID> --billing-account=<BILLING_ACCOUNT>
gcloud services enable cloudresourcemanager.googleapis.com iam.googleapis.com --project=<PROJECT_ID>
```

### Terraform
```bash
terraform init
terraform plan -var="project_id=..." -var="billing_account=..." -var="bucket_name=..." -var="alert_email=..."
terraform apply -var-file="terraform.tfvars"
```

### Testing SSP Generation
```bash
# Run CLI tool
python ssp_cli.py

# Or manually trigger workflows:
gcloud workflows run ssp-dispatcher-primary --project=PROJECT_ID --location=us-central1 \
  --data='{"controls":["control-id"],"concept":"System description"}'

gcloud workflows run ssp-worker-primary --project=PROJECT_ID --location=us-central1 \
  --data='{"control_id":"control-id"}'
```

## Architecture

### Zero-Trust Identity Model
- **Dispatcher SA (`ssp-dispatcher-sa`)**: Cloud Tasks enqueuer, Workflows invoker, Firestore access (for cleanup queries)
- **Worker SA (`ssp-worker-sa`)**: Vertex AI user, Firestore user, Storage admin, Cloud Run invoker

### Worker Workflow State Machine (worker.yaml)
Six-phase resumable state machine:
1. **INITIALIZED/PENDING** → Phase 1: Generate qualification questions via Gemini
2. **AWAITING_QUALIFICATION** → Phase 2: Validate user answers (requires `classification_level`, `project_name`)
3. **QUALIFIED** → Phase 3: Research with Google Search grounding + template fetch from ASD
4. **RESEARCHED** → Phase 4: Section-by-section drafting with dual review (factual + quality checks)
5. **DRAFTED** → Phase 5: Format validation against ASD template
6. **COMPLETED** → Phase 6: Upload to GCS, mark complete

### Key Components
| Component | Purpose |
|-----------|---------|
| `dispatcher.yaml` | Orchestrates batch control processing, creates Firestore docs, enqueues Cloud Tasks |
| `worker.yaml` | Multi-phase SSP generation with Vertex AI, includes `sub_dual_review` subworkflow |
| `ssp_fact_checker/` | Cloud Function validating SSP content against Terraform-injected truth values |
| `ssp_cli.py` | Interactive CLI for testing the full generation flow |

### Workflow Expression Escaping
- Terraform variables: `${bucket}` (single `$`)
- Runtime expressions: `$${sys.get_env(...)}` (double `$$` to escape Terraform)

## Required Variables
| Variable | Description |
|----------|-------------|
| `project_id` | GCP project ID |
| `billing_account` | Billing account ID (format: 012345-6789AB-CDEF01) |
| `bucket_name` | Base name for GCS bucket |
| `alert_email` | Email for ops notifications |
| `model_id` | Vertex AI model (default: `gemini-2.0-flash`) |
| `template_url` | ASD SSP template URL |

## Known Issues
- **Cloud Tasks OIDC auth**: May return 401 when dispatcher creates tasks for worker. Workaround: trigger worker manually via `gcloud workflows run`
- **VPC SC**: Requires GCP Organization. Disable with `mv security.tf security.tf.disabled`
- **Budget API**: Requires quota project setup. Disable with `mv budget.tf budget.tf.disabled`

## Firestore Document Schema
Collection: `ssp_controls/{control_id}`
```
status: string (PENDING|AWAITING_QUALIFICATION|QUALIFIED|RESEARCHED|DRAFTED|COMPLETED)
concept: string
qualification_questions: string (JSON array)
qualification_answers: map {classification_level, project_name, inherited_controls}
research_context: string
source_metadata: string (JSON citations)
full_document: string (Markdown SSP)
template_uploaded: boolean
```
