import os
import json
import re
import functions_framework
from google.cloud import storage
import vertexai
from vertexai.generative_models import GenerativeModel
from pydantic import BaseModel
from typing import List, Dict, Any

# --- Configuration ---
BUCKET_NAME = os.environ.get("TF_VAR_bucket_name")
PROJECT_ID = os.environ.get("GOOGLE_CLOUD_PROJECT_ID")
LOCATION = os.environ.get("TF_VAR_primary_region", "us-central1")

# Weasel words to ban (Domain 1)
WEASEL_WORDS = [
    r"\bensure\b", r"\bstrive\b", r"\baim to\b", r"\brobust\b", 
    r"\btypically\b", r"\bvarious\b", r"\bappropriate\b", 
    r"\bshould\b", r"\bmay\b", r"\bcould\b"
]

class ValidationRequest(BaseModel):
    text: str
    section: str = "Unknown"

class ValidationResponse(BaseModel):
    weasel_errors: List[str] = []
    infra_errors: List[str] = []
    evidence_errors: List[str] = []
    score: float = 1.0

def load_tf_state(bucket_name: str) -> Dict[str, Any]:
    """Loads terraform.tfstate from GCS and returns Dict."""
    try:
        if not bucket_name:
            return {}
        storage_client = storage.Client()
        bucket = storage_client.bucket(bucket_name)
        
        # Try standard paths
        blobs = list(bucket.list_blobs(prefix="terraform/state/"))
        state_blob = blobs[0] if blobs else bucket.blob("terraform.tfstate")
        
        if state_blob.exists():
            return json.loads(state_blob.download_as_text())
        return {}
    except Exception as e:
        print(f"Error loading tfstate: {e}")
        return {}

def simplify_state_for_llm(state_dict: Dict) -> str:
    """Optimizes state for LLM context."""
    simplified = {"resources": []}
    if "resources" in state_dict:
        for res in state_dict["resources"]:
            for inst in res.get("instances", []):
                attrs = inst.get("attributes", {})
                simplified["resources"].append({
                    "type": res.get("type"),
                    "name": res.get("name"),
                    "id": attrs.get("id"),
                    "details": {k:v for k,v in attrs.items() if k in ["name", "email", "roles", "members", "network", "region"]}
                })
    return json.dumps(simplified)

def check_weasel_words(text: str) -> List[str]:
    """Domain 1: Syntax & Tone"""
    errors = []
    for pattern in WEASEL_WORDS:
        matches = re.findall(pattern, text, re.IGNORECASE)
        if matches:
            errors.append(f"Found banned word: '{matches[0]}'. Use binary language (Requires, Enforces).")
    return list(set(errors))

def check_evidence_existence(text: str, bucket_name: str) -> List[str]:
    """Domain 2: Evidence Integrity (File Existence)"""
    errors = []
    if not bucket_name:
        return []
        
    # Extract "See [filename]" (excluding google_ resource IDs)
    matches = re.findall(r"See \[(.*?)\]", text)
    if not matches:
        return []

    try:
        storage_client = storage.Client()
        bucket = storage_client.bucket(bucket_name)
        
        for filename in matches:
            if filename.startswith("google_"): continue # Handled by Resource ID check
            if "." not in filename: continue 
            
            blob = bucket.blob(filename)
            if not blob.exists():
                blob_ev = bucket.blob(f"evidence/{filename}")
                if not blob_ev.exists():
                    errors.append(f"Evidence artifact '{filename}' not found in GCS bucket '{bucket_name}'.")
    except Exception as e:
        print(f"Error checking evidence: {e}")
        
    return errors

def check_resource_id_validity(text: str, state_dict: Dict) -> List[str]:
    """Domain 2: Evidence Integrity (Terraform Resource ID Check)"""
    errors = []
    # Extract "See [google_storage_bucket.ssp_bucket]"
    matches = re.findall(r"See \[(google_.*?)\]", text)
    
    if not matches:
        return []

    # Flatten state resources for easy lookup
    valid_ids = set()
    if "resources" in state_dict:
        for res in state_dict["resources"]:
            # Format 1: type.name (e.g. google_storage_bucket.ssp_bucket)
            if "type" in res and "name" in res:
                valid_ids.add(f"{res['type']}.{res['name']}")
                
    for ref in matches:
        if ref not in valid_ids:
             errors.append(f"Cited Terraform Resource '{ref}' not found in State.")
             
    return errors

def validate_infra_llm(text: str, tf_state_str: str) -> List[str]:
    """Domain 4: Infrastructure Truth (Vertex AI)"""
    try:
        vertexai.init(project=PROJECT_ID, location=LOCATION)
        model = GenerativeModel("gemini-pro")
        
        prompt = f"""
        ACT AS: Infrastructure Auditor.
        TASK: Validate claims in the TEXT against the TERRAFORM STATE.
        
        TERRAFORM STATE:
        {tf_state_str}
        
        TEXT TO VALIDATE:
        {text}
        
        RULES:
        1. Extract every infrastructure claim from TEXT.
        2. Check if it exists in TERRAFORM STATE.
        3. IGNORE non-infra claims.
        4. IF CLAIM IS FALSE or NOT IN STATE (Hallucination), report it.
        
        OUTPUT FORMAT:
        Return a JSON list of strings. Each string is an error message.
        """
        
        response = model.generate_content(prompt)
        content = response.text.strip().replace("```json", "").replace("```", "")
        errors = json.loads(content)
        return errors if isinstance(errors, list) else []
        
    except Exception as e:
        print(f"Error in Vertex Infrastructure Check: {str(e)}")
        # Don't fail the build on LLM errors, but warn
        return [] # Fail open for LLM issues

@functions_framework.http
def validate_ssp(request):
    try:
        req_json = request.get_json(silent=True)
        if not req_json:
            return {"error": "Invalid JSON"}, 400
        
        val_req = ValidationRequest(**req_json)
        
        # 1. Load context
        tf_state_dict = load_tf_state(BUCKET_NAME)
        tf_state_str = simplify_state_for_llm(tf_state_dict)
        
        # 2. Parallel Checks
        # 2. Parallel Checks
        weasel_errs = check_weasel_words(val_req.text)
        file_errs = check_evidence_existence(val_req.text, BUCKET_NAME)
        res_id_errs = check_resource_id_validity(val_req.text, tf_state_dict)
        infra_errs = validate_infra_llm(val_req.text, tf_state_str)
        
        evidence_errs = file_errs + res_id_errs
        
        # 3. Score
        total_errors = len(weasel_errs) + len(evidence_errs) + len(infra_errs)
        score = max(0.0, 1.0 - (total_errors * 0.15))
        
        return ValidationResponse(
            weasel_errors=weasel_errs,
            infra_errors=infra_errs,
            evidence_errors=evidence_errs,
            score=score
        ).model_dump()
        
    except Exception as e:
        print(f"Global error: {e}")
        return {"error": str(e)}, 500
