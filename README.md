# Integrated Construction Project Monitoring System

This platform is a unified digital ecosystem designed for transparent, accountable, and safe construction project delivery. It combines Daily Progress Report (DPR) verification, Contractor Performance Tracking, and Real-Time Safety Monitoring into a single accountability loop.

## Project Vision
To build safer, better, and more accountable infrastructure by eliminating manual errors, data manipulation, and safety negligence through AI-driven oversight.

---

## Core Pillars

### 1. DPR Verification (Under Development)
This system validates Daily Progress Reports with geo-tagged evidence. It ensures that what is reported on paper matches the actual work completed on-site.
- **Status:** Basic OCR and PDF extraction are implemented.
- **Workflow:** Supervisor uploads report -> Automatic validation check -> Real-time dashboard update.

### 2. Safety Violation Monitoring (Active MVP)
Protecting worker lives through real-time detection and instant alerts. This is the "Soul Layer" of the project.
- **Status:** Functional. Uses YOLOv8 for PPE detection and Mistral 7B to generate compliance notices.
- **Scope:** Detects missing helmets/vests and hazardous site conditions.

### 3. Contractor Report Card (Coming Soon)
A performance-based evaluation framework that rates contractors across quality, timeline, financial compliance, and safety records.
- **Status:** Conceptual. Scores will eventually feed directly into future tender eligibility to reward excellence and hold underperformers accountable.

### 4. Satellite Ghost Project Detection (Active MVP)
Detecting projects that exist only on paper by comparing contractor reports against satellite reality.
- **Status:** Functional with mock satellite data.

---

## How It Works (The Closed-Loop Ecosystem)

The three features work together to ensure no data is siloed:
- **DPR → Report Card:** Quality and timeline metrics are auto-calculated from daily reports.
- **Safety → Report Card:** Violations instantly impact contractor ratings and future eligibility.
- **DPR + Safety:** Daily safety compliance is embedded within every DPR submission.

---

## Implementation Roadmap

- **Phase 1 (Months 1-3):** Pilot across 5 active projects to refine vision and OCR accuracy.
- **Phase 2 (Months 4-6):** State-wide rollout with government integration.
- **Phase 3 (Months 7-12):** National expansion and standardized reporting.

---

## Technical Setup & Requirements

To test the current AI modules, you must download the large model files locally as they are not stored in the repository.

### Models to Download:
1. **Mistral 7B:** `mistral-7b-instruct-v0.2.Q4_K_M.gguf` (4.3GB). Place in `backend/models/`.
2. **YOLO Weights:** `construction_safety.pt`. Place in `backend/`.

### System Requirements:
- **RAM:** 16GB minimum.
- **Hardware:** M-series Mac or equivalent laptop with GPU support is highly recommended for running Mistral and YOLO together.

---

## Current Status & Contribution
This project is in its early phase. The core AI logic for safety and satellite detection is working, but the integration into a full government portal is ongoing. 

We are open to new features, better training datasets, and architectural improvements. The goal is to create an immutable audit trail that government authorities can review in real time.
