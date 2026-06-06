"use client";

import { useEffect, useState } from "react";
import { Satellite, FileText, Shield, SearchCode, ShieldCheck, ExternalLink, AlertTriangle, CheckCircle2, Gavel } from "lucide-react";
import { GovernanceEventsProvider } from "@/lib/governanceEvents";
import { MountedTab } from "@/components/MountedTab";
import { ProjectsRail } from "@/components/ProjectsRail";
import { SatelliteView } from "@/components/SatelliteView";
import { FraudAnalytics } from "@/components/FraudAnalytics";
import { SiteGuard } from "@/components/SiteGuard";
import { TruthLens } from "@/components/TruthLens";
import { ContractorTrust } from "@/components/ContractorTrust";
import { TenderRegistry } from "@/components/TenderRegistry";
import { fetchAlerts, SatelliteAlert } from "@/lib/api";

type Tab = "satellite" | "dpr" | "ppe" | "forensics" | "governance";
type Mode = "projects" | "tenders";

const TABS: { key: Tab; label: string; icon: typeof Satellite; hint: string }[] = [
  { key: "satellite", label: "Satellite", icon: Satellite, hint: "Sentinel-2 change detection" },
  { key: "dpr", label: "DPR", icon: FileText, hint: "Upload progress report" },
  { key: "ppe", label: "PPE Safety", icon: Shield, hint: "YOLO site photo audit" },
  { key: "forensics", label: "Forensics", icon: SearchCode, hint: "Verify image authenticity" },
  { key: "governance", label: "NCRI Score", icon: ShieldCheck, hint: "Contractor reliability index" },
];

const STATUS_TONE: Record<string, { chip: string; label: string }> = {
  GHOST_ALERT: { chip: "chip-danger", label: "Ghost alert" },
  LAG_WARNING: { chip: "chip-warning", label: "Lagging behind" },
  UNREPORTED_PROGRESS: { chip: "chip-info", label: "Unreported progress" },
  NORMAL: { chip: "chip-success", label: "On track" },
  AWAITING_DPR: { chip: "chip-muted", label: "Awaiting DPR" },
  AWAITING_SCAN: { chip: "chip-muted", label: "Awaiting scan" },
};

export default function Home() {
  const [mode, setMode] = useState<Mode>("projects");
  const [selected, setSelected] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("satellite");
  const [alerts, setAlerts] = useState<SatelliteAlert[]>([]);
  const [backendOk, setBackendOk] = useState<boolean | null>(null);

  useEffect(() => {
    fetchAlerts()
      .then((d) => {
        setAlerts(d.alerts);
        setBackendOk(true);
      })
      .catch(() => setBackendOk(false));
  }, []);

  const current = alerts.find((a) => a.id === selected) ?? null;
  const ghostCount = alerts.filter((a) => a.status === "GHOST_ALERT").length;
  const awaitingCount = alerts.filter((a) => a.status === "AWAITING_DPR" || a.status === "AWAITING_SCAN").length;

  return (
    <GovernanceEventsProvider>
      <div className="flex min-h-screen flex-col">
        {/* Top mode toggle bar */}
        <div className="flex items-center gap-1 px-4 py-2 border-b border-[color:var(--border)] bg-[color:var(--surface)] shrink-0">
          <button
            onClick={() => setMode("projects")}
            className={`tab inline-flex items-center gap-2 text-[12px] ${mode === "projects" ? "tab-active" : ""}`}
          >
            <Satellite className="w-3.5 h-3.5" />
            Projects
          </button>
          <button
            onClick={() => setMode("tenders")}
            className={`tab inline-flex items-center gap-2 text-[12px] ${mode === "tenders" ? "tab-active" : ""}`}
          >
            <Gavel className="w-3.5 h-3.5" />
            Tender Registry
          </button>
        </div>

        {mode === "tenders" ? (
          <TenderRegistry />
        ) : (
          <div className="flex flex-1 min-h-0">
        <ProjectsRail selected={selected} onSelect={setSelected} />

        <main className="flex-1 flex flex-col min-w-0">
          <header className="border-b border-[color:var(--border)] bg-[color:var(--surface)] px-8 py-4 flex items-center justify-between gap-4">
            <div>
              <h1 className="text-lg font-semibold">Executive Command</h1>
              <p className="text-xs text-[color:var(--muted)] mt-0.5">Real-time infrastructure governance</p>
            </div>
            <div className="flex items-center gap-3">
              <Summary icon={AlertTriangle} tone="danger" label="Ghost alerts" value={ghostCount} />
              <Summary icon={FileText} tone="muted" label="Awaiting docs" value={awaitingCount} />
              <BackendIndicator ok={backendOk} />
            </div>
          </header>

          {!selected ? (
            <EmptyState />
          ) : !current ? (
            <div className="p-8"><div className="skeleton h-96 w-full" /></div>
          ) : (
            <div className="flex-1 overflow-y-auto scroll-thin">
              <ProjectHeader alert={current} />

              <div className="px-8 pt-2 pb-4 border-b border-[color:var(--border)] flex flex-wrap gap-2 bg-[color:var(--surface)]">
                {TABS.map((t) => {
                  const Icon = t.icon;
                  return (
                    <button key={t.key} onClick={() => setTab(t.key)} className={`tab inline-flex items-center gap-2 ${tab === t.key ? "tab-active" : ""}`}>
                      <Icon className="w-3.5 h-3.5" />
                      {t.label}
                      <span className="text-[10px] text-[color:var(--muted-2)] hidden md:inline">· {t.hint}</span>
                    </button>
                  );
                })}
              </div>

              <div className="p-8 max-w-6xl">
                <MountedTab active={tab === "satellite"}><SatelliteView projectId={current.id} /></MountedTab>
                <MountedTab active={tab === "dpr"}><FraudAnalytics projectId={current.id} /></MountedTab>
                <MountedTab active={tab === "ppe"}><SiteGuard projectId={current.id} /></MountedTab>
                <MountedTab active={tab === "forensics"}><TruthLens projectId={current.id} /></MountedTab>
                <MountedTab active={tab === "governance"}><ContractorTrust projectId={current.id} /></MountedTab>
              </div>
            </div>
          )}
        </main>
          </div>
        )}
      </div>
    </GovernanceEventsProvider>
  );
}

function ProjectHeader({ alert }: { alert: SatelliteAlert }) {
  const tone = STATUS_TONE[alert.status] ?? { chip: "chip-muted", label: alert.status };
  return (
    <div className="px-8 py-6 bg-[color:var(--surface)] border-b border-[color:var(--border)]">
      <div className="flex items-start justify-between gap-4 flex-wrap">
        <div className="min-w-0">
          <div className="flex items-center gap-3 flex-wrap">
            <h2 className="text-2xl font-semibold tracking-tight">{alert.project}</h2>
            <span className={`chip ${tone.chip}`}>{tone.label}</span>
          </div>
          <p className="text-sm text-[color:var(--muted)] mt-1">
            {alert.contractor} · {alert.id} · {alert.location?.[0]?.toFixed(3)}, {alert.location?.[1]?.toFixed(3)}
          </p>
        </div>
        <div className="flex flex-wrap gap-3">
          <Stat label="Reported" value={alert.reported_progress_pct != null ? `${alert.reported_progress_pct}%` : "—"} />
          <Stat label="Satellite" value={alert.satellite_actual_pct != null ? `${alert.satellite_actual_pct}%` : "—"} />
          <Stat
            label="Discrepancy"
            value={alert.discrepancy_pct != null ? `${alert.discrepancy_pct > 0 ? "+" : ""}${alert.discrepancy_pct}%` : "—"}
            tone={alert.status === "GHOST_ALERT" ? "danger" : alert.status === "LAG_WARNING" ? "warning" : undefined}
          />
        </div>
      </div>
      {alert.evidence && (
        <p className="text-xs text-[color:var(--muted)] mt-3 max-w-3xl">
          <span className="text-[color:var(--muted-2)] uppercase text-[10px] tracking-widest mr-2">Evidence</span>
          {alert.evidence}
        </p>
      )}
      {alert.dpr_record?.source_url && (
        <a href={alert.dpr_record.source_url} target="_blank" rel="noreferrer" className="text-[11px] text-[color:var(--primary)] hover:underline inline-flex items-center gap-1 mt-2">
          DPR source <ExternalLink className="w-3 h-3" />
        </a>
      )}
    </div>
  );
}

function Stat({ label, value, tone }: { label: string; value: string; tone?: "danger" | "warning" }) {
  const color = tone === "danger" ? "text-[color:var(--danger)]" : tone === "warning" ? "text-[color:var(--warning)]" : "text-[color:var(--foreground)]";
  return (
    <div className="surface-elev px-4 py-2.5">
      <p className="text-[10px] uppercase tracking-widest text-[color:var(--muted)]">{label}</p>
      <p className={`text-lg font-semibold metric-value mt-0.5 ${color}`}>{value}</p>
    </div>
  );
}

function Summary({ icon: Icon, tone, label, value }: { icon: typeof Satellite; tone: "danger" | "muted"; label: string; value: number }) {
  const color = tone === "danger" && value > 0 ? "text-[color:var(--danger)]" : "text-[color:var(--muted)]";
  return (
    <div className="flex items-center gap-2 px-3 py-1.5 rounded-lg bg-[color:var(--surface-2)] border border-[color:var(--border)]">
      <Icon className={`w-3.5 h-3.5 ${color}`} />
      <span className="text-[10px] uppercase tracking-widest text-[color:var(--muted)]">{label}</span>
      <span className={`text-sm font-semibold metric-value ${color}`}>{value}</span>
    </div>
  );
}

function BackendIndicator({ ok }: { ok: boolean | null }) {
  if (ok === null) {
    return (
      <span className="chip chip-muted">
        <span className="dot bg-[color:var(--muted)]" /> connecting
      </span>
    );
  }
  return ok ? (
    <span className="chip chip-success">
      <CheckCircle2 className="w-3 h-3" /> Backend live
    </span>
  ) : (
    <span className="chip chip-danger">
      <AlertTriangle className="w-3 h-3" /> Backend offline
    </span>
  );
}

function EmptyState() {
  return (
    <div className="flex-1 flex items-center justify-center p-8">
      <div className="text-center max-w-md">
        <div className="w-12 h-12 rounded-xl bg-[color:var(--surface-2)] border border-[color:var(--border)] flex items-center justify-center mx-auto mb-4">
          <Satellite className="w-5 h-5 text-[color:var(--muted)]" />
        </div>
        <h2 className="text-base font-semibold">Select a project to begin</h2>
        <p className="text-sm text-[color:var(--muted)] mt-1">
          Pick a registered project from the left to view its live Sentinel-2 analysis, ingested DPRs, PPE inspections, and image forensics.
        </p>
      </div>
    </div>
  );
}
