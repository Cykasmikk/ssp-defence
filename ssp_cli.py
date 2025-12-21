#!/usr/bin/env python3
"""
SSP Generator CLI - Quick & Dirty testing tool
Usage: python ssp_cli.py
"""

import subprocess
import json
import time
import sys

PROJECT_ID = "ssp-test-481705"
REGION = "us-central1"
DISPATCHER_WORKFLOW = "ssp-dispatcher-primary"
WORKER_WORKFLOW = "ssp-worker-primary"
BUCKET = None  # Will be discovered from terraform output


def run_cmd(cmd, capture=True):
    """Run a shell command and return output."""
    result = subprocess.run(cmd, shell=True, capture_output=capture, text=True)
    if result.returncode != 0 and capture:
        print(f"Error: {result.stderr}")
    return result.stdout.strip() if capture else None


def get_bucket_name():
    """Get the bucket name from GCS."""
    output = run_cmd(f"gcloud storage buckets list --project={PROJECT_ID} --format='value(name)' | grep ssp-data")
    return output.split('\n')[0] if output else None


def start_ssp(control_id: str, concept: str):
    """Trigger the dispatcher workflow to start SSP generation."""
    print(f"\n🚀 Starting SSP generation for: {control_id}")

    payload = json.dumps({"controls": [control_id], "concept": concept})
    cmd = f"""gcloud workflows run {DISPATCHER_WORKFLOW} \
        --project={PROJECT_ID} \
        --location={REGION} \
        --data='{payload}' \
        --format='value(result)'"""

    result = run_cmd(cmd)
    print(f"✅ Dispatcher triggered: {result}")
    return True


def get_status(control_id: str):
    """Get current status from Firestore."""
    cmd = f"""gcloud firestore documents get \
        projects/{PROJECT_ID}/databases/'(default)'/documents/ssp_controls/{control_id} \
        --format=json 2>/dev/null"""

    output = run_cmd(cmd)
    if not output:
        return None, None

    try:
        doc = json.loads(output)
        fields = doc.get('fields', {})
        status = fields.get('status', {}).get('stringValue', 'UNKNOWN')
        return status, fields
    except json.JSONDecodeError:
        return None, None


def get_questions(fields: dict):
    """Extract qualification questions from Firestore fields."""
    q_str = fields.get('qualification_questions', {}).get('stringValue', '')
    if not q_str:
        return []
    try:
        return json.loads(q_str)
    except json.JSONDecodeError:
        print(f"Warning: Could not parse questions: {q_str[:100]}...")
        return []


def submit_answers(control_id: str, answers: dict):
    """Update Firestore with qualification answers."""
    print("\n📝 Submitting answers to Firestore...")

    # Build the answers as Firestore map format
    answer_fields = {}
    for key, value in answers.items():
        if isinstance(value, bool):
            answer_fields[key] = {"booleanValue": value}
        else:
            answer_fields[key] = {"stringValue": str(value)}

    # Create the update payload
    update_data = {
        "fields": {
            "qualification_answers": {
                "mapValue": {
                    "fields": answer_fields
                }
            }
        }
    }

    # Write to temp file and use gcloud
    with open('/tmp/answers.json', 'w') as f:
        json.dump(update_data, f)

    cmd = f"""gcloud firestore documents update \
        projects/{PROJECT_ID}/databases/'(default)'/documents/ssp_controls/{control_id} \
        --update-mask='qualification_answers' \
        --document-data-file=/tmp/answers.json \
        --project={PROJECT_ID} 2>&1"""

    result = run_cmd(cmd)
    print(f"✅ Answers submitted")
    return True


def trigger_worker(control_id: str):
    """Manually trigger the worker workflow to continue processing."""
    print("\n⚙️  Triggering worker to continue...")

    payload = json.dumps({"control_id": control_id})
    cmd = f"""gcloud workflows run {WORKER_WORKFLOW} \
        --project={PROJECT_ID} \
        --location={REGION} \
        --data='{payload}' \
        --format='value(result)'"""

    result = run_cmd(cmd)
    print(f"Worker result: {result}")
    return result


def download_ssp(control_id: str, bucket: str):
    """Download the generated SSP from GCS."""
    print("\n📥 Downloading generated SSP...")

    local_path = f"./{control_id}_SSP.md"
    cmd = f"gcloud storage cp gs://{bucket}/{control_id}_Submitted_SSP.md {local_path} 2>&1"

    result = run_cmd(cmd)
    if "Completed" in result or "copied" in result.lower():
        print(f"✅ SSP downloaded to: {local_path}")
        return local_path
    else:
        print(f"❌ Download failed: {result}")
        return None


def poll_status(control_id: str, target_status: str, timeout: int = 300):
    """Poll Firestore until target status is reached."""
    print(f"\n⏳ Waiting for status: {target_status}...")
    start = time.time()

    while time.time() - start < timeout:
        status, fields = get_status(control_id)
        if status:
            print(f"   Current status: {status}")
            if status == target_status:
                return status, fields
            if status == "COMPLETED":
                return status, fields
            if "Error" in status:
                print(f"❌ Error detected: {status}")
                return status, fields
        time.sleep(5)

    print(f"❌ Timeout waiting for {target_status}")
    return None, None


def interactive_answers(questions: list) -> dict:
    """Interactively collect answers from user."""
    print("\n" + "="*60)
    print("📋 QUALIFICATION QUESTIONS")
    print("="*60)

    answers = {}

    for i, q in enumerate(questions, 1):
        q_text = q.get('text', q.get('question', str(q)))
        q_type = q.get('type', 'text')
        required = q.get('required', False)
        options = q.get('options', [])

        print(f"\n{i}. {q_text}")
        if required:
            print("   (Required)")
        if options:
            print(f"   Options: {', '.join(options)}")

        while True:
            answer = input("   → ").strip()
            if answer or not required:
                break
            print("   This field is required. Please provide an answer.")

        # Determine key name from question
        key = q.get('key', q_text.lower().replace(' ', '_').replace('?', '')[:30])

        # Handle boolean answers
        if q_type == 'boolean' or answer.lower() in ['yes', 'no', 'true', 'false']:
            answers[key] = answer.lower() in ['yes', 'true']
        else:
            answers[key] = answer

    # Ensure mandatory fields have proper keys
    key_mapping = {
        'classification': 'classification_level',
        'project': 'project_name',
        'inherited': 'inherited_controls'
    }

    final_answers = {}
    for k, v in answers.items():
        mapped = False
        for short, full in key_mapping.items():
            if short in k.lower():
                final_answers[full] = v
                mapped = True
                break
        if not mapped:
            final_answers[k] = v

    return final_answers


def main():
    print("="*60)
    print("🛡️  SSP GENERATOR CLI")
    print("="*60)

    # Get bucket name
    global BUCKET
    BUCKET = get_bucket_name()
    if not BUCKET:
        print("❌ Could not find SSP bucket. Is the infrastructure deployed?")
        sys.exit(1)
    print(f"📦 Using bucket: {BUCKET}")

    # Get user input
    print("\n📝 Enter SSP details:")
    control_id = input("   Control ID (e.g., ssp-001): ").strip() or "ssp-001"
    print("\n   Describe your system (the 'concept'):")
    print("   (Enter a blank line to finish)")

    lines = []
    while True:
        line = input("   ")
        if not line:
            break
        lines.append(line)
    concept = ' '.join(lines) or "A cloud-based web application hosted on Google Cloud Platform"

    # Step 1: Start generation
    start_ssp(control_id, concept)

    # Step 2: Wait for questions
    status, fields = poll_status(control_id, "AWAITING_QUALIFICATION", timeout=120)

    if status != "AWAITING_QUALIFICATION":
        print(f"❌ Unexpected status: {status}")
        sys.exit(1)

    # Step 3: Get and answer questions
    questions = get_questions(fields)
    if not questions:
        print("⚠️  No questions found. Using default mandatory fields.")
        questions = [
            {"text": "What is the classification level?", "key": "classification_level", "required": True, "options": ["OFFICIAL", "PROTECTED", "SECRET"]},
            {"text": "What is the project name?", "key": "project_name", "required": True},
            {"text": "Does this system inherit controls from a parent system?", "key": "inherited_controls", "type": "boolean", "required": True}
        ]

    answers = interactive_answers(questions)
    print(f"\n📋 Collected answers: {json.dumps(answers, indent=2)}")

    # Step 4: Submit answers
    submit_answers(control_id, answers)

    # Step 5: Trigger worker to continue
    time.sleep(2)
    trigger_worker(control_id)

    # Step 6: Poll for completion
    print("\n⏳ SSP generation in progress (this may take several minutes)...")
    status, fields = poll_status(control_id, "COMPLETED", timeout=600)

    if status == "COMPLETED":
        print("\n✅ SSP GENERATION COMPLETE!")
        download_ssp(control_id, BUCKET)
    else:
        print(f"\n⚠️  Final status: {status}")
        if fields:
            print(f"   Full document available: {'full_document' in fields}")

    print("\n" + "="*60)
    print("Done!")


if __name__ == "__main__":
    main()
