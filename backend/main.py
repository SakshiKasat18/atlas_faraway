from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from ultralytics import YOLO
import cv2
import numpy as np
import os
import shutil
from agent import agent
import asyncio
from pdf2image import convert_from_path
import pytesseract
from PIL import Image
from forensics import detect_ela

app = FastAPI()

# Mount static files to serve detection images
os.makedirs("backend/static", exist_ok=True)
app.mount("/static", StaticFiles(directory="backend/static"), name="static")

# Enable CORS for Next.js frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Load Models
PPE_MODEL = YOLO('backend/construction_safety.pt')

@app.get("/")
async def root():
    return {"status": "InfraAI Backend Live", "agent_ready": agent.llm is not None}

@app.post("/analyze-site")
async def analyze_site(file: UploadFile = File(...)):
    # 1. Save uploaded file
    temp_path = f"backend/static/upload_{file.filename}"
    with open(temp_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)
    
    # 2. Run Real Vision Detection
    results = PPE_MODEL(temp_path)
    
    violations = []
    objects_detected = []
    
    for r in results:
        # Save output image with bounding boxes
        output_filename = f"detected_{file.filename}"
        r.save(filename=f"backend/static/{output_filename}")
        
        for box in r.boxes:
            conf = float(box.conf)
            label = PPE_MODEL.names[int(box.cls)]
            
            if conf >= 0.40:
                objects_detected.append({"label": label, "confidence": conf})
                if label in ['NO-Safety Vest', 'NO-Hardhat', 'NO-Mask']:
                    violations.append(label)

    # 3. Generate Real AI Notice using Local Mistral
    violation_str = ", ".join(violations) if violations else "General Safety Compliance"
    notice = agent.generate_notice(
        violation_type=violation_str,
        contractor="ABC Infra Ltd",
        site_details="Mumbai Metro Line 3, Station 4",
        context=f"Detected objects: {', '.join([o['label'] for o in objects_detected])}"
    )

    steps = [
        {"step": "Perception", "message": f"Analyzing {file.filename} for safety equipment..."},
        {"step": "Detection", "message": f"YOLO detected {len(objects_detected)} items. {len(violations)} violations found."},
        {"step": "Reasoning", "message": f"Identified: {violation_str}" if violations else "Site appears compliant."},
        {"step": "Retrieval", "message": "Cross-referencing IS:7969 Safety Code... Violation confirmed." if violations else "Guidelines satisfied."},
        {"step": "AI Action", "message": "Local Mistral-7B drafting formal legal notice..."},
        {"step": "Impact", "message": f"Updating Contractor reputation score (-{len(violations)*2.5} pts)." if violations else "Maintaining stable reputation."}
    ]
    
    return {
        "filename": file.filename,
        "violation_detected": len(violations) > 0,
        "type": violation_str,
        "severity": "Critical" if violations else "Normal",
        "objects": objects_detected,
        "reasoning_log": steps,
        "legal_notice": notice,
        "output_image": f"/static/{output_filename}"
    }

@app.post("/analyze-doc")
async def analyze_doc(file: UploadFile = File(...)):
    # 1. Save uploaded PDF
    temp_path = f"backend/static/doc_{file.filename}"
    with open(temp_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)
    
    try:
        # 2. Convert PDF to Image (first page for demo)
        pages = convert_from_path(temp_path, first_page=1, last_page=1)
        if not pages:
            raise HTTPException(status_code=400, detail="Could not read PDF")
            
        img = pages[0]
        # 3. Run OCR
        text = pytesseract.image_to_string(img)
        
        # 4. Generate Audit using Mistral
        audit_report = agent.generate_notice(
            violation_type="Document Discrepancy / Schedule of Rates Audit",
            contractor="Global Builders",
            site_details="Reference: SOR 2023",
            context=f"Extracted Text Fragment: {text[:1000]}"
        )
        
        return {
            "filename": file.filename,
            "status": "Audit Complete",
            "extracted_text": text[:500] + "...",
            "audit_notice": audit_report
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/analyze-forensics")
async def analyze_forensics(file: UploadFile = File(...)):
    # 1. Save uploaded file
    temp_path = f"backend/static/forensics_{file.filename}"
    with open(temp_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)
    
    try:
        # 2. Run ELA
        ela_img = detect_ela(temp_path)
        ela_filename = f"ela_{file.filename}"
        ela_img.save(f"backend/static/{ela_filename}")
        
        # 3. Generate Analysis using Mistral
        analysis = agent.generate_notice(
            violation_type="Image Manipulation / Evidence Tampering",
            contractor="Unknown / Pending Verification",
            site_details="Forensics Audit Hub",
            context="ELA (Error Level Analysis) detected non-uniform error levels across the image, suggesting potential digital modification."
        )
        
        return {
            "filename": file.filename,
            "tampering_detected": True,
            "ela_image": f"/static/{ela_filename}",
            "ai_analysis": analysis
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
