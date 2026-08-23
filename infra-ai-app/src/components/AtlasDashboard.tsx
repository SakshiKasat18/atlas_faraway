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
  Presentation,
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
  atlasGetProjectJourney,
  atlasGetEvidenceSummary,
  atlasAssetUrl,
  atlasListAssuranceCycles,
  atlasCreateAssuranceCycle,
  atlasGetAssuranceCycle,
  atlasSubmitProgressClaim,
  atlasAddEvidence,
  atlasImportSatelliteEvidence,
  atlasVerifyAssuranceCycle,
  type AtlasVerificationResult,
  atlasDecideFinding,
  atlasGenerateAssuranceReport,
  atlasOpenReport,
  atlasCloseAssuranceCycle,
  type AtlasUser,
  type AtlasProject,
  type AtlasDprDocument,
  type AtlasProcessResult,
  type AtlasBaseline,
  type AtlasComplianceFinding,
  type AtlasAuditLog,
  type AtlasChangeEvent,
  type AtlasEvidenceSummary,
  type AtlasEvidenceModule,
  type AtlasAssuranceCycle,
  type AtlasEvidenceArtifact,
  type AtlasSatelliteImages,
  type AtlasSatelliteMetadata,
  type AtlasSatelliteProvenance,
} from "@/lib/atlasApi";

// ── Helpers & Badges ──────────────────────────────────────────────────────────

/** Human-readable status label for DPR validation status values. */
function humanStatus(status: string): string {
  const map: Record<string, string> = {
    UPLOADED:       "Uploaded",
    VALIDATED:      "Validated",
    BASELINE_READY: "Baseline Ready",
    REVIEW_REQUIRED:"Review Required",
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
  REVIEW_REQUIRED:"bg-amber-500/10 text-amber-400 border-amber-500/30",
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

type WorkspaceStage = "dpr" | "baseline" | "approval" | "execution" | "evidence" | "verification" | "finding" | "decision" | "report" | "journey" | "audit";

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
  const [projectDeleteConfirm, setProjectDeleteConfirm] = useState("");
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

  // State: Project Journey
  const [journeyEvents, setJourneyEvents] = useState<AtlasChangeEvent[]>([]);
  const [journeyLoading, setJourneyLoading] = useState(false);
  const [journeyError, setJourneyError] = useState<string | null>(null);

  // State: Evidence command center
  const [evidenceSummary, setEvidenceSummary] = useState<AtlasEvidenceSummary | null>(null);
  const [evidenceLoading, setEvidenceLoading] = useState(false);
  const [evidenceError, setEvidenceError] = useState<string | null>(null);

  // State: Canonical execution assurance
  const [assuranceCycle, setAssuranceCycle] = useState<AtlasAssuranceCycle | null>(null);
  const [assuranceLoading, setAssuranceLoading] = useState(false);
  const [assuranceError, setAssuranceError] = useState<string | null>(null);

  // State: View tab
  const [activeTab, setActiveTab] = useState<WorkspaceStage>("dpr");

  // Presenter Mode: quiet chrome for the 3-minute demo. Purely visual.
  // Persisted so the presenter can preload the toggle before opening the demo.
  const [presenterMode, setPresenterMode] = useState<boolean>(false);
  useEffect(() => {
    try {
      const stored = typeof window !== "undefined" ? window.localStorage.getItem("atlas_presenter_mode") : null;
      if (stored === "1") setPresenterMode(true);
    } catch { /* ignore */ }
  }, []);
  const togglePresenterMode = useCallback(() => {
    setPresenterMode((prev) => {
      const next = !prev;
      try {
        if (typeof window !== "undefined") window.localStorage.setItem("atlas_presenter_mode", next ? "1" : "0");
      } catch { /* ignore */ }
      return next;
    });
  }, []);

  // State: Create project form
  const [newProj, setNewProj] = useState({
    id: "", name: "", client_authority: "", contractor_name: "",
    project_type: "road", location_name: "",
    sanctioned_budget_cr: "", planned_start_date: "", planned_end_date: "",
  });
  const [createProjLoading, setCreateProjLoading] = useState(false);
  const [createProjError, setCreateProjError] = useState<string | null>(null);
  const [createProjectStep, setCreateProjectStep] = useState<"details" | "dpr">("details");
  const [createdProject, setCreatedProject] = useState<AtlasProject | null>(null);
  const [createDprStatus, setCreateDprStatus] = useState<"idle" | "uploading" | "processing" | "ready" | "review" | "error">("idle");
  const [createDprError, setCreateDprError] = useState<string | null>(null);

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
  const journeyAbortRef = useRef<AbortController | null>(null);
  const evidenceAbortRef = useRef<AbortController | null>(null);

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
    journeyAbortRef.current?.abort();
    evidenceAbortRef.current?.abort();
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
    setJourneyEvents([]);
    setJourneyError(null);
    setEvidenceSummary(null);
    setEvidenceError(null);
    setAssuranceCycle(null);
    setAssuranceError(null);
    setActiveTab("dpr");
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
      setProcessingDpr(true);
      const result = await atlasProcessDpr(res.dpr_id);
      const refreshed = await atlasListDprs(projectId);
      if (selectedProj.id !== projectId) return;
      setDprs(refreshed);
      const matched = refreshed.find((d) => d.sha256 === res.sha256) || refreshed[0];
      if (matched) {
        selectDpr(matched);
        setProcessResult(result);
        if (result.requires_review) {
          await Promise.all([loadFindings(matched.id), loadEvidence(projectId, matched.id)]);
        } else if (result.is_valid) {
          await Promise.all([loadBaseline(matched.id), loadFindings(matched.id)]);
        }
      }
    } catch (err: unknown) {
      setDprError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setProcessingDpr(false);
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
      if (result.requires_review) {
        await Promise.all([loadFindings(dprId), loadEvidence(projectId, dprId)]);
      } else if (result.is_valid) {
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
      journeyAbortRef.current?.abort();
      evidenceAbortRef.current?.abort();
      setDeletingProject(null);
      setProjectDeleteConfirm("");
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

  const loadJourney = useCallback(async (projectId: string) => {
    journeyAbortRef.current?.abort();
    const controller = new AbortController();
    journeyAbortRef.current = controller;
    setJourneyLoading(true);
    setJourneyError(null);
    try {
      const events = await atlasGetProjectJourney(projectId, controller.signal);
      setJourneyEvents(events);
    } catch (error: unknown) {
      if (!isAbortError(error)) {
        setJourneyError(error instanceof Error ? error.message : "Unable to load project journey");
      }
    } finally {
      if (journeyAbortRef.current === controller) setJourneyLoading(false);
    }
  }, []);

  useEffect(() => {
    if (activeTab !== "journey" || !selectedProj) return;
    const timer = window.setTimeout(() => void loadJourney(selectedProj.id), 0);
    return () => window.clearTimeout(timer);
  }, [activeTab, selectedProj, loadJourney]);

  const loadEvidence = useCallback(async (projectId: string, dprId?: string) => {
    evidenceAbortRef.current?.abort();
    const controller = new AbortController();
    evidenceAbortRef.current = controller;
    setEvidenceLoading(true);
    setEvidenceError(null);
    try {
      const summary = await atlasGetEvidenceSummary(projectId, dprId, controller.signal);
      setEvidenceSummary(summary);
    } catch (error: unknown) {
      if (!isAbortError(error)) {
        setEvidenceError(error instanceof Error ? error.message : "Unable to load project evidence");
      }
    } finally {
      if (evidenceAbortRef.current === controller) setEvidenceLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!selectedProj) return;
    const timer = window.setTimeout(() => void loadEvidence(selectedProj.id, selectedDpr?.id), 0);
    return () => window.clearTimeout(timer);
  }, [selectedProj, selectedDpr?.id, loadEvidence]);

  const loadAssurance = useCallback(async (projectId: string) => {
    setAssuranceLoading(true);
    setAssuranceError(null);
    try {
      const cycles = await atlasListAssuranceCycles(projectId);
      if (!cycles.length) {
        setAssuranceCycle(null);
        return;
      }
      setAssuranceCycle(await atlasGetAssuranceCycle(cycles[0].id));
    } catch (error: unknown) {
      setAssuranceError(error instanceof Error ? error.message : "Unable to load execution assurance");
    } finally {
      setAssuranceLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!selectedProj) return;
    const timer = window.setTimeout(() => void loadAssurance(selectedProj.id), 0);
    return () => window.clearTimeout(timer);
  }, [selectedProj, loadAssurance]);

  const refreshAssuranceState = async () => {
    if (!selectedProj) return;
    await Promise.all([
      loadAssurance(selectedProj.id),
      loadJourney(selectedProj.id),
      loadEvidence(selectedProj.id, selectedDpr?.id),
    ]);
  };

  const createCycle = async (fields: { period_start: string; period_end: string; baseline_progress_pct: number }) => {
    if (!selectedProj || !baseline) return;
    await atlasCreateAssuranceCycle(selectedProj.id, { ...fields, baseline_id: baseline.baseline_id });
    await refreshAssuranceState();
  };

  const submitClaim = async (fields: { claimed_progress_pct: number; milestone_id?: string; completed_milestone_ids?: string[]; issues?: string; delays?: string; supporting_information?: string }) => {
    if (!assuranceCycle) return;
    await atlasSubmitProgressClaim(assuranceCycle.id, fields);
    await refreshAssuranceState();
  };

  const addEvidence = async (fields: { evidence_type: string; description?: string; observed_progress_pct?: number; file: File }) => {
    if (!assuranceCycle) return;
    await atlasAddEvidence(assuranceCycle.id, { ...fields, claim_id: assuranceCycle.claim?.id });
    await refreshAssuranceState();
  };

  const importSatelliteEvidence = async (refresh = false) => {
    if (!assuranceCycle) return;
    await atlasImportSatelliteEvidence(assuranceCycle.id, refresh);
    await refreshAssuranceState();
  };

  const verifyCycle = async () => {
    if (!assuranceCycle) return;
    await atlasVerifyAssuranceCycle(assuranceCycle.id);
    await refreshAssuranceState();
  };

  const decideFinding = async (findingId: string, decision: string, reason: string) => {
    await atlasDecideFinding(findingId, decision, reason);
    await refreshAssuranceState();
  };

  const generateReport = async () => {
    if (!assuranceCycle) return;
    await atlasGenerateAssuranceReport(assuranceCycle.id);
    await refreshAssuranceState();
  };

  const closeCycle = async (reason: string) => {
    if (!assuranceCycle) return;
    await atlasCloseAssuranceCycle(assuranceCycle.id, reason);
    await refreshAssuranceState();
  };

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
      await loadProjects();
      setCreatedProject(created);
      setCreateProjectStep("dpr");
      setCreateDprStatus("idle");
    } catch (err: unknown) {
      setCreateProjError(err instanceof Error ? err.message : "Failed to create project");
    } finally {
      setCreateProjLoading(false);
    }
  };

  const handleCreatedProjectDpr = async (file: File) => {
    if (!createdProject) return;
    setCreateDprStatus("uploading");
    setCreateDprError(null);
    try {
      const uploaded = await atlasUploadDpr(createdProject.id, file);
      setCreateDprStatus("processing");
      const processed = await atlasProcessDpr(uploaded.dpr_id);
      if (processed.requires_review) {
        setCreateDprStatus("review");
        await loadProjects();
        return;
      }
      if (!processed.is_valid) {
        throw new Error(processed.errors?.join(" ") || "The DPR was rejected during validation.");
      }
      setCreateDprStatus("ready");
      await loadProjects();
    } catch (error: unknown) {
      setCreateDprStatus("error");
      setCreateDprError(error instanceof Error ? error.message : "DPR upload or processing failed");
    }
  };

  const finishCreatedProject = () => {
    if (createdProject) setSelectedProj(createdProject);
    setShowCreateProj(false);
    setCreateProjectStep("details");
    setCreatedProject(null);
    setCreateDprStatus("idle");
    setCreateDprError(null);
    setNewProj({
      id:"", name:"", client_authority:"", contractor_name:"",
      project_type:"road", location_name:"", sanctioned_budget_cr:"", planned_start_date:"", planned_end_date:""
    });
  };

  const roleMeta = ROLE_BADGE[user.role] || ROLE_BADGE.INSPECTOR;
  const cycleAvailable = Boolean(assuranceCycle);
  const executionEvidenceAvailable = Boolean(assuranceCycle?.evidence?.length);
  const verificationAvailable = Boolean(assuranceCycle?.claim && assuranceCycle.evidence?.some((item) => item.observed_progress_pct != null));
  const findingAvailable = Boolean(assuranceCycle?.findings?.length);
  const decisionAvailable = findingAvailable;
  const showDocumentRail = activeTab === "dpr" || activeTab === "baseline" || activeTab === "approval";
  const workflowStages: Array<{ key: Exclude<WorkspaceStage, "audit">; label: string; phase: string; icon: React.ComponentType<{ className?: string }>; enabled: boolean; complete: boolean }> = [
    { key: "dpr", label: "DPR", phase: "Promise", icon: FileText, enabled: true, complete: Boolean(baseline) },
    { key: "baseline", label: "Baseline", phase: "Promise", icon: FileSpreadsheet, enabled: Boolean(baseline), complete: Boolean(baseline?.is_approved) },
    { key: "approval", label: "Approval", phase: "Promise", icon: Check, enabled: Boolean(baseline), complete: Boolean(baseline?.is_approved) },
    { key: "execution", label: "Execution", phase: "Execution", icon: Activity, enabled: Boolean(baseline?.is_approved), complete: cycleAvailable },
    { key: "evidence", label: "Evidence", phase: "Execution", icon: Layers, enabled: cycleAvailable, complete: executionEvidenceAvailable },
    { key: "verification", label: "Verification", phase: "Assurance", icon: Scale, enabled: verificationAvailable, complete: Boolean(assuranceCycle?.verification) },
    { key: "finding", label: "Finding", phase: "Assurance", icon: AlertTriangle, enabled: findingAvailable, complete: findingAvailable },
    { key: "decision", label: "Decision", phase: "Governance", icon: Gavel, enabled: decisionAvailable, complete: Boolean(assuranceCycle?.findings?.some((finding) => finding.decisions.length)) },
    { key: "report", label: "Report", phase: "Governance", icon: BookOpen, enabled: cycleAvailable, complete: Boolean(assuranceCycle?.report) },
    { key: "journey", label: "Project Journey", phase: "Record", icon: Clock, enabled: true, complete: false },
  ];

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
            data-testid="workspace-logout-button"
            onClick={onLogout}
            title="Sign out"
            className="p-1.5 rounded-lg text-[color:var(--muted)] hover:text-[color:var(--foreground)] hover:bg-[color:var(--surface-2)] transition-colors"
          >
            <LogOut className="w-3.5 h-3.5" />
          </button>
        </div>

        {/* User Persona Chip */}
        {!presenterMode && (
        <div className="px-5 py-3 border-b border-[color:var(--border)] bg-[color:var(--surface-2)]/40 flex items-center justify-between">
          <div className="min-w-0 pr-2">
            <p className="text-xs font-semibold truncate">{user.full_name}</p>
            <p className="text-[10px] text-[color:var(--muted)] truncate">{user.email}</p>
          </div>
          <span className={`px-2 py-0.5 rounded-md border text-[10px] font-bold uppercase tracking-wider ${roleMeta.bg} ${roleMeta.text} ${roleMeta.border}`}>
            {user.role}
          </span>
        </div>
        )}
        {/* Project List */}
        <div className="flex-1 overflow-y-auto scroll-thin">
          <div className="px-5 py-3 flex items-center justify-between">
            <p className="text-[10px] font-bold uppercase tracking-widest text-[color:var(--muted)]">Projects</p>
            <div className={`flex items-center gap-1.5 ${presenterMode ? "hidden" : ""}`}>
              <button
                data-testid="projects-refresh-button"
                onClick={loadProjects}
                title="Refresh projects"
                className="p-1 text-[color:var(--muted)] hover:text-[color:var(--foreground)] transition-colors"
              >
                <RefreshCw className="w-3 h-3" />
              </button>
              {isAuthority && (
                <button
                  data-testid="new-project-button"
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
                  data-testid={`project-${p.id}-button`}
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
          {workflowStages.map((item, index) => {
            const Icon = item.icon;
            const enabled = item.enabled;
            const startsPhase = index === 0 || workflowStages[index - 1].phase !== item.phase;
            return <div key={item.key}>
              {startsPhase && <p className="px-3 pt-2 pb-1 text-[9px] font-bold uppercase tracking-widest text-[color:var(--muted)]/60">{item.phase}</p>}
              <button data-testid={`workflow-${item.key}-button`} onClick={() => enabled && setActiveTab(item.key)} disabled={!enabled} className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-xs font-semibold transition-colors ${activeTab === item.key ? "bg-[color:var(--primary)]/10 text-[color:var(--primary)]" : enabled ? "text-[color:var(--muted)] hover:text-[color:var(--foreground)] hover:bg-[color:var(--surface-2)]" : "text-[color:var(--muted)]/40 cursor-not-allowed"}`}>
                <Icon className="w-3.5 h-3.5 shrink-0" />
                <span className="flex-1 text-left">{item.label}{item.key === "journey" && journeyEvents.length ? ` (${journeyEvents.length})` : ""}</span>
                {item.complete && <Check className="w-3 h-3 text-green-400 shrink-0" />}
              </button>
            </div>;
          })}

          {isAuthority && (
            <button
              data-testid="audit-trail-button"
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
                  <button
                    data-testid="presenter-mode-toggle"
                    onClick={togglePresenterMode}
                    title={presenterMode ? "Exit Presenter Mode" : "Enter Presenter Mode"}
                    aria-pressed={presenterMode}
                    className={`flex items-center gap-1.5 px-2 py-1 rounded-md border text-[10px] font-bold uppercase tracking-wider transition-colors ${
                      presenterMode
                        ? "bg-[color:var(--primary)] text-white border-[color:var(--primary)]"
                        : "bg-[color:var(--surface-2)] text-[color:var(--muted)] border-[color:var(--border)] hover:text-[color:var(--foreground)] hover:border-[color:var(--border-strong)]"
                    }`}
                  >
                    <Presentation className="w-3 h-3" />
                    Presenter
                  </button>
                  <span className="text-[10px] text-[color:var(--muted)]">Active Workspace:</span>
                  <span className={`px-2 py-0.5 rounded-md border text-[10px] font-bold uppercase ${roleMeta.bg} ${roleMeta.text} ${roleMeta.border}`}>
                    {user.role} MODE
                  </span>
                  {isAuthority && !presenterMode && (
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
              <div className={`mt-4 pt-3 border-t border-[color:var(--border)]/60 ${presenterMode ? "pb-2" : ""}`}>
                <div className={`flex items-center gap-1 flex-wrap ${presenterMode ? "text-xs" : "text-[10px]"}`}>
                  {workflowStages.map((stage, index) => <div key={stage.key} className="flex items-center gap-1">{index > 0 && <span className="text-[color:var(--muted)]">→</span>}<WorkflowLifecycleStep index={index + 1} label={stage.label} enabled={stage.enabled} complete={stage.complete} current={activeTab === stage.key} onClick={() => setActiveTab(stage.key)} /></div>)}
                </div>
              </div>
            </header>

            {/* Split workspace: DPR selector on left, content on right */}
            <div className="flex-1 flex overflow-hidden">

              {/* Left Column: DPR Document Ingestion & List */}
              {showDocumentRail && (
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
                          <><Loader2 className="w-4 h-4 animate-spin text-[color:var(--primary)]" /><p className="text-[11px] font-medium text-[color:var(--muted)]">{processingDpr ? "Processing DPR intelligence…" : "Uploading…"}</p></>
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
              )}

              {/* Right Column: Main DPR Intelligence & Baseline View */}
              <div className="flex-1 overflow-y-auto scroll-thin p-8 space-y-6 max-w-5xl">

                {activeTab === "execution" ? (
                  <ExecutionWorkspace cycle={assuranceCycle} baseline={baseline} loading={assuranceLoading} error={assuranceError} role={user.role} onCreateCycle={createCycle} onSubmitClaim={submitClaim} />
                ) : activeTab === "evidence" ? (
                  <EvidenceWorkspace
                    summary={evidenceSummary}
                    cycle={assuranceCycle}
                    role={user.role}
                    loading={evidenceLoading}
                    error={evidenceError}
                    onRefresh={() => void refreshAssuranceState()}
                    onAddEvidence={addEvidence}
                    onImportSatellite={importSatelliteEvidence}
                  />
                ) : activeTab === "verification" ? (
                  <div className="space-y-5"><VerificationWorkspace cycle={assuranceCycle} onVerify={verifyCycle} /><ReverificationAction cycle={assuranceCycle} onVerify={verifyCycle} /><CycleClosureControl cycle={assuranceCycle} role={user.role} onClose={closeCycle} /></div>
                ) : activeTab === "finding" ? (
                  <FindingWorkspace cycle={assuranceCycle} />
                ) : activeTab === "decision" ? (
                  <DecisionWorkspace cycle={assuranceCycle} role={user.role} onDecision={decideFinding} />
                ) : activeTab === "report" ? (
                  <ReportWorkspace cycle={assuranceCycle} role={user.role} onGenerate={generateReport} />
                ) : activeTab === "journey" ? (
                  <ProjectJourneyView
                    events={journeyEvents}
                    loading={journeyLoading}
                    error={journeyError}
                    onRefresh={() => loadJourney(selectedProj.id)}
                    evidence={assuranceCycle?.evidence || []}
                  />
                ) : activeTab === "audit" && isAuthority ? (
                  <AuditLogView logs={auditLogs} loading={auditLoading} error={auditError} onRefresh={loadAuditLogs} />
                ) : !selectedDpr ? (
                  <div className="flex flex-col items-center justify-center py-20 text-center">
                    <FileText className="w-12 h-12 text-[color:var(--muted)]/30 mb-4" />
                    <h3 className="text-sm font-bold text-[color:var(--foreground)]">No DPR Selected</h3>
                    <p className="text-xs text-[color:var(--muted)] mt-1 max-w-sm">
                      Upload a real infrastructure DPR (PDF) or select an existing document from the left list.
                    </p>
                  </div>
                ) : (
                  <>
                    {activeTab === "dpr" && (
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
                        processResult.requires_review ? "bg-amber-500/10 border-amber-500/30 text-amber-400" : processResult.is_valid ? "bg-green-500/10 border-green-500/30 text-green-400" : "bg-red-500/10 border-red-500/30 text-red-400"
                      }`}>
                        <div className="flex items-center gap-2 font-bold text-xs">
                          {processResult.requires_review ? <AlertTriangle className="w-4 h-4" /> : processResult.is_valid ? <CheckCircle2 className="w-4 h-4" /> : <XCircle className="w-4 h-4" />}
                          {processResult.requires_review ? "Classification Uncertain — Provisional Intelligence Requires Review" : processResult.is_valid ? "DPR Successfully Processed — Draft Baseline Generated" : "DPR Validation Failed"}
                        </div>
                        {processResult.classification && (
                          <p className="text-[11px] text-[color:var(--muted)] mt-1">
                            Document classified as: <span className="font-semibold text-[color:var(--foreground)]">{processResult.classification.document_type}</span> ({(processResult.classification.confidence * 100).toFixed(0)}% confidence)
                          </p>
                        )}
                      </div>
                    )}
                    <DprIntelligenceSummary baseline={baseline} provisional={recordValue(recordData(evidenceSummary?.modules.document).provisional_intelligence)} reviewRequired={selectedDpr.validation_status === "REVIEW_REQUIRED"} loading={baselineLoading || evidenceLoading} />
                    <ComplianceCorpusView
                      key={selectedDpr.id}
                      findings={findings}
                      loading={findingsLoading}
                      accounting={baseline?.compliance_accounting}
                      error={findingsError}
                      onRetry={() => loadFindings(selectedDpr.id)}
                    />
                    </>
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

                    {activeTab === "approval" && (
                      <ApprovalWorkspace baseline={baseline} loading={baselineLoading} isAuthority={isAuthority} onApprove={() => setShowApproveConfirm(true)} />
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
              <div><h3 className="font-bold text-sm">{createProjectStep === "details" ? "Create New Infrastructure Project" : "Upload Project DPR"}</h3><p className="text-[10px] text-[color:var(--muted)] mt-0.5">Step {createProjectStep === "details" ? "1 of 2 · Project details" : "2 of 2 · DPR intelligence"}</p></div>
              <button onClick={() => { if (createProjectStep === "dpr") finishCreatedProject(); else { setShowCreateProj(false); setCreateProjError(null); } }} className="text-[color:var(--muted)] hover:text-[color:var(--foreground)]">
                <XCircle className="w-4 h-4" />
              </button>
            </div>
            {createProjectStep === "details" ? (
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
                  Create Project & Continue
                </button>
              </div>
            </form>
            ) : (
              <div className="p-6 space-y-5">
                <div className="rounded-xl border border-[color:var(--border)] bg-[color:var(--surface-2)] p-3">
                  <p className="text-xs font-bold">{createdProject?.name}</p>
                  <p className="text-[10px] font-mono text-[color:var(--muted)] mt-1">{createdProject?.id}</p>
                </div>

                {createDprStatus === "idle" || createDprStatus === "error" ? (
                  <label className="block cursor-pointer">
                    <input type="file" accept="application/pdf" className="hidden" onChange={(event) => event.target.files?.[0] && handleCreatedProjectDpr(event.target.files[0])} />
                    <div className="rounded-2xl border border-dashed border-[color:var(--primary)]/50 bg-[color:var(--primary)]/5 p-8 text-center hover:bg-[color:var(--primary)]/10 transition-colors">
                      <Upload className="w-7 h-7 text-[color:var(--primary)] mx-auto" />
                      <p className="text-sm font-bold mt-3">Upload DPR PDF</p>
                      <p className="text-[10px] text-[color:var(--muted)] mt-1">Upload starts immediately. Atlas will process, extract and validate the DPR automatically.</p>
                    </div>
                  </label>
                ) : (
                  <div className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface-2)] p-5 space-y-3">
                    <ProcessingStep label="Uploading DPR" complete={createDprStatus !== "uploading"} active={createDprStatus === "uploading"} />
                    <ProcessingStep label="Extracting document intelligence" complete={createDprStatus === "ready"} active={createDprStatus === "processing"} />
                    <ProcessingStep label="Validating and generating baseline" complete={createDprStatus === "ready"} active={createDprStatus === "processing"} />
                    <ProcessingStep label={createDprStatus === "review" ? "Classification Review Required" : "Baseline Ready"} complete={createDprStatus === "ready" || createDprStatus === "review"} active={false} warning={createDprStatus === "review"} />
                  </div>
                )}

                {createDprError && <div className="p-3 rounded-xl bg-red-500/10 border border-red-500/20 text-xs text-red-400">{createDprError}</div>}

                <div className="flex gap-3 pt-2 border-t border-[color:var(--border)]">
                  <button onClick={finishCreatedProject} disabled={createDprStatus === "uploading" || createDprStatus === "processing"} className="flex-1 px-4 py-2.5 border border-[color:var(--border)] text-[color:var(--muted)] rounded-xl text-xs font-semibold disabled:opacity-50">{createDprStatus === "ready" || createDprStatus === "review" ? "Open Project Workspace" : "Finish Later"}</button>
                  {(createDprStatus === "ready" || createDprStatus === "review") && <button onClick={finishCreatedProject} className="flex-1 px-4 py-2.5 bg-[color:var(--primary)] text-black rounded-xl text-xs font-bold">View DPR Intelligence</button>}
                </div>
              </div>
            )}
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
              <button onClick={() => { setDeletingProject(null); setProjectDeleteError(null); setProjectDeleteConfirm(""); }} disabled={projectDeleteLoading}>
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
              <div className="space-y-1.5">
                <label className="text-[10px] font-bold uppercase tracking-wider text-[color:var(--muted)]">Type <span className="font-mono text-[color:var(--foreground)]">{deletingProject.name}</span> to confirm</label>
                <input value={projectDeleteConfirm} onChange={(event) => setProjectDeleteConfirm(event.target.value)} placeholder={deletingProject.name} autoComplete="off" className="w-full px-3 py-2 bg-[color:var(--surface-2)] border border-[color:var(--border)] rounded-lg text-xs" />
              </div>
              {projectDeleteError && <p className="p-2.5 rounded-lg bg-red-500/10 border border-red-500/20 text-red-400">{projectDeleteError}</p>}
              <div className="flex gap-3 pt-2 border-t border-[color:var(--border)]">
                <button onClick={() => { setDeletingProject(null); setProjectDeleteError(null); setProjectDeleteConfirm(""); }} disabled={projectDeleteLoading} className="flex-1 px-4 py-2.5 border border-[color:var(--border)] rounded-xl font-semibold text-[color:var(--muted)] disabled:opacity-60">Cancel</button>
                <button onClick={handleDeleteProject} disabled={projectDeleteLoading || projectDeleteConfirm.trim() !== deletingProject.name} className="flex-1 px-4 py-2.5 bg-red-600 hover:bg-red-700 text-white rounded-xl font-bold flex items-center justify-center gap-2 disabled:opacity-40 disabled:cursor-not-allowed">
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

function DprIntelligenceSummary({ baseline, provisional, reviewRequired, loading }: { baseline: AtlasBaseline | null; provisional: Record<string, unknown>; reviewRequired: boolean; loading: boolean }) {
  if (loading) return <div className="p-6 text-xs text-[color:var(--muted)] flex items-center gap-2"><Loader2 className="w-4 h-4 animate-spin" /> Extracting and validating DPR intelligence…</div>;
  if (reviewRequired && Object.keys(provisional).length > 0) {
    const technical = recordValue(provisional.technical_specifications);
    const milestones = arrayValue(provisional.milestones);
    const boq = arrayValue(provisional.boq_items);
    return <section className="rounded-2xl border border-amber-500/30 bg-amber-500/5 p-5 space-y-5"><div className="flex items-start gap-3"><AlertTriangle className="w-5 h-5 text-amber-400 shrink-0" /><div><h3 className="text-xs font-bold uppercase tracking-widest text-amber-400">Provisional Document Intelligence</h3><p className="text-[10px] text-[color:var(--muted)] mt-1">Classification is uncertain. Extracted values are unverified and no project baseline has been generated.</p></div></div><div className="grid grid-cols-2 md:grid-cols-4 gap-2"><EvidenceMetric label="Project" value={provisional.project_name} /><EvidenceMetric label="Budget" value={provisional.sanctioned_budget_cr != null ? `₹${provisional.sanctioned_budget_cr} Cr` : null} /><EvidenceMetric label="Duration" value={provisional.duration_months != null ? `${provisional.duration_months} months` : null} /><EvidenceMetric label="BOQ" value={provisional.boq_completeness} /><EvidenceMetric label="Milestones" value={milestones.length} /><EvidenceMetric label="BOQ lines" value={boq.length} /><EvidenceMetric label="Start" value={provisional.start_date} /><EvidenceMetric label="End" value={provisional.end_date} /></div><div><p className="text-[10px] uppercase font-bold text-[color:var(--muted)]">Provisional technical facts</p><div className="mt-2 flex flex-wrap gap-1.5">{Object.entries(technical).map(([key, value]) => <span key={key} className="px-2 py-1 rounded-lg border border-amber-500/20 bg-[color:var(--surface)] text-[10px]">{key.replace(/_/g, " ")}: <strong>{displayValue(value)}</strong></span>)}</div></div></section>;
  }
  if (!baseline) return <div className="rounded-2xl border border-[color:var(--border)] p-6 text-xs text-[color:var(--muted)]">Baseline preview will appear after DPR processing completes.</div>;
  const checks = Array.isArray(baseline.deterministic_checks.checks) ? baseline.deterministic_checks.checks.map(recordValue) : [];
  return <section className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] p-5 space-y-5"><div><h3 className="text-xs font-bold uppercase tracking-widest">Document Intelligence</h3><p className="text-[10px] text-[color:var(--muted)] mt-1">Extracted project promise before authority approval</p></div><div className="grid grid-cols-2 md:grid-cols-4 gap-2"><EvidenceMetric label="Scope / Project" value={baseline.project_name} /><EvidenceMetric label="Cost" value={baseline.sanctioned_budget_cr != null ? `₹${baseline.sanctioned_budget_cr} Cr` : null} /><EvidenceMetric label="Timeline" value={baseline.duration_months != null ? `${baseline.duration_months} months` : null} /><EvidenceMetric label="BOQ" value={baseline.boq_completeness} /><EvidenceMetric label="Milestones" value={baseline.milestones.length} /><EvidenceMetric label="BOQ lines" value={baseline.boq_items.length} /><EvidenceMetric label="Start" value={baseline.start_date} /><EvidenceMetric label="End" value={baseline.end_date} /></div><div><p className="text-[10px] uppercase font-bold text-[color:var(--muted)]">Specifications and materials</p><div className="mt-2 flex flex-wrap gap-1.5">{Object.entries(baseline.technical_specifications).map(([key, value]) => <span key={key} className="px-2 py-1 rounded-lg border border-[color:var(--border)] bg-[color:var(--surface-2)] text-[10px]">{key.replace(/_/g, " ")}: <strong>{displayValue(value)}</strong></span>)}</div></div><div><p className="text-[10px] uppercase font-bold text-[color:var(--muted)]">Validation and reconciliation</p><div className="mt-2 space-y-2">{checks.length ? checks.map((check, index) => <div key={index} className="p-2.5 rounded-lg border border-[color:var(--border)] bg-[color:var(--surface-2)]"><div className="flex justify-between gap-3"><span className="text-[10px] font-bold">{displayValue(check.check_name)}</span><span className="text-[9px] font-mono">{displayValue(check.status)}</span></div><p className="text-[10px] text-[color:var(--muted)] mt-1">{displayValue(check.reason)}</p></div>) : <p className="text-[10px] text-[color:var(--muted)]">No deterministic checks were returned.</p>}</div></div></section>;
}

function ApprovalWorkspace({ baseline, loading, isAuthority, onApprove }: { baseline: AtlasBaseline | null; loading: boolean; isAuthority: boolean; onApprove: () => void }) {
  if (loading) return <div className="p-8 text-xs text-[color:var(--muted)] flex items-center gap-2"><Loader2 className="w-4 h-4 animate-spin" /> Loading approval state…</div>;
  if (!baseline) return <UnavailableWorkspace title="Approval unavailable" message="A generated baseline is required before authority review." />;
  return <div className="space-y-5"><section className={`rounded-2xl border p-6 ${baseline.is_approved ? "border-green-500/30 bg-green-500/5" : "border-amber-500/30 bg-amber-500/5"}`}><p className="text-[10px] uppercase font-bold tracking-widest text-[color:var(--muted)]">Project Promise</p><h2 className={`text-lg font-bold mt-1 ${baseline.is_approved ? "text-green-400" : "text-amber-400"}`}>{baseline.is_approved ? "APPROVED · AUTHORITATIVE" : "PENDING AUTHORITY APPROVAL"}</h2><p className="text-xs text-[color:var(--muted)] mt-2">Baseline v{baseline.version_number} · {baseline.project_name || "Project name not extracted"}</p>{baseline.is_approved ? <div className="mt-4 text-xs space-y-1"><p>Approved by: <strong>{baseline.approved_by || "Not provided"}</strong></p><p>Timestamp: <strong>{baseline.approved_at ? new Date(baseline.approved_at).toLocaleString() : "Not provided"}</strong></p>{baseline.approval_notes && <p>Reason: <strong>{baseline.approval_notes}</strong></p>}</div> : isAuthority ? <button onClick={onApprove} className="mt-5 px-5 py-2.5 bg-green-600 hover:bg-green-700 text-white rounded-xl text-xs font-bold flex items-center gap-2"><Gavel className="w-4 h-4" /> Approve Baseline</button> : <p className="mt-4 text-xs text-[color:var(--muted)]">Awaiting Project Authority action.</p>}</section><section className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] p-5"><div className="grid grid-cols-2 md:grid-cols-4 gap-2"><EvidenceMetric label="Budget" value={baseline.sanctioned_budget_cr != null ? `₹${baseline.sanctioned_budget_cr} Cr` : null} /><EvidenceMetric label="Duration" value={baseline.duration_months != null ? `${baseline.duration_months} months` : null} /><EvidenceMetric label="Milestones" value={baseline.milestones.length} /><EvidenceMetric label="BOQ" value={baseline.boq_completeness} /></div><p className="mt-4 text-[10px] text-[color:var(--muted)]">Revision requests are not available because the backend does not currently expose a baseline-revision workflow.</p></section></div>;
}

function ExecutionWorkspace({ cycle, baseline, loading, error, role, onCreateCycle, onSubmitClaim }: { cycle: AtlasAssuranceCycle | null; baseline: AtlasBaseline | null; loading: boolean; error: string | null; role: string; onCreateCycle: (fields: { period_start: string; period_end: string; baseline_progress_pct: number }) => Promise<void>; onSubmitClaim: (fields: { claimed_progress_pct: number; milestone_id?: string; completed_milestone_ids?: string[]; issues?: string; delays?: string; supporting_information?: string }) => Promise<void> }) {
  const [periodStart, setPeriodStart] = useState("");
  const [periodEnd, setPeriodEnd] = useState("");
  const [baselineProgress, setBaselineProgress] = useState("");
  const [claimProgress, setClaimProgress] = useState("");
  const [milestoneId, setMilestoneId] = useState("");
  const [issues, setIssues] = useState("");
  const [delays, setDelays] = useState("");
  const [supporting, setSupporting] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  if (loading) return <div className="p-8 text-xs text-[color:var(--muted)] flex items-center gap-2"><Loader2 className="w-4 h-4 animate-spin" /> Loading execution assurance…</div>;
  if (error) return <UnavailableWorkspace title="Execution unavailable" message={error} />;
  const submit = async (action: () => Promise<void>) => { setSubmitting(true); setFormError(null); try { await action(); } catch (err: unknown) { setFormError(err instanceof Error ? err.message : "Operation failed"); } finally { setSubmitting(false); } };
  if (!cycle) return <div className="space-y-5"><WorkspaceHeading title="Execution" subtitle="Start assurance against the approved baseline" />{role === "AUTHORITY" ? <form onSubmit={(event) => { event.preventDefault(); void submit(() => onCreateCycle({ period_start: periodStart, period_end: periodEnd, baseline_progress_pct: Number(baselineProgress) })); }} className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] p-6 space-y-4"><div className="grid grid-cols-1 md:grid-cols-3 gap-3"><Field label="Period Start" type="date" value={periodStart} onChange={setPeriodStart} required /><Field label="Period End" type="date" value={periodEnd} onChange={setPeriodEnd} required /><Field label="Baseline Progress %" type="number" value={baselineProgress} onChange={setBaselineProgress} required /></div>{formError && <p className="text-xs text-red-400">{formError}</p>}<button disabled={submitting || !baseline?.is_approved} className="px-5 py-2.5 rounded-xl bg-[color:var(--primary)] text-black text-xs font-bold disabled:opacity-50">{submitting ? "Starting…" : "Start Assurance Cycle"}</button></form> : <UnavailableWorkspace title="Awaiting assurance cycle" message="The Project Authority must start the execution assurance cycle." />}</div>;
  return <div className="space-y-5"><WorkspaceHeading title="Execution" subtitle="Current assurance cycle and contractor claim" /><section className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] p-6"><div className="flex items-center justify-between"><div><p className="text-[10px] uppercase font-bold text-[color:var(--muted)]">Assurance Cycle {String(cycle.sequence_number).padStart(2, "0")}</p><h2 className="text-lg font-bold mt-1">{cycle.period_start} – {cycle.period_end}</h2></div><span className="px-2 py-1 rounded-lg border border-[color:var(--border)] text-[10px] font-bold">{cycle.status}</span></div><div className="mt-5 grid grid-cols-2 md:grid-cols-4 gap-2"><EvidenceMetric label="Baseline progress" value={`${cycle.baseline_progress_pct}%`} /><EvidenceMetric label="Claimed" value={cycle.claim ? `${cycle.claim.claimed_progress_pct}%` : null} /><EvidenceMetric label="Evidence" value={cycle.evidence?.length || 0} /><EvidenceMetric label="Verification" value={cycle.verification?.status} /></div></section>{!cycle.claim && ["CONTRACTOR", "AUTHORITY"].includes(role) && <form onSubmit={(event) => { event.preventDefault(); void submit(() => onSubmitClaim({ claimed_progress_pct: Number(claimProgress), milestone_id: milestoneId || undefined, completed_milestone_ids: milestoneId ? [milestoneId] : [], issues: issues || undefined, delays: delays || undefined, supporting_information: supporting || undefined })); }} className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] p-6 space-y-4"><h3 className="text-xs font-bold uppercase tracking-wider">Submit Progress Claim</h3><div className="grid grid-cols-1 md:grid-cols-2 gap-3"><Field label="Overall Progress %" type="number" value={claimProgress} onChange={setClaimProgress} required /><div className="space-y-1.5"><label className="text-[10px] font-bold uppercase tracking-widest text-[color:var(--muted)]">Milestone</label><select value={milestoneId} onChange={(event) => setMilestoneId(event.target.value)} className="w-full px-3 py-2 text-xs bg-[color:var(--surface-2)] border border-[color:var(--border)] rounded-lg"><option value="">No milestone selected</option>{baseline?.milestones.map((milestone) => <option key={milestone.id || String(milestone.sequence)} value={milestone.id || String(milestone.sequence)}>{milestone.name}</option>)}</select></div></div><Field label="Issues" value={issues} onChange={setIssues} /><Field label="Delays" value={delays} onChange={setDelays} /><Field label="Supporting Information" value={supporting} onChange={setSupporting} />{formError && <p className="text-xs text-red-400">{formError}</p>}<button disabled={submitting} className="px-5 py-2.5 rounded-xl bg-[color:var(--primary)] text-black text-xs font-bold disabled:opacity-50">{submitting ? "Submitting…" : "Submit Claim"}</button></form>}</div>;
}

/**
 * Who produced a conclusion. Atlas computes; the Authority decides. The
 * distinction is rendered on every card so a reviewer is never left to infer
 * that a deterministic variance check is an accusation.
 */
function AttributionTag({ actor }: { actor: "ATLAS" | "AUTHORITY" | "CONTRACTOR" | "INSPECTOR" }) {
  const tone = actor === "AUTHORITY"
    ? "text-[color:var(--primary)] border-[color:var(--primary)]/30 bg-[color:var(--primary)]/5"
    : "text-[color:var(--muted)] border-[color:var(--border)]";
  const label = actor === "ATLAS" ? "Atlas analysis"
    : actor === "AUTHORITY" ? "Authority decision"
    : actor === "CONTRACTOR" ? "Contractor submission"
    : "Inspector submission";
  return <span className={`px-2 py-0.5 rounded-md border text-[9px] font-bold uppercase tracking-wider ${tone}`}>{label}</span>;
}

/**
 * The whole assurance story in one strip: what was claimed, what was observed,
 * what Atlas verified, what corroboration concluded, whether a finding was
 * raised, and what the Authority decided. Every value is read from persisted
 * records; a step with no record yet reads "Pending".
 */
function AssuranceChain({ cycle }: { cycle: AtlasAssuranceCycle }) {
  const observations = (cycle.evidence || []).filter(
    (item) => item.observed_progress_pct != null && ["FIELD_PROGRESS", "SATELLITE_OBSERVATION"].includes(item.evidence_type),
  );
  const finding = cycle.findings?.[cycle.findings.length - 1];
  const decision = finding?.decisions?.[finding.decisions.length - 1];
  const steps = [
    { label: "Claimed", actor: "Contractor", value: cycle.claim ? `${cycle.claim.claimed_progress_pct}%` : null },
    { label: "Observed", actor: "Evidence", value: observations.length ? `${observations.length} source${observations.length === 1 ? "" : "s"}` : null },
    { label: "Verified", actor: "Atlas", value: cycle.verification?.status || null },
    { label: "Corroborated", actor: "Atlas", value: cycle.corroboration?.status || null },
    { label: "Finding", actor: "Atlas", value: finding ? finding.status : cycle.verification ? "None raised" : null },
    { label: "Decision", actor: "Authority", value: decision ? decision.decision : null },
  ];
  return <section data-testid="assurance-chain" className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] p-5">
    <div className="flex items-center justify-between gap-3">
      <h3 className="text-xs font-bold uppercase tracking-widest text-[color:var(--muted)]">Assurance Chain</h3>
      <p className="text-[10px] text-[color:var(--muted-2)]">Promise → Claim → Observation → Verification → Finding → Decision</p>
    </div>
    <div className="mt-4 flex items-stretch gap-1 overflow-x-auto scroll-thin">
      {steps.map((step, i) => (
        <div key={step.label} className="flex items-stretch gap-1 min-w-max">
          <div className={`flex flex-col justify-between px-3.5 py-2.5 rounded-xl border min-w-[110px] ${
            step.value ? "border-[color:var(--border-strong)] bg-[color:var(--surface-2)]" : "border-dashed border-[color:var(--border)] bg-[color:var(--surface)]"
          }`}>
            <p className="text-[8px] font-bold uppercase tracking-widest text-[color:var(--muted-2)]">{step.actor}</p>
            <p className="text-[11px] font-bold text-[color:var(--foreground)] mt-0.5">{step.label}</p>
            <p className={`text-[10px] font-mono mt-1 ${step.value ? "text-[color:var(--foreground)]" : "text-[color:var(--muted-2)] italic"}`}>{step.value || "Pending"}</p>
          </div>
          {i < steps.length - 1 && (
            <div className="flex items-center px-0.5 text-[color:var(--border-strong)]"><ChevronRight className="w-3.5 h-3.5" /></div>
          )}
        </div>
      ))}
    </div>
  </section>;
}

/** The observations that produced the verified figure, and how they combined. */
function ObservationBreakdown({ cycle }: { cycle: AtlasAssuranceCycle }) {
  const observations = (cycle.evidence || []).filter(
    (item) => item.observed_progress_pct != null && ["FIELD_PROGRESS", "SATELLITE_OBSERVATION"].includes(item.evidence_type),
  );
  if (!observations.length) return null;
  const verification = cycle.verification;
  return <section className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] p-5">
    <div className="flex items-center justify-between gap-3">
      <h3 className="text-xs font-bold uppercase tracking-wider">What Was Observed</h3>
      <AttributionTag actor="ATLAS" />
    </div>
    <div className="mt-3 space-y-2">
      {observations.map((item) => <div key={item.id} className="flex items-center justify-between gap-3 p-2.5 rounded-lg bg-[color:var(--surface-2)] border border-[color:var(--border)]">
        <div className="min-w-0">
          <p className="text-[10px] font-bold">{item.evidence_type.replace(/_/g, " ")}</p>
          <p className="text-[9px] text-[color:var(--muted)] truncate">{item.description || item.submitted_by || "—"}</p>
        </div>
        <span className="text-xs font-mono font-bold shrink-0">{item.observed_progress_pct}%</span>
      </div>)}
    </div>
    {verification?.observed_progress_pct != null && <p className="mt-3 text-[10px] text-[color:var(--muted)]">
      Observed progress is the mean of these {observations.length} independent observation{observations.length === 1 ? "" : "s"} = <span className="font-mono font-bold text-[color:var(--foreground)]">{verification.observed_progress_pct}%</span>,
      compared against the claim with a ±{verification.threshold_pct} percentage-point tolerance ({verification.method} v{verification.method_version}).
    </p>}
  </section>;
}

/**
 * What a verification status means in plain words.
 *
 * "ALIGNED" is a tolerance verdict, not an equality claim. Shown bare next to
 * "Claim 40% / Observed 31%" it invites an authority to read 40% = 31%, so the
 * tolerance that produced the verdict is stated alongside it.
 */
function verificationVerdict(v: AtlasVerificationResult): { headline: string; explanation: string; tone: string } {
  const variance = v.variance_pct != null ? Math.abs(v.variance_pct) : null;
  const within = `Variance ${variance ?? "—"} percentage points against an allowed tolerance of ±${v.threshold_pct} points.`;
  switch (v.status) {
    case "ALIGNED":
      return {
        headline: "WITHIN TOLERANCE",
        explanation: `${within} The claim is not identical to what was observed — it falls inside the configured tolerance.`,
        tone: "text-green-400 border-green-500/30 bg-green-500/5",
      };
    case "REVIEW_REQUIRED":
      return {
        headline: "VARIANCE EXCEEDS TOLERANCE",
        explanation: `${within} Referred for human review.`,
        tone: "text-amber-400 border-amber-500/30 bg-amber-500/5",
      };
    case "INSUFFICIENT_EVIDENCE":
      return {
        headline: "INSUFFICIENT EVIDENCE",
        explanation: "No structured field or satellite observation was available to compare against the claim.",
        tone: "text-[color:var(--muted)] border-[color:var(--border)]",
      };
    default:
      return { headline: v.status, explanation: v.summary, tone: "border-[color:var(--border)]" };
  }
}

/** Corroboration outcomes, spelled out. "Completed" is not "succeeded". */
const CORROBORATION_MEANING: Record<string, string> = {
  CORROBORATED_CONCERN: "Two or more independent sources agree that the claim overstates progress.",
  CLEAR: "Independent sources agree with the claim.",
  INSUFFICIENT_EVIDENCE: "Fewer than two independent observation sources were available, so the claim could not be corroborated either way.",
  INCONCLUSIVE: "The independent sources disagree with each other, so they cannot corroborate one another.",
  REVIEW_REQUIRED: "A variance was found that requires human review.",
};

function VerificationWorkspace({ cycle, onVerify }: { cycle: AtlasAssuranceCycle | null; onVerify: () => Promise<void> }) {
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (!cycle?.claim) return <UnavailableWorkspace title="Verification unavailable" message="A contractor claim is required before verification." />;
  const verification = cycle.verification;
  const corroboration = cycle.corroboration;
  const run = async () => { setRunning(true); setError(null); try { await onVerify(); } catch (err: unknown) { setError(err instanceof Error ? err.message : "Verification failed"); } finally { setRunning(false); } };

  const claimPct = cycle.claim.claimed_progress_pct;
  const observedPct = verification?.observed_progress_pct ?? null;
  const variancePct = verification?.variance_pct ?? null;
  const verdict = verification ? verificationVerdict(verification) : null;

  // Verdict tone → light-theme chip
  const verdictChip = (() => {
    if (!verification) return "chip-muted";
    const s = verification.status || "";
    if (s === "VERIFIED") return "chip-success";
    if (s === "INCONCLUSIVE" || s === "INSUFFICIENT_EVIDENCE") return "chip-info";
    if (s === "REVIEW_REQUIRED") return "chip-warning";
    return "chip-warning";
  })();

  return <div data-testid="verification-workspace" className="space-y-6">
    <WorkspaceHeading title="Verification" subtitle="Deterministic comparison of claim against structured independent observations" />
    <AssuranceChain cycle={cycle} />

    {/* Headline comparison — the single most important visual on this screen */}
    <section data-testid="verification-comparison" className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] p-8">
      <div className="flex items-center justify-between gap-3 mb-6">
        <div>
          <p className="text-[10px] font-bold uppercase tracking-widest text-[color:var(--muted)]">Claim vs Observed</p>
          <p className="text-[11px] text-[color:var(--muted-2)] mt-1">Baseline reference: {cycle.baseline_progress_pct}% approved.</p>
        </div>
        <AttributionTag actor="ATLAS" />
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <div data-testid="verification-claim" className="rounded-xl border border-[color:var(--border)] bg-[color:var(--surface-2)] p-5">
          <p className="text-[10px] font-bold uppercase tracking-widest text-[color:var(--muted)]">Contractor Claim</p>
          <p className="mt-3 text-4xl font-extrabold metric-value text-[color:var(--foreground)]">{claimPct}<span className="text-xl text-[color:var(--muted-2)] ml-0.5">%</span></p>
          <p className="mt-2 text-[11px] text-[color:var(--muted)]">Reported progress this cycle</p>
        </div>
        <div data-testid="verification-observed" className="rounded-xl border border-[color:var(--border)] bg-[color:var(--surface-2)] p-5">
          <p className="text-[10px] font-bold uppercase tracking-widest text-[color:var(--muted)]">Independently Observed</p>
          <p className="mt-3 text-4xl font-extrabold metric-value text-[color:var(--foreground)]">
            {observedPct != null ? <>{observedPct}<span className="text-xl text-[color:var(--muted-2)] ml-0.5">%</span></> : <span className="text-[color:var(--muted-2)]">—</span>}
          </p>
          <p className="mt-2 text-[11px] text-[color:var(--muted)]">Weighted evidence observation</p>
        </div>
        <div data-testid="verification-variance" className={`rounded-xl border p-5 ${
          variancePct == null ? "border-[color:var(--border)] bg-[color:var(--surface-2)]" :
          Math.abs(variancePct) >= 15 ? "border-[color:var(--warning)]/40 bg-[color:var(--warning-soft)]" :
          Math.abs(variancePct) >= 5 ? "border-[color:var(--info)]/30 bg-[#edf3ff]" :
          "border-[color:var(--success)]/30 bg-[color:var(--success-soft)]"
        }`}>
          <p className="text-[10px] font-bold uppercase tracking-widest text-[color:var(--muted)]">Variance</p>
          <p className="mt-3 text-4xl font-extrabold metric-value text-[color:var(--foreground)]">
            {variancePct != null ? <>{variancePct > 0 ? "+" : ""}{variancePct}<span className="text-xl text-[color:var(--muted-2)] ml-0.5"> pts</span></> : <span className="text-[color:var(--muted-2)]">—</span>}
          </p>
          <p className="mt-2 text-[11px] text-[color:var(--muted)]">
            Tolerance: ±{verification?.tolerance_pct ?? 5} pts
          </p>
        </div>
      </div>

      {verification && verdict ? (
        <div data-testid="verification-verdict" className="mt-6 rounded-xl border border-[color:var(--border)] bg-[color:var(--surface-2)] p-5">
          <div className="flex items-center flex-wrap gap-3">
            <span className={`chip ${verdictChip}`}>{verdict.headline}</span>
            <span className="text-[10px] font-mono text-[color:var(--muted)]">status: {verification.status}</span>
          </div>
          <p className="text-sm text-[color:var(--foreground)] mt-3 leading-relaxed">{verdict.explanation}</p>
          {verification.summary && verification.summary !== verdict.explanation && (
            <p className="text-xs text-[color:var(--muted)] mt-2 leading-relaxed">{verification.summary}</p>
          )}
        </div>
      ) : (
        <div className="mt-6 flex items-center gap-3">
          <button data-testid="run-verification-button" onClick={() => void run()} disabled={running} className="btn btn-primary disabled:opacity-50">
            {running ? "Verifying…" : "Run Verification"}
          </button>
          <p className="text-xs text-[color:var(--muted)]">Deterministic. Uses the persisted claim and evidence records.</p>
        </div>
      )}
      {error && <p className="mt-3 text-xs text-[color:var(--danger)]">{error}</p>}
    </section>

    {/* Evidence sufficiency — quick trust check */}
    <section data-testid="evidence-sufficiency" className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] p-6">
      <div className="flex items-center justify-between">
        <h3 className="text-xs font-bold uppercase tracking-widest text-[color:var(--muted)]">Evidence Sufficiency</h3>
        <p className="text-[11px] text-[color:var(--muted-2)]">Which independent sources contributed to this verification.</p>
      </div>
      <div className="mt-4 grid grid-cols-1 md:grid-cols-2 gap-2">
        <SourceStatus label="Contractor claim" available />
        <SourceStatus label="Field progress observation" available={Boolean(cycle.evidence?.some((item) => item.evidence_type === "FIELD_PROGRESS"))} />
        <SourceStatus label="Satellite observation" available={Boolean(cycle.evidence?.some((item) => item.evidence_type === "SATELLITE_OBSERVATION"))} />
        <SourceStatus label="Safety evidence" available={Boolean(cycle.evidence?.some((item) => item.evidence_type === "SAFETY_PHOTO"))} />
      </div>
    </section>

    <ObservationBreakdown cycle={cycle} />

    {corroboration && (
      <section data-testid="corroboration-panel" className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] p-6">
        <div className="flex items-center justify-between gap-3 flex-wrap">
          <div className="flex items-center gap-2">
            <h3 className="text-xs font-bold uppercase tracking-widest text-[color:var(--muted)]">Corroboration</h3>
            <AttributionTag actor="ATLAS" />
          </div>
          <span className={`chip ${
            corroboration.status === "CORROBORATED" ? "chip-success" :
            corroboration.status === "INSUFFICIENT_EVIDENCE" ? "chip-muted" :
            corroboration.status === "INCONCLUSIVE" ? "chip-info" :
            "chip-warning"
          }`}>{corroboration.status.replace(/_/g, " ")}</span>
        </div>

        <div className="mt-4 grid grid-cols-1 md:grid-cols-3 gap-3">
          <div className="rounded-xl bg-[color:var(--surface-2)] border border-[color:var(--border)] p-4">
            <p className="text-[10px] font-bold uppercase tracking-widest text-[color:var(--muted)]">Independent sources</p>
            <p className="mt-2 text-2xl font-extrabold metric-value">{corroboration.source_types.length}</p>
            <p className="mt-1 text-[11px] text-[color:var(--muted)]">{corroboration.source_types.join(", ") || "None"}</p>
          </div>
          <div className="rounded-xl bg-[color:var(--surface-2)] border border-[color:var(--border)] p-4">
            <p className="text-[10px] font-bold uppercase tracking-widest text-[color:var(--muted)]">Confidence</p>
            <p className="mt-2 text-2xl font-extrabold metric-value">{Math.round(corroboration.confidence * 100)}<span className="text-base text-[color:var(--muted-2)]">%</span></p>
            <p className="mt-1 text-[11px] text-[color:var(--muted)]">Independent-source agreement</p>
          </div>
          <div className="rounded-xl bg-[color:var(--surface-2)] border border-[color:var(--border)] p-4 md:col-span-1">
            <p className="text-[10px] font-bold uppercase tracking-widest text-[color:var(--muted)]">Outcome meaning</p>
            <p className="mt-2 text-xs leading-relaxed text-[color:var(--foreground)]">{CORROBORATION_MEANING[corroboration.status] || "—"}</p>
          </div>
        </div>

        <p className="mt-4 text-[11px] text-[color:var(--muted)] leading-relaxed border-t border-[color:var(--border)] pt-3">
          {corroboration.summary}
        </p>
      </section>
    )}
  </div>;
}

function ReverificationAction({ cycle, onVerify }: { cycle: AtlasAssuranceCycle | null; onVerify: () => Promise<void> }) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const requested = cycle?.findings?.some((finding) => finding.status === "EVIDENCE_REQUESTED");
  if (!cycle || cycle.status !== "EVIDENCE_ADDED" || !requested || !cycle.verification) return null;
  const run = async () => { setLoading(true); setError(null); try { await onVerify(); } catch (err: unknown) { setError(err instanceof Error ? err.message : "Re-verification failed"); } finally { setLoading(false); } };
  return <section className="rounded-2xl border border-[color:var(--primary)]/25 bg-[color:var(--primary-soft)] p-5"><h3 className="text-xs font-bold uppercase tracking-widest text-[color:var(--muted)]">Additional Evidence Received</h3><p className="text-xs text-[color:var(--muted)] mt-2 leading-relaxed">The Authority requested evidence and new evidence has been added. Re-run verification to update the current result and finding.</p><button data-testid="rerun-verification-button" onClick={() => void run()} disabled={loading} className="mt-3 btn btn-primary disabled:opacity-50">{loading ? "Re-verifying…" : "Re-run Verification"}</button>{error && <p className="mt-2 text-xs text-[color:var(--danger)]">{error}</p>}</section>;
}

function CycleClosureControl({ cycle, role, onClose }: { cycle: AtlasAssuranceCycle | null; role: string; onClose: (reason: string) => Promise<void> }) {
  const [reason, setReason] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (!cycle?.verification || cycle.status === "CLOSED" || role !== "AUTHORITY") return null;
  const terminal = new Set(["CLOSED", "INCONCLUSIVE", "OVERRIDDEN", "RESOLVED"]);
  if (cycle.findings?.some((finding) => !terminal.has(finding.status))) return null;
  const submit = async (event: React.FormEvent) => { event.preventDefault(); setLoading(true); setError(null); try { await onClose(reason); setReason(""); } catch (err: unknown) { setError(err instanceof Error ? err.message : "Cycle closure failed"); } finally { setLoading(false); } };
  return <form onSubmit={submit} className="rounded-2xl border border-[color:var(--success)]/25 bg-[color:var(--success-soft)] p-5"><h3 className="text-xs font-bold uppercase tracking-widest text-[color:var(--success)]">Close Assurance Cycle</h3><p className="text-xs text-[color:var(--muted)] mt-2 leading-relaxed">This verification has no unresolved finding. Record the Authority closure reason to complete the cycle.</p><textarea data-testid="cycle-closure-reason-input" required rows={2} value={reason} onChange={(event) => setReason(event.target.value)} className="mt-3 w-full px-3 py-2 bg-[color:var(--surface)] border border-[color:var(--border)] rounded-lg text-xs" />{error && <p className="mt-2 text-xs text-[color:var(--danger)]">{error}</p>}<button data-testid="cycle-closure-submit-button" disabled={loading} className="mt-3 btn btn-primary disabled:opacity-50">{loading ? "Closing…" : "Close Cycle"}</button></form>;
}

function FindingWorkspace({ cycle }: { cycle: AtlasAssuranceCycle | null }) {
  const findings = cycle?.findings || [];
  if (!findings.length) return <UnavailableWorkspace title="No assurance finding" message="Verification has not produced a review finding for this cycle." />;
  return <div data-testid="finding-workspace" className="space-y-6">
    <WorkspaceHeading title="Assurance Finding" subtitle="What Atlas observed, why it matters, and what the Authority should attend to" />
    {cycle && <AssuranceChain cycle={cycle} />}
    {findings.map((finding) => {
      const sev = (finding.severity || "").toUpperCase();
      const tone = sev === "HIGH" || sev === "CRITICAL"
        ? { border: "border-[color:var(--danger)]/30", bg: "bg-[color:var(--danger-soft)]", chip: "chip-danger", heading: "text-[color:var(--danger)]" }
        : sev === "LOW"
        ? { border: "border-[color:var(--info)]/25", bg: "bg-[#edf3ff]", chip: "chip-info", heading: "text-[color:var(--info)]" }
        : { border: "border-[color:var(--warning)]/30", bg: "bg-[color:var(--warning-soft)]", chip: "chip-warning", heading: "text-[color:var(--warning)]" };
      return (
        <section key={finding.id} data-testid={`finding-${finding.id}`} className={`rounded-2xl border ${tone.border} ${tone.bg} p-6`}>
          <div className="flex items-start justify-between gap-3 flex-wrap">
            <div>
              <div className="flex items-center gap-2 flex-wrap">
                <p className="text-[10px] uppercase font-bold tracking-widest text-[color:var(--muted)]">{finding.finding_type.replace(/_/g, " ")}</p>
                <AttributionTag actor="ATLAS" />
              </div>
              <h2 className={`text-xl font-bold mt-2 ${tone.heading}`}>{finding.title}</h2>
            </div>
            <div className="flex items-center gap-2">
              <span className={`chip ${tone.chip}`}>{finding.severity || "REVIEW"}</span>
              <span className="chip chip-muted">{finding.status.replace(/_/g, " ")}</span>
            </div>
          </div>
          <p className="text-sm text-[color:var(--foreground)] mt-4 leading-relaxed">{finding.summary}</p>
          <div className="mt-5 grid grid-cols-2 md:grid-cols-3 gap-3">
            <div className="rounded-xl bg-[color:var(--surface)] border border-[color:var(--border)] p-4">
              <p className="text-[10px] font-bold uppercase tracking-widest text-[color:var(--muted)]">Severity</p>
              <p className="mt-2 text-lg font-extrabold metric-value">{finding.severity || "—"}</p>
            </div>
            <div className="rounded-xl bg-[color:var(--surface)] border border-[color:var(--border)] p-4">
              <p className="text-[10px] font-bold uppercase tracking-widest text-[color:var(--muted)]">Confidence</p>
              <p className="mt-2 text-lg font-extrabold metric-value">{Math.round(finding.confidence * 100)}<span className="text-sm text-[color:var(--muted-2)]">%</span></p>
            </div>
            <div className="rounded-xl bg-[color:var(--surface)] border border-[color:var(--border)] p-4">
              <p className="text-[10px] font-bold uppercase tracking-widest text-[color:var(--muted)]">Evidence items</p>
              <p className="mt-2 text-lg font-extrabold metric-value">{finding.evidence_ids.length}</p>
            </div>
          </div>
          {cycle?.verification && (
            <p className="mt-4 text-[11px] text-[color:var(--muted)]">
              Basis: verification <span className="font-mono text-[color:var(--foreground)]">{cycle.verification.status}</span>
              {cycle.corroboration ? <> · corroboration <span className="font-mono text-[color:var(--foreground)]">{cycle.corroboration.status}</span></> : null}.
            </p>
          )}
          <p className="mt-3 text-[11px] text-[color:var(--muted)] border-t border-[color:var(--border)] pt-3 leading-relaxed">
            Atlas raises this finding from a deterministic comparison of the claim against independent observations. It is a referral for human review, not a determination of wrongdoing — disposition rests with the Authority.
          </p>
        </section>
      );
    })}
  </div>;
}

function DecisionWorkspace({ cycle, role, onDecision }: { cycle: AtlasAssuranceCycle | null; role: string; onDecision: (findingId: string, decision: string, reason: string) => Promise<void> }) {
  const finding = cycle?.findings?.[0];
  const [decision, setDecision] = useState("REQUEST_EVIDENCE");
  const [reason, setReason] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (!finding) return <UnavailableWorkspace title="Decision unavailable" message="A persisted assurance finding is required before authority action." />;
  const submit = async (event: React.FormEvent) => { event.preventDefault(); setSubmitting(true); setError(null); try { await onDecision(finding.id, decision, reason); setReason(""); } catch (err: unknown) { setError(err instanceof Error ? err.message : "Decision failed"); } finally { setSubmitting(false); } };
  return <div data-testid="decision-workspace" className="space-y-6">
    <WorkspaceHeading title="Authority Decision" subtitle="Atlas reports evidence · the Authority decides consequences" />

    {/* Atlas assessment (upper strip) */}
    <section className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] p-6">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div className="flex items-center gap-2">
          <p className="text-[10px] uppercase font-bold tracking-widest text-[color:var(--muted)]">Atlas Assessment</p>
          <AttributionTag actor="ATLAS" />
        </div>
        <span className="chip chip-muted">{finding.status.replace(/_/g, " ")}</span>
      </div>
      <h2 className="text-lg font-bold mt-3">{finding.title}</h2>
      <p className="text-sm text-[color:var(--foreground)] mt-2 leading-relaxed">{finding.summary}</p>
      <p className="mt-3 text-[11px] text-[color:var(--muted)]">Atlas reports what it observed. The consequential decision below is recorded against the Authority, not against Atlas.</p>
    </section>

    {role === "AUTHORITY" && (
      <form onSubmit={submit} className="rounded-2xl border border-[color:var(--primary)]/25 bg-[color:var(--primary-soft)] p-6 space-y-4">
        <div className="flex items-center gap-2">
          <p className="text-[10px] uppercase font-bold tracking-widest text-[color:var(--muted)]">Authority Action</p>
          <AttributionTag actor="AUTHORITY" />
        </div>
        <div className="space-y-1.5">
          <label className="text-[10px] font-bold uppercase tracking-widest text-[color:var(--muted)]">Action</label>
          <select data-testid="decision-action-select" value={decision} onChange={(event) => setDecision(event.target.value)} className="w-full px-3 py-2 bg-[color:var(--surface)] border border-[color:var(--border)] rounded-lg text-xs">
            <option value="CONFIRM_CONCERN">Confirm Concern</option>
            <option value="REQUEST_EVIDENCE">Request Evidence</option>
            <option value="MARK_INCONCLUSIVE">Mark Inconclusive</option>
            <option value="OVERRIDE">Override</option>
            <option value="CLOSE">Close</option>
          </select>
        </div>
        {(() => {
          const corr = cycle?.corroboration?.status;
          const uncorroborated = corr === "INSUFFICIENT_EVIDENCE" || corr === "INCONCLUSIVE";
          const closes = ["CLOSE", "OVERRIDE", "MARK_INCONCLUSIVE"].includes(decision);
          if (!uncorroborated || !closes) return null;
          return <div className="p-3 rounded-xl border border-[color:var(--warning)]/30 bg-[color:var(--warning-soft)]">
            <p className="text-[10px] font-bold uppercase tracking-widest text-[color:var(--warning)]">Closing without independent corroboration</p>
            <p className="text-[11px] text-[color:var(--muted)] mt-1 leading-relaxed">
              Corroboration returned <span className="font-mono text-[color:var(--foreground)]">{corr}</span>, so Atlas could not confirm the claim against two independent sources.
              You may still close this cycle — that is a governance decision reserved to the Authority — but the reason you give below is recorded
              permanently against your name in the project journey and the final report.
            </p>
          </div>;
        })()}
        <div className="space-y-1.5">
          <label className="text-[10px] font-bold uppercase tracking-widest text-[color:var(--muted)]">Decision Reason <span className="normal-case text-[color:var(--muted-2)]">(recorded in the Journey)</span></label>
          <textarea data-testid="decision-reason-input" required rows={3} value={reason} onChange={(event) => setReason(event.target.value)} className="w-full px-3 py-2 bg-[color:var(--surface)] border border-[color:var(--border)] rounded-lg text-xs" />
        </div>
        {error && <p className="text-xs text-[color:var(--danger)]">{error}</p>}
        <button data-testid="submit-decision-button" disabled={submitting} className="btn btn-primary disabled:opacity-50">
          {submitting ? "Submitting…" : "Submit Decision"}
        </button>
      </form>
    )}

    <section className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] p-6">
      <div className="flex items-center justify-between gap-3">
        <h3 className="text-xs font-bold uppercase tracking-widest text-[color:var(--muted)]">Decision History</h3>
        <AttributionTag actor="AUTHORITY" />
      </div>
      <div className="mt-3 space-y-2">
        {finding.decisions.length ? finding.decisions.map((item) => (
          <div key={item.id} className="p-3 rounded-lg bg-[color:var(--surface-2)] border border-[color:var(--border)]">
            <p className="text-xs font-bold text-[color:var(--foreground)]">{item.decision.replace(/_/g, " ")}</p>
            <p className="text-[11px] text-[color:var(--muted)] mt-1">{item.actor} · {item.reason}</p>
          </div>
        )) : <p className="text-xs text-[color:var(--muted)]">No decision recorded yet.</p>}
      </div>
    </section>
  </div>;
}


function ReportWorkspace({ cycle, role, onGenerate }: { cycle: AtlasAssuranceCycle | null; role: string; onGenerate: () => Promise<void> }) {
  if (!cycle) return <UnavailableWorkspace title="Report unavailable" message="An assurance cycle is required before a final report can be produced." />;
  const finding = cycle.findings?.[cycle.findings.length - 1];
  const decision = finding?.decisions?.[finding.decisions.length - 1];
  return <div className="space-y-5">
    <WorkspaceHeading title="Report" subtitle="Final assurance report compiled from the persisted canonical record" />
    <AssuranceChain cycle={cycle} />
    {cycle.status !== "CLOSED" && !cycle.report && <section className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] p-5">
      <p className="text-xs text-[color:var(--muted)]">The assurance cycle must be closed before the final report can be generated. Current status: <span className="font-mono font-bold text-[color:var(--foreground)]">{cycle.status}</span>.</p>
    </section>}
    <section className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] p-5">
      <h3 className="text-xs font-bold uppercase tracking-wider">What the report will contain</h3>
      <div className="mt-3 grid grid-cols-2 md:grid-cols-4 gap-2">
        <EvidenceMetric label="Claim" value={cycle.claim ? `${cycle.claim.claimed_progress_pct}%` : null} />
        <EvidenceMetric label="Evidence items" value={cycle.evidence?.length || 0} />
        <EvidenceMetric label="Verification" value={cycle.verification?.status} />
        <EvidenceMetric label="Decision" value={decision?.decision} />
      </div>
    </section>
    <CanonicalReportActions cycle={cycle} role={role} onGenerate={onGenerate} />
  </div>;
}

function CanonicalReportActions({ cycle, role, onGenerate }: { cycle: AtlasAssuranceCycle | null; role: string; onGenerate: () => Promise<void> }) {
  const [loading, setLoading] = useState(false);
  const [opening, setOpening] = useState<"html" | "json" | null>(null);
  const [error, setError] = useState<string | null>(null);
  if (!cycle || (!cycle.report && cycle.status !== "CLOSED")) return null;
  const generate = async () => { setLoading(true); setError(null); try { await onGenerate(); } catch (err: unknown) { setError(err instanceof Error ? err.message : "Report generation failed"); } finally { setLoading(false); } };
  // The report endpoint is JWT-protected and a plain link cannot carry the
  // token, so the download is performed through the API client that already
  // holds the session rather than by opening the URL directly.
  const open = async (format: "html" | "json") => { setOpening(format); setError(null); try { await atlasOpenReport(cycle.id, format); } catch (err: unknown) { setError(err instanceof Error ? err.message : "Report could not be opened"); } finally { setOpening(null); } };
  return <section className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] p-5"><h3 className="text-xs font-bold uppercase tracking-wider">Final Assurance Report</h3>{cycle.report ? <div className="mt-3 flex flex-wrap gap-2"><button type="button" onClick={() => void open("html")} disabled={opening !== null} className="px-2.5 py-1.5 rounded-lg border border-[color:var(--primary)]/30 bg-[color:var(--primary)]/5 text-[10px] font-bold text-[color:var(--primary)] hover:bg-[color:var(--primary)]/10 disabled:opacity-50">{opening === "html" ? "Opening…" : "View HTML Report"}</button><button type="button" onClick={() => void open("json")} disabled={opening !== null} className="px-2.5 py-1.5 rounded-lg border border-[color:var(--primary)]/30 bg-[color:var(--primary)]/5 text-[10px] font-bold text-[color:var(--primary)] hover:bg-[color:var(--primary)]/10 disabled:opacity-50">{opening === "json" ? "Downloading…" : "Download JSON Report"}</button><span className="text-[10px] text-[color:var(--muted)] self-center">Generated {new Date(cycle.report.generated_at).toLocaleString()}</span></div> : role === "AUTHORITY" ? <button onClick={() => void generate()} disabled={loading} className="mt-3 px-4 py-2.5 bg-[color:var(--primary)] text-black rounded-xl text-xs font-bold disabled:opacity-50">{loading ? "Generating…" : "Generate Final Report"}</button> : <p className="mt-3 text-xs text-[color:var(--muted)]">Awaiting Authority report generation.</p>}{error && <p className="mt-2 text-xs text-red-400">{error}</p>}</section>;
}

function WorkspaceHeading({ title, subtitle }: { title: string; subtitle: string }) {
  return <div><h2 className="text-lg font-bold">{title}</h2><p className="text-xs text-[color:var(--muted)] mt-1">{subtitle}</p></div>;
}

function UnavailableWorkspace({ title, message }: { title: string; message: string }) {
  return <div className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] p-10 text-center"><AlertTriangle className="w-8 h-8 mx-auto text-[color:var(--muted)]/40" /><h2 className="text-sm font-bold mt-3">{title}</h2><p className="text-xs text-[color:var(--muted)] mt-2">{message}</p></div>;
}

function SourceStatus({ label, available }: { label: string; available: boolean }) {
  return <div className={`flex items-center gap-2.5 px-3 py-2 rounded-lg border ${available ? "bg-[color:var(--success-soft)] border-[color:var(--success)]/25" : "bg-[color:var(--surface-2)] border-[color:var(--border)]"}`}>
    {available
      ? <CheckCircle2 className="w-4 h-4 text-[color:var(--success)]" />
      : <span className="w-4 h-4 rounded-full border border-[color:var(--border-strong)]" />}
    <span className={`text-xs ${available ? "text-[color:var(--foreground)] font-semibold" : "text-[color:var(--muted)]"}`}>{label}</span>
    <span className={`ml-auto text-[10px] font-bold uppercase tracking-wider ${available ? "text-[color:var(--success)]" : "text-[color:var(--muted-2)]"}`}>{available ? "Present" : "Absent"}</span>
  </div>;
}

function CanonicalEvidenceSubmission({ cycle, role, satelliteAvailable, onAddEvidence, onImportSatellite }: { cycle: AtlasAssuranceCycle; role: string; satelliteAvailable: boolean; onAddEvidence: (fields: { evidence_type: string; description?: string; observed_progress_pct?: number; file: File }) => Promise<void>; onImportSatellite: (refresh?: boolean) => Promise<void> }) {
  const allowedTypes = role === "CONTRACTOR" ? ["SUPPORTING_DOCUMENT"] : role === "INSPECTOR" ? ["FIELD_PROGRESS", "SAFETY_PHOTO"] : ["FIELD_PROGRESS", "SAFETY_PHOTO", "SUPPORTING_DOCUMENT"];
  const [type, setType] = useState(allowedTypes[0]);
  const [description, setDescription] = useState("");
  const [observed, setObserved] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const submit = async (event: React.FormEvent) => { event.preventDefault(); if (!file) return; setSubmitting(true); setError(null); try { await onAddEvidence({ evidence_type: type, description: description || undefined, observed_progress_pct: type === "FIELD_PROGRESS" ? Number(observed) : undefined, file }); setDescription(""); setObserved(""); setFile(null); } catch (err: unknown) { setError(err instanceof Error ? err.message : "Evidence upload failed"); } finally { setSubmitting(false); } };
  // refresh=true bypasses the stored observation and contacts the provider again.
  const importSatellite = async (refresh: boolean) => { setSubmitting(true); setError(null); try { await onImportSatellite(refresh); } catch (err: unknown) { const message = err instanceof Error ? err.message : "Satellite evidence import failed"; setError(refresh ? `${message} The existing observation remains unchanged.` : message); } finally { setSubmitting(false); } };
  return <section className="rounded-2xl border border-[color:var(--primary)]/20 bg-[color:var(--surface)] p-5"><div className="flex items-center justify-between gap-3"><div><h3 className="text-xs font-bold uppercase tracking-wider">Add Evidence</h3><p className="text-[10px] text-[color:var(--muted)] mt-1">Assurance Cycle {String(cycle.sequence_number).padStart(2, "0")}</p></div>{satelliteAvailable && ["INSPECTOR", "AUTHORITY"].includes(role) && (() => {
      const hasSatellite = Boolean(cycle.evidence?.some((item) => item.evidence_type === "SATELLITE_OBSERVATION"));
      return <div className="text-right shrink-0"><button type="button" onClick={() => void importSatellite(hasSatellite)} disabled={submitting} className="px-3 py-2 rounded-lg border border-[color:var(--primary)]/30 text-[10px] font-bold text-[color:var(--primary)] disabled:opacity-50">{submitting ? "Contacting provider…" : hasSatellite ? "Re-run Live Observation" : "Import Satellite Observation"}</button><p className="text-[9px] text-[color:var(--muted)] mt-1 max-w-[190px]">Contacts the satellite provider live; takes a few minutes.</p></div>;
    })()}</div><form onSubmit={submit} className="mt-4 space-y-3"><div className="grid grid-cols-1 md:grid-cols-2 gap-3"><div className="space-y-1.5"><label className="text-[10px] font-bold uppercase text-[color:var(--muted)]">Evidence Type</label><select value={type} onChange={(event) => setType(event.target.value)} className="w-full px-3 py-2 bg-[color:var(--surface-2)] border border-[color:var(--border)] rounded-lg text-xs">{allowedTypes.map((item) => <option key={item} value={item}>{item.replace(/_/g, " ")}</option>)}</select></div>{type === "FIELD_PROGRESS" && <Field label="Observed Progress %" type="number" value={observed} onChange={setObserved} required />}</div><Field label="Description" value={description} onChange={setDescription} /><input type="file" required onChange={(event) => setFile(event.target.files?.[0] || null)} className="block w-full text-xs text-[color:var(--muted)] file:mr-3 file:px-3 file:py-2 file:rounded-lg file:border-0 file:bg-[color:var(--primary)] file:text-black file:font-bold" />{error && <p className="text-xs text-red-400">{error}</p>}<button disabled={submitting || !file} className="px-4 py-2.5 bg-[color:var(--primary)] text-black rounded-xl text-xs font-bold disabled:opacity-50">{submitting ? "Submitting…" : "Submit Evidence"}</button></form></section>;
}

// The four evidence categories a reviewer actually thinks in. Each is shown
// even when empty, so a missing category reads as "nothing submitted" rather
// than being invisible.
const EVIDENCE_GROUPS: { type: string; title: string; blurb: string; icon: "field" | "safety" | "satellite" | "document" }[] = [
  { type: "FIELD_PROGRESS", title: "Field / Progress Photos", blurb: "Inspector observations of physical execution", icon: "field" },
  { type: "SAFETY_PHOTO", title: "Safety / PPE Photos", blurb: "Site safety evidence analysed by the PPE model", icon: "safety" },
  { type: "SATELLITE_OBSERVATION", title: "Satellite Observation", blurb: "Independent overhead observation of the project AOI", icon: "satellite" },
  { type: "SUPPORTING_DOCUMENT", title: "Supporting Documents", blurb: "Contractor measurement sheets and correspondence", icon: "document" },
];

/**
 * Where an artifact sits in its lifecycle: Uploaded → Processing → Analysis
 * complete → Available for verification.
 *
 * Derived only from persisted fields. "Ready for verification" is claimed just
 * for artifacts that actually carry an observed value, because those are the
 * ones the verification step consumes.
 */
function evidenceStage(item: AtlasEvidenceArtifact): { label: string; tone: string } {
  if (item.analysis_status === "FAILED") return { label: "Analysis failed", tone: "chip-danger" };
  if (item.analysis_status === "PENDING") return { label: "Processing", tone: "chip-warning" };
  if (item.analysis_status === "NOT_APPLICABLE") return { label: "Stored", tone: "chip-muted" };
  if (item.observed_progress_pct != null) return { label: "Ready for verification", tone: "chip-success" };
  return { label: "Analysis complete", tone: "chip-success" };
}

function CanonicalEvidenceGroups({ evidence }: { evidence: AtlasEvidenceArtifact[] }) {
  const iconFor = (icon: string) => {
    switch (icon) {
      case "field": return <ClipboardList className="w-4 h-4 text-[color:var(--info)]" />;
      case "safety": return <AlertTriangle className="w-4 h-4 text-[color:var(--warning)]" />;
      case "satellite": return <Layers className="w-4 h-4 text-[color:var(--primary)]" />;
      case "document": return <FileText className="w-4 h-4 text-[color:var(--muted)]" />;
      default: return null;
    }
  };
  return <div data-testid="evidence-groups" className="space-y-4">{EVIDENCE_GROUPS.map((group) => {
    const items = evidence
      .filter((item) => item.evidence_type === group.type)
      .sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime());
    return <section key={group.type} data-testid={`evidence-group-${group.type.toLowerCase()}`} className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] p-5">
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <div className="mt-0.5 w-8 h-8 rounded-lg bg-[color:var(--surface-2)] border border-[color:var(--border)] flex items-center justify-center shrink-0">
            {iconFor(group.icon)}
          </div>
          <div>
            <h3 className="text-sm font-bold text-[color:var(--foreground)]">{group.title}</h3>
            <p className="text-[11px] text-[color:var(--muted)] mt-1">{group.blurb}</p>
          </div>
        </div>
        <span className={`chip ${items.length ? "chip-success" : "chip-muted"} shrink-0`}>{items.length} {items.length === 1 ? "item" : "items"}</span>
      </div>
      <div className="mt-4 space-y-3">
        {items.length && group.type === "SATELLITE_OBSERVATION"
          ? <><CanonicalEvidenceItem item={items[0]} />{items.length > 1 && <details className="rounded-xl border border-[color:var(--border)] bg-[color:var(--surface-2)]"><summary className="cursor-pointer px-3 py-2 text-[11px] font-semibold text-[color:var(--muted)]">Previous observations ({items.length - 1})</summary><div className="space-y-3 border-t border-[color:var(--border)] p-3">{items.slice(1).map((item) => <CanonicalEvidenceItem key={item.id} item={item} />)}</div></details>}</>
          : items.length
          ? items.map((item) => <CanonicalEvidenceItem key={item.id} item={item} />)
          : <div className="rounded-xl border border-dashed border-[color:var(--border)] bg-[color:var(--surface-2)]/60 p-4 text-center">
              <p className="text-[11px] text-[color:var(--muted)]">Nothing submitted for this cycle yet.</p>
            </div>}
      </div>
    </section>;
  })}</div>;
}

/**
 * What the PPE model actually established.
 *
 * An empty violation list is not proof of compliance. When the detector found
 * no people at all, nothing about PPE was verified, and saying "Clear" would
 * assert a safety conclusion the evidence does not support.
 */
function ppeVerdict(ppe: Record<string, DisplayValue>): { headline: string; detail: string } {
  const people = Number(ppe.people_detected ?? 0);
  const violations = arrayValue(ppe.violations).map(displayValue).filter(Boolean);
  if (ppe.violation_detected) {
    return { headline: "Violation detected", detail: violations.join(", ") || "Violation flagged by the PPE model." };
  }
  if (!people) {
    return {
      headline: "Not assessable",
      detail: "No people were detected in this image, so PPE compliance could not be assessed either way.",
    };
  }
  return {
    headline: "No violations detected",
    detail: `${people} ${people === 1 ? "person" : "people"} detected; no PPE violations flagged.`,
  };
}

function CanonicalSatelliteEvidence({ item }: { item: AtlasEvidenceArtifact }) {
  const metadata = item.metadata as AtlasSatelliteMetadata;
  const provenance = item.provenance as AtlasSatelliteProvenance;
  const provider = stringValue(provenance.data_source);
  const currentScene = stringValue(provenance.current_scene_id);
  const baselineScene = stringValue(provenance.baseline_scene_id);
  const currentAcquired = stringValue(provenance.current_acquired_at || provenance.current_observation_date || item.captured_at);
  const baselineAcquired = stringValue(provenance.baseline_acquired_at || provenance.baseline_observation_date);
  const stacUrl = stringValue(provenance.stac_url);
  const collection = stringValue(provenance.collection);
  const providerCollectionStatus = stringValue(provenance.provider_collection_status);
  const nonProductionSource = /\b(test|mock)/i.test(provider);
  const providerBacked = Boolean(providerCollectionStatus === "COLLECTED" && provider && stacUrl && collection && currentScene && baselineScene && currentAcquired && baselineAcquired && !nonProductionSource);
  const observed = providerBacked ? finiteNumber(item.observed_progress_pct) : null;
  const confidence = providerBacked ? finiteNumber(item.confidence) : null;
  const images = providerBacked ? satelliteImageRecord(metadata.images) : {};
  const baselineCover = providerBacked ? numericRecord(metadata.landcover_baseline_pct, 0, 100) : {};
  const currentCover = providerBacked ? numericRecord(metadata.landcover_current_pct, 0, 100) : {};
  const transitions = providerBacked ? numericRecord(metadata.transitions_px, 0) : {};
  const temporal = providerBacked ? objectRecord(objectRecord(metadata.quality).temporal_consistency) : {};
  const ready = providerBacked && item.analysis_status === "COMPLETED" && observed != null;
  const status = item.analysis_status === "FAILED" ? "Observation failed" : ready ? "Ready for verification" : "Provider provenance incomplete";
  const statusChip = ready ? "chip-success" : item.analysis_status === "FAILED" ? "chip-danger" : "chip-warning";

  return <article data-testid={`satellite-evidence-${item.id}`} className="overflow-hidden rounded-xl border border-[color:var(--border)] bg-[color:var(--surface-2)]">
    <div className="p-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <p className="text-[10px] font-bold uppercase tracking-widest text-[color:var(--primary)]">Satellite observation</p>
          <p className="mt-1 text-[11px] text-[color:var(--muted)]">
            {providerBacked ? provider : nonProductionSource ? "Non-production provider record" : "Provider not established"}
          </p>
        </div>
        <span className={`chip ${statusChip} w-fit`}>{status}</span>
      </div>

      <div className="mt-5 grid grid-cols-2 gap-x-4 gap-y-4 md:grid-cols-4">
        <SatelliteMetric label="Observed change" value={observed == null ? "—" : `${observed.toFixed(2)}%`} prominent />
        <SatelliteMetric label="Confidence" value={confidence == null ? "—" : `${(confidence * 100).toFixed(1)}%`} />
        <SatelliteMetric label="Current acquisition" value={formatSatelliteDate(currentAcquired)} />
        <SatelliteMetric label="Baseline acquisition" value={formatSatelliteDate(baselineAcquired)} />
      </div>

      {providerBacked && item.description && (
        <p className="mt-4 max-w-3xl text-[11px] leading-relaxed text-[color:var(--muted)]">{item.description}</p>
      )}
      {!providerBacked && (
        <p className="mt-4 max-w-3xl text-[11px] leading-relaxed text-[color:var(--warning)] bg-[color:var(--warning-soft)] border border-[color:var(--warning)]/25 rounded-lg p-2.5">
          This persisted record does not contain production provider provenance. Atlas will not present its observation values or imagery as live evidence.
        </p>
      )}
    </div>

    <details className="border-t border-[color:var(--border)]">
      <summary className="cursor-pointer list-none px-5 py-3 text-[11px] font-bold text-[color:var(--primary)] hover:bg-[color:var(--surface)] transition-colors">View satellite evidence</summary>
      <div className="space-y-6 border-t border-[color:var(--border)] bg-[color:var(--surface)] p-5">
        {(images.rgb_baseline || images.rgb_current) && <SatelliteImagePair title="RGB comparison" leftLabel="Baseline" left={images.rgb_baseline} rightLabel="Current" right={images.rgb_current} />}
        {(images.ndvi_baseline || images.ndvi_current) && <SatelliteImagePair title="NDVI" leftLabel="NDVI before" left={images.ndvi_baseline} rightLabel="NDVI now" right={images.ndvi_current} />}
        {(images.landcover_baseline || images.landcover_current) && <SatelliteImagePair title="Land cover" leftLabel="Land cover before" left={images.landcover_baseline} rightLabel="Land cover now" right={images.landcover_current} />}
        {images.transitions && <div><SatelliteSectionTitle title="Detected change" /><SatelliteImage label="Transition map" path={images.transitions} /></div>}
        {(Object.keys(baselineCover).length > 0 || Object.keys(currentCover).length > 0) && <LandCoverComparison baseline={baselineCover} current={currentCover} />}
        {Object.keys(transitions).some((key) => key !== "total_aoi_px") && <TransitionChart transitions={transitions} />}
        <div className="rounded-xl border border-[color:var(--border)] bg-[color:var(--surface-2)] p-3">
          <p className="text-[10px] font-bold uppercase tracking-widest text-[color:var(--muted)]">Temporal observations</p>
          <p className="mt-1.5 text-[11px] text-[color:var(--muted)]">
            {finiteNumber(temporal.scenes_usable) != null
              ? `${finiteNumber(temporal.scenes_usable)} usable scenes contributed to confidence. Per-scene history is not persisted, so no temporal trend is shown.`
              : "Temporal history is not available for this observation."}
          </p>
        </div>
        <details className="rounded-xl border border-[color:var(--border)] bg-[color:var(--surface-2)]">
          <summary className="cursor-pointer px-3 py-2 text-[11px] font-semibold text-[color:var(--muted)] hover:text-[color:var(--foreground)] transition-colors">Evidence details</summary>
          <dl className="grid grid-cols-1 gap-3 border-t border-[color:var(--border)] p-3 text-[11px] sm:grid-cols-2">
            <SatelliteDetailFact label="Provider" value={providerBacked ? provider : nonProductionSource ? "Non-production source withheld" : "Not available"} />
            <SatelliteDetailFact label="Collection" value={stringValue(provenance.collection) || "Not available"} />
            <SatelliteDetailFact label="Current scene" value={currentScene || "Not available"} />
            <SatelliteDetailFact label="Baseline scene" value={baselineScene || "Not available"} />
            <SatelliteDetailFact label="AOI" value={formatAoi(provenance.bbox)} />
            <SatelliteDetailFact label="Collection mode" value={providerBacked ? formatObservationMode(stringValue(provenance.observation_mode)) : "Not established"} />
            <SatelliteDetailFact label="Analysed" value={formatSatelliteDate(stringValue(provenance.scanned_at))} />
            <SatelliteDetailFact label="Method" value={stringValue(provenance.method) || "Not available"} />
          </dl>
          {providerBacked && provenance.stac_url && <div className="border-t border-[color:var(--border)] px-3 py-2"><EvidenceLink href={provenance.stac_url} label="Provider catalogue" /></div>}
        </details>
      </div>
    </details>
  </article>;
}

function SatelliteMetric({ label, value, prominent = false }: { label: string; value: string; prominent?: boolean }) {
  return <div>
    <p className="text-[9px] font-bold uppercase tracking-widest text-[color:var(--muted)]">{label}</p>
    <p className={`mt-1.5 font-mono font-bold text-[color:var(--foreground)] ${prominent ? "text-2xl" : "text-sm"}`}>{value}</p>
  </div>;
}

function SatelliteSectionTitle({ title }: { title: string }) {
  return <h4 className="mb-2 text-[10px] font-bold uppercase tracking-widest text-[color:var(--muted)]">{title}</h4>;
}

function SatelliteImagePair({ title, leftLabel, left, rightLabel, right }: { title: string; leftLabel: string; left?: string; rightLabel: string; right?: string }) {
  return <div><SatelliteSectionTitle title={title} /><div className="grid grid-cols-1 gap-3 sm:grid-cols-2">{left && <SatelliteImage label={leftLabel} path={left} />}{right && <SatelliteImage label={rightLabel} path={right} />}</div></div>;
}

function SatelliteImage({ label, path }: { label: string; path: string }) {
  const url = atlasAssetUrl(path);
  if (!url) return null;
  return <figure className="overflow-hidden rounded-xl border border-[color:var(--border)] bg-[color:var(--surface-2)]"><div className="aspect-video overflow-hidden">
    {/* Canonical asset URLs can be local or provider-backed at runtime. */}
    {/* eslint-disable-next-line @next/next/no-img-element */}
    <img src={url} alt={`${label} satellite analysis`} loading="lazy" className="h-full w-full object-cover" />
  </div><figcaption className="flex items-center justify-between gap-2 px-3 py-2 text-[9px] font-bold uppercase tracking-wider text-[color:var(--muted)]"><span>{label}</span><a href={url} target="_blank" rel="noreferrer" className="normal-case tracking-normal text-[color:var(--primary)]">Open</a></figcaption></figure>;
}

function LandCoverComparison({ baseline, current }: { baseline: Record<string, number>; current: Record<string, number> }) {
  const categories = Array.from(new Set([...Object.keys(baseline), ...Object.keys(current)]));
  return <div><SatelliteSectionTitle title="Land-cover comparison · two dates" /><div className="space-y-3">{categories.map((category) => <div key={category} className="grid grid-cols-[100px_1fr] gap-3 text-[9px]"><span className="capitalize text-[color:var(--muted)]">{category.replace(/_/g, " ")}</span><div className="space-y-1"><ComparisonBar label="Baseline" value={baseline[category]} tone="bg-[color:var(--muted-2)]" /><ComparisonBar label="Current" value={current[category]} tone="bg-[color:var(--primary)]" /></div></div>)}</div></div>;
}

function ComparisonBar({ label, value, tone }: { label: string; value: number | undefined; tone: string }) {
  const valid = finiteNumber(value);
  return <div className="flex items-center gap-2"><span className="w-12 text-[8px] text-[color:var(--muted)]">{label}</span><div className="h-1.5 flex-1 overflow-hidden rounded-full bg-[color:var(--border)]"><div className={`h-full rounded-full ${tone}`} style={{ width: `${valid == null ? 0 : Math.max(0, Math.min(100, valid))}%` }} /></div><span className="w-12 text-right font-mono">{valid == null ? "N/A" : `${valid.toFixed(2)}%`}</span></div>;
}

function TransitionChart({ transitions }: { transitions: Record<string, number> }) {
  const total = finiteNumber(transitions.total_aoi_px);
  const entries = Object.entries(transitions).filter(([key]) => key !== "total_aoi_px");
  return <div><SatelliteSectionTitle title="Land-cover transitions" /><div className="space-y-2">{entries.map(([label, raw]) => { const count = finiteNumber(raw) || 0; const share = total && total > 0 ? count / total * 100 : null; return <div key={label} className="text-[9px]"><div className="mb-1 flex justify-between gap-3"><span className="capitalize text-[color:var(--muted)]">{label.replace(/_/g, " ")}</span><span className="font-mono">{count.toLocaleString()} px{share == null ? "" : ` · ${share.toFixed(2)}%`}</span></div><div className="h-1.5 overflow-hidden rounded-full bg-[color:var(--border)]"><div className="h-full rounded-full bg-[color:var(--warning)]" style={{ width: `${share == null ? 0 : Math.max(0, Math.min(100, share))}%` }} /></div></div>; })}</div>{total != null && <p className="mt-2 text-[9px] text-[color:var(--muted)]">Valid AOI pixels: {total.toLocaleString()}</p>}</div>;
}

function SatelliteDetailFact({ label, value }: { label: string; value: string }) {
  return <div><dt className="text-[8px] uppercase tracking-wider text-[color:var(--muted)]">{label}</dt><dd className="mt-0.5 break-all font-mono">{value}</dd></div>;
}

function CanonicalEvidenceItem({ item }: { item: AtlasEvidenceArtifact }) {
  if (item.evidence_type === "SATELLITE_OBSERVATION") return <CanonicalSatelliteEvidence item={item} />;
  const ppe = recordValue(item.observation.ppe);
  const forensics = recordValue(item.observation.forensics);
  // Satellite provenance comes straight from the persisted artifact. Nothing is
  // defaulted or filled in: a field the provider did not return stays absent,
  // so the card cannot present a mocked observation as a real one.
  const satellite = item.evidence_type === "SATELLITE_OBSERVATION" ? recordValue(item.provenance) : {};
  const satelliteImages = item.evidence_type === "SATELLITE_OBSERVATION" ? recordValue(recordValue(item.metadata).images) : {};
  const stage = evidenceStage(item);
  const ppeAssessment = ppe.analysis_type ? ppeVerdict(ppe) : null;
  const ppeTone = ppe.violation_detected ? "chip-warning" : ppe.people_detected ? "chip-success" : "chip-muted";
  return <article data-testid={`evidence-item-${item.id}`} className="rounded-xl border border-[color:var(--border)] bg-[color:var(--surface-2)] p-4">
    <div className="flex items-start justify-between gap-3 flex-wrap">
      <div className="min-w-0">
        <p className="text-xs font-bold text-[color:var(--foreground)]">{item.evidence_type.replace(/_/g, " ")}</p>
        <p className="text-[11px] text-[color:var(--muted)] mt-1">{item.submitted_by} · {new Date(item.created_at).toLocaleString()}</p>
      </div>
      <div className="flex flex-col items-end shrink-0 gap-1.5">
        {item.observed_progress_pct != null && (
          <p className="text-lg font-extrabold metric-value text-[color:var(--foreground)]">{item.observed_progress_pct}<span className="text-xs text-[color:var(--muted-2)] font-semibold ml-0.5">% observed</span></p>
        )}
        <span className={`chip ${stage.tone}`}>{stage.label}</span>
      </div>
    </div>
    {item.description && <p className="text-[12px] text-[color:var(--muted)] mt-3 leading-relaxed">{item.description}</p>}

    {ppeAssessment && (
      <div className="mt-3 rounded-lg border border-[color:var(--border)] bg-[color:var(--surface)] p-3">
        <div className="flex items-center justify-between gap-2 flex-wrap">
          <p className="text-[11px] font-bold text-[color:var(--foreground)]">PPE Analysis</p>
          <span className={`chip ${ppeTone}`}>{ppeAssessment.headline}</span>
        </div>
        <p className="text-[11px] text-[color:var(--muted)] mt-1.5 leading-relaxed">{ppeAssessment.detail}</p>
        {ppe.annotated_image_url && <div className="mt-2"><EvidenceLink href={ppe.annotated_image_url} label="View PPE analysis" /></div>}
      </div>
    )}

    {forensics.analysis_type && (
      <div className="mt-3 rounded-lg border border-[color:var(--border)] bg-[color:var(--surface)] p-3">
        <div className="flex items-center justify-between gap-2 flex-wrap">
          <p className="text-[11px] font-bold text-[color:var(--foreground)]">Image Integrity</p>
          <span className={`chip ${item.integrity_status === "AUTHENTIC" ? "chip-success" : item.integrity_status === "SUSPECT" ? "chip-warning" : "chip-muted"}`}>{item.integrity_status || "—"}</span>
        </div>
        <p className="text-[11px] text-[color:var(--muted)] mt-1.5">Tampering score: <span className="font-mono text-[color:var(--foreground)]">{displayValue(forensics.tampering_score)}</span></p>
        {forensics.ela_image_url && <div className="mt-2"><EvidenceLink href={forensics.ela_image_url} label="View ELA overlay" /></div>}
      </div>
    )}

    {satellite.data_source && (
      <div className="mt-3 rounded-lg border border-[color:var(--border)] bg-[color:var(--surface)] p-3">
        <p className="text-[11px] font-bold text-[color:var(--foreground)]">Provider: <span className="font-mono">{displayValue(satellite.data_source)}</span></p>
        <dl className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1.5 text-[10px] text-[color:var(--muted)]">
          {satellite.current_scene_id && <SatelliteFact label="Scene" value={displayValue(satellite.current_scene_id)} />}
          {satellite.current_observation_date && <SatelliteFact label="Acquired" value={displayValue(satellite.current_observation_date)} />}
          {satellite.baseline_scene_id && <SatelliteFact label="Baseline scene" value={displayValue(satellite.baseline_scene_id)} />}
          {satellite.baseline_observation_date && <SatelliteFact label="Baseline acquired" value={displayValue(satellite.baseline_observation_date)} />}
          {satellite.bbox && <SatelliteFact label="AOI" value={arrayValue(satellite.bbox).map(displayValue).join(", ")} />}
          {satellite.scanned_at && <SatelliteFact label="Observed at" value={displayValue(satellite.scanned_at)} />}
          {satellite.observation_mode && <SatelliteFact label="Mode" value={displayValue(satellite.observation_mode)} />}
        </dl>
        {Object.keys(satelliteImages).length > 0 && <div className="mt-2"><EvidenceLinks images={satelliteImages} /></div>}
      </div>
    )}

    {item.analysis_error && (
      <p className="mt-3 text-[11px] text-[color:var(--danger)] bg-[color:var(--danger-soft)] border border-[color:var(--danger)]/20 rounded-lg p-2.5">{item.analysis_error}</p>
    )}
    {item.file_url && <div className="mt-3"><EvidenceLink href={item.file_url} label="View evidence file" /></div>}
  </article>;
}

function SatelliteFact({ label, value }: { label: string; value: string }) {
  if (!value) return null;
  return <div><dt className="text-[9px] uppercase tracking-widest text-[color:var(--muted-2)]">{label}</dt><dd className="mt-0.5 break-all font-mono text-[color:var(--foreground)]">{value}</dd></div>;
}

function EvidenceWorkspace({
  summary,
  cycle,
  role,
  loading,
  error,
  onRefresh,
  onAddEvidence,
  onImportSatellite,
}: {
  summary: AtlasEvidenceSummary | null;
  cycle: AtlasAssuranceCycle | null;
  role: string;
  loading: boolean;
  error: string | null;
  onRefresh: () => void;
  onAddEvidence: (fields: { evidence_type: string; description?: string; observed_progress_pct?: number; file: File }) => Promise<void>;
  onImportSatellite: (refresh?: boolean) => Promise<void>;
}) {
  if (loading) {
    return <div className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] p-10 flex items-center justify-center gap-3 text-xs text-[color:var(--muted)]"><Loader2 className="w-4 h-4 animate-spin text-[color:var(--primary)]" /> Loading project evidence…</div>;
  }
  if (error) {
    return <div className="rounded-2xl border border-[color:var(--danger)]/30 bg-[color:var(--danger-soft)] p-6 text-center"><p className="text-xs text-[color:var(--danger)]">{error}</p><button onClick={onRefresh} className="mt-3 btn btn-secondary text-xs">Retry evidence</button></div>;
  }
  if (!summary) {
    return <div className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] p-8 text-center text-xs text-[color:var(--muted)]">No evidence summary has been loaded.</div>;
  }

  const modules = summary.modules;
  const claim = recordData(modules.progress_claim);
  const canonicalClaim = cycle?.claim;
  const cycleModule: AtlasEvidenceModule | undefined = cycle ? {
    state: "AVAILABLE",
    message: "Canonical execution assurance cycle is active for this project.",
    data: cycle,
    provenance: { source: "SQL:assurance_cycles", linkage: "PROJECT_FOREIGN_KEY" },
  } : modules.assurance_cycle;
  const claimModule: AtlasEvidenceModule | undefined = canonicalClaim ? {
    state: "AVAILABLE",
    message: "Canonical contractor progress claim is persisted for the current cycle.",
    data: canonicalClaim,
    provenance: { source: "SQL:progress_claims", linkage: "CYCLE_FOREIGN_KEY" },
  } : modules.progress_claim;

  // Multi-source evidence overview counts
  const evidenceItems = cycle?.evidence || [];
  const counts = {
    field: evidenceItems.filter((i) => i.evidence_type === "FIELD_PROGRESS").length,
    safety: evidenceItems.filter((i) => i.evidence_type === "SAFETY_PHOTO").length,
    satellite: evidenceItems.filter((i) => i.evidence_type === "SATELLITE_OBSERVATION").length,
    documents: evidenceItems.filter((i) => i.evidence_type === "SUPPORTING_DOCUMENT").length,
  };
  const sourcesPresent = (counts.field > 0 ? 1 : 0) + (counts.safety > 0 ? 1 : 0) + (counts.satellite > 0 ? 1 : 0) + (counts.documents > 0 ? 1 : 0);

  return (
    <div data-testid="evidence-workspace" className="space-y-5">
      <section className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] p-6">
        <div className="flex items-start justify-between gap-4 flex-wrap">
          <div className="min-w-0">
            <h2 className="text-lg font-bold text-[color:var(--foreground)]">Evidence</h2>
            <p className="text-xs text-[color:var(--muted)] mt-1 leading-relaxed max-w-2xl">
              Multi-source evidence for {summary.project.name}{summary.selected_dpr_id ? ` · DPR ${summary.selected_dpr_id}` : ""}. Each artifact is analysed on upload and becomes available to verification once analysis completes.
            </p>
          </div>
          <button data-testid="evidence-refresh-button" onClick={onRefresh} className="btn btn-ghost p-2" aria-label="Refresh evidence"><RefreshCw className="w-3.5 h-3.5" /></button>
        </div>
        <div className="mt-5 grid grid-cols-2 md:grid-cols-5 gap-3">
          <div className="rounded-xl border border-[color:var(--border)] bg-[color:var(--surface-2)] p-3">
            <p className="text-[9px] font-bold uppercase tracking-widest text-[color:var(--muted)]">Independent sources</p>
            <p className="mt-1.5 text-2xl font-extrabold metric-value text-[color:var(--foreground)]">{sourcesPresent}<span className="text-sm text-[color:var(--muted-2)] font-semibold"> / 4</span></p>
          </div>
          <div className="rounded-xl border border-[color:var(--border)] bg-[color:var(--surface-2)] p-3">
            <p className="text-[9px] font-bold uppercase tracking-widest text-[color:var(--muted)]">Field</p>
            <p className="mt-1.5 text-2xl font-extrabold metric-value text-[color:var(--foreground)]">{counts.field}</p>
          </div>
          <div className="rounded-xl border border-[color:var(--border)] bg-[color:var(--surface-2)] p-3">
            <p className="text-[9px] font-bold uppercase tracking-widest text-[color:var(--muted)]">Safety</p>
            <p className="mt-1.5 text-2xl font-extrabold metric-value text-[color:var(--foreground)]">{counts.safety}</p>
          </div>
          <div className="rounded-xl border border-[color:var(--border)] bg-[color:var(--surface-2)] p-3">
            <p className="text-[9px] font-bold uppercase tracking-widest text-[color:var(--muted)]">Satellite</p>
            <p className="mt-1.5 text-2xl font-extrabold metric-value text-[color:var(--foreground)]">{counts.satellite}</p>
          </div>
          <div className="rounded-xl border border-[color:var(--border)] bg-[color:var(--surface-2)] p-3">
            <p className="text-[9px] font-bold uppercase tracking-widest text-[color:var(--muted)]">Documents</p>
            <p className="mt-1.5 text-2xl font-extrabold metric-value text-[color:var(--foreground)]">{counts.documents}</p>
          </div>
        </div>
      </section>

      {cycle && <CanonicalEvidenceSubmission cycle={cycle} role={role} satelliteAvailable onAddEvidence={onAddEvidence} onImportSatellite={onImportSatellite} />}

      {cycle && <CanonicalEvidenceGroups evidence={cycle.evidence || []} />}

      <section className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] overflow-hidden">
        <EvidenceSectionHeader title="Current Assurance Context" module={cycleModule} />
        <div className="p-5 grid grid-cols-1 md:grid-cols-2 gap-3">
          <EvidenceLine label="Cycle" value={cycle ? `Cycle ${String(cycle.sequence_number).padStart(2, "0")}` : recordData(modules.assurance_cycle).cycle_id} />
          <EvidenceLine label="Claimed progress" value={cycle?.claim ? `${cycle.claim.claimed_progress_pct}%` : claim.reported_progress_pct != null ? `${claim.reported_progress_pct}%` : null} />
        </div>
      </section>

      <section className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] overflow-hidden">
        <EvidenceSectionHeader title="Field / Progress Evidence" module={claimModule} />
        <div className="p-5 space-y-2">
          <EvidenceLine label="Reported progress" value={canonicalClaim ? `${canonicalClaim.claimed_progress_pct}%` : claim.reported_progress_pct != null ? `${claim.reported_progress_pct}%` : null} />
          <EvidenceLine label="Source" value={canonicalClaim?.submitted_by || claim.source} />
          <EvidenceLine label="Reported date" value={canonicalClaim?.submitted_at || claim.reported_date} />
          <EvidenceLine label="Raw evidence" value={canonicalClaim?.supporting_information || claim.raw_excerpt} />
        </div>
      </section>

      <section className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] overflow-hidden">
        <EvidenceSectionHeader title="Contractor Risk Evidence" module={modules.ncri} />
        <div className="p-5">{modules.ncri?.state === "AVAILABLE" ? <div className="grid grid-cols-2 gap-2"><EvidenceMetric label="NCRI score" value={recordData(modules.ncri).ncri_score} /><EvidenceMetric label="Eligibility" value={recordValue(recordData(modules.ncri).eligibility).label || recordValue(recordData(modules.ncri).eligibility).tier} /></div> : <UnavailableEvidence module={modules.ncri} />}</div>
      </section>
    </div>
  );
}


/**
 * Provenance in product language.
 *
 * The backend labels sources by table ("SQL:progress_claims") which is exactly
 * the kind of implementation detail that should not face a reviewer. The
 * provenance itself is worth keeping — only its vocabulary changes.
 */
function formatProvenanceSource(source: string): string {
  if (!source.startsWith("SQL:")) return source;
  const table = source.slice(4).replace(/_/g, " ");
  return `Atlas record · ${table.charAt(0).toUpperCase()}${table.slice(1)}`;
}

function EvidenceSectionHeader({ title, module }: { title: string; module?: AtlasEvidenceModule }) {
  const tone = module?.state === "AVAILABLE" ? "text-green-400 border-green-500/20 bg-green-500/10" : module?.state === "NOT_RUN" ? "text-amber-400 border-amber-500/20 bg-amber-500/10" : "text-[color:var(--muted)] border-[color:var(--border)] bg-[color:var(--surface-2)]";
  return <div className="px-5 py-3 border-b border-[color:var(--border)] bg-[color:var(--surface-2)]/60"><div className="flex items-center justify-between gap-3"><h3 className="text-xs font-bold uppercase tracking-wider">{title}</h3><span className={`px-2 py-0.5 rounded border text-[9px] font-bold ${tone}`}>{module?.state || "NOT_LINKED"}</span></div><p className="text-[10px] text-[color:var(--muted)] mt-1">{module?.message || "This evidence module is unavailable."}</p>{module?.provenance?.source && <p className="mt-1 text-[9px] text-[color:var(--muted)]">Source: {formatProvenanceSource(String(module.provenance.source))}</p>}</div>;
}

function UnavailableEvidence({ module }: { module?: AtlasEvidenceModule }) {
  return <p className="text-xs text-[color:var(--muted)]">{module?.message || "No persisted evidence is available."}</p>;
}

function EvidenceLine({ label, value, mono = false }: { label: string; value: unknown; mono?: boolean }) {
  return <div className="flex items-start justify-between gap-3"><span className="text-[10px] uppercase font-bold text-[color:var(--muted)]">{label}</span><span className={`text-right text-[11px] ${mono ? "font-mono break-all" : "font-semibold"}`}>{value == null || value === "" ? "Not available" : displayValue(value)}</span></div>;
}

function EvidenceMetric({ label, value }: { label: string; value: unknown }) {
  return <div className="p-2 rounded-lg bg-[color:var(--surface-2)] border border-[color:var(--border)]"><p className="text-[9px] uppercase font-bold text-[color:var(--muted)]">{label}</p><p className="text-xs font-bold mt-1 break-words">{value == null || value === "" ? "Not available" : displayValue(value)}</p></div>;
}

function EvidenceLinks({ images }: { images: Record<string, unknown> }) {
  const entries = Object.entries(images).filter(([, value]) => typeof value === "string");
  if (!entries.length) return null;
  return <div className="flex flex-wrap gap-2">{entries.map(([label, path]) => <EvidenceLink key={label} href={path} label={label.replace(/_/g, " ")} />)}</div>;
}

function EvidenceLink({ href, label }: { href: unknown; label: string }) {
  const url = typeof href === "string" ? atlasAssetUrl(href) : null;
  return url ? <a href={url} target="_blank" rel="noreferrer" className="px-2.5 py-1.5 rounded-lg border border-[color:var(--primary)]/30 bg-[color:var(--primary)]/5 text-[10px] font-bold text-[color:var(--primary)] hover:bg-[color:var(--primary)]/10 capitalize">{label}</a> : null;
}

function stringValue(value: unknown): string {
  return typeof value === "string" ? value : "";
}

function finiteNumber(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function objectRecord(value: unknown): Record<string, unknown> {
  return value != null && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : {};
}

function numericRecord(value: unknown, minimum = Number.NEGATIVE_INFINITY, maximum = Number.POSITIVE_INFINITY): Record<string, number> {
  return Object.fromEntries(Object.entries(objectRecord(value)).filter((entry): entry is [string, number] => typeof entry[1] === "number" && Number.isFinite(entry[1]) && entry[1] >= minimum && entry[1] <= maximum));
}

function satelliteImageRecord(value: unknown): AtlasSatelliteImages {
  const allowed = new Set(["rgb_baseline", "rgb_current", "ndvi_baseline", "ndvi_current", "landcover_baseline", "landcover_current", "transitions"]);
  return Object.fromEntries(Object.entries(objectRecord(value)).filter((entry): entry is [string, string] => allowed.has(entry[0]) && typeof entry[1] === "string" && entry[1].length > 0)) as AtlasSatelliteImages;
}

function formatSatelliteDate(value: string): string {
  if (!value) return "Not available";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Not available" : date.toLocaleDateString(undefined, { day: "2-digit", month: "short", year: "numeric" });
}

function formatAoi(value: unknown): string {
  if (!Array.isArray(value) || value.length !== 4 || !value.every((coordinate) => typeof coordinate === "number" && Number.isFinite(coordinate))) return "Not available";
  return value.map((coordinate) => coordinate.toFixed(5)).join(", ");
}

function formatObservationMode(value: string): string {
  if (value === "LIVE_REFRESH") return "Provider refresh";
  if (value === "LIVE") return "Provider collection";
  return "Not established";
}

type DisplayValue = string | number | boolean | null | undefined;

function recordData(module?: AtlasEvidenceModule): Record<string, DisplayValue> {
  return recordValue(module?.data);
}

function recordValue(value: unknown): Record<string, DisplayValue> {
  return value != null && typeof value === "object" && !Array.isArray(value) ? value as Record<string, DisplayValue> : {};
}

function arrayValue(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}

function displayValue(value: unknown): string {
  if (value == null) return "";
  if (typeof value === "string" || typeof value === "number" || typeof value === "boolean") return String(value);
  return JSON.stringify(value);
}

// Human labels for the meaningful product-state changes. Unknown types fall
// back to the prettified enum, so a newly added event still appears rather
// than being silently dropped.
const JOURNEY_LABELS: Record<string, { title: string; meaning: string }> = {
  PROJECT_CREATED: { title: "Project Created", meaning: "The project was registered in Atlas." },
  DPR_SUBMITTED: { title: "DPR Submitted", meaning: "A detailed project report was uploaded for validation." },
  DPR_PROCESSED: { title: "DPR Processed", meaning: "Atlas parsed and classified the DPR." },
  CLASSIFICATION_UNCERTAIN: { title: "Classification Uncertain", meaning: "Atlas could not confirm the document is a project DPR; provisional intelligence was kept for review." },
  BASELINE_GENERATED: { title: "Baseline Generated", meaning: "Atlas derived the authoritative baseline from the DPR." },
  BASELINE_APPROVED: { title: "Baseline Approved", meaning: "The Authority accepted the baseline as the project promise." },
  ASSURANCE_CYCLE_STARTED: { title: "Assurance Cycle Started", meaning: "A verification period was opened against the approved baseline." },
  CLAIM_SUBMITTED: { title: "Progress Claim Submitted", meaning: "The contractor stated the progress achieved." },
  EVIDENCE_ADDED: { title: "Evidence Added", meaning: "An evidence artifact was submitted to the cycle." },
  PPE_ANALYSIS_COMPLETED: { title: "PPE Analysis Completed", meaning: "The site-safety model finished analysing a photograph." },
  FORENSIC_ANALYSIS_COMPLETED: { title: "Forensic Analysis Completed", meaning: "Image-integrity analysis finished for an artifact." },
  SATELLITE_OBSERVATION_ADDED: { title: "Satellite Observation Added", meaning: "An independent overhead observation was recorded." },
  VERIFICATION_COMPLETED: { title: "Verification Completed", meaning: "Atlas compared the claim against independent observations." },
  CORROBORATION_COMPLETED: { title: "Corroboration Completed", meaning: "Atlas checked whether independent sources agree." },
  FINDING_CREATED: { title: "Finding Raised", meaning: "Atlas referred a variance for human review." },
  FINDING_STATUS_CHANGED: { title: "Finding Status Changed", meaning: "The finding moved to a new disposition." },
  AUTHORITY_DECISION_RECORDED: { title: "Authority Decision Recorded", meaning: "A human officer recorded a decision." },
  ASSURANCE_CYCLE_CLOSED: { title: "Assurance Cycle Closed", meaning: "The verification period was closed." },
  REPORT_GENERATED: { title: "Report Generated", meaning: "The final assurance report was produced from persisted records." },
};

function journeyLabel(eventType: string): { title: string; meaning: string | null } {
  return JOURNEY_LABELS[eventType] ?? { title: eventType.replace(/_/g, " "), meaning: null };
}

/**
 * Field-level before/after for one event.
 *
 * Only keys that genuinely differ are listed, and only from what the
 * ChangeEvent actually stored. Nothing is inferred: an event with no
 * previous_state is shown as an initial state rather than being given an
 * invented "before".
 */
function JourneyDiff({ previous, next }: { previous: Record<string, unknown> | null; next: Record<string, unknown> | null }) {
  const fmt = (value: unknown) => value == null ? "—" : typeof value === "object" ? JSON.stringify(value) : String(value);
  if (!next && !previous) {
    return <p className="text-[10px] text-[color:var(--muted)] italic">This event did not record a state change.</p>;
  }
  if (!previous) {
    return <div className="space-y-1">
      <p className="text-[9px] uppercase tracking-wider text-[color:var(--muted)]">Initial state recorded</p>
      {Object.entries(next || {}).map(([key, value]) => <div key={key} className="flex items-baseline justify-between gap-3 text-[10px]">
        <span className="text-[color:var(--muted)] shrink-0">{key.replace(/_/g, " ")}</span>
        <span className="font-mono text-right break-all">{fmt(value)}</span>
      </div>)}
    </div>;
  }
  const keys = Array.from(new Set([...Object.keys(previous || {}), ...Object.keys(next || {})]))
    .filter((key) => fmt((previous || {})[key]) !== fmt((next || {})[key]));
  if (!keys.length) return <p className="text-[10px] text-[color:var(--muted)] italic">No field values differed.</p>;
  return <div className="space-y-1.5">
    {keys.map((key) => <div key={key} className="text-[10px]">
      <p className="text-[color:var(--muted)]">{key.replace(/_/g, " ")}</p>
      <p className="font-mono break-all"><span className="text-red-400/80 line-through">{fmt((previous || {})[key])}</span><span className="mx-1.5 text-[color:var(--muted)]">→</span><span className="text-green-400">{fmt((next || {})[key])}</span></p>
    </div>)}
  </div>;
}

/** Evidence artifacts this event cited, resolved to their type where loaded. */
function JourneyEvidence({ ids, evidence }: { ids: string[]; evidence: AtlasEvidenceArtifact[] }) {
  if (!ids.length) return null;
  return <div>
    <p className="text-[10px] font-bold uppercase text-[color:var(--muted)]">Supporting Evidence</p>
    <div className="mt-1 space-y-1">
      {ids.map((id) => {
        const match = evidence.find((item) => item.id === id);
        return <p key={id} className="text-[10px] font-mono break-all">
          {match ? <span className="text-[color:var(--foreground)]">{match.evidence_type.replace(/_/g, " ")}{match.observed_progress_pct != null ? ` · ${match.observed_progress_pct}%` : ""}</span> : <span className="text-[color:var(--muted)]">{id}</span>}
        </p>;
      })}
    </div>
  </div>;
}

function ProjectJourneyView({
  events,
  loading,
  error,
  onRefresh,
  evidence = [],
}: {
  events: AtlasChangeEvent[];
  loading: boolean;
  error: string | null;
  onRefresh: () => void;
  evidence?: AtlasEvidenceArtifact[];
}) {
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const selected = events.find((event) => event.id === selectedId) ?? events[events.length - 1] ?? null;

  // Tone accent per journey category
  const eventTone = (t: string): { dot: string; ring: string; pill: string } => {
    if (t.startsWith("DPR") || t === "PROJECT_CREATED") return { dot: "bg-[color:var(--info)]", ring: "border-[color:var(--info)]/30", pill: "chip-info" };
    if (t.startsWith("BASELINE")) return { dot: "bg-[color:var(--primary)]", ring: "border-[color:var(--primary)]/30", pill: "chip-success" };
    if (t.startsWith("CLAIM") || t === "ASSURANCE_CYCLE_STARTED") return { dot: "bg-[color:var(--info)]", ring: "border-[color:var(--info)]/30", pill: "chip-info" };
    if (t.includes("EVIDENCE") || t === "SATELLITE_OBSERVATION_ADDED" || t.endsWith("_COMPLETED")) return { dot: "bg-[color:var(--muted-2)]", ring: "border-[color:var(--border-strong)]", pill: "chip-muted" };
    if (t.startsWith("VERIFICATION") || t.startsWith("CORROBORATION")) return { dot: "bg-[color:var(--primary)]", ring: "border-[color:var(--primary)]/30", pill: "chip-success" };
    if (t.startsWith("FINDING")) return { dot: "bg-[color:var(--warning)]", ring: "border-[color:var(--warning)]/40", pill: "chip-warning" };
    if (t.startsWith("AUTHORITY") || t.includes("DECISION")) return { dot: "bg-[color:var(--primary)]", ring: "border-[color:var(--primary)]/30", pill: "chip-success" };
    if (t.includes("CLOSED") || t.includes("REPORT")) return { dot: "bg-[color:var(--foreground)]", ring: "border-[color:var(--border-strong)]", pill: "chip-muted" };
    return { dot: "bg-[color:var(--muted-2)]", ring: "border-[color:var(--border)]", pill: "chip-muted" };
  };

  if (loading) {
    return <div className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] p-10 flex items-center justify-center gap-3 text-xs text-[color:var(--muted)]"><Loader2 className="w-4 h-4 animate-spin" /> Loading project journey…</div>;
  }
  if (error) {
    return <div className="rounded-2xl border border-[color:var(--danger)]/30 bg-[color:var(--danger-soft)] p-6 text-center"><p className="text-xs text-[color:var(--danger)]">{error}</p><button onClick={onRefresh} className="mt-3 btn btn-secondary text-xs">Retry journey</button></div>;
  }
  if (events.length === 0) {
    return <div className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] p-10 text-center">
      <Clock className="w-8 h-8 mx-auto text-[color:var(--muted-2)]" />
      <p className="mt-3 text-sm font-semibold text-[color:var(--foreground)]">No project events yet</p>
      <p className="mt-1 text-xs text-[color:var(--muted)]">Meaningful project-state changes will appear here once the DPR is uploaded and the assurance cycle begins.</p>
    </div>;
  }

  return (
    <div data-testid="project-journey-view" className="grid grid-cols-1 xl:grid-cols-[minmax(0,1fr)_23rem] gap-5">
      <section className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] p-6">
        <div className="flex items-start justify-between mb-6 gap-4">
          <div>
            <h3 className="text-sm font-bold text-[color:var(--foreground)]">Project Journey</h3>
            <p className="text-[11px] text-[color:var(--muted)] mt-1 leading-relaxed max-w-xl">
              Meaningful project-state changes, oldest to newest — what changed, why, and on what evidence.
              Distinct from the security audit log, which records who performed an action.
            </p>
          </div>
          <button data-testid="journey-refresh-button" onClick={onRefresh} className="btn btn-ghost p-2" aria-label="Refresh journey">
            <RefreshCw className="w-3.5 h-3.5" />
          </button>
        </div>

        <div className="relative">
          <div className="absolute left-[13px] top-2 bottom-2 w-px bg-[color:var(--border)]" />
          <div className="space-y-3">
            {events.map((event, idx) => {
              const tone = eventTone(event.event_type);
              const label = journeyLabel(event.event_type);
              const isSelected = selected?.id === event.id;
              return (
                <button
                  key={event.id}
                  data-testid={`journey-event-${idx}`}
                  onClick={() => setSelectedId(event.id)}
                  className={`relative flex items-start gap-4 w-full text-left rounded-xl border transition-all pl-3 pr-4 py-3.5 ${
                    isSelected
                      ? "border-[color:var(--primary)]/40 bg-[color:var(--primary-soft)] shadow-[0_2px_10px_-6px_rgba(30,81,40,0.35)]"
                      : "border-[color:var(--border)] bg-[color:var(--surface)] hover:bg-[color:var(--surface-2)] hover:border-[color:var(--border-strong)]"
                  }`}
                >
                  <span className={`relative z-10 mt-1 shrink-0 w-3.5 h-3.5 rounded-full ${tone.dot} ring-4 ring-[color:var(--surface)]`} />
                  <div className="flex-1 min-w-0">
                    <div className="flex items-start justify-between gap-3 flex-wrap">
                      <div className="min-w-0">
                        <p className="text-sm font-bold text-[color:var(--foreground)]">{label.title}</p>
                        <p className="text-[11px] text-[color:var(--muted)] mt-0.5">{event.actor} · <span className="font-mono">{event.actor_role}</span></p>
                      </div>
                      <time className="text-[10px] font-mono text-[color:var(--muted-2)] shrink-0">{new Date(event.timestamp).toLocaleString()}</time>
                    </div>
                    {event.reason && <p className="text-[11px] text-[color:var(--muted)] mt-2 leading-relaxed">{event.reason}</p>}
                  </div>
                </button>
              );
            })}
          </div>
        </div>
      </section>

      {selected && (
        <aside data-testid="journey-detail-panel" className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] p-6 h-fit xl:sticky xl:top-0 space-y-5">
          <div>
            <p className="text-[10px] font-bold uppercase tracking-widest text-[color:var(--muted)]">What Changed</p>
            <h3 className="text-base font-bold mt-1.5 text-[color:var(--foreground)]">{journeyLabel(selected.event_type).title}</h3>
            {journeyLabel(selected.event_type).meaning && <p className="text-[11px] text-[color:var(--muted)] mt-1.5 leading-relaxed">{journeyLabel(selected.event_type).meaning}</p>}
          </div>
          <div>
            <p className="text-[10px] font-bold uppercase tracking-widest text-[color:var(--muted)]">Before · After</p>
            <div className="mt-2 p-3 rounded-lg bg-[color:var(--surface-2)] border border-[color:var(--border)]">
              <JourneyDiff previous={selected.previous_state} next={selected.new_state} />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3 text-xs">
            <InfoCell label="Actor" value={selected.actor} />
            <InfoCell label="Role" value={selected.actor_role} />
          </div>
          {selected.reason && (
            <div>
              <p className="text-[10px] font-bold uppercase tracking-widest text-[color:var(--muted)]">Why</p>
              <p className="text-xs mt-1.5 text-[color:var(--foreground)] leading-relaxed">{selected.reason}</p>
            </div>
          )}
          <JourneyEvidence ids={arrayValue(recordValue(selected.details).evidence_ids).map(String)} evidence={evidence} />
          {(selected.reference_type || selected.reference_id) && (
            <div>
              <p className="text-[10px] font-bold uppercase tracking-widest text-[color:var(--muted)]">Reference</p>
              <p className="text-[10px] font-mono mt-1 break-all text-[color:var(--muted)]">{selected.reference_type}: {selected.reference_id}</p>
            </div>
          )}
          <p className="text-[10px] font-mono text-[color:var(--muted-2)]">{new Date(selected.timestamp).toLocaleString()}</p>
        </aside>
      )}
    </div>
  );
}

function JourneyState({ label, value }: { label: string; value: Record<string, unknown> | null }) {
  return <div><p className="text-[10px] font-bold uppercase text-[color:var(--muted)]">{label}</p><pre className="mt-1 p-2.5 rounded-lg bg-[color:var(--surface-2)] border border-[color:var(--border)] text-[10px] font-mono whitespace-pre-wrap break-words">{value ? JSON.stringify(value, null, 2) : "Not applicable"}</pre></div>;
}

// ── Small UI Building Blocks ──────────────────────────────────────────────────

function WorkflowLifecycleStep({ index, label, enabled, complete, current, onClick }: { index: number; label: string; enabled: boolean; complete: boolean; current: boolean; onClick: () => void }) {
  return (
    <button data-testid={`lifecycle-step-${label.toLowerCase().replace(/\s+/g,'-')}`} disabled={!enabled} onClick={onClick} className={`px-2.5 py-1 rounded-lg text-[11px] font-bold transition-all ${
      current
        ? "bg-[color:var(--primary)] text-white shadow-sm"
        : complete
        ? "bg-[color:var(--success-soft)] text-[color:var(--success)] border border-[color:var(--success)]/30"
        : enabled
        ? "bg-[color:var(--surface-2)] text-[color:var(--foreground)] border border-[color:var(--border)] hover:border-[color:var(--primary)]/40"
        : "bg-[color:var(--surface-2)] text-[color:var(--muted-2)] border border-[color:var(--border)] cursor-not-allowed"
    }`}>
      {complete ? "✓" : index} {label}
    </button>
  );
}

function ProcessingStep({ label, complete, active, warning = false }: { label: string; complete: boolean; active: boolean; warning?: boolean }) {
  return <div className="flex items-center gap-3 text-xs">
    {active
      ? <Loader2 className="w-4 h-4 animate-spin text-[color:var(--primary)]" />
      : warning
      ? <AlertTriangle className="w-4 h-4 text-[color:var(--warning)]" />
      : complete
      ? <CheckCircle2 className="w-4 h-4 text-[color:var(--success)]" />
      : <span className="w-4 h-4 rounded-full border border-[color:var(--border)]" />}
    <span className={
      warning ? "text-[color:var(--warning)] font-semibold" :
      complete ? "text-[color:var(--success)] font-semibold" :
      active ? "text-[color:var(--foreground)] font-semibold" :
      "text-[color:var(--muted)]"}>{label}</span>
  </div>;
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
