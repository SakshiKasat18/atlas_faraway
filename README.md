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
- **How it works:** This is the core computer vision model. It is fine-tuned to identify helmets (hard hats), safety vests, and personnel on construction sites.

### 2. The Brain: Mistral 7B (Reasoning)
- **Model:** `mistral-7b-instruct-v0.2.Q4_K_M.gguf`
- **Role:** Decision making and compliance reporting.
- **How it works:** It takes the output from the Vision and OCR models. It analyzes the severity of a violation and automatically writes professional compliance notices.

### 3. The Reader: Tesseract OCR (Document Analysis)
- **Engine:** Tesseract
- **Role:** Data extraction from physical and digital reports.
- **How it works:** It reads Daily Progress Reports (DPR) and Schedule of Rates (SOR). It extracts completion percentages to verify if reported progress matches reality.

### 4. The Truth Verifier: ELA (Forensics)
- **Method:** Error Level Analysis
- **Role:** Image integrity verification.
- **How it works:** It scans uploaded site photos for digital manipulation or photoshopping to prevent fraudulent reporting.

### 5. The Auditor: Satellite Change Detection (Sentinel-2)
- **Role:** Large-scale project verification and anti-corruption.
- **Data Source:** Sentinel-2 L2A 10m imagery via STAC API.
- **How it works:** Computes per-pixel NDVI (Normalized Difference Vegetation Index) transitions to detect ground disturbance and vegetation removal. This verifies if work has actually started on "Ghost Projects."
- **Registered Projects:** Navi Mumbai Airport (PRJ-NMA), Dholera Smart City (PRJ-DHL), Delhi-Mumbai Expressway (PRJ-DME).

---

## Tech Stack

- **Backend:** FastAPI (Python 3.10+)
- **Frontend:** Next.js 14, TailwindCSS, Framer Motion
- **Vision:** YOLOv8 (Ultralytics), OpenCV
- **LLM:** Mistral 7B (GGUF via llama-cpp-python)
- **GIS:** Rasterio, PySTAC-Client (for Sentinel-2 integration)

---

## Testing & Setup

### Models to Download
Some models are too large for GitHub and must be downloaded manually:
1. **Mistral 7B (Brain):** 
   - **File:** `mistral-7b-instruct-v0.2.Q4_K_M.gguf` (4.3GB)
   - **Download Link:** [Hugging Face - TheBloke/Mistral-7B-Instruct-v0.2-GGUF](https://huggingface.co/TheBloke/Mistral-7B-Instruct-v0.2-GGUF/blob/main/mistral-7b-instruct-v0.2.Q4_K_M.gguf)
   - **Placement:** Save this file in the `backend/models/` folder.

*Note: The **YOLO Weights** (`construction_safety.pt`, `yolov8m.pt`, and `yolov8n.pt`) and local **Environment Files** (.env) have been included in the repository for team collaboration.*

### Team Setup (Internal)
1. **Clone the Repo:** `git clone https://github.com/Sumit-ai-dev/infra-ai-governance-mvp.git`
2. **Setup External Modules:** Run `./setup_external.sh` to clone required external libraries.
3. **Backend Setup:**
   ```bash
   pip install -r backend/requirements.txt
   python backend/main.py
   ```
4. **Frontend Setup:**
   ```bash
   cd infra-ai-app
   npm install
   npm run dev
   ```

### Laptop Compatibility
- **RAM:** 16GB minimum.
- **Processor:** M-series Mac or a laptop with a dedicated GPU is highly recommended.
- **Storage:** Ensure at least 10GB of free space.

---

## Dashboard Breakdown

- **ProjectsRail:** A high-level overview of all active infrastructure projects under monitoring.
- **SatelliteView:** Real-time NDVI transition analysis showing baseline vs. current progress from space.
- **SiteGuard:** Real-time Vision feedback showing PPE compliance on the ground.
- **DPRValidator:** Automated OCR checking of daily reports against verified site data.

---

## Current Status
This is a hackathon project in its early phase. The core AI logic for safety, satellite detection, and document extraction is live. We are now focusing on refining the "Contractor Report Card" logic to automate tender eligibility based on these real-time signals.

**Full Project History**: See [CHANGELOG.md](CHANGELOG.md) for detailed updates and milestones.

"Let's build safer, better, and accountable infrastructure together."
