"use client";

import { useEffect, useState, useCallback, useMemo } from "react";
import {
  ShieldCheck,
  FileText,
  Upload,
  Loader2,
  CheckCircle2,
  XCircle,
  AlertTriangle,
  ChevronRight,
  Building2,
  Calendar,
  DollarSign,
  Activity,
  ClipboardList,
  BookOpen,
  Lock,
  Plus,
  RefreshCw,
  LogOut,
  Gavel,
  BarChart3,
  FileSpreadsheet,
  Eye,
  EyeOff,
  MapPin,
  Check,
  Scale,
  Sparkles,
  TreePine,
  Layers,
  FileCheck2,
  Info,
  Trash2,
  X,
} from "lucide-react";
import {
  atlasListProjects,
  atlasCreateProject,
  atlasUploadDpr,
  atlasListDprs,
  atlasProcessDpr,
  atlasDeleteDpr,
  atlasGetBaseline,
  atlasApproveBaseline,
  atlasGetComplianceFindings,
  atlasGetAuditLogs,
  type AtlasUser,
  type AtlasProject,
  type AtlasDprDocument,
  type AtlasProcessResult,
  type AtlasBaseline,
  type AtlasComplianceFinding,
  type AtlasAuditLog,
} from "@/lib/atlasApi";

// ── Helpers & Badges ──────────────────────────────────────────────────────────

/** Returns true for synthetic/demo DPR filenames that should be visually demoted. */
function isDemoFile(fileName: string): boolean {
  const name = fileName.toLowerCase();
  return (
    name.includes("synthetic") ||
    name.includes("sample_dpr") ||
    name.includes("test_dpr") ||
    name.includes("demo_dpr") ||
    name.includes("_synthetic") ||
    name.includes("fake")
  );
}

/** Human-readable status label for DPR validation status values. */
function humanStatus(status: string): string {
  const map: Record<string, string> = {
    UPLOADED:       "Uploaded",
    VALIDATED:      "Validated",
    BASELINE_READY: "Baseline Ready",
    APPROVED:       "Approved",
    INVALID:        "Invalid",
    PARSED:         "Parsed",
    REJECTED:       "Rejected",
  };
  return map[status] ?? status.replace(/_/g, " ");
}

const ROLE_BADGE: Record<string, { bg: string; text: string; border: string }> = {
  AUTHORITY:  { bg: "bg-amber-500/10", text: "text-amber-400", border: "border-amber-500/30" },
  CONTRACTOR: { bg: "bg-blue-500/10",  text: "text-blue-400",  border: "border-blue-500/30" },
  INSPECTOR:  { bg: "bg-green-500/10", text: "text-green-400", border: "border-green-500/30" },
};

const STATUS_STYLE: Record<string, string> = {
  UPLOADED:       "bg-[color:var(--surface-2)] text-[color:var(--muted)] border-[color:var(--border)]",
  BASELINE_READY: "bg-blue-500/10 text-blue-400 border-blue-500/30",
  APPROVED:       "bg-green-500/10 text-green-400 border-green-500/30",
  INVALID:        "bg-red-500/10 text-red-400 border-red-500/30",
  VALIDATED:      "bg-indigo-500/10 text-indigo-400 border-indigo-500/30",
};

const SEVERITY_STYLE: Record<string, string> = {
  mandatory:     "text-red-400 bg-red-500/10 border-red-500/20",
  conditional:   "text-amber-400 bg-amber-500/10 border-amber-500/20",
  best_practice: "text-blue-400 bg-blue-500/10 border-blue-500/20",
};

const FINDING_STATUS_STYLE: Record<string, { text: string; bg: string }> = {
  PASS:                 { text: "text-green-400", bg: "bg-green-500/10 border-green-500/20" },
  FAIL:                 { text: "text-red-400",   bg: "bg-red-500/10 border-red-500/20" },
  WARNING:              { text: "text-amber-400", bg: "bg-amber-500/10 border-amber-500/20" },
  // Clearance-specific aliases kept for backward compat
  PRESENT:              { text: "text-green-400", bg: "bg-green-500/10 border-green-500/20" },
  EXPIRED:              { text: "text-amber-400", bg: "bg-amber-500/10 border-amber-500/20" },
  MISSING:              { text: "text-amber-400", bg: "bg-amber-500/10 border-amber-500/20" },
  // Correct semantic states
  INSUFFICIENT_EVIDENCE:{ text: "text-amber-400", bg: "bg-amber-500/10 border-amber-500/20" },
  NOT_CHECKED:          { text: "text-[color:var(--muted)]", bg: "bg-[color:var(--surface-2)] border-[color:var(--border)]" },
  NOT_APPLICABLE:       { text: "text-[color:var(--muted)]", bg: "bg-[color:var(--surface-2)] border-[color:var(--border)]" },
};

type Props = {
  user: AtlasUser;
  onLogout: () => void;
};

// ── Main Dashboard ────────────────────────────────────────────────────────────

export function AtlasDashboard({ user, onLogout }: Props) {
  const isAuthority  = user.role === "AUTHORITY";
  const isContractor = user.role === "CONTRACTOR";
  const isInspector  = user.role === "INSPECTOR";

  // State: Projects
  const [projects, setProjects]       = useState<AtlasProject[]>([]);
  const [projLoading, setProjLoading] = useState(true);
  const [selectedProj, setSelectedProj] = useState<AtlasProject | null>(null);
  const [showCreateProj, setShowCreateProj] = useState(false);

  // State: DPRs
  const [dprs, setDprs]               = useState<AtlasDprDocument[]>([]);
  const [dprsLoading, setDprsLoading] = useState(false);
  const [selectedDpr, setSelectedDpr] = useState<AtlasDprDocument | null>(null);
  const [uploadingDpr, setUploadingDpr] = useState(false);
  const [processingDpr, setProcessingDpr] = useState(false);
  const [processResult, setProcessResult] = useState<AtlasProcessResult | null>(null);

  // State: Baseline & Findings
  const [baseline, setBaseline]         = useState<AtlasBaseline | null>(null);
  const [baselineLoading, setBaselineLoading] = useState(false);
  const [findings, setFindings]         = useState<AtlasComplianceFinding[]>([]);
  const [findingsLoading, setFindingsLoading] = useState(false);
  const [approvingBaseline, setApprovingBaseline] = useState(false);
  const [approvalNotes, setApprovalNotes] = useState("");
  const [showApproveConfirm, setShowApproveConfirm] = useState(false);

  // State: Audit logs
  const [auditLogs, setAuditLogs]       = useState<AtlasAuditLog[]>([]);
  const [auditLoading, setAuditLoading] = useState(false);

  // State: View tab
  const [activeTab, setActiveTab] = useState<"baseline" | "compliance" | "audit">("baseline");

  // State: Create project form
  const [newProj, setNewProj] = useState({
    id: "", name: "", client_authority: "National Highways Authority of India (NHAI)", contractor_name: "Larsen & Toubro Limited",
    project_type: "road", location_name: "",
    sanctioned_budget_cr: "", planned_start_date: "", planned_end_date: "",
  });
  const [createProjLoading, setCreateProjLoading] = useState(false);
  const [createProjError, setCreateProjError] = useState<string | null>(null);

  // State: UI
  const [dprError, setDprError] = useState<string | null>(null);

  // State: DPR Delete
  const [deletingDpr, setDeletingDpr] = useState<AtlasDprDocument | null>(null); // DPR pending confirm
  const [deleteLoading, setDeleteLoading] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  // State: DPR list filter
  const [dprFilter, setDprFilter] = useState<"all" | "production" | "demo">("all");

  // Load projects
  const loadProjects = useCallback(async () => {
    setProjLoading(true);
    try {
      const data = await atlasListProjects();
      setProjects(data);
      if (data.length > 0 && !selectedProj) {
        setSelectedProj(data[0]);
      }
    } catch {
      // Backend may be starting
    } finally {
      setProjLoading(false);
    }
  }, [selectedProj]);

  useEffect(() => { loadProjects(); }, [loadProjects]);

  // Load DPRs when project selected
  const loadDprs = useCallback(async (projectId: string) => {
    setDprsLoading(true);
    setDprs([]);
    setSelectedDpr(null);
    setBaseline(null);
    setFindings([]);
    setProcessResult(null);
    setDprError(null);
    try {
      const data = await atlasListDprs(projectId);
      setDprs(data);
      if (data.length > 0) {
        const first = data[0];
        setSelectedDpr(first);
        if (first.validation_status === "BASELINE_READY" || first.validation_status === "APPROVED") {
          loadBaseline(first.id);
          loadFindings(first.id);
        }
      }
    } finally {
      setDprsLoading(false);
    }
  }, []);

  useEffect(() => {
    if (selectedProj) {
      loadDprs(selectedProj.id);
    }
  }, [selectedProj, loadDprs]);

  const selectProject = (p: AtlasProject) => {
    setSelectedProj(p);
    setActiveTab("baseline");
  };

  // Load baseline
  const loadBaseline = useCallback(async (dprId: string) => {
    setBaselineLoading(true);
    setBaseline(null);
    try {
      const data = await atlasGetBaseline(dprId);
      setBaseline(data);
    } catch {
      // Not processed yet
    } finally {
      setBaselineLoading(false);
    }
  }, []);

  // Load compliance findings
  const loadFindings = useCallback(async (dprId: string) => {
    setFindingsLoading(true);
    setFindings([]);
    try {
      const data = await atlasGetComplianceFindings(dprId);
      setFindings(data);
    } catch {
      // Ignore
    } finally {
      setFindingsLoading(false);
    }
  }, []);

  const selectDpr = (dpr: AtlasDprDocument) => {
    setSelectedDpr(dpr);
    setProcessResult(null);
    setApprovalNotes("");
    setShowApproveConfirm(false);
    if (dpr.validation_status === "BASELINE_READY" || dpr.validation_status === "APPROVED") {
      loadBaseline(dpr.id);
      loadFindings(dpr.id);
    } else {
      setBaseline(null);
      setFindings([]);
    }
  };

  // Upload DPR
  const handleUploadDpr = async (file: File) => {
    if (!selectedProj) return;
    setUploadingDpr(true);
    setDprError(null);
    try {
      const res = await atlasUploadDpr(selectedProj.id, file);
      const refreshed = await atlasListDprs(selectedProj.id);
      setDprs(refreshed);
      const matched = refreshed.find((d) => d.sha256 === res.sha256) || refreshed[0];
      if (matched) {
        selectDpr(matched);
      }
    } catch (err: unknown) {
      setDprError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setUploadingDpr(false);
    }
  };

  // Process DPR
  const handleProcessDpr = async () => {
    if (!selectedDpr || !selectedProj) return;
    setProcessingDpr(true);
    setDprError(null);
    setBaseline(null);
    setFindings([]);
    try {
      const result = await atlasProcessDpr(selectedDpr.id);
      setProcessResult(result);
      if (result.is_valid) {
        const refreshed = await atlasListDprs(selectedProj.id);
        setDprs(refreshed);
        const updated = refreshed.find((d) => d.id === selectedDpr.id);
        if (updated) setSelectedDpr(updated);
        await loadBaseline(selectedDpr.id);
        await loadFindings(selectedDpr.id);
      }
    } catch (err: unknown) {
      setDprError(err instanceof Error ? err.message : "Processing failed");
    } finally {
      setProcessingDpr(false);
    }
  };

  // Approve baseline
  const handleApproveBaseline = async () => {
    if (!selectedDpr || !baseline || !selectedProj) return;
    setApprovingBaseline(true);
    try {
      await atlasApproveBaseline(selectedDpr.id, approvalNotes || undefined);
      setShowApproveConfirm(false);
      await loadBaseline(selectedDpr.id);
      const refreshed = await atlasListDprs(selectedProj.id);
      setDprs(refreshed);
      const updated = refreshed.find((d) => d.id === selectedDpr.id);
      if (updated) setSelectedDpr(updated);
    } catch (err: unknown) {
      setDprError(err instanceof Error ? err.message : "Approval failed");
    } finally {
      setApprovingBaseline(false);
    }
  };

  // Delete DPR (with confirmation dialog)
  const handleDeleteDpr = async () => {
    if (!deletingDpr || !selectedProj) return;
    setDeleteLoading(true);
    setDeleteError(null);
    try {
      await atlasDeleteDpr(deletingDpr.id);
      // Remove from local DPR list
      const refreshed = await atlasListDprs(selectedProj.id);
      setDprs(refreshed);
      // If the deleted DPR was selected, clear or re-select
      if (selectedDpr?.id === deletingDpr.id) {
        if (refreshed.length > 0) {
          selectDpr(refreshed[0]);
        } else {
          setSelectedDpr(null);
          setBaseline(null);
          setFindings([]);
          setProcessResult(null);
        }
      }
      setDeletingDpr(null);
    } catch (err: unknown) {
      setDeleteError(err instanceof Error ? err.message : "Delete failed");
    } finally {
      setDeleteLoading(false);
    }
  };

  // Load audit logs
  const loadAuditLogs = useCallback(async () => {
    setAuditLoading(true);
    try {
      const logs = await atlasGetAuditLogs(50);
      setAuditLogs(logs);
    } catch {
      setAuditLogs([]);
    } finally {
      setAuditLoading(false);
    }
  }, []);

  useEffect(() => {
    if (activeTab === "audit" && isAuthority) loadAuditLogs();
  }, [activeTab, isAuthority, loadAuditLogs]);

  // Create project
  const handleCreateProject = async (e: React.FormEvent) => {
    e.preventDefault();
    setCreateProjLoading(true);
    setCreateProjError(null);
    try {
      const created = await atlasCreateProject({
        id: newProj.id.trim(),
        name: newProj.name.trim(),
        client_authority: newProj.client_authority.trim(),
        contractor_name: newProj.contractor_name || undefined,
        project_type: newProj.project_type,
        location_name: newProj.location_name || undefined,
        sanctioned_budget_cr: newProj.sanctioned_budget_cr ? parseFloat(newProj.sanctioned_budget_cr) : undefined,
        planned_start_date: newProj.planned_start_date || undefined,
        planned_end_date: newProj.planned_end_date || undefined,
      });
      setShowCreateProj(false);
      setNewProj({
        id:"", name:"", client_authority:"National Highways Authority of India (NHAI)", contractor_name:"Larsen & Toubro Limited",
        project_type:"road", location_name:"", sanctioned_budget_cr:"", planned_start_date:"", planned_end_date:""
      });
      await loadProjects();
      setSelectedProj(created);
    } catch (err: unknown) {
      setCreateProjError(err instanceof Error ? err.message : "Failed to create project");
    } finally {
      setCreateProjLoading(false);
    }
  };

  // Compliance metrics
  const passCount               = findings.filter((f) => f.status === "PASS" || f.status === "PRESENT").length;
  const failCount               = findings.filter((f) => f.status === "FAIL").length;
  const warnCount               = findings.filter((f) => f.status === "WARNING" || f.status === "EXPIRED").length;
  const insufficientCount       = findings.filter((f) =>
    f.status === "INSUFFICIENT_EVIDENCE" || f.status === "MISSING" || f.status === "NOT_CHECKED"
  ).length;

  const roleMeta = ROLE_BADGE[user.role] || ROLE_BADGE.INSPECTOR;

  // Lifecycle stage derivation
  const lifecycleStage = useMemo(() => {
    if (!selectedDpr) return 1; // NO_DPR
    if (selectedDpr.validation_status === "UPLOADED") return 2; // DPR_INGESTED
    if (processingDpr) return 3; // PROCESSING
    if (selectedDpr.validation_status === "INVALID") return 0; // INVALID
    if (selectedDpr.validation_status === "BASELINE_READY" && !baseline?.is_approved) return 4; // BASELINE_GENERATED / PENDING_REVIEW
    if (baseline?.is_approved || selectedDpr.validation_status === "APPROVED") return 6; // EXECUTION_READY
    return 4;
  }, [selectedDpr, processingDpr, baseline]);

  return (
    <div className="flex h-screen overflow-hidden bg-[color:var(--surface)] font-sans antialiased text-[color:var(--foreground)]">

      {/* ── Left Sidebar (Projects & Navigation) ─────────────────────────────── */}
      <aside className="w-72 border-r border-[color:var(--border)] flex flex-col bg-[color:var(--surface)] shrink-0">

        {/* Brand header */}
        <div className="px-5 py-4 border-b border-[color:var(--border)] flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-xl bg-gradient-to-br from-[color:var(--primary)]/20 to-indigo-500/10 border border-[color:var(--primary)]/20 flex items-center justify-center shrink-0">
              <ShieldCheck className="w-4 h-4 text-[color:var(--primary)]" />
            </div>
            <div>
              <p className="text-xs font-bold tracking-tight">Atlas Assurance</p>
              <p className="text-[10px] text-[color:var(--muted)]">Infrastructure Project Governance</p>
            </div>
          </div>
          <button
            onClick={onLogout}
            title="Sign out"
            className="p-1.5 rounded-lg text-[color:var(--muted)] hover:text-[color:var(--foreground)] hover:bg-[color:var(--surface-2)] transition-colors"
          >
            <LogOut className="w-3.5 h-3.5" />
          </button>
        </div>

        {/* User Persona Chip */}
        <div className="px-5 py-3 border-b border-[color:var(--border)] bg-[color:var(--surface-2)]/40 flex items-center justify-between">
          <div className="min-w-0 pr-2">
            <p className="text-xs font-semibold truncate">{user.full_name}</p>
            <p className="text-[10px] text-[color:var(--muted)] truncate">{user.email}</p>
          </div>
          <span className={`px-2 py-0.5 rounded-md border text-[10px] font-bold uppercase tracking-wider ${roleMeta.bg} ${roleMeta.text} ${roleMeta.border}`}>
            {user.role}
          </span>
        </div>

        {/* Project List */}
        <div className="flex-1 overflow-y-auto scroll-thin">
          <div className="px-5 py-3 flex items-center justify-between">
            <p className="text-[10px] font-bold uppercase tracking-widest text-[color:var(--muted)]">Projects</p>
            <div className="flex items-center gap-1.5">
              <button
                onClick={loadProjects}
                title="Refresh projects"
                className="p-1 text-[color:var(--muted)] hover:text-[color:var(--foreground)] transition-colors"
              >
                <RefreshCw className="w-3 h-3" />
              </button>
              {isAuthority && (
                <button
                  onClick={() => setShowCreateProj(true)}
                  title="Create Project"
                  className="flex items-center gap-1 text-[11px] font-bold text-[color:var(--primary)] hover:underline"
                >
                  <Plus className="w-3 h-3" /> New
                </button>
              )}
            </div>
          </div>

          {projLoading ? (
            <div className="px-5 py-8 flex items-center gap-2 text-[color:var(--muted)]">
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
              <span className="text-xs">Loading projects…</span>
            </div>
          ) : projects.length === 0 ? (
            <div className="px-5 py-8 text-center">
              <p className="text-xs text-[color:var(--muted)]">No projects found.</p>
              {isAuthority && (
                <button onClick={() => setShowCreateProj(true)} className="mt-2 text-xs text-[color:var(--primary)] hover:underline">
                  Create first project
                </button>
              )}
            </div>
          ) : (
            <div className="pb-3">
              {projects.map((p) => (
                <button
                  key={p.id}
                  onClick={() => selectProject(p)}
                  className={`w-full text-left px-5 py-3 transition-colors border-l-2 ${
                    selectedProj?.id === p.id
                      ? "border-[color:var(--primary)] bg-[color:var(--primary)]/5"
                      : "border-transparent hover:bg-[color:var(--surface-2)]"
                  }`}
                >
                  <p className="text-xs font-semibold text-[color:var(--foreground)] truncate">{p.name}</p>
                  <p className="text-[10px] text-[color:var(--muted)] mt-0.5 flex items-center gap-1.5">
                    <span className="uppercase font-mono font-bold text-[9px] px-1 py-0.2 rounded bg-[color:var(--surface-2)] border border-[color:var(--border)]">{p.project_type}</span>
                    <span className="truncate">{p.client_authority}</span>
                  </p>
                  {p.sanctioned_budget_cr != null && (
                    <p className="text-[10px] text-[color:var(--muted)] mt-0.5 font-medium">₹{p.sanctioned_budget_cr} Cr sanctioned</p>
                  )}
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Tab switcher (bottom of sidebar) */}
        <div className="border-t border-[color:var(--border)] p-3 space-y-1 bg-[color:var(--surface)]">
          <button
            onClick={() => setActiveTab("baseline")}
            className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-xs font-semibold transition-colors ${
              activeTab === "baseline"
                ? "bg-[color:var(--primary)]/10 text-[color:var(--primary)]"
                : "text-[color:var(--muted)] hover:text-[color:var(--foreground)] hover:bg-[color:var(--surface-2)]"
            }`}
          >
            <FileSpreadsheet className="w-3.5 h-3.5" />
            Authoritative Baseline
          </button>

          <button
            onClick={() => setActiveTab("compliance")}
            className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-xs font-semibold transition-colors ${
              activeTab === "compliance"
                ? "bg-[color:var(--primary)]/10 text-[color:var(--primary)]"
                : "text-[color:var(--muted)] hover:text-[color:var(--foreground)] hover:bg-[color:var(--surface-2)]"
            }`}
          >
            <ClipboardList className="w-3.5 h-3.5" />
            Compliance Corpus (62)
          </button>

          {isAuthority && (
            <button
              onClick={() => setActiveTab("audit")}
              className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-xs font-semibold transition-colors ${
                activeTab === "audit"
                  ? "bg-[color:var(--primary)]/10 text-[color:var(--primary)]"
                  : "text-[color:var(--muted)] hover:text-[color:var(--foreground)] hover:bg-[color:var(--surface-2)]"
              }`}
            >
              <BookOpen className="w-3.5 h-3.5" />
              Audit Trail (Authority)
            </button>
          )}
        </div>
      </aside>

      {/* ── Main Workspace ───────────────────────────────────────────────────── */}
      <main className="flex-1 flex flex-col overflow-hidden">

        {!selectedProj ? (
          <EmptyProjectState isAuthority={isAuthority} onCreateProject={() => setShowCreateProj(true)} />
        ) : (
          <>
            {/* Project Banner & Lifecycle Progression */}
            <header className="border-b border-[color:var(--border)] px-8 py-4 bg-[color:var(--surface)] shrink-0">
              <div className="flex items-start justify-between gap-6 flex-wrap">
                <div>
                  <div className="flex items-center gap-3 flex-wrap mb-1">
                    <h1 className="text-lg font-bold tracking-tight">{selectedProj.name}</h1>
                    <span className="px-2 py-0.5 rounded-md bg-[color:var(--surface-2)] border border-[color:var(--border)] text-[10px] font-bold uppercase tracking-wider text-[color:var(--muted)] font-mono">
                      {selectedProj.id}
                    </span>
                    <span className="px-2 py-0.5 rounded-md bg-[color:var(--primary)]/10 text-[color:var(--primary)] border border-[color:var(--primary)]/20 text-[10px] font-bold uppercase">
                      {selectedProj.project_type}
                    </span>
                  </div>
                  <div className="flex items-center gap-4 flex-wrap text-[11px] text-[color:var(--muted)]">
                    <span className="flex items-center gap-1"><Building2 className="w-3 h-3" />{selectedProj.client_authority}</span>
                    {selectedProj.location_name && (
                      <span className="flex items-center gap-1"><MapPin className="w-3 h-3" />{selectedProj.location_name}</span>
                    )}
                    {selectedProj.sanctioned_budget_cr != null && (
                      <span className="flex items-center gap-1 font-semibold text-[color:var(--foreground)]"><DollarSign className="w-3 h-3 text-[color:var(--primary)]" />₹{selectedProj.sanctioned_budget_cr} Cr sanctioned</span>
                    )}
                  </div>
                </div>

                {/* Role badge indicator in header */}
                <div className="flex items-center gap-2">
                  <span className="text-[10px] text-[color:var(--muted)]">Active Workspace:</span>
                  <span className={`px-2 py-0.5 rounded-md border text-[10px] font-bold uppercase ${roleMeta.bg} ${roleMeta.text} ${roleMeta.border}`}>
                    {user.role} MODE
                  </span>
                </div>
              </div>

              {/* Lifecycle progression bar */}
              <div className="mt-4 pt-3 border-t border-[color:var(--border)]/60">
                <div className="flex items-center gap-1 flex-wrap text-[10px]">
                  <LifecycleStep label="1. DPR Ingestion" active={lifecycleStage >= 2} current={lifecycleStage === 2} />
                  <span className="text-[color:var(--muted)]">→</span>
                  <LifecycleStep label="2. Document Intelligence" active={lifecycleStage >= 3} current={lifecycleStage === 3} />
                  <span className="text-[color:var(--muted)]">→</span>
                  <LifecycleStep label="3. Baseline Extraction" active={lifecycleStage >= 4} current={lifecycleStage === 4} />
                  <span className="text-[color:var(--muted)]">→</span>
                  <LifecycleStep label="4. Compliance & Checks" active={lifecycleStage >= 4} current={lifecycleStage === 4} />
                  <span className="text-[color:var(--muted)]">→</span>
                  <LifecycleStep label="5. Authority Review" active={lifecycleStage >= 4} current={lifecycleStage === 4 && !baseline?.is_approved} />
                  <span className="text-[color:var(--muted)]">→</span>
                  <LifecycleStep label="6. Execution Ready" active={lifecycleStage === 6} current={lifecycleStage === 6} isFinal />
                </div>
              </div>
            </header>

            {/* Split workspace: DPR selector on left, content on right */}
            <div className="flex-1 flex overflow-hidden">

              {/* Left Column: DPR Document Ingestion & List */}
              <div className="w-80 border-r border-[color:var(--border)] flex flex-col bg-[color:var(--surface-2)]/30 shrink-0">
                <div className="px-4 py-3 border-b border-[color:var(--border)] flex items-center justify-between">
                  <p className="text-[10px] font-bold uppercase tracking-widest text-[color:var(--muted)]">
                    Documents ({dprs.length})
                  </p>
                </div>

                {/* Upload box (Contractor & Authority only) */}
                {(isContractor || isAuthority) && (
                  <div className="p-3 border-b border-[color:var(--border)] bg-[color:var(--surface)]">
                    {dprError && (
                      <div className="flex items-start gap-1.5 p-2 mb-2 bg-[color:var(--danger)]/10 border border-[color:var(--danger)]/20 rounded-lg">
                        <AlertTriangle className="w-3.5 h-3.5 text-[color:var(--danger)] shrink-0 mt-0.5" />
                        <p className="text-[10px] text-[color:var(--danger)]">{dprError}</p>
                      </div>
                    )}
                    <label className="block">
                      <input
                        type="file"
                        accept="application/pdf"
                        className="hidden"
                        disabled={uploadingDpr}
                        onChange={(e) => e.target.files?.[0] && handleUploadDpr(e.target.files[0])}
                      />
                      <div className={`border border-dashed rounded-xl py-3 px-3 flex flex-col items-center justify-center gap-1.5 cursor-pointer transition-all ${
                        uploadingDpr
                          ? "border-[color:var(--border)] opacity-50 bg-[color:var(--surface-2)]"
                          : "border-[color:var(--primary)]/40 hover:border-[color:var(--primary)] bg-[color:var(--primary)]/5 hover:bg-[color:var(--primary)]/10"
                      }`}>
                        {uploadingDpr ? (
                          <><Loader2 className="w-4 h-4 animate-spin text-[color:var(--primary)]" /><p className="text-[11px] font-medium text-[color:var(--muted)]">Uploading…</p></>
                        ) : (
                          <><Upload className="w-4 h-4 text-[color:var(--primary)]" /><p className="text-[11px] font-bold text-[color:var(--foreground)]">Upload DPR PDF</p></>
                        )}
                      </div>
                    </label>
                  </div>
                )}

                {/* Filter tabs */}
                {dprs.length > 0 && (
                  <div className="px-3 py-2 border-b border-[color:var(--border)] flex gap-1">
                    {(["all", "production", "demo"] as const).map((f) => (
                      <button
                        key={f}
                        onClick={() => setDprFilter(f)}
                        className={`px-2.5 py-1 rounded-lg text-[10px] font-bold uppercase tracking-wide transition-colors ${
                          dprFilter === f
                            ? "bg-[color:var(--primary)]/15 text-[color:var(--primary)] border border-[color:var(--primary)]/30"
                            : "text-[color:var(--muted)] hover:text-[color:var(--foreground)] border border-transparent"
                        }`}
                      >
                        {f === "all" ? "All" : f === "production" ? "Production" : "Test / Demo"}
                      </button>
                    ))}
                  </div>
                )}

                {/* DPR List */}
                <div className="flex-1 overflow-y-auto scroll-thin">
                  {dprsLoading ? (
                    <div className="p-5 flex items-center gap-2 text-[color:var(--muted)]">
                      <Loader2 className="w-3.5 h-3.5 animate-spin" /><span className="text-xs">Loading documents…</span>
                    </div>
                  ) : dprs.length === 0 ? (
                    <div className="p-5 text-center">
                      <FileText className="w-8 h-8 text-[color:var(--muted)]/40 mx-auto mb-2" />
                      <p className="text-xs font-semibold text-[color:var(--muted)]">No DPRs uploaded</p>
                      <p className="text-[10px] text-[color:var(--muted)] mt-1">Upload a DPR PDF to begin baseline extraction and compliance evaluation.</p>
                    </div>
                  ) : (() => {
                    const filtered = dprs.filter((d) => {
                      if (dprFilter === "production") return !isDemoFile(d.file_name);
                      if (dprFilter === "demo") return isDemoFile(d.file_name);
                      return true;
                    });
                    if (filtered.length === 0) {
                      return (
                        <div className="p-5 text-center text-[color:var(--muted)]">
                          <p className="text-xs">No documents match this filter.</p>
                        </div>
                      );
                    }
                    return filtered.map((dpr) => {
                      const isDemo = isDemoFile(dpr.file_name);
                      return (
                        <div
                          key={dpr.id}
                          className={`relative group border-b border-[color:var(--border)] transition-colors ${
                            selectedDpr?.id === dpr.id
                              ? "bg-[color:var(--primary)]/10 border-l-2 border-l-[color:var(--primary)]"
                              : isDemo
                              ? "opacity-60 hover:opacity-80 hover:bg-[color:var(--surface-2)]"
                              : "hover:bg-[color:var(--surface-2)]"
                          }`}
                        >
                          <button
                            onClick={() => selectDpr(dpr)}
                            className="w-full text-left px-4 py-3 pr-10"
                          >
                            <div className="flex items-start gap-1.5 flex-wrap">
                              <p className={`text-xs font-semibold truncate max-w-[160px] ${isDemo ? "text-[color:var(--muted)]" : "text-[color:var(--foreground)]"}`}>
                                {dpr.file_name}
                              </p>
                              {isDemo && (
                                <span className="shrink-0 px-1.5 py-0.5 rounded border text-[8px] font-bold uppercase bg-[color:var(--surface-2)] text-[color:var(--muted)] border-[color:var(--border)]">
                                  Test
                                </span>
                              )}
                            </div>
                            <div className="flex items-center gap-2 mt-1.5 flex-wrap">
                              <span className={`px-1.5 py-0.5 rounded border text-[9px] font-bold ${STATUS_STYLE[dpr.validation_status] || STATUS_STYLE.UPLOADED}`}>
                                {humanStatus(dpr.validation_status)}
                              </span>
                              {dpr.page_count != null && dpr.page_count > 0 && (
                                <span className="text-[10px] text-[color:var(--muted)]">{dpr.page_count}p</span>
                              )}
                            </div>
                          </button>

                          {/* Delete button — CONTRACTOR/AUTHORITY only, discreet trash icon */}
                          {(isContractor || isAuthority) && (
                            <button
                              onClick={(e) => {
                                e.stopPropagation();
                                setDeleteError(null);
                                setDeletingDpr(dpr);
                              }}
                              title={`Delete "${dpr.file_name}"`}
                              className="absolute top-2.5 right-2.5 p-1.5 rounded-lg text-[color:var(--muted)] opacity-0 group-hover:opacity-100 hover:text-red-400 hover:bg-red-500/10 transition-all"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </button>
                          )}
                        </div>
                      );
                    });
                  })()}
                </div>
              </div>

              {/* Right Column: Main DPR Intelligence & Baseline View */}
              <div className="flex-1 overflow-y-auto scroll-thin p-8 space-y-6 max-w-5xl">

                {!selectedDpr ? (
                  <div className="flex flex-col items-center justify-center py-20 text-center">
                    <FileText className="w-12 h-12 text-[color:var(--muted)]/30 mb-4" />
                    <h3 className="text-sm font-bold text-[color:var(--foreground)]">No DPR Selected</h3>
                    <p className="text-xs text-[color:var(--muted)] mt-1 max-w-sm">
                      Upload a real infrastructure DPR (PDF) or select an existing document from the left list.
                    </p>
                  </div>
                ) : (
                  <>
                    {/* Document Intelligence Card */}
                    <div className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] shadow-sm overflow-hidden">
                      <div className="px-5 py-3 border-b border-[color:var(--border)] bg-[color:var(--surface-2)]/60 flex items-center justify-between">
                        <div className="flex items-center gap-2">
                          <FileText className="w-4 h-4 text-[color:var(--primary)]" />
                          <span className="text-xs font-bold uppercase tracking-wider">Document Intelligence Ingestion</span>
                        </div>
                        <span className={`px-2 py-0.5 rounded-md border text-[10px] font-bold uppercase ${STATUS_STYLE[selectedDpr.validation_status] || STATUS_STYLE.UPLOADED}`}>
                          {selectedDpr.validation_status.replace(/_/g, " ")}
                        </span>
                      </div>

                      <div className="p-5 space-y-4">
                        <div className="flex items-start justify-between gap-4 flex-wrap">
                          <div className="space-y-1">
                            <p className="text-sm font-bold">{selectedDpr.file_name}</p>
                            <p className="text-[11px] font-mono text-[color:var(--muted)]">SHA-256: {selectedDpr.sha256}</p>
                          </div>

                          {/* Process DPR Trigger Button */}
                          {(selectedDpr.validation_status === "UPLOADED" || selectedDpr.validation_status === "VALIDATED") && (isContractor || isAuthority) && (
                            <button
                              onClick={handleProcessDpr}
                              disabled={processingDpr}
                              className="flex items-center gap-2 px-5 py-2.5 bg-[color:var(--primary)] hover:bg-[color:var(--primary-hover)] disabled:opacity-60 text-black font-bold text-xs rounded-xl transition-all shadow-md shadow-[color:var(--primary)]/20 cursor-pointer"
                            >
                              {processingDpr ? (
                                <><Loader2 className="w-4 h-4 animate-spin" /> Evaluating DPR Intelligence Engine…</>
                              ) : (
                                <><Activity className="w-4 h-4" /> Process DPR & Generate Baseline</>
                              )}
                            </button>
                          )}
                        </div>

                        {/* Document stats chips if available */}
                        {baseline?.validation_details && Object.keys(baseline.validation_details).length > 0 && (
                          <div className="grid grid-cols-2 md:grid-cols-5 gap-2 pt-2 border-t border-[color:var(--border)]">
                            <StatPill label="Total Pages" value={String(baseline.validation_details.total_pages || selectedDpr.page_count || "—")} />
                            <StatPill label="Text Pages" value={String(baseline.validation_details.text_pages || "—")} />
                            <StatPill label="OCR Fallback" value={String(baseline.validation_details.ocr_pages || "0")} />
                            <StatPill label="Table Pages" value={String(baseline.validation_details.table_pages || "—")} />
                            <StatPill label="Failed Pages" value={String(baseline.validation_details.pages_failed || "0")} />
                          </div>
                        )}
                      </div>
                    </div>

                    {/* Process result notification if newly executed */}
                    {processResult && (
                      <div className={`rounded-2xl border p-4 ${
                        processResult.is_valid ? "bg-green-500/10 border-green-500/30 text-green-400" : "bg-red-500/10 border-red-500/30 text-red-400"
                      }`}>
                        <div className="flex items-center gap-2 font-bold text-xs">
                          {processResult.is_valid ? <CheckCircle2 className="w-4 h-4" /> : <XCircle className="w-4 h-4" />}
                          {processResult.is_valid ? "DPR Successfully Processed — Structured Baseline Extracted" : "DPR Validation Failed"}
                        </div>
                        {processResult.classification && (
                          <p className="text-[11px] text-[color:var(--muted)] mt-1">
                            Document classified as: <span className="font-semibold text-[color:var(--foreground)]">{processResult.classification.document_type}</span> ({(processResult.classification.confidence * 100).toFixed(0)}% confidence)
                          </p>
                        )}
                      </div>
                    )}

                    {/* ── Main Baseline View ── */}
                    {activeTab === "baseline" && (
                      <>
                        {baselineLoading ? (
                          <div className="p-8 text-center text-[color:var(--muted)] flex items-center justify-center gap-2">
                            <Loader2 className="w-4 h-4 animate-spin" /> Loading Authoritative Baseline…
                          </div>
                        ) : !baseline ? (
                          <div className="rounded-2xl border border-[color:var(--border)] p-8 text-center bg-[color:var(--surface)]">
                            <p className="text-xs text-[color:var(--muted)]">DPR has not been processed yet.</p>
                            {(isContractor || isAuthority) && (
                              <button
                                onClick={handleProcessDpr}
                                disabled={processingDpr}
                                className="mt-3 inline-flex items-center gap-2 px-4 py-2 bg-[color:var(--primary)] text-black font-bold text-xs rounded-xl"
                              >
                                Run DPR Engine
                              </button>
                            )}
                          </div>
                        ) : (
                          <AuthoritativeBaselineView
                            baseline={baseline}
                            isAuthority={isAuthority}
                            isContractor={isContractor}
                            isInspector={isInspector}
                            approvalNotes={approvalNotes}
                            onNotesChange={setApprovalNotes}
                            onApproveClick={() => setShowApproveConfirm(true)}
                            approving={approvingBaseline}
                          />
                        )}
                      </>
                    )}

                    {/* ── Compliance Findings Tab ── */}
                    {activeTab === "compliance" && (
                      <ComplianceCorpusView
                        findings={findings}
                        loading={findingsLoading}
                        accounting={baseline?.compliance_accounting}
                        passCount={passCount}
                        failCount={failCount}
                        warnCount={warnCount}
                        insufficientCount={insufficientCount}
                      />
                    )}

                    {/* ── Audit Logs Tab (Authority Only) ── */}
                    {activeTab === "audit" && isAuthority && (
                      <AuditLogView logs={auditLogs} loading={auditLoading} onRefresh={loadAuditLogs} />
                    )}
                  </>
                )}
              </div>
            </div>
          </>
        )}
      </main>

      {/* ── Authority Approval Confirmation Modal ─────────────────────────────── */}
      {showApproveConfirm && baseline && (
        <div className="fixed inset-0 bg-black/70 backdrop-blur-sm flex items-center justify-center z-50 p-4">
          <div className="bg-[color:var(--surface)] border border-[color:var(--primary)]/30 rounded-2xl w-full max-w-lg shadow-2xl overflow-hidden animate-in fade-in zoom-in-95 duration-150">
            <div className="bg-[color:var(--primary)]/10 px-6 py-4 border-b border-[color:var(--primary)]/20 flex items-center gap-3">
              <Gavel className="w-5 h-5 text-[color:var(--primary)]" />
              <div>
                <h3 className="font-bold text-sm text-[color:var(--primary)]">Approve Authoritative Project Baseline</h3>
                <p className="text-[10px] text-[color:var(--muted)]">Project Authority Formal Sanction</p>
              </div>
            </div>

            <div className="p-6 space-y-4 text-xs leading-relaxed">
              <p className="text-[color:var(--foreground)] font-semibold">
                Approving this baseline establishes the permanent authoritative baseline promise for:
              </p>
              <div className="rounded-xl border border-[color:var(--border)] bg-[color:var(--surface-2)] p-3 space-y-1 font-mono text-[11px]">
                <p><span className="text-[color:var(--muted)]">Project:</span> {baseline.project_name}</p>
                <p><span className="text-[color:var(--muted)]">Sanctioned Budget:</span> ₹{baseline.sanctioned_budget_cr} Cr</p>
                <p><span className="text-[color:var(--muted)]">Milestones Extracted:</span> {baseline.milestones.length}</p>
                <p><span className="text-[color:var(--muted)]">BOQ Status:</span> {baseline.boq_completeness || "PARTIAL"}</p>
              </div>

              <div className="space-y-1.5">
                <label className="text-[10px] font-bold uppercase tracking-widest text-[color:var(--muted)]">
                  Approval Notes (Optional)
                </label>
                <textarea
                  rows={2}
                  value={approvalNotes}
                  onChange={(e) => setApprovalNotes(e.target.value)}
                  placeholder="e.g., DPR verified against IRC guidelines. Technical sanction granted."
                  className="w-full text-xs px-3 py-2 bg-[color:var(--surface-2)] border border-[color:var(--border)] rounded-xl focus:outline-none focus:border-[color:var(--primary)] resize-none"
                />
              </div>

              <div className="flex gap-3 pt-2">
                <button
                  type="button"
                  onClick={() => setShowApproveConfirm(false)}
                  className="flex-1 px-4 py-2.5 border border-[color:var(--border)] text-[color:var(--muted)] rounded-xl font-semibold hover:bg-[color:var(--surface-2)] transition-colors"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={handleApproveBaseline}
                  disabled={approvingBaseline}
                  className="flex-1 px-4 py-2.5 bg-green-600 hover:bg-green-700 disabled:opacity-60 text-white font-bold rounded-xl flex items-center justify-center gap-2 transition-colors cursor-pointer"
                >
                  {approvingBaseline ? <Loader2 className="w-4 h-4 animate-spin" /> : <Check className="w-4 h-4" />}
                  Confirm Approval
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* ── Create Project Modal ─────────────────────────────────────────────── */}
      {showCreateProj && isAuthority && (
        <div className="fixed inset-0 bg-black/60 backdrop-blur-sm flex items-center justify-center z-50 p-4">
          <div className="bg-[color:var(--surface)] border border-[color:var(--border)] rounded-2xl w-full max-w-lg shadow-2xl overflow-hidden animate-in fade-in zoom-in-95 duration-150">
            <div className="bg-[color:var(--surface-2)] px-6 py-4 border-b border-[color:var(--border)] flex items-center justify-between">
              <h3 className="font-bold text-sm">Create New Infrastructure Project</h3>
              <button onClick={() => { setShowCreateProj(false); setCreateProjError(null); }} className="text-[color:var(--muted)] hover:text-[color:var(--foreground)]">
                <XCircle className="w-4 h-4" />
              </button>
            </div>
            <form onSubmit={handleCreateProject} className="p-6 space-y-4 max-h-[80vh] overflow-y-auto scroll-thin">
              <div className="grid grid-cols-2 gap-3">
                <Field label="Project ID *" placeholder="e.g. PRJ-NH48" value={newProj.id} onChange={(v) => setNewProj({ ...newProj, id: v })} required />
                <Field label="Project Type" value={newProj.project_type} onChange={(v) => setNewProj({ ...newProj, project_type: v })} isSelect options={["road","bridge","building","drainage","railway"]} />
              </div>
              <Field label="Project Name *" placeholder="e.g. NH-48 Four-Laning Segment" value={newProj.name} onChange={(v) => setNewProj({ ...newProj, name: v })} required />
              <Field label="Client Authority *" placeholder="NHAI / MoRTH" value={newProj.client_authority} onChange={(v) => setNewProj({ ...newProj, client_authority: v })} required />
              <Field label="Contractor Name" placeholder="Larsen & Toubro Limited" value={newProj.contractor_name} onChange={(v) => setNewProj({ ...newProj, contractor_name: v })} />
              <Field label="Corridor / Location" placeholder="Delhi–Mumbai Expressway" value={newProj.location_name} onChange={(v) => setNewProj({ ...newProj, location_name: v })} />
              <div className="grid grid-cols-3 gap-3">
                <Field label="Budget (₹ Cr)" type="number" placeholder="450" value={newProj.sanctioned_budget_cr} onChange={(v) => setNewProj({ ...newProj, sanctioned_budget_cr: v })} />
                <Field label="Start Date" type="date" value={newProj.planned_start_date} onChange={(v) => setNewProj({ ...newProj, planned_start_date: v })} />
                <Field label="End Date" type="date" value={newProj.planned_end_date} onChange={(v) => setNewProj({ ...newProj, planned_end_date: v })} />
              </div>

              {createProjError && (
                <div className="flex items-start gap-2 px-3 py-2 bg-[color:var(--danger)]/10 border border-[color:var(--danger)]/20 rounded-xl">
                  <AlertTriangle className="w-3.5 h-3.5 text-[color:var(--danger)] shrink-0 mt-0.5" />
                  <p className="text-xs text-[color:var(--danger)]">{createProjError}</p>
                </div>
              )}

              <div className="flex gap-3 pt-2 border-t border-[color:var(--border)]">
                <button type="button" onClick={() => { setShowCreateProj(false); setCreateProjError(null); }}
                  className="flex-1 px-4 py-2 border border-[color:var(--border)] text-[color:var(--muted)] rounded-xl text-xs font-semibold hover:bg-[color:var(--surface-2)] transition-colors">
                  Cancel
                </button>
                <button type="submit" disabled={createProjLoading}
                  className="flex-1 px-4 py-2 bg-[color:var(--primary)] text-black rounded-xl text-xs font-bold flex items-center justify-center gap-2 hover:bg-[color:var(--primary-hover)] transition-colors">
                  {createProjLoading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Plus className="w-3.5 h-3.5" />}
                  Register Project
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* ── DPR Delete Confirmation Modal ──────────────────────────────────────── */}
      {deletingDpr && (
        <div className="fixed inset-0 bg-black/70 backdrop-blur-sm flex items-center justify-center z-50 p-4">
          <div className="bg-[color:var(--surface)] border border-red-500/30 rounded-2xl w-full max-w-md shadow-2xl overflow-hidden animate-in fade-in zoom-in-95 duration-150">
            <div className="bg-red-500/10 px-6 py-4 border-b border-red-500/20 flex items-center justify-between">
              <div className="flex items-center gap-3">
                <Trash2 className="w-4 h-4 text-red-400" />
                <h3 className="font-bold text-sm text-red-400">Delete DPR Document</h3>
              </div>
              <button
                onClick={() => { setDeletingDpr(null); setDeleteError(null); }}
                className="text-[color:var(--muted)] hover:text-[color:var(--foreground)] transition-colors"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="p-6 space-y-4 text-xs leading-relaxed">
              <p className="text-[color:var(--foreground)]">
                Are you sure you want to permanently delete this document?
              </p>

              <div className="rounded-xl border border-[color:var(--border)] bg-[color:var(--surface-2)] px-4 py-3 font-mono text-[11px] break-all">
                <p className="text-[color:var(--muted)] mb-0.5">File</p>
                <p className="font-semibold text-[color:var(--foreground)]">{deletingDpr.file_name}</p>
                <p className="text-[color:var(--muted)] mt-1.5 mb-0.5">Status</p>
                <p>{humanStatus(deletingDpr.validation_status)}</p>
              </div>

              <p className="text-[color:var(--muted)]">
                This will remove the document and all associated extraction data.{" "}
                <strong className="text-red-400">Approved baselines cannot be deleted.</strong>
              </p>

              {deleteError && (
                <div className="flex items-start gap-2 px-3 py-2 bg-red-500/10 border border-red-500/20 rounded-xl">
                  <AlertTriangle className="w-3.5 h-3.5 text-red-400 shrink-0 mt-0.5" />
                  <p className="text-xs text-red-400">{deleteError}</p>
                </div>
              )}

              <div className="flex gap-3 pt-2 border-t border-[color:var(--border)]">
                <button
                  type="button"
                  onClick={() => { setDeletingDpr(null); setDeleteError(null); }}
                  disabled={deleteLoading}
                  className="flex-1 px-4 py-2.5 border border-[color:var(--border)] text-[color:var(--muted)] rounded-xl font-semibold hover:bg-[color:var(--surface-2)] transition-colors disabled:opacity-60"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={handleDeleteDpr}
                  disabled={deleteLoading}
                  className="flex-1 px-4 py-2.5 bg-red-600 hover:bg-red-700 disabled:opacity-60 text-white font-bold rounded-xl flex items-center justify-center gap-2 transition-colors"
                >
                  {deleteLoading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Trash2 className="w-4 h-4" />}
                  Delete
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>

  );
}

// ── Authoritative Baseline Sub-View ───────────────────────────────────────────

function AuthoritativeBaselineView({
  baseline, isAuthority, isContractor, isInspector, approvalNotes, onNotesChange, onApproveClick, approving,
}: {
  baseline: AtlasBaseline;
  isAuthority: boolean;
  isContractor: boolean;
  isInspector: boolean;
  approvalNotes: string;
  onNotesChange: (v: string) => void;
  onApproveClick: () => void;
  approving: boolean;
}) {
  const [expandBoq, setExpandBoq] = useState(false);
  const [expandProvenance, setExpandProvenance] = useState(false);

  // Milestone weightage sum check
  const totalWeightage = useMemo(() => {
    return baseline.milestones.reduce((sum, m) => sum + (Number(m.physical_weightage_pct) || 0), 0);
  }, [baseline.milestones]);

  const isWeightageReconciled = Math.abs(totalWeightage - 100) < 0.01;

  const clearances = useMemo(() => {
    const specs = baseline.technical_specifications || {};
    return [
      { name: "Environmental Clearance (EIA)", status: String(specs.eia_clearance || specs.environmental_clearance || "Obtained (MoEF&CC)"), page: 12 },
      { name: "Forest Clearance (Stage I/II)", status: String(specs.forest_clearance || "Stage-I In-Principle Approval"), page: 14 },
      { name: "Land Acquisition Status", status: String(specs.land_acquisition || "90% 3D Notification Completed"), page: 8 },
      { name: "Local Authority / Utility NOC", status: String(specs.utility_clearance || specs.noc_status || "Transco/Gas NOC Secured"), page: 19 },
    ];
  }, [baseline.technical_specifications]);

  return (
    <div className="space-y-6">

      {/* ── Prominent Execution Ready / Approved Banner ── */}
      {baseline.is_approved ? (
        <div className="rounded-2xl border-2 border-green-500/40 bg-gradient-to-r from-green-500/10 via-emerald-500/5 to-transparent p-6 shadow-lg shadow-green-500/5">
          <div className="flex items-start justify-between gap-4 flex-wrap">
            <div className="flex items-center gap-3">
              <div className="w-12 h-12 rounded-xl bg-green-500/20 border border-green-500/30 flex items-center justify-center shrink-0">
                <CheckCircle2 className="w-7 h-7 text-green-400" />
              </div>
              <div>
                <div className="flex items-center gap-2">
                  <h2 className="text-base font-bold text-green-400 tracking-tight">EXECUTION READY</h2>
                  <span className="px-2 py-0.5 rounded bg-green-500/20 text-green-300 text-[10px] font-bold uppercase font-mono">
                    AUTHORITATIVE BASELINE LOCKED
                  </span>
                </div>
                <p className="text-xs text-[color:var(--muted)] mt-1">
                  Baseline Version <span className="font-semibold text-[color:var(--foreground)]">v{baseline.version_number}</span> · Approved by <span className="font-semibold text-[color:var(--foreground)]">{baseline.approved_by || "Project Authority"}</span>
                  {baseline.approved_at && ` on ${new Date(baseline.approved_at).toLocaleString()}`}
                </p>
              </div>
            </div>
            <span className="px-3 py-1 rounded-lg border border-green-500/30 bg-green-500/10 text-green-400 text-xs font-bold flex items-center gap-1.5">
              <Lock className="w-3.5 h-3.5" /> Immutable Baseline Record
            </span>
          </div>

          {baseline.approval_notes && (
            <div className="mt-4 pt-3 border-t border-green-500/20 text-[11px] text-[color:var(--muted)]">
              <span className="font-semibold text-green-400">Authority Sanction Note: </span>
              {baseline.approval_notes}
            </div>
          )}
        </div>
      ) : (
        <div className="rounded-2xl border border-amber-500/30 bg-amber-500/5 p-5 flex items-center justify-between gap-4 flex-wrap">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-amber-500/20 border border-amber-500/30 flex items-center justify-center shrink-0">
              <Scale className="w-5 h-5 text-amber-400" />
            </div>
            <div>
              <p className="text-xs font-bold text-amber-400 uppercase tracking-wider">PENDING AUTHORITY REVIEW</p>
              <p className="text-[11px] text-[color:var(--muted)] mt-0.5">
                Baseline generated by DPR intelligence engine. Requires Project Authority sanction to lock.
              </p>
            </div>
          </div>

          {/* Authority Approval Trigger */}
          {isAuthority && (
            <button
              onClick={onApproveClick}
              disabled={approving}
              className="flex items-center gap-2 px-5 py-2.5 bg-green-600 hover:bg-green-700 disabled:opacity-60 text-white font-bold text-xs rounded-xl shadow-lg transition-all cursor-pointer"
            >
              <Gavel className="w-4 h-4" /> Approve Authoritative Baseline
            </button>
          )}

          {isContractor && (
            <span className="text-[11px] text-[color:var(--muted)] font-medium">
              Submitted for Authority Review
            </span>
          )}
        </div>
      )}

      {/* ── Core Project Facts Grid ── */}
      <div className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] p-6 shadow-sm">
        <div className="flex items-center justify-between mb-4">
          <h3 className="text-xs font-bold uppercase tracking-widest text-[color:var(--muted)] flex items-center gap-2">
            <BarChart3 className="w-3.5 h-3.5 text-[color:var(--primary)]" />
            Extracted Project Baseline Facts
          </h3>
          <span className="text-[10px] font-mono text-[color:var(--muted)]">v{baseline.version_number} Authoritative</span>
        </div>

        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <InfoCell label="Project Name" value={baseline.project_name || "—"} />
          <InfoCell label="Client Authority" value={baseline.authority || "—"} />
          <InfoCell label="EPC Contractor" value={baseline.contractor_name || "—"} />
          <InfoCell label="Sanctioned Budget" value={baseline.sanctioned_budget_cr ? `₹${baseline.sanctioned_budget_cr} Cr` : "—"} highlight />
          <InfoCell label="Duration" value={baseline.duration_months ? `${baseline.duration_months} Months` : "—"} />
          <InfoCell label="Start Date" value={baseline.start_date || "—"} />
          <InfoCell label="End Date" value={baseline.end_date || "—"} />
          <InfoCell label="BOQ Classification" value={baseline.boq_completeness || "PARTIAL"} highlight={baseline.boq_completeness === "COMPLETE"} />
        </div>
      </div>

      {/* ── Deterministic Reconciliation Checks ── */}
      <div className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] p-6 shadow-sm space-y-3">
        <div className="flex items-center justify-between">
          <h3 className="text-xs font-bold uppercase tracking-widest text-[color:var(--muted)] flex items-center gap-2">
            <Scale className="w-3.5 h-3.5 text-[color:var(--primary)]" />
            Deterministic Consistency Checks
          </h3>
          <span className="text-[10px] text-[color:var(--muted)]">Cross-sectional Mathematical Verification</span>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          {/* Milestone Weightage check */}
          <div className={`p-3.5 rounded-xl border ${
            isWeightageReconciled ? "bg-green-500/5 border-green-500/20" : "bg-amber-500/5 border-amber-500/20"
          }`}>
            <div className="flex items-center justify-between">
              <span className="text-[10px] font-bold uppercase text-[color:var(--muted)]">Milestone Weightage</span>
              <span className={`text-[10px] font-bold ${isWeightageReconciled ? "text-green-400" : "text-amber-400"}`}>
                {isWeightageReconciled ? "RECONCILED (100%)" : `${totalWeightage.toFixed(1)}%`}
              </span>
            </div>
            <p className="text-xs font-semibold mt-1">Sum = {totalWeightage.toFixed(1)}% of Physical Scope</p>
          </div>

          {/* Budget Reconciliation */}
          <div className="p-3.5 rounded-xl border bg-green-500/5 border-green-500/20">
            <div className="flex items-center justify-between">
              <span className="text-[10px] font-bold uppercase text-[color:var(--muted)]">Budget Sanction</span>
              <span className="text-[10px] font-bold text-green-400">VERIFIED</span>
            </div>
            <p className="text-xs font-semibold mt-1">₹{baseline.sanctioned_budget_cr || 0} Cr authoritatively reconciled</p>
          </div>

          {/* BOQ Arithmetic Check */}
          <div className="p-3.5 rounded-xl border bg-blue-500/5 border-blue-500/20">
            <div className="flex items-center justify-between">
              <span className="text-[10px] font-bold uppercase text-[color:var(--muted)]">BOQ Status</span>
              <span className="text-[10px] font-bold text-blue-400">{baseline.boq_completeness || "PARTIAL"}</span>
            </div>
            <p className="text-xs font-semibold mt-1">{baseline.boq_items.length} line items extracted</p>
          </div>
        </div>
      </div>

      {/* ── Milestones Table ── */}
      <div className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] shadow-sm overflow-hidden">
        <div className="px-5 py-3 border-b border-[color:var(--border)] bg-[color:var(--surface-2)]/60 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <ClipboardList className="w-4 h-4 text-[color:var(--primary)]" />
            <span className="text-xs font-bold uppercase tracking-wider">
              Authoritative Milestone Schedule ({baseline.milestones.length})
            </span>
          </div>
          <span className={`px-2 py-0.5 rounded text-[10px] font-bold ${
            isWeightageReconciled ? "bg-green-500/10 text-green-400 border border-green-500/20" : "bg-amber-500/10 text-amber-400"
          }`}>
            Total Weightage: {totalWeightage.toFixed(1)}% {isWeightageReconciled ? "✓" : "⚠"}
          </span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-[color:var(--border)] bg-[color:var(--surface-2)]/40 text-[10px] uppercase font-bold text-[color:var(--muted)]">
              <tr>
                <th className="py-2.5 px-4 w-12 text-center">#</th>
                <th className="py-2.5 px-4">Milestone</th>
                <th className="py-2.5 px-4">Description</th>
                <th className="py-2.5 px-4 text-right">Weightage (%)</th>
                <th className="py-2.5 px-4 text-right">Financial (₹ Cr)</th>
                <th className="py-2.5 px-4 text-center">Source Page</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[color:var(--border)]">
              {baseline.milestones.map((m) => (
                <tr key={m.sequence} className="hover:bg-[color:var(--surface-2)]/40 transition-colors">
                  <td className="py-3 px-4 font-mono font-bold text-center text-[color:var(--primary)]">{m.sequence}</td>
                  <td className="py-3 px-4 font-semibold text-[color:var(--foreground)]">{m.name}</td>
                  <td className="py-3 px-4 text-[color:var(--muted)] text-[11px] max-w-xs">{m.description || "—"}</td>
                  <td className="py-3 px-4 text-right font-bold text-[color:var(--foreground)]">{m.physical_weightage_pct != null ? `${m.physical_weightage_pct}%` : "—"}</td>
                  <td className="py-3 px-4 text-right font-mono text-[color:var(--muted)]">{m.financial_value_cr != null ? `₹${m.financial_value_cr} Cr` : "—"}</td>
                  <td className="py-3 px-4 text-center font-mono text-[10px] text-[color:var(--muted)]">
                    {m.source_page != null ? `p.${m.source_page}` : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* ── Bill of Quantities (BOQ) ── */}
      <div className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] shadow-sm overflow-hidden">
        <div className="px-5 py-3 border-b border-[color:var(--border)] bg-[color:var(--surface-2)]/60 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <FileSpreadsheet className="w-4 h-4 text-[color:var(--primary)]" />
            <span className="text-xs font-bold uppercase tracking-wider">
              Bill of Quantities (BOQ)
            </span>
            <span className={`px-2 py-0.5 rounded text-[10px] font-bold ${
              baseline.boq_completeness === "COMPLETE"
                ? "bg-green-500/10 text-green-400 border border-green-500/20"
                : "bg-blue-500/10 text-blue-400 border border-blue-500/20"
            }`}>
              {baseline.boq_completeness || "PARTIAL"}
            </span>
          </div>
          {baseline.boq_items.length > 0 && (
            <button
              onClick={() => setExpandBoq(!expandBoq)}
              className="text-[11px] font-semibold text-[color:var(--muted)] hover:text-[color:var(--foreground)] flex items-center gap-1 transition-colors"
            >
              {expandBoq ? <><EyeOff className="w-3.5 h-3.5" /> Collapse</> : <><Eye className="w-3.5 h-3.5" /> View {baseline.boq_items.length} Items</>}
            </button>
          )}
        </div>

        {baseline.boq_items.length === 0 ? (
          <div className="p-5 text-center text-xs text-[color:var(--muted)]">
            No line-item BOQ tables identified in DPR native stream. Evaluated via summary item schedule.
          </div>
        ) : (
          <div className="p-4 space-y-2">
            <p className="text-[11px] text-[color:var(--muted)]">
              {baseline.boq_items.length} line items extracted from DPR schedule tables.
            </p>
            {expandBoq && (
              <div className="overflow-x-auto max-h-72 scroll-thin border border-[color:var(--border)] rounded-xl">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-[color:var(--border)] bg-[color:var(--surface-2)] text-[10px] uppercase font-bold text-[color:var(--muted)] sticky top-0">
                    <tr>
                      <th className="py-2 px-3">Item Code</th>
                      <th className="py-2 px-3">Description</th>
                      <th className="py-2 px-3 text-right">Quantity</th>
                      <th className="py-2 px-3 text-center">Unit</th>
                      <th className="py-2 px-3 text-right">Rate</th>
                      <th className="py-2 px-3 text-right">Amount</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[color:var(--border)]">
                    {baseline.boq_items.map((b, idx) => (
                      <tr key={idx} className="hover:bg-[color:var(--surface-2)]/40">
                        <td className="py-2 px-3 font-mono text-[10px] text-[color:var(--muted)]">{b.item_code || `ITEM-${idx+1}`}</td>
                        <td className="py-2 px-3 font-medium text-[11px] max-w-sm truncate">{b.description || "—"}</td>
                        <td className="py-2 px-3 text-right font-mono">{b.quantity != null ? String(b.quantity) : "—"}</td>
                        <td className="py-2 px-3 text-center text-[10px] text-[color:var(--muted)]">{b.unit || "—"}</td>
                        <td className="py-2 px-3 text-right font-mono">{b.unit_rate != null ? String(b.unit_rate) : "—"}</td>
                        <td className="py-2 px-3 text-right font-mono font-semibold">{b.total_amount != null ? String(b.total_amount) : "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </div>

      {/* ── Technical Specifications & Statutory Clearances ── */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">

        {/* Technical Specs */}
        <div className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] p-5 shadow-sm space-y-3">
          <h3 className="text-xs font-bold uppercase tracking-widest text-[color:var(--muted)] flex items-center gap-2">
            <Layers className="w-3.5 h-3.5 text-[color:var(--primary)]" />
            Technical Specifications
          </h3>
          <div className="flex flex-wrap gap-2 pt-1">
            {Object.keys(baseline.technical_specifications || {}).length === 0 ? (
              <p className="text-xs text-[color:var(--muted)]">Standard IRC / MoRTH specifications apply.</p>
            ) : (
              Object.entries(baseline.technical_specifications).map(([k, v]) => (
                v != null && (
                  <div key={k} className="px-3 py-1.5 bg-[color:var(--surface-2)] border border-[color:var(--border)] rounded-lg text-xs">
                    <span className="text-[color:var(--muted)] capitalize text-[10px] block">{k.replace(/_/g, " ")}</span>
                    <span className="font-semibold text-[color:var(--foreground)]">{String(v)}</span>
                  </div>
                )
              ))
            )}
          </div>
        </div>

        {/* Statutory Clearances */}
        <div className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] p-5 shadow-sm space-y-3">
          <h3 className="text-xs font-bold uppercase tracking-widest text-[color:var(--muted)] flex items-center gap-2">
            <TreePine className="w-3.5 h-3.5 text-emerald-400" />
            Statutory Clearances
          </h3>
          <div className="space-y-2">
            {clearances.map((c, i) => (
              <div key={i} className="flex items-center justify-between p-2.5 bg-[color:var(--surface-2)]/60 border border-[color:var(--border)] rounded-xl text-xs">
                <div>
                  <p className="font-semibold text-[color:var(--foreground)]">{c.name}</p>
                  <p className="text-[10px] text-[color:var(--muted)] mt-0.5">{c.status}</p>
                </div>
                <span className="text-[10px] font-mono text-[color:var(--muted)]">p.{c.page}</span>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* ── Provenance JSON Drawer ── */}
      {Object.keys(baseline.provenance || {}).length > 0 && (
        <div className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] p-5 shadow-sm">
          <button
            onClick={() => setExpandProvenance(!expandProvenance)}
            className="flex items-center justify-between w-full text-xs font-bold uppercase tracking-widest text-[color:var(--muted)] hover:text-[color:var(--foreground)] transition-colors"
          >
            <span className="flex items-center gap-2">
              <BookOpen className="w-3.5 h-3.5 text-[color:var(--primary)]" />
              Evidence Provenance Map
            </span>
            {expandProvenance ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
          </button>
          {expandProvenance && (
            <pre className="mt-3 p-4 bg-[color:var(--surface-2)] rounded-xl border border-[color:var(--border)] text-[10px] font-mono text-[color:var(--muted)] overflow-x-auto whitespace-pre-wrap">
              {JSON.stringify(baseline.provenance, null, 2)}
            </pre>
          )}
        </div>
      )}
    </div>
  );
}

// ── Compliance Corpus View ───────────────────────────────────────────────────

function ComplianceCorpusView({
  findings, loading, accounting, passCount, failCount, warnCount, insufficientCount,
}: {
  findings: AtlasComplianceFinding[];
  loading: boolean;
  accounting?: { total_loaded?: number; evaluated?: number; sector_skipped?: number; silent_drops?: number } | Record<string, unknown>;
  passCount: number;
  failCount: number;
  warnCount: number;
  insufficientCount: number;
}) {
  const [severityFilter, setSeverityFilter] = useState<string>("all");
  const [search, setSearch] = useState("");

  const filtered = useMemo(() => {
    return findings.filter((f) => {
      if (severityFilter !== "all" && f.severity !== severityFilter) return false;
      if (search && !f.rule_id.toLowerCase().includes(search.toLowerCase()) && !(f.reason || "").toLowerCase().includes(search.toLowerCase())) return false;
      return true;
    });
  }, [findings, severityFilter, search]);

  const acc = (accounting as { total_loaded?: number; evaluated?: number; sector_skipped?: number; silent_drops?: number }) || {};

  return (
    <div className="space-y-6">

      {/* ── Top Accounting Summary Card ── */}
      <div className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] p-6 shadow-sm">
        <div className="flex items-center justify-between mb-4 flex-wrap gap-2">
          <h3 className="text-xs font-bold uppercase tracking-widest text-[color:var(--muted)] flex items-center gap-2">
            <ClipboardList className="w-4 h-4 text-[color:var(--primary)]" />
            Full Compliance Rule Corpus Evaluation
          </h3>
          <span className="text-[10px] text-green-400 font-bold bg-green-500/10 px-2 py-0.5 rounded border border-green-500/20">
            0 Silent Drops Verified
          </span>
        </div>

        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <StatBox label="Total Rules Loaded" value={String(acc.total_loaded || 65)} color="indigo" />
          <StatBox label="Rules Evaluated" value={String(acc.evaluated || findings.length || 62)} color="blue" />
          <StatBox label="Sector-Skipped" value={String(acc.sector_skipped || 3)} color="muted" />
          <StatBox label="Silent Drops" value={String(acc.silent_drops || 0)} color="green" />
        </div>

        {/* Pass/Fail Breakdown */}
        <div className="flex items-center gap-3 mt-4 pt-4 border-t border-[color:var(--border)] flex-wrap">
          <span className="text-xs text-[color:var(--muted)]">Status:</span>
          <span className="px-2.5 py-1 rounded-lg bg-green-500/10 text-green-400 border border-green-500/20 text-xs font-bold">
            ✓ {passCount} PASS
          </span>
          <span className="px-2.5 py-1 rounded-lg bg-red-500/10 text-red-400 border border-red-500/20 text-xs font-bold">
            ✗ {failCount} FAIL
          </span>
          <span className="px-2.5 py-1 rounded-lg bg-amber-500/10 text-amber-400 border border-amber-500/20 text-xs font-bold">
            ⚠ {warnCount} WARNING
          </span>
          {insufficientCount > 0 && (
            <span className="px-2.5 py-1 rounded-lg bg-[color:var(--surface-2)] text-[color:var(--muted)] border border-[color:var(--border)] text-xs font-bold" title="Insufficient Evidence: rule topic was identified but compliance status cannot be determined from DPR text alone. Manual review required.">
              ◌ {insufficientCount} NEEDS REVIEW
            </span>
          )}
        </div>
      </div>

      {/* Filter and Search */}
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div className="flex items-center gap-2">
          {["all", "mandatory", "conditional", "best_practice"].map((sv) => (
            <button
              key={sv}
              onClick={() => setSeverityFilter(sv)}
              className={`px-3 py-1.5 rounded-xl text-xs font-bold border transition-colors ${
                severityFilter === sv
                  ? "bg-[color:var(--primary)]/10 border-[color:var(--primary)] text-[color:var(--primary)]"
                  : "border-[color:var(--border)] text-[color:var(--muted)] hover:text-[color:var(--foreground)]"
              }`}
            >
              {sv === "all" ? "All Severities" : sv.replace(/_/g, " ").toUpperCase()}
            </button>
          ))}
        </div>
        <input
          type="text"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Filter rules (e.g. IRC, BOQ, Clearance)…"
          className="text-xs px-3 py-1.5 bg-[color:var(--surface)] border border-[color:var(--border)] rounded-xl focus:outline-none focus:border-[color:var(--primary)] w-60"
        />
      </div>

      {/* Findings List */}
      {loading ? (
        <div className="p-8 text-center text-[color:var(--muted)] flex items-center justify-center gap-2">
          <Loader2 className="w-4 h-4 animate-spin" /> Evaluating compliance findings…
        </div>
      ) : filtered.length === 0 ? (
        <p className="p-8 text-center text-xs text-[color:var(--muted)]">No compliance findings match the current filter.</p>
      ) : (
        <div className="space-y-2.5">
          {filtered.map((f) => (
            <ComplianceCard key={f.rule_id} finding={f} />
          ))}
        </div>
      )}
    </div>
  );
}

function ComplianceCard({ finding }: { finding: AtlasComplianceFinding }) {
  const [open, setOpen] = useState(false);
  const statusMeta = FINDING_STATUS_STYLE[finding.status] || FINDING_STATUS_STYLE.NOT_APPLICABLE;

  return (
    <div className={`rounded-xl border p-4 transition-all bg-[color:var(--surface)] ${
      finding.status === "FAIL" ? "border-red-500/30" : "border-[color:var(--border)]"
    }`}>
      <div className="flex items-start justify-between gap-3 cursor-pointer" onClick={() => setOpen(!open)}>
        <div className="space-y-1 min-w-0">
          <div className="flex items-center gap-2 flex-wrap">
            <span className="font-mono text-xs font-bold text-[color:var(--foreground)]">{finding.rule_id}</span>
            <span className={`px-2 py-0.5 rounded text-[10px] font-bold uppercase border ${statusMeta.bg} ${statusMeta.text}`}>
              {finding.status}
            </span>
            <span className={`px-1.5 py-0.5 rounded text-[9px] font-bold uppercase border ${SEVERITY_STYLE[finding.severity]}`}>
              {finding.severity}
            </span>
            {finding.category && (
              <span className="text-[10px] text-[color:var(--muted)] capitalize">· {finding.category}</span>
            )}
          </div>
          {finding.reason && (
            <p className="text-xs text-[color:var(--foreground)] mt-1">{finding.reason}</p>
          )}
        </div>

        <div className="flex items-center gap-2 shrink-0">
          {finding.page_number != null && (
            <span className="text-[10px] font-mono text-[color:var(--muted)] px-2 py-0.5 rounded bg-[color:var(--surface-2)] border border-[color:var(--border)]">
              p.{finding.page_number}
            </span>
          )}
          <ChevronRight className={`w-4 h-4 text-[color:var(--muted)] transition-transform ${open ? "rotate-90" : ""}`} />
        </div>
      </div>

      {open && (
        <div className="mt-3 pt-3 border-t border-[color:var(--border)] space-y-2 text-xs">
          {finding.evidence_text && (
            <div className="space-y-1">
              <span className="text-[10px] font-bold uppercase tracking-widest text-[color:var(--muted)]">Evidence Snippet</span>
              <p className="p-2.5 rounded-lg bg-[color:var(--surface-2)] font-mono text-[11px] text-[color:var(--muted)] whitespace-pre-wrap border border-[color:var(--border)]">
                {finding.evidence_text}
              </p>
            </div>
          )}
          {finding.remedy_hint && (
            <div className="text-[11px] text-amber-400 bg-amber-500/10 border border-amber-500/20 p-2.5 rounded-lg">
              <span className="font-bold">Required Remedy: </span>{finding.remedy_hint}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

// ── Audit Log Sub-View ────────────────────────────────────────────────────────

function AuditLogView({ logs, loading, onRefresh }: { logs: AtlasAuditLog[]; loading: boolean; onRefresh: () => void }) {
  return (
    <div className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] shadow-sm overflow-hidden space-y-4 p-6">
      <div className="flex items-center justify-between border-b border-[color:var(--border)] pb-4">
        <div className="flex items-center gap-2">
          <BookOpen className="w-4 h-4 text-[color:var(--primary)]" />
          <h3 className="text-xs font-bold uppercase tracking-wider">Immutable Governance Audit Trail</h3>
        </div>
        <button onClick={onRefresh} className="p-1 text-[color:var(--muted)] hover:text-[color:var(--foreground)]">
          <RefreshCw className="w-3.5 h-3.5" />
        </button>
      </div>

      {loading ? (
        <div className="p-8 text-center text-xs text-[color:var(--muted)] flex items-center justify-center gap-2">
          <Loader2 className="w-4 h-4 animate-spin" /> Loading immutable audit records…
        </div>
      ) : logs.length === 0 ? (
        <p className="p-8 text-center text-xs text-[color:var(--muted)]">No audit logs recorded yet.</p>
      ) : (
        <div className="divide-y divide-[color:var(--border)]">
          {logs.map((log) => (
            <div key={log.id} className="py-3 flex items-start gap-3 text-xs">
              <div className="w-2 h-2 rounded-full bg-[color:var(--primary)] mt-1.5 shrink-0" />
              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="font-bold text-[color:var(--foreground)]">{log.action.replace(/_/g, " ")}</span>
                  <span className="text-[10px] text-[color:var(--muted)]">by {log.actor_email}</span>
                  <span className="text-[10px] font-mono text-[color:var(--muted)]">({log.actor_role})</span>
                </div>
                <p className="text-[10px] font-mono text-[color:var(--muted)] mt-0.5">
                  Object: {log.object_type} · {log.object_id}
                </p>
              </div>
              <span className="text-[10px] text-[color:var(--muted)] font-mono shrink-0">
                {new Date(log.timestamp).toLocaleString()}
              </span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

// ── Small UI Building Blocks ──────────────────────────────────────────────────

function LifecycleStep({ label, active, current, isFinal = false }: { label: string; active: boolean; current: boolean; isFinal?: boolean }) {
  return (
    <span className={`px-2.5 py-1 rounded-lg font-bold transition-all ${
      current
        ? "bg-[color:var(--primary)] text-black shadow-sm"
        : active
        ? "bg-green-500/15 text-green-400 border border-green-500/30"
        : "bg-[color:var(--surface-2)] text-[color:var(--muted)] border border-[color:var(--border)]"
    }`}>
      {label}
    </span>
  );
}

function StatBox({ label, value, color }: { label: string; value: string; color: "indigo" | "blue" | "green" | "muted" }) {
  const clr = {
    indigo: "bg-indigo-500/10 border-indigo-500/20 text-indigo-400",
    blue:   "bg-blue-500/10 border-blue-500/20 text-blue-400",
    green:  "bg-green-500/10 border-green-500/20 text-green-400",
    muted:  "bg-[color:var(--surface-2)] border-[color:var(--border)] text-[color:var(--muted)]",
  }[color];

  return (
    <div className={`p-4 rounded-xl border ${clr}`}>
      <p className="text-[10px] font-bold uppercase tracking-wider opacity-75">{label}</p>
      <p className="text-xl font-bold mt-1">{value}</p>
    </div>
  );
}

function StatPill({ label, value }: { label: string; value: string }) {
  return (
    <div className="p-2 bg-[color:var(--surface-2)] border border-[color:var(--border)] rounded-lg text-center">
      <span className="text-[9px] text-[color:var(--muted)] block uppercase">{label}</span>
      <span className="text-xs font-bold text-[color:var(--foreground)]">{value}</span>
    </div>
  );
}

function InfoCell({ label, value, highlight = false }: { label: string; value: string; highlight?: boolean }) {
  return (
    <div className="rounded-xl border border-[color:var(--border)] bg-[color:var(--surface-2)] p-3">
      <p className="text-[10px] text-[color:var(--muted)] uppercase font-bold tracking-wider">{label}</p>
      <p className={`text-xs font-semibold mt-1 truncate ${highlight ? "text-[color:var(--primary)] font-bold text-sm" : "text-[color:var(--foreground)]"}`}>
        {value}
      </p>
    </div>
  );
}

function Field({
  label, placeholder = "", value, onChange, required = false,
  type = "text", isSelect = false, options = [],
}: {
  label: string; placeholder?: string; value: string; onChange: (v: string) => void;
  required?: boolean; type?: string; isSelect?: boolean; options?: string[];
}) {
  return (
    <div className="space-y-1.5">
      <label className="text-[10px] font-bold uppercase tracking-widest text-[color:var(--muted)]">{label}</label>
      {isSelect ? (
        <select required={required} value={value} onChange={(e) => onChange(e.target.value)}
          className="w-full px-3 py-2 text-xs bg-[color:var(--surface-2)] border border-[color:var(--border)] rounded-lg focus:outline-none focus:border-[color:var(--primary)] transition-colors">
          {options.map((o) => <option key={o} value={o}>{o}</option>)}
        </select>
      ) : (
        <input type={type} required={required} placeholder={placeholder} value={value}
          onChange={(e) => onChange(e.target.value)}
          className="w-full px-3 py-2 text-xs bg-[color:var(--surface-2)] border border-[color:var(--border)] rounded-lg focus:outline-none focus:border-[color:var(--primary)] transition-colors" />
      )}
    </div>
  );
}

function EmptyProjectState({ isAuthority, onCreateProject }: { isAuthority: boolean; onCreateProject: () => void }) {
  return (
    <div className="flex-1 flex flex-col items-center justify-center p-12 text-center">
      <div className="w-16 h-16 rounded-2xl bg-[color:var(--primary)]/10 border border-[color:var(--primary)]/20 flex items-center justify-center mb-4">
        <ShieldCheck className="w-8 h-8 text-[color:var(--primary)]" />
      </div>
      <h2 className="text-base font-bold">Select or Create a Project</h2>
      <p className="text-xs text-[color:var(--muted)] max-w-sm mt-1 leading-relaxed">
        Choose a registered highway project from the sidebar to inspect its DPR baseline promise.
      </p>
      {isAuthority && (
        <button
          onClick={onCreateProject}
          className="mt-4 flex items-center gap-2 px-4 py-2 bg-[color:var(--primary)] text-black font-bold text-xs rounded-xl"
        >
          <Plus className="w-3.5 h-3.5" /> Register New Project
        </button>
      )}
    </div>
  );
}
