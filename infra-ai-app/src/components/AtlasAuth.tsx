"use client";

import { useState } from "react";
import {
  ShieldCheck,
  Mail,
  Lock,
  User,
  Building,
  LogIn,
  UserPlus,
  Loader2,
  AlertTriangle,
  ChevronDown,
  ChevronUp,
  Gavel,
  HardHat,
  ClipboardCheck,
} from "lucide-react";
import {
  atlasLogin,
  atlasRegister,
  atlasDemoLogin,
  setAtlasToken,
  type AtlasUser,
} from "@/lib/atlasApi";

type Props = {
  onAuthenticated: (user: AtlasUser, token: string) => void;
};

// ── Product Roles ─────────────────────────────────────────────────────────────

const PERSONAS = [
  {
    role: "AUTHORITY" as const,
    icon: Gavel,
    title: "Authority",
    subtitle: "Chief Engineer",
    org: "Registered Project Authority",
    color: "from-amber-500/20 to-amber-600/10 border-amber-500/30 hover:border-amber-400/60",
    badge: "bg-amber-500/10 text-amber-400 border-amber-500/20",
    iconColor: "text-amber-400",
    description: "Full access · Create projects · Approve baselines",
  },
  {
    role: "CONTRACTOR" as const,
    icon: HardHat,
    title: "Contractor",
    subtitle: "EPC Contractor",
    org: "Registered EPC Organization",
    color: "from-blue-500/20 to-blue-600/10 border-blue-500/30 hover:border-blue-400/60",
    badge: "bg-blue-500/10 text-blue-400 border-blue-500/20",
    iconColor: "text-blue-400",
    description: "Upload DPRs · Process documents · View baseline",
  },
  {
    role: "INSPECTOR" as const,
    icon: ClipboardCheck,
    title: "Inspector",
    subtitle: "Field Inspector",
    org: "Registered Inspection Organization",
    color: "from-green-500/20 to-green-600/10 border-green-500/30 hover:border-green-400/60",
    badge: "bg-green-500/10 text-green-400 border-green-500/20",
    iconColor: "text-green-400",
    description: "View projects · Review approved baselines",
  },
] as const;

export function AtlasAuth({ onAuthenticated }: Props) {
  const [loadingRole, setLoadingRole] = useState<string | null>(null);
  const [showManual, setShowManual] = useState(false);
  const [authMode, setAuthMode] = useState<"login" | "register">("login");
  
  // Form fields
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [organization, setOrganization] = useState("");
  const [regRole, setRegRole] = useState<"CONTRACTOR" | "INSPECTOR">("CONTRACTOR");

  const [manualLoading, setManualLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleRoleSignIn = async (role: "AUTHORITY" | "CONTRACTOR" | "INSPECTOR") => {
    setLoadingRole(role);
    setError(null);
    try {
      const resp = await atlasDemoLogin(role);
      setAtlasToken(resp.access_token);
      localStorage.setItem("atlas_user", JSON.stringify(resp.user));
      onAuthenticated(resp.user, resp.access_token);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Role sign-in failed");
    } finally {
      setLoadingRole(null);
    }
  };

  const handleManualAuth = async (e: React.FormEvent) => {
    e.preventDefault();
    setManualLoading(true);
    setError(null);
    try {
      let resp;
      if (authMode === "login") {
        resp = await atlasLogin(email, password);
      } else {
        resp = await atlasRegister({
          email,
          password,
          full_name: fullName,
          role: regRole,
          organization: organization || undefined,
        });
      }
      setAtlasToken(resp.access_token);
      localStorage.setItem("atlas_user", JSON.stringify(resp.user));
      onAuthenticated(resp.user, resp.access_token);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setManualLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-[color:var(--surface)] flex flex-col items-center justify-center p-6">
      <div className="w-full max-w-2xl">

        {/* Header */}
        <div className="text-center mb-10">
          <div className="inline-flex items-center justify-center w-16 h-16 rounded-2xl bg-gradient-to-br from-[color:var(--primary)]/20 to-indigo-500/10 border border-[color:var(--primary)]/20 mb-5 shadow-xl shadow-[color:var(--primary)]/10">
            <ShieldCheck className="w-8 h-8 text-[color:var(--primary)]" />
          </div>
          <h1 className="text-3xl font-bold tracking-tight">Atlas Assurance</h1>
          <p className="text-sm text-[color:var(--muted)] mt-2 leading-relaxed">
            Infrastructure assurance and project compliance platform.
          </p>

          {/* Lifecycle strip */}
          <div className="flex items-center justify-center gap-1.5 mt-5 flex-wrap">
            {["DPR Ingestion", "Document Intelligence", "Baseline Extraction", "Compliance & Checks", "Authority Review", "Execution Ready"].map((step, i, arr) => (
              <div key={step} className="flex items-center gap-1.5">
                <span className="text-[10px] font-semibold text-[color:var(--muted)] px-2.5 py-1 rounded-full border border-[color:var(--border)] bg-[color:var(--surface-2)]">
                  {step}
                </span>
                {i < arr.length - 1 && <span className="text-[color:var(--border)] text-xs">→</span>}
              </div>
            ))}
          </div>
        </div>

        {/* Role selection */}
        <div className="mb-2">
          <p className="text-center text-[11px] font-bold uppercase tracking-widest text-[color:var(--muted)] mb-4">
            Select Your Role to Continue
          </p>
          <div className="grid grid-cols-3 gap-3">
            {PERSONAS.map((persona) => {
              const Icon = persona.icon;
              const isLoading = loadingRole === persona.role;
              return (
                <button
                  key={persona.role}
                  onClick={() => handleRoleSignIn(persona.role)}
                  disabled={loadingRole !== null}
                  className={`relative flex flex-col items-center text-center p-5 rounded-2xl border bg-gradient-to-b ${persona.color} transition-all duration-200 disabled:opacity-60 group cursor-pointer`}
                >
                  <div className={`w-12 h-12 rounded-xl bg-black/20 flex items-center justify-center mb-3 group-hover:scale-105 transition-transform`}>
                    {isLoading
                      ? <Loader2 className="w-6 h-6 animate-spin text-[color:var(--muted)]" />
                      : <Icon className={`w-6 h-6 ${persona.iconColor}`} />
                    }
                  </div>
                  <span className="font-bold text-sm">{persona.title}</span>
                  <span className="text-[11px] text-[color:var(--muted)] mt-0.5">{persona.subtitle}</span>
                  <span className="text-[10px] text-[color:var(--muted)] mt-0.5 opacity-70">{persona.org}</span>
                  <span className={`mt-3 px-2 py-0.5 rounded-md border text-[10px] font-bold ${persona.badge}`}>
                    {persona.role}
                  </span>
                  <p className="text-[10px] text-[color:var(--muted)] mt-2 leading-relaxed">{persona.description}</p>
                </button>
              );
            })}
          </div>
        </div>

        {/* Error */}
        {error && (
          <div className="mt-4 flex items-start gap-2 px-3 py-2.5 bg-[color:var(--danger)]/10 border border-[color:var(--danger)]/20 rounded-xl">
            <AlertTriangle className="w-3.5 h-3.5 text-[color:var(--danger)] shrink-0 mt-0.5" />
            <p className="text-xs text-[color:var(--danger)]">{error}</p>
          </div>
        )}

        {/* Manual auth (collapsed by default) */}
        <div className="mt-6">
          <button
            onClick={() => { setShowManual(!showManual); setError(null); }}
            className="w-full flex items-center justify-center gap-1.5 text-[11px] font-semibold text-[color:var(--muted)] hover:text-[color:var(--foreground)] transition-colors py-2"
          >
            {showManual ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
            {showManual ? "Hide credentials form" : "Sign in or register with email"}
          </button>

          {showManual && (
            <div className="mt-3 rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] p-5">
              {/* Toggle Sign In / Create Account */}
              <div className="flex rounded-xl bg-[color:var(--surface-2)] p-1 mb-4 border border-[color:var(--border)]">
                <button
                  type="button"
                  onClick={() => { setAuthMode("login"); setError(null); }}
                  className={`flex-1 py-1.5 text-xs font-semibold rounded-lg transition-colors ${
                    authMode === "login"
                      ? "bg-[color:var(--surface)] text-[color:var(--foreground)] shadow-sm"
                      : "text-[color:var(--muted)] hover:text-[color:var(--foreground)]"
                  }`}
                >
                  Sign In
                </button>
                <button
                  type="button"
                  onClick={() => { setAuthMode("register"); setError(null); }}
                  className={`flex-1 py-1.5 text-xs font-semibold rounded-lg transition-colors ${
                    authMode === "register"
                      ? "bg-[color:var(--surface)] text-[color:var(--foreground)] shadow-sm"
                      : "text-[color:var(--muted)] hover:text-[color:var(--foreground)]"
                  }`}
                >
                  Create Account
                </button>
              </div>

              <form onSubmit={handleManualAuth} className="space-y-3">
                {authMode === "register" && (
                  <>
                    <div className="space-y-1.5">
                      <label className="text-[10px] font-bold uppercase tracking-widest text-[color:var(--muted)]">Full Name</label>
                      <div className="relative">
                        <User className="absolute left-3 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-[color:var(--muted)]" />
                        <input
                          type="text" required value={fullName} onChange={(e) => setFullName(e.target.value)}
                          placeholder="Er. Rajesh Sharma"
                          className="w-full pl-9 pr-3 py-2.5 text-sm bg-[color:var(--surface-2)] border border-[color:var(--border)] rounded-xl focus:outline-none focus:border-[color:var(--primary)] transition-colors"
                        />
                      </div>
                    </div>

                    <div className="grid grid-cols-2 gap-3">
                      <div className="space-y-1.5">
                        <label className="text-[10px] font-bold uppercase tracking-widest text-[color:var(--muted)]">Role</label>
                        <select
                          value={regRole}
                          onChange={(e) => setRegRole(e.target.value as "CONTRACTOR" | "INSPECTOR")}
                          className="w-full px-3 py-2.5 text-sm bg-[color:var(--surface-2)] border border-[color:var(--border)] rounded-xl focus:outline-none focus:border-[color:var(--primary)] transition-colors"
                        >
                          <option value="CONTRACTOR">Contractor</option>
                          <option value="INSPECTOR">Inspector</option>
                        </select>
                      </div>

                      <div className="space-y-1.5">
                        <label className="text-[10px] font-bold uppercase tracking-widest text-[color:var(--muted)]">Organization</label>
                        <div className="relative">
                          <Building className="absolute left-3 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-[color:var(--muted)]" />
                          <input
                            type="text" value={organization} onChange={(e) => setOrganization(e.target.value)}
                            placeholder="Organization name"
                            className="w-full pl-9 pr-3 py-2.5 text-sm bg-[color:var(--surface-2)] border border-[color:var(--border)] rounded-xl focus:outline-none focus:border-[color:var(--primary)] transition-colors"
                          />
                        </div>
                      </div>
                    </div>
                  </>
                )}

                <div className="space-y-1.5">
                  <label className="text-[10px] font-bold uppercase tracking-widest text-[color:var(--muted)]">Email</label>
                  <div className="relative">
                    <Mail className="absolute left-3 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-[color:var(--muted)]" />
                    <input
                      type="email" required value={email} onChange={(e) => setEmail(e.target.value)}
                      placeholder="user@organization.gov.in"
                      className="w-full pl-9 pr-3 py-2.5 text-sm bg-[color:var(--surface-2)] border border-[color:var(--border)] rounded-xl focus:outline-none focus:border-[color:var(--primary)] transition-colors"
                    />
                  </div>
                </div>

                <div className="space-y-1.5">
                  <label className="text-[10px] font-bold uppercase tracking-widest text-[color:var(--muted)]">Password</label>
                  <div className="relative">
                    <Lock className="absolute left-3 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-[color:var(--muted)]" />
                    <input
                      type="password" required value={password} onChange={(e) => setPassword(e.target.value)}
                      placeholder="••••••••"
                      className="w-full pl-9 pr-3 py-2.5 text-sm bg-[color:var(--surface-2)] border border-[color:var(--border)] rounded-xl focus:outline-none focus:border-[color:var(--primary)] transition-colors"
                    />
                  </div>
                </div>

                <button
                  type="submit" disabled={manualLoading}
                  className="w-full flex items-center justify-center gap-2 py-2.5 bg-[color:var(--primary)] hover:bg-[color:var(--primary-hover)] disabled:opacity-60 text-black font-bold text-sm rounded-xl transition-colors cursor-pointer"
                >
                  {manualLoading ? (
                    <Loader2 className="w-4 h-4 animate-spin" />
                  ) : authMode === "login" ? (
                    <><LogIn className="w-4 h-4" /> Sign In</>
                  ) : (
                    <><UserPlus className="w-4 h-4" /> Create Account</>
                  )}
                </button>
              </form>
            </div>
          )}
        </div>

        <p className="text-center text-[10px] text-[color:var(--muted)] mt-8">
          Atlas Assurance · Infrastructure Project Governance Platform
        </p>
      </div>
    </div>
  );
}
