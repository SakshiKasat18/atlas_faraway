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

export function assetUrl(path: string | null | undefined): string | null {
  if (!path) return null;
  if (path.startsWith("http")) return path;
  return `${API_BASE}${path}`;
}
