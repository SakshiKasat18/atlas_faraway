# Integrated Construction Project Monitoring System

This platform is a unified digital ecosystem designed for transparent, accountable, and safe construction project delivery. It combines Daily Progress Report (DPR) verification, Contractor Performance Tracking, and Real-Time Safety Monitoring into a single accountability loop.

## Project Vision
To build safer, better, and more accountable infrastructure by eliminating manual errors, data manipulation, and safety negligence through AI-driven oversight.

---

## AI Model Architecture & Roles

The system uses a multi-model approach where each AI component has a specific job.

### 1. The Eyes: YOLOv8
- **Role:** Real-time object detection.
- **Specific Weights:** `construction_safety.pt` (Custom-trained for PPE).
- **How it works:** This is the core computer vision model. It is fine-tuned to identify helmets (hard hats), safety vests, and personnel on construction sites. It processes images and provides bounding boxes as evidence for safety violations.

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
Some models are too large for GitHub and must be downloaded manually:
1. **Mistral 7B (Brain):** 
   - **File:** `mistral-7b-instruct-v0.2.Q4_K_M.gguf` (approx 4.3GB)
   - **Download Link:** [Hugging Face - TheBloke/Mistral-7B-Instruct-v0.2-GGUF](https://huggingface.co/TheBloke/Mistral-7B-Instruct-v0.2-GGUF/blob/main/mistral-7b-instruct-v0.2.Q4_K_M.gguf)
   - **Placement:** Save this file in the `backend/models/` folder.

*Note: The **YOLO Weights** (`construction_safety.pt` and `yolov8m.pt`) and local **Environment Files** (.env) have been included in the repository for team collaboration.*

### Team Setup (Internal)
Since this is a **Private Repository** for the team, extra care has been taken to include necessary configuration:
1. **Clone the Repo:** `git clone https://github.com/Sumit-ai-dev/infra-ai-governance-mvp.git`
2. **Setup External Modules:** Run `./setup_external.sh` to automatically clone the 1GB of required external libraries and modules.
3. **Download LLM:** Download the Mistral model from the link above and place it in `backend/models/`.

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

---

## Contribution Workflow

To keep the `main` branch safe and stable, please follow these steps when contributing:

### 1. Create a Branch
Do not work directly on the `main` branch. Create a new branch for every feature or fix:
`git checkout -b feature/your-feature-name`

### 2. Make Your Changes
- Commit your changes with clear messages:
  `git commit -m "Add safety violation alerts to backend"`
- Push your branch to GitHub:
  `git push origin feature/your-feature-name`

### 3. Open a Pull Request (PR)
- Go to the GitHub repository and click on **Pull Requests**.
- Click **New Pull Request** and select your branch.
- Describe what you have changed and link any relevant issues.
- Wait for a team review before merging into `main`.

### 4. Code Standards
- Ensure your code is tested locally (if your hardware supports it).
- Do not push large model files or sensitive credentials to the repository.

"Let's build safer, better, and accountable infrastructure together."
