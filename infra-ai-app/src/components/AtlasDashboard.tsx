"use client";

import { useEffect, useState, useCallback, useMemo, useRef } from "react";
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
  TreePine,
  Layers,
  Trash2,
  X,
  Clock,
} from "lucide-react";
import {
  atlasListProjects,
  atlasCreateProject,
  atlasUploadDpr,
  atlasListDprs,
  atlasProcessDpr,
  atlasDeleteDpr,
  atlasDeleteProject,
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
  advisory:      "text-blue-400 bg-blue-500/10 border-blue-500/20",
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

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === "AbortError";
}

// ── Main Dashboard ────────────────────────────────────────────────────────────

export function AtlasDashboard({ user, onLogout }: Props) {
  const isAuthority  = user.role === "AUTHORITY";
  const isContractor = user.role === "CONTRACTOR";

  // State: Projects
  const [projects, setProjects]       = useState<AtlasProject[]>([]);
  const [projLoading, setProjLoading] = useState(true);
  const [selectedProj, setSelectedProj] = useState<AtlasProject | null>(null);
  const [showCreateProj, setShowCreateProj] = useState(false);
  const [projectError, setProjectError] = useState<string | null>(null);
  const [deletingProject, setDeletingProject] = useState<AtlasProject | null>(null);
  const [projectDeleteLoading, setProjectDeleteLoading] = useState(false);
  const [projectDeleteError, setProjectDeleteError] = useState<string | null>(null);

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
  const [baselineError, setBaselineError] = useState<string | null>(null);
  const [findingsError, setFindingsError] = useState<string | null>(null);
  const [approvingBaseline, setApprovingBaseline] = useState(false);
  const [approvalNotes, setApprovalNotes] = useState("");
  const [showApproveConfirm, setShowApproveConfirm] = useState(false);

  // State: Audit logs
  const [auditLogs, setAuditLogs]       = useState<AtlasAuditLog[]>([]);
  const [auditLoading, setAuditLoading] = useState(false);
  const [auditError, setAuditError] = useState<string | null>(null);

  // State: View tab
  const [activeTab, setActiveTab] = useState<"baseline" | "compliance" | "audit">("baseline");

  // State: Create project form
  const [newProj, setNewProj] = useState({
    id: "", name: "", client_authority: "", contractor_name: "",
    project_type: "road", location_name: "",
    sanctioned_budget_cr: "", planned_start_date: "", planned_end_date: "",
  });
  const [createProjLoading, setCreateProjLoading] = useState(false);
  const [createProjError, setCreateProjError] = useState<string | null>(null);

  // State: UI
  const [dprError, setDprError] = useState<string | null>(null);
  const [dprsError, setDprsError] = useState<string | null>(null);
  const [actionNotice, setActionNotice] = useState<string | null>(null);

  // State: DPR Delete
  const [deletingDpr, setDeletingDpr] = useState<AtlasDprDocument | null>(null); // DPR pending confirm
  const [deleteLoading, setDeleteLoading] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  const dprListAbortRef = useRef<AbortController | null>(null);
  const baselineAbortRef = useRef<AbortController | null>(null);
  const findingsAbortRef = useRef<AbortController | null>(null);

  // Load projects
  const loadProjects = useCallback(async () => {
    setProjLoading(true);
    setProjectError(null);
    try {
      const data = await atlasListProjects();
      setProjects(data);
      setSelectedProj((current) => current ? data.find((project) => project.id === current.id) ?? data[0] ?? null : data[0] ?? null);
    } catch (error: unknown) {
      setProjectError(error instanceof Error ? error.message : "Unable to load projects");
    } finally {
      setProjLoading(false);
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => void loadProjects(), 0);
    return () => window.clearTimeout(timer);
  }, [loadProjects]);

  // Load baseline
  const loadBaseline = useCallback(async (dprId: string) => {
    baselineAbortRef.current?.abort();
    const controller = new AbortController();
    baselineAbortRef.current = controller;
    setBaselineLoading(true);
    setBaseline(null);
    setBaselineError(null);
    try {
      const data = await atlasGetBaseline(dprId, controller.signal);
      setBaseline(data);
    } catch (error: unknown) {
      if (!isAbortError(error)) {
        const message = error instanceof Error ? error.message : "Unable to load baseline";
        if (!message.includes("No baseline found")) setBaselineError(message);
      }
    } finally {
      if (baselineAbortRef.current === controller) setBaselineLoading(false);
    }
  }, []);

  // Load compliance findings
  const loadFindings = useCallback(async (dprId: string) => {
    findingsAbortRef.current?.abort();
    const controller = new AbortController();
    findingsAbortRef.current = controller;
    setFindingsLoading(true);
    setFindings([]);
    setFindingsError(null);
    try {
      const data = await atlasGetComplianceFindings(dprId, controller.signal);
      setFindings(data);
    } catch (error: unknown) {
      if (!isAbortError(error)) {
        setFindingsError(error instanceof Error ? error.message : "Unable to load compliance findings");
      }
    } finally {
      if (findingsAbortRef.current === controller) setFindingsLoading(false);
    }
  }, []);

  // Load DPRs when project selected
  const loadDprs = useCallback(async (projectId: string) => {
    dprListAbortRef.current?.abort();
    const controller = new AbortController();
    dprListAbortRef.current = controller;
    setDprsLoading(true);
    setDprs([]);
    setSelectedDpr(null);
    setBaseline(null);
    setFindings([]);
    setProcessResult(null);
    setDprError(null);
    setDprsError(null);
    try {
      const data = await atlasListDprs(projectId, controller.signal);
      setDprs(data);
      if (data.length > 0) {
        const first = data[0];
        setSelectedDpr(first);
        loadBaseline(first.id);
        loadFindings(first.id);
      }
    } catch (error: unknown) {
      if (!isAbortError(error)) {
        setDprsError(error instanceof Error ? error.message : "Unable to load DPR documents");
      }
    } finally {
      if (dprListAbortRef.current === controller) setDprsLoading(false);
    }
  }, [loadBaseline, loadFindings]);

  useEffect(() => {
    if (!selectedProj) return;
    const timer = window.setTimeout(() => void loadDprs(selectedProj.id), 0);
    return () => window.clearTimeout(timer);
  }, [selectedProj, loadDprs]);

  const selectProject = (p: AtlasProject) => {
    dprListAbortRef.current?.abort();
    baselineAbortRef.current?.abort();
    findingsAbortRef.current?.abort();
    setSelectedProj(p);
    setSelectedDpr(null);
    setDprs([]);
    setBaseline(null);
    setFindings([]);
    setProcessResult(null);
    setApprovalNotes("");
    setShowApproveConfirm(false);
    setDeletingDpr(null);
    setDeletingProject(null);
    setDprError(null);
    setBaselineError(null);
    setFindingsError(null);
    setActionNotice(null);
    setActiveTab("baseline");
  };

  const selectDpr = (dpr: AtlasDprDocument) => {
    setSelectedDpr(dpr);
    setProcessResult(null);
    setApprovalNotes("");
    setShowApproveConfirm(false);
    loadBaseline(dpr.id);
    loadFindings(dpr.id);
  };

  // Upload DPR
  const handleUploadDpr = async (file: File) => {
    if (!selectedProj) return;
    const projectId = selectedProj.id;
    setUploadingDpr(true);
    setDprError(null);
    try {
      const res = await atlasUploadDpr(projectId, file);
      const refreshed = await atlasListDprs(projectId);
      if (selectedProj.id !== projectId) return;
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
    const dprId = selectedDpr.id;
    const projectId = selectedProj.id;
    setProcessingDpr(true);
    setDprError(null);
    setBaseline(null);
    setFindings([]);
    try {
      const result = await atlasProcessDpr(dprId);
      if (selectedDpr.id !== dprId) return;
      setProcessResult(result);
      const refreshed = await atlasListDprs(projectId);
      if (selectedProj.id !== projectId || selectedDpr.id !== dprId) return;
      setDprs(refreshed);
      const updated = refreshed.find((d) => d.id === dprId);
      if (updated) setSelectedDpr(updated);
      if (result.is_valid) {
        await Promise.all([loadBaseline(dprId), loadFindings(dprId)]);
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
    const dprId = selectedDpr.id;
    const projectId = selectedProj.id;
    setApprovingBaseline(true);
    try {
      await atlasApproveBaseline(dprId, approvalNotes || undefined);
      if (selectedDpr.id !== dprId) return;
      setShowApproveConfirm(false);
      await loadBaseline(dprId);
      await loadProjects();
      const refreshed = await atlasListDprs(projectId);
      if (selectedProj.id !== projectId || selectedDpr.id !== dprId) return;
      setDprs(refreshed);
      const updated = refreshed.find((d) => d.id === dprId);
      if (updated) setSelectedDpr(updated);
      setActionNotice("Authoritative baseline approved and persisted.");
    } catch (err: unknown) {
      setDprError(err instanceof Error ? err.message : "Approval failed");
    } finally {
      setApprovingBaseline(false);
    }
  };

  // Delete DPR (with confirmation dialog)
  const handleDeleteDpr = async () => {
    if (!deletingDpr || !selectedProj) return;
    const targetDpr = deletingDpr;
    const projectId = selectedProj.id;
    setDeleteLoading(true);
    setDeleteError(null);
    try {
      await atlasDeleteDpr(targetDpr.id);
      const refreshed = await atlasListDprs(projectId);
      if (selectedProj.id !== projectId) return;
      setDprs(refreshed);
      if (selectedDpr?.id === targetDpr.id) {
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
      setActionNotice(`Deleted DPR ${targetDpr.file_name}.`);
    } catch (err: unknown) {
      setDeleteError(err instanceof Error ? err.message : "Delete failed");
    } finally {
      setDeleteLoading(false);
    }
  };

  const handleDeleteProject = async () => {
    if (!deletingProject) return;
    const target = deletingProject;
    setProjectDeleteLoading(true);
    setProjectDeleteError(null);
    try {
      await atlasDeleteProject(target.id);
      baselineAbortRef.current?.abort();
      findingsAbortRef.current?.abort();
      dprListAbortRef.current?.abort();
      setDeletingProject(null);
      setSelectedProj(null);
      setSelectedDpr(null);
      setDprs([]);
      setBaseline(null);
      setFindings([]);
      setProcessResult(null);
      const refreshed = await atlasListProjects();
      setProjects(refreshed);
      setSelectedProj(refreshed[0] ?? null);
      setActionNotice(`Deleted project ${target.name}.`);
    } catch (error: unknown) {
      setProjectDeleteError(error instanceof Error ? error.message : "Project deletion failed");
    } finally {
      setProjectDeleteLoading(false);
    }
  };

  // Load audit logs
  const loadAuditLogs = useCallback(async () => {
    setAuditLoading(true);
    setAuditError(null);
    try {
      const logs = await atlasGetAuditLogs(50);
      setAuditLogs(logs);
    } catch (error: unknown) {
      setAuditError(error instanceof Error ? error.message : "Unable to load audit events");
    } finally {
      setAuditLoading(false);
    }
  }, []);

  useEffect(() => {
    if (activeTab !== "audit" || !isAuthority) return;
    const timer = window.setTimeout(() => void loadAuditLogs(), 0);
    return () => window.clearTimeout(timer);
  }, [activeTab, isAuthority, loadAuditLogs, selectedProj?.id, selectedDpr?.id]);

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
        id:"", name:"", client_authority:"", contractor_name:"",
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
          ) : projectError ? (
            <div className="px-5 py-8 text-center">
              <p className="text-xs text-red-400">{projectError}</p>
              <button onClick={loadProjects} className="mt-2 text-xs text-[color:var(--primary)] hover:underline">Retry</button>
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
            Compliance Corpus ({findings.length})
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
                  {isAuthority && (
                    <button
                      onClick={() => { setProjectDeleteError(null); setDeletingProject(selectedProj); }}
                      className="ml-2 flex items-center gap-1.5 px-2.5 py-1 rounded-lg border border-red-500/30 text-red-400 hover:bg-red-500/10 text-[10px] font-bold uppercase"
                    >
                      <Trash2 className="w-3 h-3" /> Delete Project
                    </button>
                  )}
                </div>
              </div>

              {actionNotice && (
                <p className="mt-3 text-[11px] text-green-400">{actionNotice}</p>
              )}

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
                  <LifecycleStep label="6. Execution Ready" active={lifecycleStage === 6} current={lifecycleStage === 6} />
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

                {/* DPR List */}
                <div className="flex-1 overflow-y-auto scroll-thin">
                  {dprsLoading ? (
                    <div className="p-5 flex items-center gap-2 text-[color:var(--muted)]">
                      <Loader2 className="w-3.5 h-3.5 animate-spin" /><span className="text-xs">Loading documents…</span>
                    </div>
                  ) : dprsError ? (
                    <div className="p-5 text-center">
                      <p className="text-xs text-red-400">{dprsError}</p>
                      <button onClick={() => selectedProj && loadDprs(selectedProj.id)} className="mt-2 text-xs text-[color:var(--primary)] hover:underline">Retry</button>
                    </div>
                  ) : dprs.length === 0 ? (
                    <div className="p-5 text-center">
                      <FileText className="w-8 h-8 text-[color:var(--muted)]/40 mx-auto mb-2" />
                      <p className="text-xs font-semibold text-[color:var(--muted)]">No DPRs uploaded</p>
                      <p className="text-[10px] text-[color:var(--muted)] mt-1">Upload a DPR PDF to begin baseline extraction and compliance evaluation.</p>
                    </div>
                  ) : dprs.map((dpr) => (
                        <div
                          key={dpr.id}
                          className={`relative group border-b border-[color:var(--border)] transition-colors ${
                            selectedDpr?.id === dpr.id
                              ? "bg-[color:var(--primary)]/10 border-l-2 border-l-[color:var(--primary)]"
                              : "hover:bg-[color:var(--surface-2)]"
                          }`}
                        >
                          <button
                            onClick={() => selectDpr(dpr)}
                            className="w-full text-left px-4 py-3 pr-10"
                          >
                            <div className="flex items-start gap-1.5 flex-wrap">
                              <p className="text-xs font-semibold truncate max-w-[160px] text-[color:var(--foreground)]">
                                {dpr.file_name}
                              </p>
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
                  ))}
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
                            <StatPill label="Total Pages" value={String(baseline.validation_details.total_pages ?? selectedDpr.page_count ?? "—")} />
                            <StatPill label="Text Pages" value={String(baseline.validation_details.text_pages ?? "—")} />
                            <StatPill label="OCR Fallback" value={String(baseline.validation_details.ocr_pages ?? "—")} />
                            <StatPill label="Table Pages" value={String(baseline.validation_details.table_pages ?? "—")} />
                            <StatPill label="Failed Pages" value={String(baseline.validation_details.pages_failed ?? "—")} />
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
                        ) : baselineError ? (
                          <div className="rounded-2xl border border-red-500/20 p-8 text-center bg-[color:var(--surface)]">
                            <p className="text-xs text-red-400">{baselineError}</p>
                            <button onClick={() => loadBaseline(selectedDpr.id)} className="mt-3 text-xs text-[color:var(--primary)] hover:underline">Retry baseline</button>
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
                            key={selectedDpr.id}
                            baseline={baseline}
                            findings={findings}
                            isAuthority={isAuthority}
                            isContractor={isContractor}
                            onApproveClick={() => setShowApproveConfirm(true)}
                            approving={approvingBaseline}
                          />
                        )}
                      </>
                    )}

                    {/* ── Compliance Findings Tab ── */}
                    {activeTab === "compliance" && (
                      <ComplianceCorpusView
                        key={selectedDpr.id}
                        findings={findings}
                        loading={findingsLoading}
                        accounting={baseline?.compliance_accounting}
                        error={findingsError}
                        onRetry={() => loadFindings(selectedDpr.id)}
                      />
                    )}

                    {/* ── Audit Logs Tab (Authority Only) ── */}
                    {activeTab === "audit" && isAuthority && (
                      <AuditLogView logs={auditLogs} loading={auditLoading} error={auditError} onRefresh={loadAuditLogs} />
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
                <p><span className="text-[color:var(--muted)]">BOQ Status:</span> {baseline.boq_completeness || "Not classified"}</p>
              </div>

              <div className="space-y-1.5">
                <label className="text-[10px] font-bold uppercase tracking-widest text-[color:var(--muted)]">
                  Approval Notes (Optional)
                </label>
                <textarea
                  rows={2}
                  value={approvalNotes}
                  onChange={(e) => setApprovalNotes(e.target.value)}
                  placeholder="Record the basis and conditions of this approval."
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
                <Field label="Project ID *" placeholder="Project identifier" value={newProj.id} onChange={(v) => setNewProj({ ...newProj, id: v })} required />
                <Field label="Project Type" value={newProj.project_type} onChange={(v) => setNewProj({ ...newProj, project_type: v })} isSelect options={["road","bridge","building","drainage","railway"]} />
              </div>
              <Field label="Project Name *" placeholder="Project name" value={newProj.name} onChange={(v) => setNewProj({ ...newProj, name: v })} required />
              <Field label="Client Authority *" placeholder="Client authority" value={newProj.client_authority} onChange={(v) => setNewProj({ ...newProj, client_authority: v })} required />
              <Field label="Contractor Name" placeholder="Contractor name" value={newProj.contractor_name} onChange={(v) => setNewProj({ ...newProj, contractor_name: v })} />
              <Field label="Corridor / Location" placeholder="Project location" value={newProj.location_name} onChange={(v) => setNewProj({ ...newProj, location_name: v })} />
              <div className="grid grid-cols-3 gap-3">
                <Field label="Budget (₹ Cr)" type="number" value={newProj.sanctioned_budget_cr} onChange={(v) => setNewProj({ ...newProj, sanctioned_budget_cr: v })} />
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

      {/* ── Project Delete Confirmation Modal ─────────────────────────────────── */}
      {deletingProject && (
        <div className="fixed inset-0 bg-black/70 backdrop-blur-sm flex items-center justify-center z-50 p-4">
          <div className="bg-[color:var(--surface)] border border-red-500/30 rounded-2xl w-full max-w-lg shadow-2xl overflow-hidden">
            <div className="bg-red-500/10 px-6 py-4 border-b border-red-500/20 flex items-center justify-between">
              <div className="flex items-center gap-3">
                <Trash2 className="w-4 h-4 text-red-400" />
                <h3 className="font-bold text-sm text-red-400">Permanently Delete Project</h3>
              </div>
              <button onClick={() => { setDeletingProject(null); setProjectDeleteError(null); }} disabled={projectDeleteLoading}>
                <X className="w-4 h-4 text-[color:var(--muted)]" />
              </button>
            </div>
            <div className="p-6 space-y-4 text-xs">
              <div className="rounded-xl border border-[color:var(--border)] bg-[color:var(--surface-2)] p-3">
                <p className="font-bold">{deletingProject.name}</p>
                <p className="font-mono text-[10px] text-[color:var(--muted)] mt-1">{deletingProject.id}</p>
              </div>
              <p className="text-red-300">
                This will permanently delete the project and its associated DPRs, baselines, findings and audit-linked project records.
              </p>
              <p className="text-[color:var(--muted)]">This action is executed against the backend and cannot be undone.</p>
              {projectDeleteError && <p className="p-2.5 rounded-lg bg-red-500/10 border border-red-500/20 text-red-400">{projectDeleteError}</p>}
              <div className="flex gap-3 pt-2 border-t border-[color:var(--border)]">
                <button onClick={() => { setDeletingProject(null); setProjectDeleteError(null); }} disabled={projectDeleteLoading} className="flex-1 px-4 py-2.5 border border-[color:var(--border)] rounded-xl font-semibold text-[color:var(--muted)] disabled:opacity-60">Cancel</button>
                <button onClick={handleDeleteProject} disabled={projectDeleteLoading} className="flex-1 px-4 py-2.5 bg-red-600 hover:bg-red-700 text-white rounded-xl font-bold flex items-center justify-center gap-2 disabled:opacity-60">
                  {projectDeleteLoading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Trash2 className="w-4 h-4" />}
                  Confirm Permanent Delete
                </button>
              </div>
            </div>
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
  baseline, findings, isAuthority, isContractor, onApproveClick, approving,
}: {
  baseline: AtlasBaseline;
  findings?: AtlasComplianceFinding[];
  isAuthority: boolean;
  isContractor: boolean;
  onApproveClick: () => void;
  approving: boolean;
}) {
  const [expandBoq, setExpandBoq] = useState(false);
  const [expandProvenance, setExpandProvenance] = useState(false);

  // Clearance identity is supplied explicitly by the backend.
  const statutoryClearances = useMemo(() => {
    const clearanceFindings = (findings || []).filter((finding) => finding.finding_type === "statutory_clearance");

    return clearanceFindings.map((f) => ({
      id: f.rule_id,
      name: f.display_name || f.rule_id,
      code: f.clearance_code,
      status: f.status,
      page: f.page_number || null,
      snippet: f.evidence_text || f.reason || "",
      remedy: f.remedy_hint,
      source: f.source_document,
    }));
  }, [findings]);

  const riskScore = baseline.deterministic_checks.risk_score;
  const consistencyChecks = Array.isArray(baseline.deterministic_checks.checks)
    ? baseline.deterministic_checks.checks as Array<{ check_name?: string; status?: string; reason?: string; actual?: unknown }>
    : [];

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
                    Locked Baseline v{baseline.version_number}
                  </span>
                </div>
                <p className="text-xs text-[color:var(--muted)] mt-1">
                  Approved by {baseline.approved_by || "Not provided"}
                  {baseline.approved_at ? ` on ${new Date(baseline.approved_at).toLocaleString()}` : ""}.
                </p>
              </div>
            </div>

            <div className="flex items-center gap-2">
              <span className="flex items-center gap-1.5 text-xs text-green-400 font-semibold px-3 py-1.5 bg-green-500/10 rounded-xl border border-green-500/20">
                <Lock className="w-3.5 h-3.5" /> Immutable
              </span>
            </div>
          </div>

          {baseline.approval_notes && (
            <div className="mt-4 pt-4 border-t border-green-500/20 text-xs">
              <p className="text-[10px] font-bold uppercase tracking-wider text-green-400/80">Authority Sanction Order Notes</p>
              <p className="text-[color:var(--foreground)] mt-1 font-mono text-[11px] bg-black/20 p-2.5 rounded-lg border border-green-500/10">
                {baseline.approval_notes}
              </p>
              {baseline.approved_at && (
                <p className="text-[10px] text-[color:var(--muted)] mt-1.5">
                  Sanction Timestamp: {new Date(baseline.approved_at).toLocaleString()}
                </p>
              )}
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

      {/* ── Algorithmic Risk Score & Recommendation Card ── */}
      {riskScore && (
        <div className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] p-6 shadow-sm">
          <div className="flex items-start justify-between gap-4 flex-wrap mb-4">
            <div>
              <div className="flex items-center gap-2">
                <h3 className="text-xs font-bold uppercase tracking-widest text-[color:var(--muted)] flex items-center gap-2">
                  <Activity className="w-3.5 h-3.5 text-[color:var(--primary)]" />
                  DPR Algorithmic Risk Assessment
                </h3>
                <span className={`px-2 py-0.5 rounded text-[10px] font-bold uppercase border ${
                  riskScore.risk_level === "LOW"
                    ? "bg-green-500/10 text-green-400 border-green-500/20"
                    : riskScore.risk_level === "MODERATE"
                    ? "bg-amber-500/10 text-amber-400 border-amber-500/20"
                    : "bg-red-500/10 text-red-400 border-red-500/20"
                }`}>
                  {riskScore.risk_level} RISK
                </span>
              </div>
              <p className="text-xs text-[color:var(--foreground)] font-semibold mt-1">
                Recommendation: <span className="text-[color:var(--primary)] font-mono">{riskScore.recommendation}</span>
                <span className="text-[color:var(--muted)] font-normal ml-2">({riskScore.recommendation_label})</span>
              </p>
            </div>

            <div className="text-right">
              <span className="text-2xl font-bold font-mono text-[color:var(--foreground)]">
                {riskScore.total_risk_score}
              </span>
              <span className="text-xs text-[color:var(--muted)]"> Risk Score</span>
              <p className="text-[10px] text-[color:var(--muted)] mt-0.5">Compliance: {riskScore.compliance_pct}%</p>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 pt-3 border-t border-[color:var(--border)]">
            <div className="p-3 bg-[color:var(--surface-2)] rounded-xl border border-[color:var(--border)]">
              <div className="flex justify-between text-xs mb-1">
                <span className="text-[10px] uppercase font-bold text-[color:var(--muted)]">Cost Integrity</span>
                <span className="font-mono font-bold">{riskScore.breakdown?.cost_integrity_risk ? `${riskScore.breakdown.cost_integrity_risk.score} / ${riskScore.breakdown.cost_integrity_risk.max} pts` : "Not available"}</span>
              </div>
              <p className="text-[10px] text-[color:var(--muted)] truncate">
                {riskScore.breakdown?.cost_integrity_risk?.notes?.join("; ") || "No explanatory notes returned."}
              </p>
            </div>

            <div className="p-3 bg-[color:var(--surface-2)] rounded-xl border border-[color:var(--border)]">
              <div className="flex justify-between text-xs mb-1">
                <span className="text-[10px] uppercase font-bold text-[color:var(--muted)]">Technical Standards</span>
                <span className="font-mono font-bold">{riskScore.breakdown?.technical_completeness_risk ? `${riskScore.breakdown.technical_completeness_risk.score} / ${riskScore.breakdown.technical_completeness_risk.max} pts` : "Not available"}</span>
              </div>
              <p className="text-[10px] text-[color:var(--muted)]">
                {riskScore.breakdown?.technical_completeness_risk ? `${riskScore.breakdown.technical_completeness_risk.fails ?? "Not available"} Breaches · ${riskScore.breakdown.technical_completeness_risk.warnings ?? "Not available"} Warnings` : "Not available"}
              </p>
            </div>

            <div className="p-3 bg-[color:var(--surface-2)] rounded-xl border border-[color:var(--border)]">
              <div className="flex justify-between text-xs mb-1">
                <span className="text-[10px] uppercase font-bold text-[color:var(--muted)]">Statutory Clearances</span>
                <span className="font-mono font-bold">{riskScore.breakdown?.clearance_completeness_risk ? `${riskScore.breakdown.clearance_completeness_risk.score} / ${riskScore.breakdown.clearance_completeness_risk.max} pts` : "Not available"}</span>
              </div>
              <p className="text-[10px] text-[color:var(--muted)]">
                {riskScore.breakdown?.clearance_completeness_risk ? `${riskScore.breakdown.clearance_completeness_risk.missing ?? "Not available"} Missing Documentation` : "Not available"}
              </p>
            </div>
          </div>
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
          <InfoCell label="Project Name" value={baseline.project_name || "Not extracted"} />
          <InfoCell label="Client Authority" value={baseline.authority || "Not extracted"} />
          <InfoCell label="EPC Contractor" value={baseline.contractor_name || "Not extracted"} />
          <InfoCell label="Sanctioned Budget" value={baseline.sanctioned_budget_cr != null ? `₹${baseline.sanctioned_budget_cr} Cr` : "Not extracted"} highlight />
          <InfoCell label="Duration" value={baseline.duration_months != null ? `${baseline.duration_months} Months` : "Not extracted"} />
          <InfoCell label="Start Date" value={baseline.start_date || "Not extracted"} />
          <InfoCell label="End Date" value={baseline.end_date || "Not extracted"} />
          <InfoCell label="BOQ Classification" value={baseline.boq_completeness || "Not classified"} highlight={baseline.boq_completeness === "COMPLETE"} />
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

        {consistencyChecks.length === 0 ? (
          <p className="text-xs text-[color:var(--muted)]">No deterministic consistency checks were returned.</p>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            {consistencyChecks.map((check, index) => (
              <div key={`${check.check_name || "check"}-${index}`} className="p-3.5 rounded-xl border bg-[color:var(--surface-2)] border-[color:var(--border)]">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[10px] font-bold uppercase text-[color:var(--muted)]">{check.check_name || "Unnamed check"}</span>
                  <span className="text-[10px] font-bold font-mono">{check.status || "NOT_CHECKED"}</span>
                </div>
                <p className="text-xs mt-1">{check.reason || "No reason returned."}</p>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* ── Milestones Timeline ── */}
      <div className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] p-6 shadow-sm space-y-4">
        <h3 className="text-xs font-bold uppercase tracking-widest text-[color:var(--muted)] flex items-center gap-2">
          <Clock className="w-3.5 h-3.5 text-[color:var(--primary)]" />
          Project Milestones & Physical Progress Schedule
        </h3>

        {baseline.milestones.length === 0 ? (
          <p className="text-xs text-[color:var(--muted)]">No structured milestone schedules extracted from DPR text.</p>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {baseline.milestones.map((m, idx) => (
              <div key={idx} className="p-4 rounded-xl border border-[color:var(--border)] bg-[color:var(--surface-2)] space-y-1.5">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-xs text-[color:var(--foreground)]">{m.name}</span>
                  {m.physical_weightage_pct != null && (
                    <span className="px-2 py-0.5 rounded bg-[color:var(--primary)]/10 text-[color:var(--primary)] font-mono text-[10px] font-bold">
                      {m.physical_weightage_pct}% Weightage
                    </span>
                  )}
                </div>
                <p className="text-xs text-[color:var(--muted)] leading-relaxed line-clamp-2">{m.description}</p>
                {m.financial_value_cr != null && (
                  <p className="text-[11px] font-mono text-[color:var(--foreground)] font-semibold pt-1">
                    Value: ₹{m.financial_value_cr} Cr
                  </p>
                )}
                {m.source_page != null && <p className="text-[10px] font-mono text-[color:var(--muted)]">Source: p.{m.source_page}</p>}
                {m.evidence_snippet && <p className="text-[10px] text-[color:var(--muted)] border-l border-[color:var(--border)] pl-2">{m.evidence_snippet}</p>}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* ── BOQ Items Schedule ── */}
      <div className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] overflow-hidden shadow-sm">
        <div className="p-5 border-b border-[color:var(--border)] flex items-center justify-between flex-wrap gap-2">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-lg bg-[color:var(--primary)]/10 flex items-center justify-center">
              <FileSpreadsheet className="w-4 h-4 text-[color:var(--primary)]" />
            </div>
            <div>
              <h3 className="font-bold text-xs text-[color:var(--foreground)]">Bill of Quantities (BOQ) Schedule</h3>
              <p className="text-[10px] text-[color:var(--muted)]">Line-Item Cost Breakdown</p>
            </div>
          </div>
          {baseline.boq_items.length > 0 && (
            <button
              onClick={() => setExpandBoq(!expandBoq)}
              className="text-xs text-[color:var(--primary)] font-semibold hover:underline flex items-center gap-1 cursor-pointer"
            >
              {expandBoq ? "Collapse Line Items" : `Expand All ${baseline.boq_items.length} Items`}
            </button>
          )}
        </div>

        {baseline.boq_items.length === 0 ? (
          <div className="p-5 text-center text-xs text-[color:var(--muted)]">
            No line-item BOQ tables identified in DPR native stream.
          </div>
        ) : expandBoq ? (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-[color:var(--border)] bg-[color:var(--surface-2)]/50 text-[10px] uppercase font-bold text-[color:var(--muted)]">
                <tr>
                  <th className="py-3 px-4">Code</th>
                  <th className="py-3 px-4">Description</th>
                  <th className="py-3 px-4 text-right">Qty</th>
                  <th className="py-3 px-4">Unit</th>
                  <th className="py-3 px-4 text-right">Rate</th>
                  <th className="py-3 px-4 text-right">Amount</th>
                  <th className="py-3 px-4">Source</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[color:var(--border)]">
                {baseline.boq_items.map((b, idx) => (
                  <tr key={idx} className="hover:bg-[color:var(--surface-2)]/30">
                    <td className="py-2.5 px-4 font-mono text-[color:var(--muted)]">{b.item_id ?? "—"}</td>
                    <td className="py-2.5 px-4 font-medium text-[color:var(--foreground)]">{b.description || "—"}</td>
                    <td className="py-2.5 px-4 text-right font-mono">{b.quantity ?? "—"}</td>
                    <td className="py-2.5 px-4 font-mono">{b.unit ?? "—"}</td>
                    <td className="py-2.5 px-4 text-right font-mono">{b.rate ?? "—"}</td>
                    <td className="py-2.5 px-4 text-right font-mono font-semibold">{b.amount ?? "—"}</td>
                    <td className="py-2.5 px-4 font-mono text-[color:var(--muted)]">{b.source_page != null ? `p.${b.source_page}` : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="p-5 text-xs text-[color:var(--muted)]">
            {baseline.boq_items.length} BOQ line items are available for review.
          </div>
        )}
      </div>

      {/* ── Technical Specifications & Statutory Clearances ── */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] p-5 shadow-sm space-y-3">
          <h3 className="text-xs font-bold uppercase tracking-widest text-[color:var(--muted)] flex items-center gap-2">
            <Layers className="w-3.5 h-3.5 text-[color:var(--primary)]" />
            Technical Specifications
          </h3>
          <div className="flex flex-wrap gap-2 pt-1">
            {Object.keys(baseline.technical_specifications || {}).length === 0 ? (
              <p className="text-xs text-[color:var(--muted)]">No technical specifications were extracted.</p>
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

        <div className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] p-5 shadow-sm space-y-3">
          <h3 className="text-xs font-bold uppercase tracking-widest text-[color:var(--muted)] flex items-center gap-2">
            <TreePine className="w-3.5 h-3.5 text-emerald-400" />
            Statutory Clearances ({statutoryClearances.length})
          </h3>
          {statutoryClearances.length === 0 ? (
            <p className="text-xs text-[color:var(--muted)] py-2">No statutory clearances recorded in this DPR.</p>
          ) : (
            <div className="space-y-2">
              {statutoryClearances.map((c, i) => {
                const tone = FINDING_STATUS_STYLE[c.status] || FINDING_STATUS_STYLE.INSUFFICIENT_EVIDENCE;
                return (
                  <div key={i} className="p-2.5 bg-[color:var(--surface-2)]/60 border border-[color:var(--border)] rounded-xl text-xs">
                    <div className="flex items-center justify-between gap-3">
                    <div className="min-w-0">
                      <p className="font-semibold text-[color:var(--foreground)] truncate">{c.name}</p>
                      {c.code && <p className="text-[9px] font-mono text-[color:var(--muted)]">{c.code}</p>}
                      <p className={`text-[10px] mt-0.5 ${tone.text} font-mono font-semibold`}>
                        {c.status}
                      </p>
                    </div>
                    {c.page && (
                      <span className="text-[10px] font-mono text-[color:var(--muted)] shrink-0 px-2 py-0.5 bg-[color:var(--surface)] rounded border border-[color:var(--border)]">
                        p.{c.page}
                      </span>
                    )}
                    </div>
                    {c.snippet && <p className="text-[10px] text-[color:var(--muted)] mt-2 leading-relaxed">{c.snippet}</p>}
                    {c.source && <p className="text-[9px] text-[color:var(--muted)] mt-1">Source: {c.source}</p>}
                    {c.remedy && <p className="text-[9px] text-amber-400 mt-1">Action: {c.remedy}</p>}
                  </div>
                );
              })}
            </div>
          )}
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
  findings, loading, accounting, error, onRetry,
}: {
  findings: AtlasComplianceFinding[];
  loading: boolean;
  accounting?: { total_loaded?: number; evaluated?: number; skipped?: number; silent_drops?: number } | Record<string, unknown>;
  error: string | null;
  onRetry: () => void;
}) {
  const [severityFilter, setSeverityFilter] = useState<string>("all");
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [search, setSearch] = useState("");

  const statusCounts = useMemo(() => findings.reduce<Record<string, number>>((counts, finding) => {
    counts[finding.status] = (counts[finding.status] || 0) + 1;
    return counts;
  }, {}), [findings]);
  const displayedStatuses = Array.from(new Set([
    "PASS", "FAIL", "WARNING", "PRESENT", "INSUFFICIENT_EVIDENCE", "NOT_CHECKED",
    ...Object.keys(statusCounts),
  ]));
  const clearanceFindingCount = findings.filter((finding) => finding.finding_type === "statutory_clearance").length;

  const filtered = useMemo(() => {
    return findings.filter((f) => {
      if (severityFilter !== "all" && f.severity !== severityFilter) return false;
      if (statusFilter !== "all" && f.status !== statusFilter) return false;
      const searchable = [f.rule_id, f.display_name, f.reason, f.category, f.evidence_text, f.source_document, f.clause_ref, f.clearance_code]
        .filter(Boolean).join(" ").toLowerCase();
      if (search && !searchable.includes(search.toLowerCase())) return false;
      return true;
    });
  }, [findings, severityFilter, statusFilter, search]);

  const acc = (accounting as { total_loaded?: number; evaluated?: number; skipped?: number; silent_drops?: number }) || {};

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
            {acc.silent_drops != null ? `${acc.silent_drops} Silent Drops Verified` : "Rule Accounting Unavailable"}
          </span>
        </div>

        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <StatBox label="Total Rules Loaded" value={acc.total_loaded != null ? String(acc.total_loaded) : "N/A"} color="indigo" />
          <StatBox label="Rules Evaluated" value={acc.evaluated != null ? String(acc.evaluated) : "N/A"} color="blue" />
          <StatBox label="Sector-Skipped" value={acc.skipped != null ? String(acc.skipped) : "N/A"} color="muted" />
          <StatBox label="Silent Drops" value={acc.silent_drops != null ? String(acc.silent_drops) : "N/A"} color="green" />
        </div>
        <p className="mt-3 text-[10px] text-[color:var(--muted)]">
          Displaying {findings.length} backend finding records, including {clearanceFindingCount} statutory clearance assessments appended to the evaluated rule stream.
        </p>

        {/* Pass/Fail Breakdown */}
        <div className="flex items-center gap-2 mt-4 pt-4 border-t border-[color:var(--border)] flex-wrap">
          <button onClick={() => setStatusFilter("all")} className={`px-2.5 py-1 rounded-lg border text-xs font-bold ${statusFilter === "all" ? "border-[color:var(--primary)] text-[color:var(--primary)]" : "border-[color:var(--border)] text-[color:var(--muted)]"}`}>
            {findings.length} ALL FINDINGS
          </button>
          {displayedStatuses.map((status) => {
            const style = FINDING_STATUS_STYLE[status] || FINDING_STATUS_STYLE.NOT_APPLICABLE;
            return (
              <button key={status} onClick={() => setStatusFilter(status)} className={`px-2.5 py-1 rounded-lg border text-xs font-bold ${style.bg} ${style.text} ${statusFilter === status ? "ring-1 ring-[color:var(--primary)]" : ""}`}>
                {statusCounts[status] || 0} {status}
              </button>
            );
          })}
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
      ) : error ? (
        <div className="p-8 text-center">
          <p className="text-xs text-red-400">{error}</p>
          <button onClick={onRetry} className="mt-2 text-xs text-[color:var(--primary)] hover:underline">Retry findings</button>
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
          {finding.display_name && <p className="text-xs font-semibold text-[color:var(--foreground)]">{finding.display_name}</p>}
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
          {finding.source_document && (
            <p className="text-[10px] text-[color:var(--muted)]">Source: {finding.source_document}{finding.clause_ref ? ` · ${finding.clause_ref}` : ""}</p>
          )}
        </div>
      )}
    </div>
  );
}

// ── Audit Log Sub-View ────────────────────────────────────────────────────────

function AuditLogView({ logs, loading, error, onRefresh }: { logs: AtlasAuditLog[]; loading: boolean; error: string | null; onRefresh: () => void }) {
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
      ) : error ? (
        <div className="p-8 text-center">
          <p className="text-xs text-red-400">{error}</p>
          <button onClick={onRefresh} className="mt-2 text-xs text-[color:var(--primary)] hover:underline">Retry audit trail</button>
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

function LifecycleStep({ label, active, current }: { label: string; active: boolean; current: boolean }) {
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
        Choose a registered infrastructure project from the sidebar to inspect its DPR baseline promise.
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
