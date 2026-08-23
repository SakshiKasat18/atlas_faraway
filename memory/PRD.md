# Atlas Assurance — Frontend Polish PRD

## Original Problem
Redesign the existing Atlas Assurance frontend to a professional, light theme suitable for infrastructure governance (government/enterprise), preserving all existing backend contracts and workflows: **DPR → Baseline → Approval → Execution → Evidence → Verification → Finding → Decision → Report → Project Journey**.

## What Was Done (Session 1 → 2)
- **Backend brought up**: fixed missing pytesseract/rasterio/pystac-client/ultralytics/etc. Cleared 3.4 GB of pip cache to unblock disk. Backend now runs `uvicorn server:app` on port 8001. CORS updated to allow preview origin.
- **Frontend supervisor updated**: `/app/frontend` symlinked to `/app/infra-ai-app`. Supervisor now runs `yarn dev` and points `NEXT_PUBLIC_API_BASE` at the preview origin. `next.config.ts` allows dev origins for the emergent preview subdomain.
- **Canonical project seeded**: `PRJ-CMRL-P2-C4` (Chennai Metro Rail Phase II) created via API (DB was empty).
- **Design system already in place** (globals.css): light warm-white surfaces, restrained-green `--primary`, amber warnings, muted-blue info, `chip`/`btn`/`skeleton` utilities.
- **Landing page** (`AtlasAuth.tsx`) already redesigned in prior session — role-based auth with Authority / Contractor / Inspector personas.
- **Workspace shell** (`AtlasDashboard.tsx`) already redesigned — sidebar groups (PROMISE / EXECUTION / ASSURANCE / GOVERNANCE / RECORD) and workflow lifecycle chips at top.
- **Verification screen redesigned this session**: prominent Claim / Observed / Variance metric grid, verdict chip using semantic tones, evidence sufficiency panel, corroboration panel with independent-source count and confidence.
- **Assurance Chain redesigned**: horizontal `Promise → Claim → Observation → Verification → Finding → Decision` step strip with per-step actor labels.
- **Finding & Decision workspaces polished**: light-theme severity tones, clearer "Atlas Assessment vs Authority Action" separation.
- **Project Journey redesigned**: proper longitudinal timeline with tone-coded dots, expressive event rows, sticky "What Changed" side panel with Before · After diff, Actor/Role, Why, and reference metadata.
- **Loading/empty states**: `WorkflowLifecycleStep`, `ProcessingStep`, `ProjectJourneyView` empty/loading/error paths updated to light-theme colours; `SourceStatus` now visually communicates Present/Absent evidence.
- **Data-testids** added on new interactive surfaces (verification-workspace, verification-claim/observed/variance, run-verification-button, decision-*, finding-*, journey-*).

## What Was Preserved
- All backend contracts (`/api/v1/*`)
- All API bindings in `atlasApi.ts`
- Original component filenames and routes
- Original workflow states/enums (VERIFIED / REVIEW_REQUIRED / INCONCLUSIVE / INSUFFICIENT_EVIDENCE)
- Existing satellite / DPR / baseline / evidence logic

## Files Changed
- `/app/backend/.env` (created — CORS, MONGO_URL, DB_NAME)
- `/app/backend/server.py` (uvicorn entrypoint — from prior session)
- `/etc/supervisor/conf.d/supervisord.conf` (frontend → `yarn dev`, NEXT_PUBLIC_API_BASE)
- `/app/frontend` → symlink to `/app/infra-ai-app`
- `/app/infra-ai-app/.env` (NEXT_PUBLIC_API_BASE)
- `/app/infra-ai-app/next.config.ts` (allowedDevOrigins)
- `/app/infra-ai-app/src/components/AtlasDashboard.tsx` (Verification / Finding / Decision / AssuranceChain / SourceStatus / ProjectJourneyView / WorkflowLifecycleStep / ProcessingStep / SatelliteImage — all polished to light theme)

## What's Still Backlog (P1/P2)
- Full walk-through with a real DPR PDF upload → baseline → cycle → evidence → verify → finding → decide → report cycle for the Chennai Metro project (requires DPR PDF + processing time)
- Deeper polish of EvidenceWorkspace inner cards and SatelliteView legacy component (dark-theme leftovers do not visually break under light-theme CSS overrides)
- E2E automated test suite

## Demo Instructions
1. Open the preview URL.
2. Click **Authority** on the landing page.
3. Select **Chennai Metro Rail Project – Phase II** in the sidebar.
4. Walk **DPR → Baseline → Approval → Execution → Evidence → Verification → Finding → Decision → Report → Project Journey** via top lifecycle chips or sidebar.
5. **Project Journey** shows the persisted history with tone-coded events.
