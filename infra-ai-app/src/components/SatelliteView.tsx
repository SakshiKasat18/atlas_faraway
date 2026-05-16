"use client";

import React, { useEffect, useState } from "react";
import { RefreshCw, ExternalLink, Satellite, Layers } from "lucide-react";
import { API_BASE, assetUrl, SatelliteAlert } from "@/lib/api";

type Props = { projectId: string };

type RefreshResult = SatelliteAlert & {
  landcover_baseline_pct?: Record<string, number>;
  landcover_current_pct?: Record<string, number>;
  transitions_px?: Record<string, number>;
  construction_activity_pct?: number;
  baseline_scene_id?: string;
  current_scene_id?: string;
  baseline_cloud_cover?: number;
  current_cloud_cover?: number;
  confidence?: number;
  ml_change_detection?: {
    model: string;
    method: string;
    mean_change_score: number;
    max_change_score: number;
    high_change_cells_pct: number;
    rgb_baseline_image: string;
    rgb_current_image: string;
    change_heatmap: string;
  } | null;
};

export function SatelliteView({ projectId }: Props) {
  const [data, setData] = useState<RefreshResult | null>(null);
  const [layer, setLayer] = useState<"landcover" | "ndvi" | "transitions" | "ml">("landcover");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadCached = async () => {
    setLoading(true);
    setError(null);
    try {
      const r = await fetch(`${API_BASE}/satellite-alerts`);
      const j = await r.json();
      const match = j.alerts.find((a: SatelliteAlert) => a.id === projectId);
      setData(match ?? null);
    } catch (e) {
      setError(String(e));
    } finally {
      setLoading(false);
    }
  };

  const refresh = async (withMl: boolean) => {
    setLoading(true);
    setError(null);
    try {
      const r = await fetch(`${API_BASE}/refresh-satellite/${projectId}?ml=${withMl}`, { method: "POST" });
      if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
      setData(await r.json());
    } catch (e) {
      setError(String(e));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadCached();
  }, [projectId]);

  if (loading && !data) {
    return <div className="surface p-6"><div className="skeleton h-96 w-full" /></div>;
  }

  if (!data || error) {
    return (
      <div className="surface p-6 text-sm text-[color:var(--muted)]">
        {error ?? "No satellite scan yet."}
        <button onClick={() => refresh(false)} className="btn btn-primary ml-3">Run scan</button>
      </div>
    );
  }

  const lcCurrent = (data as RefreshResult).landcover_current_pct;
  const lcBase = (data as RefreshResult).landcover_baseline_pct;
  const transitions = (data as RefreshResult).transitions_px;
  const ml = (data as RefreshResult).ml_change_detection;

  const layerImage = (() => {
    if (!data.images) return null;
    if (layer === "landcover") return data.images.landcover_current;
    if (layer === "ndvi") return data.images.ndvi_current;
    if (layer === "transitions") return data.images.transitions;
    if (layer === "ml") return ml?.change_heatmap ?? null;
    return null;
  })();

  return (
    <div className="space-y-4 fade-in">
      <div className="surface p-5">
        <div className="flex items-start justify-between mb-4 gap-4">
          <div className="flex items-start gap-3">
            <div className="w-9 h-9 rounded-lg bg-[color:var(--primary-soft)] flex items-center justify-center">
              <Satellite className="w-4 h-4 text-[color:var(--primary)]" />
            </div>
            <div>
              <p className="text-[11px] font-bold uppercase tracking-widest text-[color:var(--muted)]">Satellite Analysis</p>
              <h3 className="text-base font-semibold mt-0.5">Sentinel-2 multi-index change detection</h3>
            </div>
          </div>
          <div className="flex gap-2">
            <button onClick={() => refresh(false)} disabled={loading} className="btn btn-secondary">
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
              Refresh
            </button>
            <button onClick={() => refresh(true)} disabled={loading} className="btn btn-primary">
              <Layers className="w-3.5 h-3.5" />
              Refresh + ML
            </button>
          </div>
        </div>

        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 mb-4">
          <Metric label="Reported" value={data.reported_progress_pct != null ? `${data.reported_progress_pct}%` : "—"} sub="from ingested DPR" />
          <Metric label="Satellite" value={data.satellite_actual_pct != null ? `${data.satellite_actual_pct}%` : "—"} sub={`activity ${(data as RefreshResult).construction_activity_pct ?? "—"}%`} />
          <Metric
            label="Discrepancy"
            value={data.discrepancy_pct != null ? `${data.discrepancy_pct > 0 ? "+" : ""}${data.discrepancy_pct}%` : "—"}
            tone={data.status === "GHOST_ALERT" ? "danger" : data.status === "LAG_WARNING" ? "warning" : "default"}
            sub={data.status.replace(/_/g, " ").toLowerCase()}
          />
          <Metric label="Confidence" value={(data as RefreshResult).confidence != null ? `${Math.round(((data as RefreshResult).confidence as number) * 100)}%` : "—"} sub={`cloud ${Math.round(((data as RefreshResult).current_cloud_cover ?? 0))}%`} />
        </div>

        <div className="flex flex-wrap gap-2 mb-3">
          <button onClick={() => setLayer("landcover")} className={`tab ${layer === "landcover" ? "tab-active" : ""}`}>Land cover</button>
          <button onClick={() => setLayer("ndvi")} className={`tab ${layer === "ndvi" ? "tab-active" : ""}`}>NDVI</button>
          <button onClick={() => setLayer("transitions")} className={`tab ${layer === "transitions" ? "tab-active" : ""}`}>Transitions</button>
          {ml && <button onClick={() => setLayer("ml")} className={`tab ${layer === "ml" ? "tab-active" : ""}`}>ML change</button>}
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <ImagePanel
            title={`Baseline · ${data.baseline_date ?? ""}`}
            sub={(data as RefreshResult).baseline_scene_id}
            src={assetUrl(layer === "landcover" ? data.images?.landcover_baseline :
                         layer === "ndvi" ? data.images?.ndvi_baseline :
                         layer === "ml" && ml ? ml.rgb_baseline_image :
                         data.images?.landcover_baseline)}
          />
          <ImagePanel
            title={`${layer === "transitions" ? "Δ Transitions" : "Current"} · ${data.current_date ?? ""}`}
            sub={layer === "ml" && ml ? `mean Δ ${ml.mean_change_score}` : (data as RefreshResult).current_scene_id}
            src={assetUrl(layerImage)}
            highlight={layer !== "landcover" && layer !== "ndvi"}
          />
        </div>

        {lcBase && lcCurrent && (
          <div className="surface-elev mt-4 p-4">
            <p className="text-[10px] font-bold uppercase tracking-widest text-[color:var(--muted)] mb-3">Land-cover share (% of AOI pixels)</p>
            <div className="grid grid-cols-4 gap-3 text-xs">
              {(["vegetation", "built_up", "bare_soil", "water"] as const).map((c) => (
                <div key={c}>
                  <p className="text-[color:var(--muted)] text-[10px] uppercase tracking-wide">{c.replace("_", " ")}</p>
                  <p className="metric-value font-semibold mt-1">
                    {lcBase[c]}% <span className="text-[color:var(--muted)]">→</span> {lcCurrent[c]}%
                  </p>
                  <Delta a={lcCurrent[c]} b={lcBase[c]} />
                </div>
              ))}
            </div>
          </div>
        )}

        {transitions && (
          <div className="surface-elev mt-3 p-4">
            <p className="text-[10px] font-bold uppercase tracking-widest text-[color:var(--muted)] mb-2">Pixel transitions</p>
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 text-xs metric-value">
              <Transition label="Veg → Built-up" v={transitions.vegetation_to_built_up} tone="danger" />
              <Transition label="Veg → Bare" v={transitions.vegetation_to_bare_soil} tone="warning" />
              <Transition label="Bare → Built-up" v={transitions.bare_soil_to_built_up} tone="warning" />
              <Transition label="Built → Veg" v={transitions.built_up_to_vegetation} tone="success" />
            </div>
            <p className="text-[10px] text-[color:var(--muted-2)] mt-2">Total AOI pixels: {transitions.total_aoi_px.toLocaleString()}</p>
          </div>
        )}

        {ml && (
          <div className="surface-elev mt-3 p-4">
            <p className="text-[10px] font-bold uppercase tracking-widest text-[color:var(--muted)] mb-2">ML change detection</p>
            <p className="text-[11px] text-[color:var(--muted)] mb-3">{ml.model} · {ml.method}</p>
            <div className="grid grid-cols-3 gap-3">
              <Metric label="Mean Δ" value={ml.mean_change_score.toFixed(3)} />
              <Metric label="Max Δ" value={ml.max_change_score.toFixed(3)} />
              <Metric label="High-change cells" value={`${ml.high_change_cells_pct}%`} />
            </div>
          </div>
        )}

        <div className="mt-4 text-[10px] text-[color:var(--muted-2)] flex flex-wrap gap-x-4 gap-y-1">
          <span>Source: {data.data_source}</span>
          {data.method && <span>Method: {data.method}</span>}
          {data.dpr_record?.source_url && (
            <a href={data.dpr_record.source_url} target="_blank" rel="noreferrer" className="text-[color:var(--primary)] hover:underline inline-flex items-center gap-1">
              DPR source <ExternalLink className="w-3 h-3" />
            </a>
          )}
        </div>
      </div>
    </div>
  );
}

function Metric({ label, value, sub, tone }: { label: string; value: string; sub?: string; tone?: "danger" | "warning" | "default" }) {
  const color =
    tone === "danger" ? "text-[color:var(--danger)]" :
    tone === "warning" ? "text-[color:var(--warning)]" : "text-[color:var(--foreground)]";
  return (
    <div className="surface-elev p-3">
      <p className="text-[10px] uppercase tracking-widest text-[color:var(--muted)]">{label}</p>
      <p className={`text-xl font-semibold mt-1 metric-value ${color}`}>{value}</p>
      {sub && <p className="text-[10px] text-[color:var(--muted-2)] mt-1">{sub}</p>}
    </div>
  );
}

function ImagePanel({ title, sub, src, highlight }: { title: string; sub?: string; src: string | null; highlight?: boolean }) {
  return (
    <div className={`rounded-lg overflow-hidden border ${highlight ? "border-[color:var(--primary)]" : "border-[color:var(--border)]"} bg-black/40`}>
      <div className="px-3 py-2 flex items-center justify-between border-b border-[color:var(--border)]">
        <p className="text-[11px] font-semibold">{title}</p>
        {sub && <p className="text-[10px] text-[color:var(--muted-2)] font-mono truncate ml-3">{sub}</p>}
      </div>
      {src ? (
        <img src={src} alt={title} className="w-full h-64 object-cover" />
      ) : (
        <div className="h-64 flex items-center justify-center text-[color:var(--muted-2)] text-xs">no image</div>
      )}
    </div>
  );
}

function Delta({ a, b }: { a: number; b: number }) {
  const d = +(a - b).toFixed(2);
  const tone = d > 0 ? "text-[color:var(--success)]" : d < 0 ? "text-[color:var(--danger)]" : "text-[color:var(--muted)]";
  const sign = d > 0 ? "+" : "";
  return <p className={`text-[10px] mt-0.5 ${tone}`}>Δ {sign}{d}</p>;
}

function Transition({ label, v, tone }: { label: string; v: number; tone: "danger" | "warning" | "success" }) {
  const color = tone === "danger" ? "text-[color:var(--danger)]" : tone === "warning" ? "text-[color:var(--warning)]" : "text-[color:var(--success)]";
  return (
    <div>
      <p className="text-[10px] uppercase tracking-wide text-[color:var(--muted)]">{label}</p>
      <p className={`text-base font-semibold mt-1 ${color}`}>{v.toLocaleString()} px</p>
    </div>
  );
}
