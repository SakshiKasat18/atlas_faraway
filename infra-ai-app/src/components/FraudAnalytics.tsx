"use client";

import { useState } from "react";
import { FileText, Upload, Loader2, ShieldAlert, CheckCircle2, AlertTriangle, FileWarning, Search } from "lucide-react";
import { analyzeDpr } from "@/lib/api";
import { motion, AnimatePresence } from "framer-motion";

type ScanResult = {
  department: string;
  risk_level: "HIGH_RISK" | "LOW_RISK";
  approval_probability: number;
  rejection_probability: number;
  critical_evidence_found: string[];
  extracted_ml_features: {
    budget_cr: number;
    time_gap_months: number;
    [key: string]: number | string;
  };
};

export function FraudAnalytics({ projectId }: { projectId: string | null }) {
  const [isUploading, setIsUploading] = useState(false);
  const [result, setResult] = useState<ScanResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [scanStep, setScanStep] = useState(0);

  const handle = async (file: File) => {
    setIsUploading(true);
    setError(null);
    setResult(null);
    setScanStep(1);

    // Fake progress animation
    const interval = setInterval(() => setScanStep((s) => (s < 4 ? s + 1 : s)), 3000);

    try {
      const res = await analyzeDpr(file);
      setResult(res);
    } catch (e) {
      setError(String(e));
    } finally {
      clearInterval(interval);
      setIsUploading(false);
      setScanStep(5);
    }
  };

  const SCAN_STEPS = [
    "Initializing engine...",
    "Extracting text from PDF (PyPDF2)...",
    "Running Regex Heuristics (Budget/Time)...",
    "Vector Similarity Search (RAG)...",
    "XGBoost Multi-variate Analysis...",
    "Complete"
  ];

  return (
    <div className="surface p-8 fade-in relative overflow-hidden rounded-2xl border border-[color:var(--border)]">
      {/* Decorative gradient */}
      <div className="absolute top-0 right-0 -mr-20 -mt-20 w-64 h-64 bg-[color:var(--primary)] rounded-full blur-[100px] opacity-10 pointer-events-none" />

      <header className="flex items-center justify-between mb-8">
        <div className="flex items-center gap-4">
          <div className="w-12 h-12 rounded-xl bg-gradient-to-br from-[color:var(--surface-2)] to-[color:var(--surface)] border border-[color:var(--border)] flex items-center justify-center shadow-lg">
            <Search className="w-6 h-6 text-[color:var(--primary)]" />
          </div>
          <div>
            <p className="text-[11px] font-bold uppercase tracking-widest text-[color:var(--primary)] mb-1">Deep Scan</p>
            <h3 className="text-xl font-bold tracking-tight">DPR Risk & Fraud Analytics</h3>
          </div>
        </div>
      </header>

      {!isUploading && !result && !error && (
        <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} className="mt-8">
          <label className="block">
            <input type="file" accept="application/pdf" className="hidden" onChange={(e) => e.target.files?.[0] && handle(e.target.files[0])} />
            <div className="group relative border-2 border-dashed border-[color:var(--border-strong)] rounded-2xl py-16 flex flex-col items-center justify-center cursor-pointer hover:border-[color:var(--primary)] hover:bg-[color:var(--primary)]/5 transition-all overflow-hidden bg-[color:var(--surface-2)]">
              {/* Hover glow */}
              <div className="absolute inset-0 bg-gradient-to-b from-transparent to-[color:var(--primary)]/10 opacity-0 group-hover:opacity-100 transition-opacity" />
              
              <div className="w-16 h-16 rounded-full bg-[color:var(--surface)] border border-[color:var(--border)] shadow-md flex items-center justify-center mb-4 group-hover:scale-110 transition-transform">
                <Upload className="w-8 h-8 text-[color:var(--primary)]" />
              </div>
              <p className="text-base font-bold text-[color:var(--foreground)]">Drag & Drop PDF Document</p>
              <p className="text-sm text-[color:var(--muted)] mt-2 font-mono">Max size: 250MB</p>
            </div>
          </label>
        </motion.div>
      )}

      {isUploading && (
        <div className="py-16 flex flex-col items-center justify-center text-center">
          <div className="relative w-24 h-24 flex items-center justify-center">
            <div className="absolute inset-0 border-4 border-[color:var(--primary)]/20 rounded-full" />
            <div className="absolute inset-0 border-4 border-[color:var(--primary)] border-t-transparent rounded-full animate-spin" />
            <Search className="w-8 h-8 text-[color:var(--primary)] animate-pulse" />
          </div>
          <h4 className="text-lg font-bold mt-6 mb-2">Analyzing Document...</h4>
          <div className="h-6 overflow-hidden">
            <AnimatePresence mode="wait">
              <motion.p
                key={scanStep}
                initial={{ y: 20, opacity: 0 }}
                animate={{ y: 0, opacity: 1 }}
                exit={{ y: -20, opacity: 0 }}
                className="text-sm font-mono text-[color:var(--muted)]"
              >
                {SCAN_STEPS[Math.min(scanStep, SCAN_STEPS.length - 1)]}
              </motion.p>
            </AnimatePresence>
          </div>
        </div>
      )}

      {error && (
        <div className="rounded-xl bg-[color:var(--danger)]/10 border border-[color:var(--danger)]/30 p-6 flex items-start gap-4 mt-6">
          <FileWarning className="w-6 h-6 text-[color:var(--danger)] shrink-0" />
          <div>
            <p className="font-bold text-[color:var(--danger)] text-lg">Analysis Failed</p>
            <p className="text-sm text-[color:var(--danger)]/80 mt-1 font-mono">{error}</p>
            <button onClick={() => setError(null)} className="btn mt-4 bg-[color:var(--surface)] hover:bg-[color:var(--surface-2)] text-[color:var(--foreground)] border border-[color:var(--border)]">Try Again</button>
          </div>
        </div>
      )}

      {result && (
        <motion.div initial={{ opacity: 0, scale: 0.98 }} animate={{ opacity: 1, scale: 1 }} className="mt-6 space-y-6">
          <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
            
            {/* Verdict Card */}
            <div className={`md:col-span-2 rounded-2xl border p-8 flex flex-col justify-center relative overflow-hidden ${
              result.risk_level === "HIGH_RISK" 
                ? "bg-[color:var(--danger)]/5 border-[color:var(--danger)]/30" 
                : "bg-[color:var(--success)]/5 border-[color:var(--success)]/30"
            }`}>
              {/* Background glow */}
              <div className={`absolute top-0 right-0 w-64 h-64 rounded-full blur-[100px] opacity-20 pointer-events-none ${
                result.risk_level === "HIGH_RISK" ? "bg-[color:var(--danger)]" : "bg-[color:var(--success)]"
              }`} />

              <p className="text-[11px] font-bold uppercase tracking-widest text-[color:var(--muted)] mb-2 z-10">AI Analysis Verdict</p>
              
              <div className="flex items-end gap-6 z-10">
                <div className="relative">
                  <svg width="120" height="120" viewBox="0 0 120 120" className="-rotate-90">
                    <circle cx="60" cy="60" r="54" fill="none" stroke="currentColor" strokeWidth="12" className="text-[color:var(--surface-2)]" />
                    <motion.circle 
                      initial={{ strokeDasharray: "0 400" }}
                      animate={{ strokeDasharray: `${(result.rejection_probability / 100) * 339.29} 400` }}
                      transition={{ duration: 1.5, ease: "easeOut" }}
                      cx="60" cy="60" r="54" fill="none" stroke="currentColor" strokeWidth="12" 
                      className={result.risk_level === "HIGH_RISK" ? "text-[color:var(--danger)]" : "text-[color:var(--success)]"} 
                    />
                  </svg>
                  <div className="absolute inset-0 flex flex-col items-center justify-center">
                    <span className="text-2xl font-black">{result.rejection_probability}%</span>
                    <span className="text-[9px] uppercase tracking-wider text-[color:var(--muted)]">Risk</span>
                  </div>
                </div>

                <div className="pb-2">
                  <h2 className={`text-4xl font-black tracking-tight mb-2 ${
                    result.risk_level === "HIGH_RISK" ? "text-[color:var(--danger)]" : "text-[color:var(--success)]"
                  }`}>
                    {result.risk_level.replace("_", " ")}
                  </h2>
                  <p className="text-sm font-medium text-[color:var(--foreground)]">
                    {result.risk_level === "HIGH_RISK" 
                      ? "Critical violations or impossible budget physics detected." 
                      : "Document verified clean. No fraud heuristics triggered."}
                  </p>
                </div>
              </div>
            </div>

            {/* Extracted Stats */}
            <div className="space-y-4">
              <div className="surface-elev p-5 rounded-2xl h-full flex flex-col justify-center border border-[color:var(--border)]">
                <p className="text-[10px] font-bold uppercase tracking-widest text-[color:var(--muted)] mb-1">Extracted Budget</p>
                <p className="text-3xl font-black font-mono">₹{result.extracted_ml_features.budget_cr.toLocaleString()}</p>
                <p className="text-xs text-[color:var(--muted)] mt-1">Crores</p>
                
                <div className="w-full h-[1px] bg-[color:var(--border)] my-4" />
                
                <p className="text-[10px] font-bold uppercase tracking-widest text-[color:var(--muted)] mb-1">Time Gap</p>
                <p className="text-3xl font-black font-mono">{result.extracted_ml_features.time_gap_months}</p>
                <p className="text-xs text-[color:var(--muted)] mt-1">Months delayed</p>
              </div>
            </div>
          </div>

          {/* Evidence Locker */}
          <div className="rounded-2xl border border-[color:var(--border)] bg-[color:var(--surface)] overflow-hidden">
            <div className="bg-[color:var(--surface-2)] px-6 py-4 border-b border-[color:var(--border)] flex items-center gap-3">
              <ShieldAlert className="w-5 h-5 text-[color:var(--muted)]" />
              <h3 className="font-bold tracking-tight">Evidence Locker</h3>
            </div>
            
            <div className="p-0">
              {result.critical_evidence_found.length === 0 ? (
                <div className="p-8 text-center flex flex-col items-center">
                  <CheckCircle2 className="w-12 h-12 text-[color:var(--success)]/50 mb-3" />
                  <p className="font-semibold text-[color:var(--foreground)]">No Legal Risks Found</p>
                  <p className="text-sm text-[color:var(--muted)] mt-1">The semantic search returned zero matches for fraudulent or risky clauses.</p>
                </div>
              ) : (
                <ul className="divide-y divide-[color:var(--border)]">
                  {result.critical_evidence_found.map((evidence, i) => {
                    const split = evidence.split(" - ");
                    const title = split[0];
                    const excerpt = split.slice(1).join(" - ");
                    return (
                      <li key={i} className="p-6 hover:bg-[color:var(--surface-2)]/50 transition-colors">
                        <div className="flex items-start gap-4">
                          <AlertTriangle className="w-5 h-5 text-[color:var(--danger)] shrink-0 mt-0.5" />
                          <div>
                            <p className="font-bold text-sm text-[color:var(--danger)]">{title}</p>
                            <div className="mt-3 bg-[color:var(--surface-2)] border border-[color:var(--border)] rounded-lg p-4">
                              <p className="text-xs font-mono text-[color:var(--muted)] leading-relaxed italic">
                                {excerpt}
                              </p>
                            </div>
                          </div>
                        </div>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          </div>

          <div className="flex justify-end mt-8">
            <button onClick={() => setResult(null)} className="btn btn-secondary px-6">Scan Another Document</button>
          </div>
        </motion.div>
      )}
    </div>
  );
}
