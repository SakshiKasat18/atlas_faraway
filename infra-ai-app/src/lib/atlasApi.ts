/**
 * atlasApi.ts
 * Atlas Core API client for the Phase 1D1+ backend.
 * All calls target /api/v1/ and inject JWT Bearer tokens as required.
 */

const ATLAS_ORIGIN = process.env.NEXT_PUBLIC_API_BASE || "http://127.0.0.1:8000";
const ATLAS_BASE = ATLAS_ORIGIN + "/api/v1";

export function atlasAssetUrl(path: string | null | undefined): string | null {
  if (!path) return null;
  return path.startsWith("http") ? path : `${ATLAS_ORIGIN}${path}`;
}

// ── Token Helpers ─────────────────────────────────────────────────────────────

export function getAtlasToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem("atlas_jwt");
}

export function setAtlasToken(token: string): void {
  localStorage.setItem("atlas_jwt", token);
}

export function clearAtlasToken(): void {
  localStorage.removeItem("atlas_jwt");
  localStorage.removeItem("atlas_user");
}

export function getStoredUser(): AtlasUser | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = localStorage.getItem("atlas_user");
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

function authHeaders(): Record<string, string> {
  const token = getAtlasToken();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

async function atlasPost<T>(path: string, body: unknown, requireAuth = true): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (requireAuth) Object.assign(headers, authHeaders());
  const r = await fetch(`${ATLAS_BASE}${path}`, {
    method: "POST",
    headers,
    body: JSON.stringify(body),
  });
  if (!r.ok) {
    const err = await r.json().catch(() => ({ detail: r.statusText }));
    throw new Error(typeof err.detail === "string" ? err.detail : JSON.stringify(err.detail));
  }
  return r.json();
}

async function atlasGet<T>(path: string, requireAuth = true, signal?: AbortSignal): Promise<T> {
  const headers: Record<string, string> = requireAuth ? authHeaders() : {};
  const r = await fetch(`${ATLAS_BASE}${path}`, { headers, signal });
  if (!r.ok) {
    const err = await r.json().catch(() => ({ detail: r.statusText }));
    throw new Error(typeof err.detail === "string" ? err.detail : JSON.stringify(err.detail));
  }
  return r.json();
}

async function atlasDelete<T>(path: string): Promise<T> {
  const headers: Record<string, string> = { ...authHeaders() };
  const r = await fetch(`${ATLAS_BASE}${path}`, { method: "DELETE", headers });
  if (!r.ok) {
    const err = await r.json().catch(() => ({ detail: r.statusText }));
    throw new Error(typeof err.detail === "string" ? err.detail : JSON.stringify(err.detail));
  }
  return r.json();
}

// ── Types ─────────────────────────────────────────────────────────────────────

export type AtlasUser = {
  id: string;
  email: string;
  full_name: string;
  role: "AUTHORITY" | "CONTRACTOR" | "INSPECTOR";
  organization: string | null;
  is_active: boolean;
  created_at: string;
};

export type AtlasAuthResponse = {
  access_token: string;
  token_type: string;
  user: AtlasUser;
};

export type AtlasProject = {
  id: string;
  name: string;
  client_authority: string;
  project_type: string;
  location_name: string | null;
  sanctioned_budget_cr: number | null;
  planned_start_date: string | null;
  planned_end_date: string | null;
  created_at: string;
};

export type AtlasDprDocument = {
  id: string;
  file_name: string;
  sha256: string;
  validation_status: "UPLOADED" | "VALIDATED" | "REVIEW_REQUIRED" | "BASELINE_READY" | "APPROVED" | "INVALID";
  page_count: number | null;
  created_at: string;
};

export type AtlasProcessResult = {
  status: "SUCCESS" | "REVIEW_REQUIRED" | "REJECTED";
  is_valid: boolean;
  requires_review?: boolean;
  baseline_id?: string;
  baseline_version?: number;
  sanctioned_budget_cr?: number | null;
  milestones_count?: number;
  compliance_findings_count?: number;
  deterministic_checks?: Record<string, unknown>;
  errors?: string[];
  warnings?: string[];
  provisional_intelligence?: Record<string, unknown>;
  classification?: {
    document_type: string;
    confidence: number;
    reason?: string;
  };
};

export type AtlasMilestone = {
  id: string;
  sequence: number;
  name: string;
  description: string | null;
  physical_weightage_pct: number | null;
  financial_value_cr: number | null;
  start_date?: string | null;
  end_date?: string | null;
  target_date?: string | null;
  duration_days?: number | null;
  source_page?: number | null;
  evidence_snippet?: string | null;
  status: string;
};

export type AtlasBoqItem = {
  item_id?: string | null;
  description?: string | null;
  quantity?: number | string | null;
  unit?: string | null;
  rate?: number | string | null;
  amount?: number | string | null;
  category?: string | null;
  source_page?: number | null;
};

export type AtlasBaseline = {
  baseline_id: string;
  project_id: string;
  dpr_document_id?: string;
  version_number: number;
  is_approved: boolean;
  approved_at: string | null;
  approved_by?: string | null;
  approval_notes?: string | null;
  project_name: string | null;
  extracted_project_id?: string | null;
  location_name?: string | null;
  authority: string | null;
  contractor_name: string | null;
  sanctioned_budget_cr: number | null;
  duration_months: number | null;
  start_date: string | null;
  end_date: string | null;
  technical_specifications: Record<string, unknown>;
  boq_items: AtlasBoqItem[];
  boq_completeness?: string | null;
  boq_total_cr?: number | null;
  compliance_accounting?: {
    total_loaded?: number;
    evaluated?: number;
    skipped?: number;
    silent_drops?: number;
    warnings?: number;
    passed?: number;
    failed?: number;
    not_checked?: number;
    insufficient_evidence?: number;
    not_applicable?: number;
  } | Record<string, unknown>;
  document_classification?: {
    document_type?: string;
    confidence?: number;
    reason?: string;
  };
  validation_details?: {
    total_pages?: number;
    text_pages?: number;
    ocr_pages?: number;
    table_pages?: number;
    pages_failed?: number;
    [key: string]: unknown;
  };
  milestones: AtlasMilestone[];
  deterministic_checks: Record<string, unknown> & {
    risk_score?: AtlasRiskScore;
  };
  provenance: Record<string, unknown>;
};

export type AtlasComplianceFinding = {
  rule_id: string;
  category: string;
  severity: "mandatory" | "conditional" | "best_practice" | "advisory";
  status:
    | "PASS"
    | "FAIL"
    | "WARNING"
    | "NOT_APPLICABLE"
    | "NOT_CHECKED"
    | "INSUFFICIENT_EVIDENCE"
    | "PRESENT"   // legacy clearance alias for PASS
    | "MISSING"   // legacy clearance alias for INSUFFICIENT_EVIDENCE
    | "EXPIRED";  // clearance-specific state (alias for WARNING)
  reason: string | null;
  evidence_text: string | null;
  page_number: number | null;
  confidence: number;
  source_document: string | null;
  clause_ref?: string | null;
  remedy_hint: string | null;
  finding_type?: "compliance_rule" | "statutory_clearance";
  display_name?: string | null;
  clearance_code?: string | null;
};

export type AtlasRiskComponent = {
  score: number;
  max: number;
  notes?: string[];
  fails?: number;
  warnings?: number;
  missing?: number;
  expired?: number;
};

export type AtlasRiskScore = {
  total_risk_score: number;
  compliance_pct: number;
  risk_level: string;
  recommendation: string;
  recommendation_label?: string;
  breakdown?: {
    cost_integrity_risk?: AtlasRiskComponent;
    technical_completeness_risk?: AtlasRiskComponent;
    clearance_completeness_risk?: AtlasRiskComponent;
  };
};

export type AtlasAuditLog = {
  id: string;
  actor_email: string;
  actor_role: string;
  action: string;
  object_type: string;
  object_id: string;
  timestamp: string;
  metadata: Record<string, unknown> | null;
  ip_address: string | null;
};

export type AtlasChangeEvent = {
  id: string;
  project_id: string;
  event_type: string;
  entity_type: string | null;
  entity_id: string | null;
  reference_type: string | null;
  reference_id: string | null;
  previous_state: Record<string, unknown> | null;
  new_state: Record<string, unknown> | null;
  actor_id: string | null;
  actor: string;
  actor_role: string;
  reason: string | null;
  details: Record<string, unknown> | null;
  timestamp: string;
};

export type AtlasEvidenceModule = {
  state: "AVAILABLE" | "NOT_RUN" | "NOT_LINKED";
  message: string;
  data: unknown;
  provenance: {
    source: string;
    linkage: string;
  } | null;
};

export type AtlasEvidenceSummary = {
  project: {
    id: string;
    name: string;
    project_type: string;
  };
  selected_dpr_id: string | null;
  modules: Record<string, AtlasEvidenceModule>;
};

export type AtlasProgressClaim = {
  id: string;
  cycle_id: string;
  milestone_id: string | null;
  claimed_progress_pct: number;
  completed_milestone_ids: string[];
  issues: string | null;
  delays: string | null;
  supporting_information: string | null;
  status: string;
  submitted_by: string | null;
  submitted_at: string;
};

export type AtlasEvidenceArtifact = {
  id: string;
  cycle_id: string;
  claim_id: string | null;
  evidence_type: string;
  description: string | null;
  observed_progress_pct: number | null;
  file_name: string | null;
  media_type: string | null;
  sha256: string | null;
  file_url: string | null;
  actor_type: string;
  submitted_by: string | null;
  captured_at: string | null;
  created_at: string;
  metadata: Record<string, unknown>;
  source: string | null;
  location: Record<string, unknown> | null;
  observation: Record<string, unknown>;
  confidence: number | null;
  integrity_status: string;
  provenance: Record<string, unknown>;
  analysis_status: string;
  analysis_error: string | null;
};

export type AtlasSatelliteImages = Partial<Record<
  | "rgb_baseline"
  | "rgb_current"
  | "ndvi_baseline"
  | "ndvi_current"
  | "landcover_baseline"
  | "landcover_current"
  | "transitions",
  string
>>;

export type AtlasSatelliteMetadata = Record<string, unknown> & {
  images?: AtlasSatelliteImages;
  landcover_baseline_pct?: Record<string, number>;
  landcover_current_pct?: Record<string, number>;
  transitions_px?: Record<string, number>;
  quality?: Record<string, unknown>;
  construction_activity_pct?: number;
  satellite_actual_pct?: number;
};

export type AtlasSatelliteProvenance = Record<string, unknown> & {
  data_source?: string;
  stac_url?: string;
  collection?: string;
  provider_collection_status?: string;
  baseline_scene_id?: string;
  current_scene_id?: string;
  baseline_observation_date?: string;
  current_observation_date?: string;
  baseline_acquired_at?: string;
  current_acquired_at?: string;
  bbox?: number[];
  method?: string;
  scanned_at?: string;
  observation_mode?: string;
};

export type AtlasVerificationResult = {
  id: string;
  cycle_id: string;
  claim_id: string;
  status: string;
  claimed_progress_pct: number;
  observed_progress_pct: number | null;
  variance_pct: number | null;
  threshold_pct: number;
  confidence: number;
  method: string;
  method_version: string;
  summary: string;
  evidence_ids: string[];
  completed_at: string;
};

export type AtlasAssuranceFinding = {
  id: string;
  cycle_id: string;
  verification_id: string;
  finding_type: string;
  title: string;
  summary: string;
  severity: string;
  confidence: number;
  status: string;
  evidence_ids: string[];
  created_at: string;
  updated_at: string;
  decisions: Array<{
    id: string;
    decision: string;
    reason: string;
    previous_finding_status: string;
    new_finding_status: string;
    actor: string | null;
    created_at: string;
  }>;
};

export type AtlasCorroborationResult = {
  id: string;
  cycle_id: string;
  verification_id: string;
  status: "INSUFFICIENT_EVIDENCE" | "REVIEW_REQUIRED" | "CORROBORATED_CONCERN" | "CLEAR" | "INCONCLUSIVE";
  source_evidence_ids: string[];
  source_types: string[];
  confidence: number;
  summary: string;
  created_at: string;
};

export type AtlasAssuranceCycle = {
  id: string;
  project_id: string;
  baseline_id: string;
  sequence_number: number;
  period_start: string;
  period_end: string;
  baseline_progress_pct: number;
  status: string;
  started_at: string;
  closed_at: string | null;
  created_by: string | null;
  claim?: AtlasProgressClaim | null;
  evidence?: AtlasEvidenceArtifact[];
  verification?: AtlasVerificationResult | null;
  corroboration?: AtlasCorroborationResult | null;
  findings?: AtlasAssuranceFinding[];
  report?: {
    id: string;
    generated_at: string;
    json_url: string;
    html_url: string;
  } | null;
};

// ── Auth API ──────────────────────────────────────────────────────────────────

export async function atlasLogin(email: string, password: string): Promise<AtlasAuthResponse> {
  return atlasPost<AtlasAuthResponse>("/auth/login", { email, password }, false);
}

export async function atlasRegister(fields: {
  email: string;
  password: string;
  full_name: string;
  role?: string;
  organization?: string;
}): Promise<AtlasAuthResponse> {
  return atlasPost<AtlasAuthResponse>("/auth/register", fields, false);
}

export async function atlasBootstrapAuthority(fields: {
  email: string;
  password: string;
  full_name: string;
  organization?: string;
  bootstrap_key: string;
}): Promise<AtlasAuthResponse> {
  return atlasPost<AtlasAuthResponse>("/auth/bootstrap-authority", fields, false);
}

export async function atlasGetMe(signal?: AbortSignal): Promise<AtlasUser> {
  return atlasGet<AtlasUser>("/auth/me", true, signal);
}

export async function atlasDemoLogin(role: "AUTHORITY" | "CONTRACTOR" | "INSPECTOR"): Promise<AtlasAuthResponse> {
  return atlasPost<AtlasAuthResponse>("/auth/demo-login", { role }, false);
}

// ── Projects API ───────────────────────────────────────────────────────────────

export async function atlasListProjects(): Promise<AtlasProject[]> {
  return atlasGet<AtlasProject[]>("/projects", true);
}

export async function atlasCreateProject(fields: {
  id: string;
  name: string;
  client_authority: string;
  contractor_name?: string;
  project_type?: string;
  location_name?: string;
  latitude?: number;
  longitude?: number;
  sanctioned_budget_cr?: number;
  planned_start_date?: string;
  planned_end_date?: string;
}): Promise<AtlasProject> {
  return atlasPost<AtlasProject>("/projects", fields);
}

export async function atlasGetProject(projectId: string): Promise<{
  project: AtlasProject;
  dpr_count: number;
  baselines_count: number;
  approved_baseline: AtlasBaseline | null;
}> {
  return atlasGet(`/projects/${encodeURIComponent(projectId)}`, true);
}

export async function atlasGetProjectJourney(projectId: string, signal?: AbortSignal): Promise<AtlasChangeEvent[]> {
  return atlasGet<AtlasChangeEvent[]>(`/projects/${encodeURIComponent(projectId)}/journey`, true, signal);
}

export async function atlasGetEvidenceSummary(projectId: string, dprId?: string, signal?: AbortSignal): Promise<AtlasEvidenceSummary> {
  const query = dprId ? `?dpr_id=${encodeURIComponent(dprId)}` : "";
  return atlasGet<AtlasEvidenceSummary>(`/projects/${encodeURIComponent(projectId)}/evidence-summary${query}`, true, signal);
}

export async function atlasListAssuranceCycles(projectId: string): Promise<AtlasAssuranceCycle[]> {
  return atlasGet<AtlasAssuranceCycle[]>(`/projects/${encodeURIComponent(projectId)}/assurance-cycles`, true);
}

export async function atlasCreateAssuranceCycle(projectId: string, fields: {
  baseline_id?: string;
  period_start: string;
  period_end: string;
  baseline_progress_pct: number;
}): Promise<AtlasAssuranceCycle> {
  return atlasPost<AtlasAssuranceCycle>(`/projects/${encodeURIComponent(projectId)}/assurance-cycles`, fields);
}

export async function atlasGetAssuranceCycle(cycleId: string): Promise<AtlasAssuranceCycle> {
  return atlasGet<AtlasAssuranceCycle>(`/assurance-cycles/${encodeURIComponent(cycleId)}`, true);
}

export async function atlasSubmitProgressClaim(cycleId: string, fields: {
  claimed_progress_pct: number;
  milestone_id?: string;
  completed_milestone_ids?: string[];
  issues?: string;
  delays?: string;
  supporting_information?: string;
}): Promise<AtlasProgressClaim> {
  return atlasPost<AtlasProgressClaim>(`/assurance-cycles/${encodeURIComponent(cycleId)}/claims`, fields);
}

export async function atlasAddEvidence(cycleId: string, fields: {
  evidence_type: string;
  description?: string;
  observed_progress_pct?: number;
  claim_id?: string;
  captured_at?: string;
  file: File;
}): Promise<AtlasEvidenceArtifact> {
  const form = new FormData();
  form.append("evidence_type", fields.evidence_type);
  if (fields.description) form.append("description", fields.description);
  if (fields.observed_progress_pct != null) form.append("observed_progress_pct", String(fields.observed_progress_pct));
  if (fields.claim_id) form.append("claim_id", fields.claim_id);
  if (fields.captured_at) form.append("captured_at", fields.captured_at);
  form.append("file", fields.file);
  const r = await fetch(`${ATLAS_BASE}/assurance-cycles/${encodeURIComponent(cycleId)}/evidence`, { method: "POST", headers: authHeaders(), body: form });
  if (!r.ok) {
    const err = await r.json().catch(() => ({ detail: r.statusText }));
    throw new Error(typeof err.detail === "string" ? err.detail : JSON.stringify(err.detail));
  }
  return r.json();
}

export async function atlasImportSatelliteEvidence(cycleId: string, refresh = false): Promise<AtlasEvidenceArtifact> {
  return atlasPost<AtlasEvidenceArtifact>(`/assurance-cycles/${encodeURIComponent(cycleId)}/evidence/satellite?refresh=${refresh}`, {});
}

export async function atlasVerifyAssuranceCycle(cycleId: string): Promise<{ verification: AtlasVerificationResult; corroboration: AtlasCorroborationResult; finding: AtlasAssuranceFinding | null }> {
  return atlasPost(`/assurance-cycles/${encodeURIComponent(cycleId)}/verify`, {});
}

export async function atlasGenerateAssuranceReport(cycleId: string): Promise<{ id: string; generated_at: string; json_url: string; html_url: string }> {
  return atlasPost(`/assurance-cycles/${encodeURIComponent(cycleId)}/report`, {});
}

/**
 * Fetch a generated assurance report as a blob, authenticated.
 *
 * The report endpoint requires a JWT, and a plain <a href> cannot attach one —
 * following such a link just yields 401. Rather than opening the report up to
 * unauthenticated readers so the browser can render it, the download is made
 * here, where the token already lives, and handed to the browser as an object
 * URL. The endpoint and its auth requirement are unchanged.
 */
export async function atlasFetchReportBlob(cycleId: string, format: "html" | "json"): Promise<Blob> {
  const r = await fetch(
    `${ATLAS_BASE}/assurance-cycles/${encodeURIComponent(cycleId)}/report?format=${format}`,
    { headers: authHeaders() },
  );
  if (!r.ok) {
    const detail = await r.json().catch(() => ({ detail: r.statusText }));
    throw new Error(typeof detail.detail === "string" ? detail.detail : `Report request failed (${r.status})`);
  }
  return r.blob();
}

/** Open the HTML report in a new tab, or download the JSON, using the caller's session. */
export async function atlasOpenReport(cycleId: string, format: "html" | "json"): Promise<void> {
  const blob = await atlasFetchReportBlob(cycleId, format);
  const url = URL.createObjectURL(blob);
  if (format === "html") {
    const opened = window.open(url, "_blank", "noopener");
    if (!opened) throw new Error("The report window was blocked by the browser's pop-up blocker.");
  } else {
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `atlas-assurance-report-${cycleId}.json`;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
  }
  // Give the browser time to consume the URL before revoking it.
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

export async function atlasCloseAssuranceCycle(cycleId: string, reason: string): Promise<AtlasAssuranceCycle> {
  return atlasPost<AtlasAssuranceCycle>(`/assurance-cycles/${encodeURIComponent(cycleId)}/close`, { reason });
}

export async function atlasDecideFinding(findingId: string, decision: string, reason: string): Promise<{
  decision: string;
  finding: AtlasAssuranceFinding;
  cycle: AtlasAssuranceCycle;
}> {
  return atlasPost(`/findings/${encodeURIComponent(findingId)}/decisions`, { decision, reason });
}

export async function atlasDeleteProject(projectId: string): Promise<{
  status: string;
  project_id: string;
  project_name: string;
}> {
  return atlasDelete(`/projects/${encodeURIComponent(projectId)}`);
}

// ── DPR API ────────────────────────────────────────────────────────────────────

export async function atlasUploadDpr(projectId: string, file: File): Promise<{
  dpr_id: string;
  project_id: string;
  file_name: string;
  sha256: string;
  status: string;
  note?: string;
}> {
  const form = new FormData();
  form.append("file", file);
  const token = getAtlasToken();
  const r = await fetch(`${ATLAS_BASE}/projects/${projectId}/dprs`, {
    method: "POST",
    headers: token ? { Authorization: `Bearer ${token}` } : {},
    body: form,
  });
  if (!r.ok) {
    const err = await r.json().catch(() => ({ detail: r.statusText }));
    throw new Error(typeof err.detail === "string" ? err.detail : JSON.stringify(err.detail));
  }
  return r.json();
}

export async function atlasListDprs(projectId: string, signal?: AbortSignal): Promise<AtlasDprDocument[]> {
  return atlasGet<AtlasDprDocument[]>(`/projects/${encodeURIComponent(projectId)}/dprs`, true, signal);
}

export async function atlasDeleteDpr(dprId: string): Promise<{
  status: string;
  dpr_id: string;
  file_name: string;
}> {
  return atlasDelete(`/dprs/${dprId}`);
}

export async function atlasProcessDpr(dprId: string): Promise<AtlasProcessResult> {
  const token = getAtlasToken();
  const r = await fetch(`${ATLAS_BASE}/dprs/${dprId}/process`, {
    method: "POST",
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!r.ok) {
    const err = await r.json().catch(() => ({ detail: r.statusText }));
    throw new Error(typeof err.detail === "string" ? err.detail : JSON.stringify(err.detail));
  }
  return r.json();
}

export async function atlasGetBaseline(dprId: string, signal?: AbortSignal): Promise<AtlasBaseline> {
  return atlasGet<AtlasBaseline>(`/dprs/${encodeURIComponent(dprId)}/baseline`, true, signal);
}

export async function atlasApproveBaseline(dprId: string, notes?: string): Promise<{
  status: string;
  baseline_id: string;
  version_number: number;
  approved_by: string;
  approved_at: string;
}> {
  return atlasPost(`/dprs/${dprId}/baseline/approve`, { notes });
}

export async function atlasGetComplianceFindings(dprId: string, signal?: AbortSignal): Promise<AtlasComplianceFinding[]> {
  return atlasGet<AtlasComplianceFinding[]>(`/dprs/${encodeURIComponent(dprId)}/compliance-findings`, true, signal);
}

// ── Audit Logs API ─────────────────────────────────────────────────────────────

export async function atlasGetAuditLogs(limit = 20): Promise<AtlasAuditLog[]> {
  return atlasGet<AtlasAuditLog[]>(`/audit-logs?limit=${limit}`, true);
}
