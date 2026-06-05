# Integrated Construction Project Monitoring System

This platform is a unified digital ecosystem designed for transparent, accountable, and safe construction project delivery. It combines Daily Progress Report (DPR) verification, Contractor Performance Tracking, and Real-Time Safety Monitoring into a single accountability loop.

## Project Vision
To build safer, better, and more accountable infrastructure by eliminating manual errors, data manipulation, and safety negligence through AI-driven oversight.

## The ₹1.2 Lakh Crore Problem
India spends ₹10 lakh crore on infrastructure every year. CAG estimates 10 to 15 percent is lost to ghost projects, inflated billing, and unsafe sites. That's ₹1.2 lakh crore — enough to build 30 AIIMS hospitals every single year. 

We built a system that catches it using live satellite imagery, real DPRs, and AI — and proves the consequence with automated mobile alerts.

---
## AI Model Architecture & Roles

```mermaid
graph TD
    subgraph Inputs ["Data Ingestion"]
        DPR["DPR PDFs"]
        Sat["Sentinel-2 STAC"]
        Site["Site CCTV / Photos"]
        GSTIN["GSTIN API"]
    end

    subgraph Verification ["Verification Core (AI)"]
        OCR["Tesseract OCR<br/>(Progress Extraction)"]
        SatAI["ChangeFormer ⊗ ResNet<br/>(Pixel Change Analysis)"]
        YOLO["YOLOv8<br/>(PPE Safety Detection)"]
        ELA["Forensics ELA<br/>(Image Tampering)"]
    end

    subgraph Governance ["Governance Core"]
        NCRI["NCRI Engine<br/>(Contractor Trust Score)"]
        LLM["Mistral-7B<br/>(Notice Generation)"]
        Twilio["Twilio<br/>(WhatsApp Alerts)"]
    end

    subgraph Procurement ["Procurement Core"]
        Registry["Tender Registry"]
        BidEngine["Bidding Engine"]
        Gate{"NCRI Risk Gate"}
    end

    DPR --> OCR
    Sat --> SatAI
    Site --> YOLO
    Site --> ELA

    OCR --> NCRI
    SatAI --> NCRI
    YOLO --> NCRI
    ELA --> NCRI

    NCRI --> LLM
    LLM --> Twilio

    GSTIN --> Registry
    Registry --> BidEngine
    BidEngine --> Gate
    NCRI -.->|Risk Status| Gate
    Gate -->|Approved| Award["Contract Award"]
    Gate -->|Rejected| Block["Disqualified"]
```

The system uses a multi-model approach where each AI component has a specific job.

### 1. The Eyes: YOLOv8 (Safety & PPE)
- **Role:** Real-time object detection for safety compliance.
- **Specific Weights:** `Hexmon-yolov8m-ppe.pt` (Upgraded 14-class model).
- **How it works:** This core computer vision model identifies safety gear and hazards. It has been uniquely customized for Indian construction sites with two pure-math algorithmic upgrades:
  - **Indian Context Filter:** Uses OpenCV HSV color masking and aspect-ratio math to intercept the AI and prevent loose clothing (like a 'Gamcha' or head towel) from being misclassified as a Hardhat.
  - **SAHI (Zoom-In Engine):** Slices wide-angle photos into 4 grid quadrants to artificially zoom in and detect objects.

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

### 5. The Auditor: Deep Learning Satellite Ensemble (Sentinel-2)
- **Role:** Autonomous large-scale project verification and anti-corruption auditing.
- **Data Source:** Sentinel-2 L2A 10m imagery via AWS STAC API.
- **How it works:** Employs an advanced 2-model Deep Learning Ensemble: **ChangeFormerV6** (for optical pixel-level change detection) ⊗ **ResNet18** (for structural edge verification). It incorporates temporal stacking (5-month lookback) and seasonal normalization to eliminate AI hallucinations.
- **Registered Projects:** Navi Mumbai Airport (PRJ-NMA), Dholera Smart City (PRJ-DHL), Delhi-Mumbai Expressway (PRJ-DME).

### 6. Procurement Intelligence: NCRI Bidding Engine
- **Role:** Automated risk-gated public procurement.
- **How it works:** Integrates live GSTIN verification to authenticate contractor identities and evaluates bids against their live National Contractor Reliability Index (NCRI). It auto-disqualifies high-risk contractors with a history of safety violations or ghost billing, creating a closed-loop governance system.

### 7. The Enforcer: Live WhatsApp Alerts (Twilio)
- **Role:** Instant consequence delivery.
- **How it works:** When a high-severity violation (e.g., GHOST_ALERT) is detected, officials can issue a "Freeze Disbursement" advisory that instantly sends a formatted WhatsApp alert to registered stakeholders.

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
1. **Mistral 7B (Notice Generation Brain):** *(Optional if using Template Engine)*
   - **File:** `mistral-7b-instruct-v0.2.Q4_K_M.gguf` (4.3GB)
   - **Download Link:** [Hugging Face - TheBloke/Mistral-7B-Instruct-v0.2-GGUF](https://huggingface.co/TheBloke/Mistral-7B-Instruct-v0.2-GGUF/blob/main/mistral-7b-instruct-v0.2.Q4_K_M.gguf)
   - **Placement:** Save this file in the `backend/models/` folder.

*Note: The **YOLO Weights** (`construction_safety.pt`, `yolov8m.pt`) and local **Environment Files** (.env) have been included in the repository for team collaboration. The **ChangeFormer/ResNet** deep learning models automatically fetch pre-trained structural weights on first run.*

### Team Setup (Internal)
1. **Clone the Repo:** `git clone https://github.com/Sumit-ai-dev/infra-ai-governance-mvp.git`
2. **Setup External Modules:** Run `./setup_external.sh` to clone required external libraries.
3. **Backend Setup (Recommended Mode):**
   To run the backend without loading the heavy 4.1GB Mistral LLM into RAM (which keeps the dashboard lightning-fast on 8GB laptops), use the template fallback engine:
   ```bash
   cd backend
   pip install -r requirements.txt
   export SKIP_LLM=1 
   uvicorn main:app --host 127.0.0.1 --port 8000
   ```
4. **Frontend Setup:**
   ```bash
   cd infra-ai-app
   npm install
   npm run dev
   ```

### Generating Demo Data
A script is provided to generate highly realistic, exact-match PDF Progress Reports (DPRs) for live upload demonstrations:
```bash
python backend/generate_demo_pdfs.py
```
This generates `NHAI_March2026_DME_Progress.pdf` and `CIDCO_April2026_NMA_Progress.pdf` in a `~/Desktop/demo/` directory.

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
**Phase 4 is 100% Complete.** 

The MVP now features a fully closed-loop governance architecture:
1. **Verification Core:** Deep Learning Satellite detection (ChangeFormer/ResNet), YOLO PPE Safety, and Forensic ELA.
2. **Governance Core:** The **National Contractor Reliability Index (NCRI)** dynamically aggregates signals into live trust scores and issues automated WhatsApp show-cause notices.
3. **Procurement Core:** A live **Tender Registry & Bidding Engine** that utilizes live GSTIN authentication and mathematically gates public procurement based on NCRI trust scores.

This platform bridges the gap between what was planned, what is reported, and what is actually happening on the ground.

**Full Project History**: See [CHANGELOG.md](CHANGELOG.md) for detailed updates and milestones.

"Let's build safer, better, and accountable infrastructure together."
