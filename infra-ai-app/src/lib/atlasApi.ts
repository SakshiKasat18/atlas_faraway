/**
 * atlasApi.ts
 * Atlas Core API client for the Phase 1D1+ backend.
 * All calls target /api/v1/ and inject JWT Bearer tokens as required.
 */

const ATLAS_BASE = (process.env.NEXT_PUBLIC_API_BASE || "http://127.0.0.1:8000") + "/api/v1";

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

async function atlasGet<T>(path: string, requireAuth = false, signal?: AbortSignal): Promise<T> {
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
  validation_status: "UPLOADED" | "VALIDATED" | "BASELINE_READY" | "APPROVED" | "INVALID";
  page_count: number | null;
  created_at: string;
};

export type AtlasProcessResult = {
  status: "SUCCESS" | "REJECTED";
  is_valid: boolean;
  baseline_id?: string;
  baseline_version?: number;
  sanctioned_budget_cr?: number | null;
  milestones_count?: number;
  compliance_findings_count?: number;
  deterministic_checks?: Record<string, unknown>;
  errors?: string[];
  warnings?: string[];
  classification?: {
    document_type: string;
    confidence: number;
    reason?: string;
  };
};

export type AtlasMilestone = {
  sequence: number;
  name: string;
  description: string | null;
  physical_weightage_pct: number | null;
  financial_value_cr: number | null;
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
  authority: string | null;
  contractor_name: string | null;
  sanctioned_budget_cr: number | null;
  duration_months: number | null;
  start_date: string | null;
  end_date: string | null;
  technical_specifications: Record<string, unknown>;
  boq_items: AtlasBoqItem[];
  boq_completeness?: string | null;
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
  return atlasGet<AtlasProject[]>("/projects", false);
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
  return atlasGet(`/projects/${encodeURIComponent(projectId)}`, false);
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
  return atlasGet<AtlasDprDocument[]>(`/projects/${encodeURIComponent(projectId)}/dprs`, false, signal);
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
  return atlasGet<AtlasBaseline>(`/dprs/${encodeURIComponent(dprId)}/baseline`, false, signal);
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
  return atlasGet<AtlasComplianceFinding[]>(`/dprs/${encodeURIComponent(dprId)}/compliance-findings`, false, signal);
}

// ── Audit Logs API ─────────────────────────────────────────────────────────────

export async function atlasGetAuditLogs(limit = 20): Promise<AtlasAuditLog[]> {
  return atlasGet<AtlasAuditLog[]>(`/audit-logs?limit=${limit}`, true);
}
