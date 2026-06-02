export const API_BASE = process.env.NEXT_PUBLIC_API_BASE || "http://127.0.0.1:8000";

export type Project = {
  id: string;
  name: string;
  contractor: string;
  location: [number, number];
  baseline_date: string;
  started: string;
};

export type SatelliteAlert = {
  id: string;
  project: string;
  contractor: string;
  location: [number, number];
  status: string;
  reported_progress_pct: number | null;
  satellite_actual_pct?: number;
  discrepancy_pct?: number | null;
  baseline_date?: string;
  current_date?: string;
  evidence?: string;
  data_source?: string;
  method?: string;
  dpr_record?: {
    source: string;
    source_url: string | null;
    reported_date: string;
  };
  images?: {
    ndvi_baseline: string;
    ndvi_current: string;
    landcover_baseline: string;
    landcover_current: string;
    transitions: string;
  };
};

// ── NCRI Types ──────────────────────────────────────────────────────────────

export type SeverityLevel = "LOW" | "MODERATE" | "CRITICAL" | "FRAUD RISK";

export type SeverityMeta = {
  label: SeverityLevel;
  color: string;
  bg: string;
  dot: string;
  priority: string;
};

export type NcriEligibility = {
  tier: "A" | "B" | "C" | "F";
  status: string;
  color: string;
  badge_bg: string;
  description: string;
};

export type NcriFinancialRisk = {
  amount_inr: number;
  amount_crore: number;
  display: string;
  severity: SeverityLevel;
  meta: SeverityMeta;
  disclaimer: string;
};

export type NcriViolation = {
  type: "IMAGE_TAMPERING" | "GHOST_ALERT" | "LAG_WARNING" | "SAFETY_VIOLATION";
  date: string;
  description: string;
  severity: SeverityLevel;
  recommended_action?: string;
};

export type NcriLedgerEntry = {
  date: string;
  type: string;
  description: string;
  deduction: number;
  severity: SeverityLevel;
  balance_after: number;
};

export type NcriTimelineEntry = {
  month: string;
  satellite_image: string;
  dpr_claimed_pct: number;
  satellite_verified_pct: number;
  discrepancy: number;
  severity: SeverityLevel;
};

export type NcriData = {
  project_id: string;
  project_name: string;
  contractor: string;
  ncri_score: number;
  eligibility: NcriEligibility;
  financial_risk: NcriFinancialRisk;
  active_violations: NcriViolation[];
  audit_ledger: NcriLedgerEntry[];
  timeline: NcriTimelineEntry[];
};

// ── Fetch helpers ────────────────────────────────────────────────────────────

export async function fetchProjects(): Promise<Record<string, Project>> {
  const r = await fetch(`${API_BASE}/projects`);
  if (!r.ok) throw new Error(`fetchProjects: ${r.status}`);
  return r.json();
}

export async function fetchAlerts(): Promise<{ projects: string[]; alerts: SatelliteAlert[] }> {
  const r = await fetch(`${API_BASE}/satellite-alerts`);
  if (!r.ok) throw new Error(`fetchAlerts: ${r.status}`);
  return r.json();
}

export async function fetchNcri(projectId: string): Promise<NcriData> {
  const r = await fetch(`${API_BASE}/projects/${projectId}/ncri`);
  if (!r.ok) throw new Error(`fetchNcri: ${r.status}`);
  return r.json();
}

export function assetUrl(path: string | null | undefined): string | null {
  if (!path) return null;
  if (path.startsWith("http")) return path;
  return `${API_BASE}${path}`;
}
