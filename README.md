# Infra AI Governance MVP

This project is an AI-powered system designed to automate safety monitoring and compliance for large-scale infrastructure and construction projects. The goal is to move away from manual inspections and use AI to provide real-time oversight and accountability.

### The Problem
Construction sites are dangerous and difficult to monitor. Safety violations often go unnoticed, and documentation (like progress reports) can be faked or inaccurate. This project uses multiple AI models to verify what is actually happening on the ground.

### How it Works
The system is divided into three main parts: Site Monitoring, Document Validation, and Forensic Verification.

#### 1. Site Monitoring (Vision)
- **Model:** YOLOv8 (Trained on construction safety datasets).
- **Role:** It scans images or video feeds from the site to detect if workers are wearing proper PPE (helmets, vests) and if there are people in restricted areas.
- **Output:** It generates a visual report with bounding boxes showing exactly where violations are occurring.

#### 2. The Decision Maker (LLM)
- **Model:** Mistral 7B (Instruct v0.2, 4-bit quantized).
- **Role:** This is the "brain" of the project. It takes the raw data from the vision model and the document scanner. It then decides if a safety notice needs to be issued or if a report is non-compliant.
- **Output:** It writes professional compliance notices and summarizes site safety status.

#### 3. Satellite Monitoring (Ghost Projects)
- **Concept:** Uses mock multi-spectral/SAR satellite data (in `satellite.py`).
- **Role:** It compares "Paper Progress" (what the contractor reports) against "Satellite Reality" (what is actually visible from space). 
- **Goal:** To detect "Ghost Projects"—work that has been billed and reported as complete but hasn't actually started on the ground.

#### 4. Document Validation (OCR)
- **Tech:** Tesseract OCR and PDF processing.
- **Role:** It reads Daily Progress Reports (DPR) and Schedule of Rates (SOR) documents to extract data and compare it against project requirements.

#### 5. Forensic Check (TruthLens)
- **Method:** Error Level Analysis (ELA).
- **Role:** It checks if images submitted from the site have been digitally altered or photoshopped. This ensures that the evidence being provided is real.

### Setup and Testing
Currently, the project is in an early MVP phase. It is not fully plug-and-play yet. To test the core logic, you need to download the large model files locally as they are excluded from the repository.

#### Models to Download:
1. **Mistral 7B:** `mistral-7b-instruct-v0.2.Q4_K_M.gguf` (approx 4.3GB). Place this in `backend/models/`.
2. **YOLO Weights:** `construction_safety.pt` and `yolov8m.pt`. Place these in the `backend/` directory.

#### System Requirements:
- **RAM:** Minimum 16GB.
- **Storage:** At least 10GB for models and dependencies.
- **Processor:** M1/M2/M3 Mac or a laptop with a decent GPU is recommended to run Mistral and YOLO simultaneously.

### Current Status
The project is in its early stages. We are focusing on improving model accuracy and refining the integration between the vision and language modules. 

The idea is flexible. We are open to new features, better training data, and any changes that make the governance process more robust. If you have an idea for a feature or a better model, feel free to modify the code and test it out.
