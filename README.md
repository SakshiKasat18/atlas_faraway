# Integrated Construction Project Monitoring System

This platform is a unified digital ecosystem designed for transparent, accountable, and safe construction project delivery. It combines Daily Progress Report (DPR) verification, Contractor Performance Tracking, and Real-Time Safety Monitoring into a single accountability loop.

## Project Vision
To build safer, better, and more accountable infrastructure by eliminating manual errors, data manipulation, and safety negligence through AI-driven oversight.

---

## AI Model Architecture & Roles

The system uses a multi-model approach where each AI component has a specific job.

### 1. The Eyes: YOLOv8 (Vision)
- **Model:** `construction_safety.pt` (Specialized Weights)
- **Role:** Real-time object detection. It is a custom-trained YOLOv8 model fine-tuned specifically to identify helmets (hard hats), safety vests, and personnel on construction sites.
- **How it works:** It processes site images or video frames and provides bounding boxes. This data serves as the primary evidence for safety violations and PPE compliance.

### 2. The Brain: Mistral 7B (Reasoning)
- **Model:** `mistral-7b-instruct-v0.2.Q4_K_M.gguf`
- **Role:** Decision making and compliance reporting.
- **How it works:** It takes the output from the Vision and OCR models. It analyzes the severity of a violation and automatically writes professional compliance notices or safety warnings for the authorities.

### 3. The Reader: Tesseract OCR (Document Analysis)
- **Engine:** Tesseract
- **Role:** Data extraction from physical and digital reports.
- **How it works:** It reads Daily Progress Reports (DPR) and Schedule of Rates (SOR). It extracts completion percentages and resource logs to verify if the reported progress matches reality.

### 4. The Truth Verifier: ELA (Forensics)
- **Method:** Error Level Analysis
- **Role:** Image integrity verification.
- **How it works:** It scans uploaded site photos for digital manipulation or photoshopping. This prevents contractors from submitting fake evidence of work completion.

### 5. The Auditor: Satellite Analysis (Mock)
- **Role:** Large-scale project verification and anti-corruption.
- **How it works:** It compares "Paper Progress" (what the contractor reports in the DPR) against "Satellite Reality" (what is actually visible from space using multi-spectral or SAR imaging).
- **Goal:** To detect "Ghost Projects"—work that has been billed and reported as complete but hasn't actually started on the ground. This ensures that government funds are only spent on physical progress.

---

## Testing & Setup

The project is in an early MVP phase. It is not a finished product yet. We are currently focusing on improving model accuracy and training. The idea is flexible and open to new features or changes in architecture.

### Models to Download
Because these files are large, they are not included in the repo. You must download them to test the system:
1. **Mistral 7B:** Download `mistral-7b-instruct-v0.2.Q4_K_M.gguf` (approx 4.3GB) and place it in `backend/models/`.
2. **YOLO Weights:** Download `construction_safety.pt` and place it in the `backend/` directory.

### Laptop Compatibility
Running these models locally is resource-intensive.
- **RAM:** 16GB minimum (required to run Mistral and YOLO at the same time).
- **Processor:** M-series Mac (M1/M2/M3) or a laptop with a dedicated GPU is highly recommended.
- **Storage:** Ensure at least 10GB of free space for models and environment dependencies.

---

## Core Pillars

- **DPR Verification:** Automating the check between reported progress and site reality.
- **Safety Monitoring:** Real-time PPE detection to protect worker lives.
- **Contractor Report Card:** A performance-based evaluation that impacts future tender eligibility.

---

## Current Status
This is a hackathon project in its early stages. We are actively looking for new ideas, better training data, and features that can make construction governance more robust. If you have suggestions or want to contribute to the model training, feel free to reach out.

"Let's build safer, better, and accountable infrastructure together."
