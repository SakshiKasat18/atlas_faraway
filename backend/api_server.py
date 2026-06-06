import os
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import joblib
import pandas as pd
from langchain_community.embeddings import HuggingFaceEmbeddings
from langchain_community.vectorstores import Chroma
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
import uvicorn
import warnings

# Suppress warnings for clean output
# warnings.filterwarnings("ignore")

app = FastAPI(title="InfraAI Backend API", description="Unifies RAG and XGBoost for infrastructure governance.")

# --- 1. Global AI Model Loading ---
# We load them lazily inside the endpoint to prevent macOS OpenMP Segfaults between PyTorch and XGBoost
print("[*] API Server Ready. Models will be loaded dynamically upon request.")

# --- 2. Request Models ---
class AnalyzeRequest(BaseModel):
    department: str
    budget_cr: float
    time_gap_months: int
    dpr_text: str  # The raw text of the 500-page document uploaded by the user

# --- 3. The Core API Endpoint ---
@app.post("/analyze")
def analyze_project(req: AnalyzeRequest):
    print(f"\n--- New Request Received for {req.department} ---")
    
    print("[*] Booting up InfraAI Backend Engines dynamically...")
    embeddings = HuggingFaceEmbeddings(model_name="all-MiniLM-L6-v2")
    vector_db = Chroma(
        collection_name="infra_dpr_collection",
        embedding_function=embeddings,
        persist_directory="./chroma_db"
    )
    
    # STEP 1: INGEST DOCUMENT INTO RAG
    print("[1] Chunking and embedding the uploaded DPR document...")
    doc = Document(page_content=req.dpr_text, metadata={"source": "Uploaded_DPR"})
    text_splitter = RecursiveCharacterTextSplitter(chunk_size=500, chunk_overlap=50)
    chunks = text_splitter.split_documents([doc])
    
    # For a real system we'd use a unique collection ID per project, but for MVP we overwrite/add
    temp_db = Chroma.from_documents(chunks, embeddings)
    
    # STEP 2: USE RAG TO ANSWER THE 9 CAG AUDIT QUESTIONS
    print("[2] RAG Engine scanning document for risk factors...")
    
    # We define the 9 questions the XGBoost model needs answered
    violation_checks = {
        "violations.planning_and_dpr.faulty_topographical_survey": "Is the topographical survey faulty, inadequate, or missing?",
        "violations.planning_and_dpr.unplanned_utility_shifting": "Are there issues with unbudgeted utility shifting, like water or electrical lines?",
        "violations.clearances_and_land.land_acquisition_incomplete": "Is land acquisition incomplete, or are there protests or stays regarding land?",
        "violations.clearances_and_land.missing_forest_clearance": "Is the formal forest clearance missing or delayed?",
        "violations.clearances_and_land.missing_environmental_clearance": "Is the environmental clearance or Form 1A missing?",
        "violations.financial_and_tendering.ineligible_bidder_awarded": "Was an ineligible bidder awarded the contract?",
        "violations.financial_and_tendering.ccea_scrutiny_bypassed": "Was CCEA scrutiny bypassed?",
        "violations.financial_and_tendering.toll_management_system_noncompliant": "Is the toll management system non-compliant?"
    }
    
    extracted_features = {
        "budget_cr": req.budget_cr,
        "time_gap_months": req.time_gap_months
    }
    
    evidence_log = []
    
    for feature_key, question in violation_checks.items():
        results = temp_db.similarity_search(question, k=1)
        evidence_text = results[0].page_content.lower() if results else ""
        
        # NLP Heuristic: If the retrieved text contains strong negative/risk words regarding the topic, flag as 1 (Violation)
        risk_keywords = ["missing", "delayed", "incomplete", "unbudgeted", "unplanned", "protests", "stay order", "not been secured", "bypassed", "non-compliant", "faulty", "underestimated"]
        
        is_violation = 0
        if any(word in evidence_text for word in risk_keywords):
            is_violation = 1
            evidence_log.append(f"Risk Found: {feature_key.split('.')[-1].replace('_', ' ').title()} - '{results[0].page_content.strip()}'")
            
        extracted_features[feature_key] = is_violation

    # STEP 3: FEED EXTRACTED FEATURES INTO XGBOOST
    print("[3] Feeding RAG-extracted features into isolated XGBoost process...")
    
    import subprocess
    import json
    
    # Run XGBoost in an entirely isolated memory space to avoid macOS ARM64 OpenMP Segfaults
    try:
        payload_str = json.dumps(extracted_features)
        result_str = subprocess.check_output(
            ["python", "predict_xgboost.py", payload_str],
            text=True
        )
        xgb_result = json.loads(result_str.strip())
        
        if "error" in xgb_result:
            raise Exception(xgb_result["error"])
            
        prediction = xgb_result["prediction"]
        approval_chance = xgb_result["approval_probability"]
        rejection_chance = xgb_result["rejection_probability"]
        
    except Exception as e:
        print(f"[!] Subprocess Error: {e}")
        raise HTTPException(status_code=500, detail="XGBoost Core Error")
        
    print(f"--> Final Verdict: {'APPROVED' if prediction == 1 else 'REJECTED'}")
    
    # Return everything to the React Frontend
    return {
        "department": req.department,
        "status": "APPROVED" if prediction == 1 else "REJECTED",
        "approval_probability": round(approval_chance, 2),
        "rejection_probability": round(rejection_chance, 2),
        "critical_evidence_found": evidence_log,
        "extracted_ml_features": extracted_features
    }

if __name__ == "__main__":
    print("[*] Starting API Server on port 8001...")
    uvicorn.run(app, host="0.0.0.0", port=8001)
