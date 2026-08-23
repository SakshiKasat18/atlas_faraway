# ATLAS ASSURANCE

## Evidence-Driven Infrastructure Assurance & Governance Platform

> **From project promise to evidence-backed decision — with every meaningful change recorded along the way.**

```text
       PROJECT
          │
          ▼
   ┌────────────┐
   │    DPR     │
   └─────┬──────┘
         ↓
    PROMISE
  / BASELINE
         │
         ▼
    APPROVAL
         │
         ▼
 ASSURANCE CYCLE
         │
 ┌───────┴───────┐
 ↓               ↓
CLAIM        EVIDENCE
"What we say" "What we observe"
                 │
   ┌─────────────┼─────────────┐
   ↓             ↓             ↓
 FIELD        SAFETY       SATELLITE
EVIDENCE     EVIDENCE     OBSERVATION
   └─────────────┼─────────────┘
                 ↓
            VERIFICATION
                 │
                 ▼
           CORROBORATION
                 │
      ┌──────────┴──────────┐
      ↓                     ↓
 SUFFICIENT             INSUFFICIENT
      │                  / INCONCLUSIVE
      ▼
   FINDING
      │
      ▼
 HUMAN AUTHORITY
    DECISION
      │
      ▼
   REPORT
      │
      ▼
┌──────────────────────┐
│   PROJECT JOURNEY    │
│    CHANGE HISTORY    │
└──────────────────────┘
```

> **Atlas doesn't just show the current state of an infrastructure project. It preserves the journey that produced that state.**

---

### Key Takeaways in 30 Seconds

1. **Entire Project Lifecycle**: Built around the full infrastructure lifecycle (DPR $\rightarrow$ Baseline $\rightarrow$ Approval $\rightarrow$ Claim $\rightarrow$ Evidence $\rightarrow$ Verification $\rightarrow$ Governance $\rightarrow$ Journey), not just a document chatbot.
2. **DPR as an Authoritative Promise**: The DPR is ingested, classified, and extracted to form an authoritative baseline that requires human authority approval before execution begins.
3. **Multi-Source Evidence Architecture**: Contractor claims are evaluated against independent field, safety, document/forensic, and satellite observations.
4. **Honest Uncertainty**: Atlas explicitly surfaces `INSUFFICIENT_EVIDENCE` or `INCONCLUSIVE` instead of fabricating false certainty when data is missing or conflicting.
5. **Human Governance**: Accountable human authorities retain full decision-making power (Approve, Request Reinvestigation, Request Evidence, Override).
6. **Project Journey / Change History**: Every meaningful state transition is recorded as a domain event, creating a longitudinal, inspectable record of how the project reached its current state.

---

## 1. Round 2 Problem Statement

### User Journey Insight: Change History

> **Products change as users interact with them. Important changes should not disappear into the current state of the interface. Users should be able to understand what changed, when it changed, why it changed, and what state existed before and after the change.**

### Why Change History Matters for Physical Infrastructure

For a multi-year public infrastructure project, meaningful "change history" is **not** merely a low-level technical audit log:
- ❌ *User clicked a button*
- ❌ *User uploaded a file*
- ❌ *User opened a tab*

The meaningful domain journey of an infrastructure project consists of:
```text
DPR SUBMITTED
  │
  ▼
BASELINE GENERATED
  │
  ▼
BASELINE APPROVED
  │
  ▼
PROGRESS CLAIMED
  │
  ▼
EVIDENCE SUBMITTED
  │
  ▼
DISCREPANCY DETECTED
  │
  ▼
INDEPENDENT EVIDENCE ADDED
  │
  ▼
VERIFICATION COMPLETED
  │
  ▼
CORROBORATION ASSESSED
  │
  ▼
FINDING GENERATED
  │
  ▼
AUTHORITY DECISION RECORDED
  │
  ▼
REPORT GENERATED
  │
  ▼
PROJECT JOURNEY / CHANGE HISTORY
```

Atlas turns Change History into a longitudinal infrastructure assurance record.

| Audit Log | Project Journey / Change History |
| :--- | :--- |
| **"Who performed an action?"** | **"What meaningful project state changed, when, why/contextually, and what state existed before and after?"** |
| Low-level security/session event logging | Domain-level lifecycle transitions and evidence state |

---

## 2. Why Infrastructure Governance is Hard

Public infrastructure projects generate fragmented information across disparate stakeholders and formats:

```text
DPR / Technical Documents
  + BOQ / Milestones
  + Baseline Approvals
  + Contractor Progress Claims
  + Field Inspection Photographs
  + Safety Observations & PPE Analysis
  + Document & Image Forensics
  + Satellite Earth Observations
  + Regulatory & Environmental Clearances
  + Authority Governance Decisions
```

These sources represent different perspectives and moments in time. The real challenge in infrastructure governance is **not** simply: *"Can we read a DPR PDF?"*

It is:
> **"Can we connect the project's promise, execution claims, evidence, verification results, and authority decisions into one traceable, tamper-evident, append-only journey?"**

### Consequences of Disconnected Information
- **Claims separated from evidence**: Progress payments disbursed based on unverified contractor self-declarations.
- **Approvals disconnected from execution**: Initial baseline promises lost as field execution drifts.
- **Evidence without context**: Field photos or satellite imagery stored in isolated folders without baseline context.
- **Findings without provenance**: Audit findings raised without underlying evidence links.
- **Lost institutional memory**: Historical project changes disappear behind whatever the current dashboard shows today.

---

## 3. Atlas Assurance Core Insight

Atlas Assurance is fundamentally a:
**LONGITUDINAL STATE + EVIDENCE + GOVERNANCE SYSTEM**

Capabilities like OCR, DPR extraction, PPE computer vision, Error Level Analysis (ELA), and satellite change detection are analytical modules. They are **not** the product's identity.

### Conceptual Model

```text
  PROMISE
     ↓
   CLAIM
     ↓
OBSERVATION
     ↓
  CONTEXT
     ↓
 ASSESSMENT
     ↓
  DECISION
     ↓
   MEMORY
```

Every state transition connects to immutable provenance:
- **Source**: DPR, contractor claim, field inspector, Sentinel-2 STAC API, human authority.
- **Actor**: User ID, role, organization.
- **Timestamp**: Precise ISO acquisition/event timestamps.
- **Evidence**: Hash-verified file artifacts and structured telemetry.
- **State Delta**: Previous state $\rightarrow$ New state.

---

## 4. Complete Assurance Lifecycle

```text
PROJECT
   ↓
DPR DOCUMENT
   ↓
CLASSIFICATION GATING
   ↓
STRUCTURED EXTRACTION
   ↓
PROJECT BASELINE (PROMISE)
   ↓
AUTHORITY BASELINE APPROVAL
   ↓
ASSURANCE CYCLE
   ↓
CONTRACTOR PROGRESS CLAIM
   ↓
MULTI-SOURCE EVIDENCE (FIELD / SAFETY / FORENSIC / SATELLITE)
   ↓
AUTOMATED VERIFICATION
   ↓
INDEPENDENT CORROBORATION
   ↓
ASSURANCE FINDING
   ↓
AUTHORITY GOVERNANCE DECISION
   ↓
ASSURANCE REPORT
   ↓
PROJECT JOURNEY / CHANGE HISTORY
```

### Lifecycle Stage Breakdown

1. **DPR Ingestion**: Project documentation is uploaded and hash-verified.
2. **Classification Gating**: Atlas determines whether the document can be treated as an authoritative DPR (`BASELINE_READY` vs `UNCERTAIN` vs `INVALID`).
3. **Structured Extraction**: Extracts BOQ items, milestone schedules, financial allocations, timelines, technical specifications, and compliance clearances.
4. **Project Baseline**: The extracted DPR becomes the reference promise against which execution is evaluated.
5. **Authority Baseline Approval**: An authority officer reviews and formally approves the baseline before execution assurance begins.
6. **Assurance Cycle**: A time-bounded cycle (e.g., quarterly or monthly) is opened for execution monitoring.
7. **Contractor Progress Claim**: The contractor submits a progress claim detailing completed work and milestones.
8. **Multi-Source Evidence**: Field photos, safety inspections, document proofs, and satellite observations are attached to the cycle.
9. **Verification**: Atlas checks the claim against individual observations to identify variances.
10. **Corroboration**: Atlas evaluates whether independent evidence sources converge or diverge.
11. **Assurance Finding**: A structured finding (`CLEAR`, `REVIEW_REQUIRED`, `CORROBORATED_CONCERN`) is raised.
12. **Authority Governance Decision**: A human officer reviews the evidence synthesis and records an explicit decision (`APPROVE`, `REINVESTIGATION_REQUESTED`, `EVIDENCE_REQUIRED`, `OVERRIDE`).
13. **Assurance Report**: An immutable, audit-ready report is generated.
14. **Project Journey**: The complete sequence is appended to the project's permanent timeline.

---

## 5. Current Atlas Capabilities

### A. Project & DPR Intelligence
- **DPR Upload & Hash Verification**: SHA-256 integrity verification on all uploaded DPR documents.
- **Document Classification Gating**: Deterministic classification gating (`BASELINE_READY`, `UNCERTAIN`, `INVALID`). Uncertain documents produce provisional intelligence without creating authoritative baselines.
- **Structured Extraction**: Page-aware extraction of BOQ line items, milestone schedules, timelines, budgets, and environmental/regulatory clearances.
- **Financial & BOQ Reconciliation**: Automatic cross-validation of milestone weightages, financial values, and unit detection (Crore, Lakh, Rupees).
- **Baseline Versioning & Approval**: Full version history of baselines with mandatory human authority approval workflows.

### B. Execution Assurance
- **Time-Bounded Assurance Cycles**: Creation, tracking, and formal closure of cycle-based monitoring windows.
- **Milestone-Linked Claims**: Dropdown-linked contractor claim submission ensuring canonical milestone identity UUID linkage across downstream verification.
- **Role-Aware Workflows**: Strict Role-Based Access Control (RBAC) supporting `AUTHORITY`, `CONTRACTOR`, and `INSPECTOR` roles.

### C. Multi-Source Evidence Architecture
- **Contractor Claims**: Self-declared physical and financial progress.
- **Field & Progress Evidence**: Geotagged inspection photographs and ground-truth progress reports.
- **Safety Evidence**: Automated PPE compliance detection (Hardhats, Safety Vests, Boots) using computer vision.
- **Supporting Document Evidence**: Forensic Error Level Analysis (ELA) and file tamper verification.
- **Satellite Evidence**: Independent macro-level observation using Sentinel-2 L2A STAC Earth Observation data.

> ⚠️ **IMPORTANT ARCHITECTURAL NOTE**: Satellite imagery is **one independent evidence source** within Atlas's broader multi-source architecture. It is not treated as absolute ground truth and does not define Atlas.

---

## 6. Evidence Architecture & Provenance

```text
                        CONTRACTOR PROGRESS CLAIM
                                    │
          ┌─────────────────────────┼─────────────────────────┐
          ↓                         ↓                         ↓
    FIELD EVIDENCE           SAFETY EVIDENCE          DOCUMENT EVIDENCE
 (Geotagged Photos)         (PPE CV Detection)      (Forensic ELA Analysis)
          │                         │                         │
          └─────────────────────────┼─────────────────────────┘
                                    ↓
                           AUTOMATED VERIFICATION
                                    ↑
                           SATELLITE EVIDENCE
                      (Sentinel-2 STAC Imagery)
```

### Provenance Tracking
Every evidence artifact persisted in Atlas contains structured metadata:
- `project_id` & `cycle_id` linkage
- `evidence_type` (`FIELD_PROGRESS`, `SAFETY_INSPECTION`, `DOCUMENT_PROOF`, `SATELLITE_OBSERVATION`)
- `sha256_hash` file integrity lock
- `submitted_by_user_id` & `actor_role`
- `captured_at` & `registered_at` ISO timestamps
- `location` coordinates (`latitude`, `longitude`, `bbox`)
- `analysis_results` (PPE counts, ELA tamper metrics, STAC scene IDs)

---

## 7. Verification vs. Corroboration Philosophy

Atlas explicitly separates single-source verification from multi-source corroboration.

```text
VERIFICATION: "How does a specific observation compare against the contractor's claim?"
CORROBORATION: "Do independent evidence sources support or contradict one another?"
```

### Corroboration Outcomes

| Status | Definition |
| :--- | :--- |
| **`CLEAR`** | Independent observations consistently support the contractor's claim within tolerance limits ($\le 5\%$). |
| **`CORROBORATED_CONCERN`** | Multiple independent sources (e.g., Satellite + Field Inspection) converge to confirm a significant negative variance ($> 10\%$). |
| **`INCONCLUSIVE`** | Independent sources contradict each other (e.g., Field photo indicates progress, Satellite indicates no change). |
| **`INSUFFICIENT_EVIDENCE`** | Fewer than two independent observation sources exist for the cycle. |
| **`REVIEW_REQUIRED`** | Variance exceeds threshold and requires human authority review. |

### Governance Principles
1. **Absence of evidence is not evidence of wrongdoing**: When satellite data is obstructed by clouds or field evidence is pending, Atlas reports `INSUFFICIENT_EVIDENCE` rather than scoring a failure.
2. **Honesty over certainty**: Atlas never fabricates artificial confidence scores when evidence is missing.

---

## 8. Human Governance & Accountability

Atlas operates under a strict human-in-the-loop governance mandate:

```text
ATLAS  ──►  ANALYZE  ──►  COMPARE  ──►  SURFACE  ──►  EXPLAIN  ──►  PRESENT EVIDENCE
                                                                          │
                                                                          ▼
                                                                  HUMAN AUTHORITY
                                                                          │
                                                                          ▼
                                                                   ACCOUNTABLE DECISION
```

### Authority Actions
- **`APPROVE`**: Confirm claim and authorize disbursement.
- **`REQUEST_REINVESTIGATION`**: Flag contradictory evidence and dispatch field inspectors.
- **`REQUEST_EVIDENCE`**: Pause cycle pending additional documentation.
- **`OVERRIDE`**: Exercise administrative discretion with mandatory written audit rationale.

Every decision permanently records:
- Authority User ID & Role
- Decision Rationale (minimum 3 characters)
- Timestamp
- Baseline & Cycle state snapshot at decision time

---

## 9. Project Journey / Change History (Round 2 Centerpiece)

> **"The current state tells you WHERE the project is. Change History tells you HOW it got there."**

Atlas surfaces a dedicated **Project Journey** timeline that appends every major domain lifecycle event into a persistent, append-only project timeline:

```text
── Baseline & Setup Phase ────────────────────────────────────────────────────────
[2026-08-01 09:00] PROJECT_CREATED          │ Chennai Metro Rail Phase II Corridor 4 initialized
[2026-08-01 10:15] DPR_SUBMITTED            │ CMRL_Phase_II_Corridor_4_DPR.pdf uploaded (SHA-256 verified)
[2026-08-01 10:16] BASELINE_GENERATED       │ Version 1 generated (12 Milestones, ₹1,250 Cr budget)
[2026-08-01 11:30] BASELINE_APPROVED        │ Baseline V1 formally approved by Authority

── Cycle 01 (CLOSED) ─────────────────────────────────────────────────────────────
[2026-08-15 14:00] CYCLE_STARTED            │ Assurance Cycle 01 opened (2026-08-01 to 2026-08-31)
[2026-08-18 16:20] PROGRESS_CLAIMED         │ Contractor claimed 72.0% physical progress
[2026-08-19 09:10] FIELD_EVIDENCE_ADDED     │ Geotagged inspection photos uploaded (63.0% field progress)
[2026-08-19 09:12] SAFETY_ANALYSIS_COMPLETED│ PPE Computer Vision analysis finished (3 Hardhats, 1 Vest)
[2026-08-20 11:00] SATELLITE_ADDED          │ Sentinel-2 scene C1 acquired (25.83% observed change)
[2026-08-20 11:01] VERIFICATION_COMPLETED   │ Discrepancy 34.56% detected (Claim: 72% vs Observed: 37.44%)
[2026-08-20 11:02] CORROBORATION_ASSESSED   │ Corroboration status: INCONCLUSIVE (Field 63% vs Satellite 25.83%)
[2026-08-20 14:00] FINDING_RAISED           │ Finding raised: REVIEW_REQUIRED
[2026-08-21 10:00] AUTHORITY_DECISION       │ Action: CONFIRM_CONCERN recorded by Authority
[2026-08-21 10:01] REPORT_GENERATED         │ Audit report RPT-20260821-0001 published
[2026-08-21 10:05] CYCLE_CLOSED             │ Assurance Cycle 01 closed

── Cycle 02 (OPEN / ACTIVE DEMO STATE) ───────────────────────────────────────────
[2026-09-01 09:00] CYCLE_STARTED            │ Assurance Cycle 02 opened (2026-09-01 to 2026-12-31)
[2026-09-05 11:15] PROGRESS_CLAIMED         │ Contractor claimed 78.0% physical progress for Milestone 05
[2026-09-06 14:30] FIELD_EVIDENCE_ADDED     │ Field inspection added (63.0% observed progress)
[2026-09-07 10:00] SATELLITE_ADDED          │ Sentinel-2 scene C2 acquired (25.83% observed change)
[2026-09-07 10:01] VERIFICATION_COMPLETED   │ Discrepancy 33.59% detected (Claim: 78% vs Observed: 44.41%)
[2026-09-07 10:02] CORROBORATION_ASSESSED   │ Corroboration status: INCONCLUSIVE (Field vs Satellite divergence)
[2026-09-07 10:05] FINDING_RAISED           │ Finding raised: REVIEW_REQUIRED (Awaiting Authority Decision)
```

Clicking any event in the Project Journey exposes the full state snapshot, underlying evidence, actor attribution, and decision context.

---

## 10. Flagship Demo Project: Chennai Metro Rail Phase II

Atlas includes a synthetic, end-to-end demonstration dataset based on the **Chennai Metro Rail Project (Phase II - Corridor 4)**:

- **Project ID**: `PRJ-CMRL-P2-C4` (or canonical `CMRL-P2-C4`)
- **Project Name**: Chennai Metro Rail Phase II Corridor 4 (Lighthouse $\leftrightarrow$ Poonamallee Bypass)
- **Client Authority**: Chennai Metro Rail Limited (CMRL)
- **Contractor**: L&T / CMRL
- **Sanctioned Budget**: ₹1,250 Cr
- **Canonical Coordinates**: `latitude: 13.05`, `longitude: 80.21`
- **Canonical Bounding Box**: `[80.15, 13.02, 80.27, 13.08]`
- **Baseline Date**: `2021-06-01`

*Note: This dataset is synthetic and used strictly for demonstration purposes. It is not an official government deployment.*

### Live Demo Satellite Evidence Parameters
- **Provider**: Sentinel-2 L2A via Element84 Earth-Search STAC API
- **Baseline Acquisition**: 30 May 2021
- **Current Acquisition**: 15 July 2026
- **Observed Surface Change**: 25.83%
- **Observation Confidence**: 61.5%

### Demo Assurance Cycles

#### Cycle 01 (CLOSED)
- **Contractor Claim**: 72.0% progress
- **Evidence Attached**: Field Inspection, PPE Safety Photos, Document Proofs, Sentinel-2 Satellite Observation
- **Observed Aggregate**: 37.44%
- **Verification Result**: `REVIEW_REQUIRED` (Variance: 34.56 percentage points)
- **Corroboration**: `INCONCLUSIVE` (Field Progress: 63% vs Satellite: 25.83%)
- **Authority Action**: `CONFIRM_CONCERN` & `CLOSE`
- **Report**: Generated (`RPT-20260821-0001`)

#### Cycle 02 (OPEN / FINDING_RAISED)
- **Contractor Claim**: 78.0% progress
- **Evidence Attached**: Field Progress (63%), Sentinel-2 Satellite (25.83%)
- **Observed Aggregate**: 44.41%
- **Verification Result**: `REVIEW_REQUIRED` (Variance: 33.59 percentage points)
- **Corroboration**: `INCONCLUSIVE`
- **Current Status**: `FINDING_RAISED` (Awaiting Authority Decision)

---

## 11. Canonical System Architecture

```mermaid
flowchart TD
    subgraph UI ["Frontend (Next.js / TypeScript / React)"]
        DASH ["Atlas Dashboard"]
        EXEC ["Execution Workspace"]
        JOURNEY ["Project Journey Timeline"]
    end

    subgraph API ["Canonical API Layer (/api/v1)"]
        DPR_EP ["/projects/{id}/dprs"]
        CYCLE_EP ["/assurance-cycles"]
        SAT_EP ["/evidence/satellite"]
        DEC_EP ["/decisions"]
    end

    subgraph ENGINE ["Assurance & Intelligence Engines"]
        DPR_ENG ["DPR Extraction & Classification Engine"]
        VERIF_ENG ["Verification & Corroboration Engine"]
        SAT_ENG ["Sentinel-2 STAC Earth Observation Adapter"]
        CV_ENG ["YOLOv8 PPE Vision & Forensics"]
        REPORT_ENG ["Assurance Report Generator"]
    end

    subgraph DB ["SQL Persistence Layer (SQLAlchemy ORM)"]
        PROJ_TBL [("Project / Baseline / Milestone")]
        CYCLE_TBL [("Assurance Cycle / Claim")]
        EVID_TBL [("Evidence Artifacts / Hashes")]
        EVENT_TBL [("ChangeEvent (Project Journey)")]
    end

    UI --> API
    API --> ENGINE
    ENGINE --> DB
    DB --> JOURNEY
```

```text
                          ATLAS WEB APP
                   (Next.js / TypeScript / React)
                                │
                                ▼
                       CANONICAL API LAYER
                            (/api/v1)
                                │
       ┌────────────────────────┼────────────────────────┐
       ↓                        ↓                        ↓
  PROJECT & DPR             ASSURANCE                 PROJECT
  INTELLIGENCE              WORKFLOW                  JOURNEY
 (dpr_engine.py)       (assurance_router.py)    (change_events.py)
       │                        │                        │
       └────────────────────────┼────────────────────────┘
                                ↓
                      SQL PERSISTENCE LAYER
                         (SQLAlchemy ORM)
                                │
       ┌────────────────────────┼────────────────────────┐
       ↓                        ↓                        ↓
DOCUMENT/FORENSIC            SATELLITE                 REPORT
    EVIDENCES                 ENGINE                  GENERATOR
(forensics/ppe.py)         (satellite.py)       (report_generator.py)
```

### Core SQL Domain Entities
- `Project`: Core project metadata, budget, coordinates, and bounding box.
- `User` & `Contractor`: Auth personas with RBAC roles (`AUTHORITY`, `CONTRACTOR`, `INSPECTOR`).
- `DPRDocument`: Uploaded document metadata, validation status, SHA-256, and extracted JSON.
- `ProjectBaseline`: Extracted baseline specifications, BOQ items, and approval state.
- `Milestone`: Baseline milestone schedule, sequence order, financial value, and target dates.
- `ComplianceFinding`: Regulatory/clearance compliance items.
- `AssuranceCycle`: Time-bounded cycle monitoring state.
- `ProgressClaim`: Contractor progress claims with linked milestone UUIDs.
- `EvidenceArtifact`: Multi-source evidence records with SHA-256 hashes and telemetry.
- `VerificationResult` & `CorroborationResult`: Calculated variance and multi-source convergence metrics.
- `GovernanceDecision`: Authority decision logs with rationale.
- `AssuranceReport`: Generated report snapshots.
- `ChangeEvent`: Permanent domain event timeline for the Project Journey.

---

## 12. AI/ML vs. Deterministic Logic

> **"AI observes and assists; deterministic logic enforces workflow and governance."**

| Analytical / AI Capabilities | Deterministic & Governance Logic |
| :--- | :--- |
| **PDF OCR & Layout Analysis**: Text & table extraction | **Classification Gating**: `BASELINE_READY` rules |
| **DPR Classification**: Semantic document type detection | **Baseline Versioning**: Milestone linkage & approval locks |
| **PPE Computer Vision**: Hardhat/vest detection | **Financial Reconciliation**: BOQ budget math |
| **Image Forensics**: Error Level Analysis (ELA) tamper scores | **Claim Verification**: Variance threshold math ($\le 10\%$) |
| **Satellite STAC Integration**: Surface change detection | **RBAC & Governance**: Role enforcement & decision persistence |
| **Narrative Generation**: Report summary synthesis | **Project Journey**: Event logging & audit immutability |

---

## 13. Why Atlas Assurance ≠ Generic RAG Chatbot

| Feature | Generic RAG Chatbot | Atlas Infrastructure Assurance |
| :--- | :--- | :--- |
| **Primary Focus** | Answers one-off questions about PDFs | Governs longitudinal project execution |
| **State Management** | Ephemeral chat context | Persistent SQL domain model across years |
| **Evidence Handling** | Single document text retrieval | Multi-source evidence (Field, Safety, Satellite, Forensics) |
| **Verification** | Generates text summaries | Calculates quantitative variance and corroboration |
| **Uncertainty** | Hallucinates or gives generic answers | Surfaces explicit `INSUFFICIENT_EVIDENCE` / `INCONCLUSIVE` |
| **Governance** | No approval workflow | Mandatory human authority decision gates |
| **History** | Chat message log | Complete, inspectable Project Journey timeline |

---

## 14. Impact & Stakeholder Value

- **Infrastructure Authorities**: Continuous visibility into whether physical execution matches approved baseline promises.
- **Project Owners & Funders**: Financial variance detection preventing over-disbursement.
- **Auditors**: Complete audit trail connecting initial DPR promises to field evidence and final decisions.
- **Field Inspectors**: Standardized evidence submission directly attached to active assurance cycles.
- **Contractors**: Transparent claim evaluation based on objective, multi-source evidence.

---

## 15. Limitations & Boundaries

1. **Satellite Dependencies**: Satellite verification requires valid project bounding box geometry, realistic baseline dates, and Sentinel-2 STAC provider availability. Satellite imagery provides macro-level surface observation, not complete ground truth.
2. **Environment & Database**: Development and demo environments run on SQLite with SQLAlchemy ORM. Production migrations are managed via Alembic.
3. **Demo Dataset Notice**: The Chennai Metro Rail Phase II project dataset (`CMRL-P2-C4`) is a synthetic demonstration dataset and does not represent an official live deployment with CMRL.
4. **AI Decision Boundaries**: AI/ML outputs serve as analytical signals for human authority review. Atlas does not make autonomous administrative or legal decisions.

---

## 16. Technology Stack

### Frontend
- **Framework**: Next.js (React 18, App Router)
- **Language**: TypeScript
- **Styling**: Vanilla CSS Design System with dark mode glassmorphism & responsive layouts

### Backend
- **Framework**: FastAPI (Python 3.9+)
- **ORM & Database**: SQLAlchemy ORM with SQLite (Development/Demo)
- **Migrations**: Alembic
- **Authentication**: JWT Bearer Tokens with Passlib/Bcrypt & RBAC

### Computer Vision & Analytics
- **Document Processing**: PyPDF, pdfplumber, OpenCV
- **Safety Vision**: YOLOv8 / SAHI PPE detection pipeline
- **Forensics**: Error Level Analysis (ELA) image processing
- **Satellite**: Sentinel-2 L2A STAC API via Element84, Rasterio, Shapely

---

## 17. Setup & Demo Instructions

### Prerequisites
- Python 3.9+
- Node.js 18+

### 1. Backend Setup

```bash
cd backend

# Install dependencies
pip install -r requirements.txt

# Start FastAPI backend server
python3 -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

Backend server runs at: `http://127.0.0.1:8000`
API Documentation (Swagger): `http://127.0.0.1:8000/docs`

### 2. Frontend Setup

```bash
cd infra-ai-app

# Install dependencies
npm install

# Start Next.js development server
npm run dev
```

Frontend app runs at: `http://localhost:3000`

### 3. Running the Flagship Chennai Metro Demo Walkthrough

1. **Sign In**: Select **Authority Demo Login** (`authority@nhai.gov.in`) or **Contractor Demo Login** (`contractor@lnt.com`).
2. **Select Project**: Choose **Chennai Metro Rail Phase II Corridor 4** (`PRJ-CMRL-P2-C4`).
3. **Open Active Assurance Cycle**: Navigate to active **Assurance Cycle 02** (2026-09-01 $\rightarrow$ 2026-12-31).
4. **Review Contractor Claim**: Inspect the contractor's **78.0% progress claim** submitted for Milestone 05.
5. **Inspect Multi-Source Evidence**: Review attached field progress photos (63.0%) and Sentinel-2 satellite change observations (25.83%).
6. **Open Automated Verification**: Review the calculated aggregate observation (**44.41%**) versus the claimed **78.0%**.
7. **Evaluate Variance**: Observe the **33.59 percentage-point variance** flagged by the assurance engine.
8. **Inspect Corroboration**: Observe the **`INCONCLUSIVE`** corroboration status triggered due to divergence between field (63%) and satellite (25.83%) observations.
9. **Review Raised Finding**: Inspect the active **`REVIEW_REQUIRED`** finding currently raised on Cycle 02.
10. **Record Authority Decision**: Switch to **Authority** persona and record an explicit governance decision (`CONFIRM_CONCERN` or `REQUEST_REINVESTIGATION`) with written rationale.
11. **Generate Assurance Report**: Export the tamper-evident PDF/HTML Assurance Report (`RPT-20260907-0002`).
12. **Inspect Project Journey**: Open the **Project Journey** tab to review the complete, interactive change history timeline tracing how the project reached its current state.

---

### Team — Strawhats
> **Made for FARAWAY 2026 Round 2**

- **Sumit Das** — [@Sumit-ai-dev](https://github.com/Sumit-ai-dev)
- **Sakshi Kasat** — [@SakshiKasat18](https://github.com/SakshiKasat18)
- **Abhay Anand** — [@abhayDoes](https://github.com/abhayDoes)

