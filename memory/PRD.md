# Atlas Assurance — Frontend Polish PRD

## Original Problem
Redesign the existing Atlas Assurance frontend to a professional, light theme suitable for infrastructure governance (government/enterprise), preserving all existing backend contracts and workflows: **DPR → Baseline → Approval → Execution → Evidence → Verification → Finding → Decision → Report → Project Journey**.

## Sessions Completed
### Session 1 (Initial redesign)
- Backend brought online (missing deps installed, 3.4 GB pip cache freed)
- Frontend supervisor routed to Next.js app; CORS opened for preview origin
- **Verification** screen: prominent Claim vs Observed vs Variance grid, verdict chip, evidence sufficiency, corroboration panel
- **Finding** and **Decision** workspaces polished (Atlas Assessment vs Authority Action)
- **Assurance Chain**: horizontal Promise → Claim → Observation → Verification → Finding → Decision strip
- **Project Journey**: tone-coded longitudinal timeline with sticky "What Changed" panel
- **Light-theme cleanup**: SourceStatus, WorkflowLifecycleStep, ProcessingStep, SatelliteImage
- Pre-existing backend lint issues fixed (E722, F821, F811)

### Session 2 (Evidence polish + Presenter Mode)
- **Evidence group headers** now show category icon (Field/Safety/Satellite/Documents), item count chip, and empty-state prompt
- **CanonicalEvidenceItem** (Field / Safety / Supporting Document card): light-theme surfaces, larger "% observed" metric, chip badge for stage, dedicated inner cards for PPE Analysis / Image Integrity / Provider metadata using surface-2 wrapper
- **CanonicalSatelliteEvidence**: cleaner metric row, warning banner for non-production provider records uses `chip-warning` styling, evidence-details drawer respects light theme
- **EvidenceWorkspace top summary**: 5-column overview grid showing Independent Sources (out of 4) + counts per Field / Safety / Satellite / Documents
- **TransitionChart** and **LandCoverComparison** bars re-toned to `--warning` / `--muted-2` / `--primary`
- **Presenter Mode toggle** (new button in header):
  - Persisted in localStorage (`atlas_presenter_mode`)
  - Hides user email row and Delete Project button
  - Hides Projects toolbar refresh/new buttons
  - Enlarges workflow lifecycle chips slightly
  - **Does not** hide any assurance workflow functionality, does not alter routing, does not touch data

## What Was Preserved (across both sessions)
- All backend contracts (`/api/v1/*`)
- All API bindings in `atlasApi.ts`
- Original component filenames and routes
- Original workflow states/enums (VERIFIED / REVIEW_REQUIRED / INCONCLUSIVE / INSUFFICIENT_EVIDENCE)
- Existing satellite / DPR / baseline / evidence logic

## Files Changed (Session 2)
- `/app/infra-ai-app/src/components/AtlasDashboard.tsx` — Evidence card polish + Presenter Mode toggle wiring

## Files Changed (Session 1, unchanged)
- `/app/backend/.env`
- `/etc/supervisor/conf.d/supervisord.conf`
- `/app/frontend` → symlink to `/app/infra-ai-app`
- `/app/infra-ai-app/.env`, `next.config.ts`
- Backend lint fixes in `fetch_indian_pics.py`, `main.py`, `test_phase1d1_engine.py`

## Backlog (P1/P2)
- Deeper polish of `LegacyEvidenceWorkspace` inner sections (`EvidenceSectionHeader`, `EvidenceLine`)
- E2E automated test suite

## Demo Instructions
1. Open the preview URL.
2. Click **Authority** on the landing page.
3. Select **Chennai Metro Rail Project – Phase II** in the sidebar.
4. Walk **DPR → Baseline → Approval → Execution → Evidence → Verification → Finding → Decision → Report → Project Journey** via top lifecycle chips or sidebar.
5. Optionally click the **Presenter** chip in the header to quiet the workspace chrome for a live demo.
