"use client";

import React, { useState } from "react";
import { FileText, Search, AlertTriangle, TrendingDown, FileCheck, Loader2 } from "lucide-react";
import { cn } from "@/lib/utils";

const anomalies = [
  { item: "Bitumen Grade 60/70", report: "₹65,000/MT", market: "₹52,000/MT", diff: "+25%", status: "critical" },
  { item: "Reinforcement Steel (TMT)", report: "₹78,000/MT", market: "₹74,000/MT", diff: "+5%", status: "medium" },
  { item: "M40 Concrete Mix", report: "₹8,500/cum", market: "₹8,400/cum", diff: "+1%", status: "low" },
];

export function DPRValidator() {
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [showResults, setShowResults] = useState(false);

  const [auditResult, setAuditResult] = useState<any>(null);

  const handleDocAnalysis = async (file: File) => {
    setIsAnalyzing(true);
    setAuditResult(null);

    const formData = new FormData();
    formData.append("file", file);

    try {
      const response = await fetch("http://localhost:8000/analyze-doc", {
        method: "POST",
        body: formData,
      });
      const data = await response.json();
      setAuditResult(data);
      setShowResults(true);
    } catch (error) {
      console.error("Document analysis failed:", error);
    } finally {
      setIsAnalyzing(false);
    }
  };

  return (
    <div className="glass rounded-3xl p-8 border border-white/5 h-full flex flex-col">
      <div className="flex items-center gap-3 mb-8">
        <div className="w-12 h-12 bg-secondary/20 rounded-2xl flex items-center justify-center border border-secondary/20">
          <FileText className="text-secondary w-6 h-6" />
        </div>
        <div>
          <h3 className="text-xl font-bold">DPR Lie Detector</h3>
          <p className="text-muted text-sm">Multimodal BOQ Anomaly Scoring</p>
        </div>
      </div>

      {!showResults ? (
        <div className="flex-1 flex flex-col gap-6">
          <label className="flex-1 border-2 border-dashed border-white/10 rounded-2xl flex flex-col items-center justify-center cursor-pointer hover:border-secondary/50 hover:bg-secondary/5 transition-all group">
            <input 
              type="file" 
              className="hidden" 
              accept=".pdf"
              onChange={(e) => e.target.files?.[0] && handleDocAnalysis(e.target.files[0])} 
            />
            {isAnalyzing ? (
              <div className="text-center">
                <Loader2 className="w-12 h-12 text-secondary animate-spin mx-auto mb-4" />
                <p className="font-bold">OCR & LayoutLM Analysis...</p>
                <p className="text-xs text-muted mt-1">Comparing vs State Schedule of Rates</p>
              </div>
            ) : (
              <>
                <div className="w-16 h-16 bg-white/5 rounded-full flex items-center justify-center mb-4 group-hover:scale-110 transition-transform">
                  <Search className="text-muted group-hover:text-secondary" />
                </div>
                <p className="font-bold text-foreground/80">Upload Daily Progress Report (PDF)</p>
                <p className="text-xs text-muted mt-1">Cross-referencing SOR 2024-25</p>
              </>
            )}
          </label>
          
          <div className="bg-white/5 rounded-2xl p-4 flex items-center gap-3">
            <AlertTriangle className="text-accent w-5 h-5" />
            <p className="text-xs text-muted">
              <span className="text-accent font-bold">Hackathon Insight:</span> This model catches "Ghost Billings" by cross-verifying reported rates with dynamic market data.
            </p>
          </div>
        </div>
      ) : (
        <div className="flex-1 flex flex-col animate-in fade-in duration-500">
          <div className="bg-black/20 p-4 rounded-xl mb-4 border border-white/5">
            <p className="text-[10px] text-muted uppercase font-bold mb-2">OCR Extracted Data</p>
            <p className="text-[10px] font-mono leading-tight h-24 overflow-y-auto italic">
              {auditResult?.extracted_text}
            </p>
          </div>

          <div className="space-y-4 flex-1 overflow-y-auto max-h-[150px] pr-2 custom-scrollbar">
            {anomalies.map((item, i) => (
              <div key={i} className="bg-white/5 rounded-xl p-4 border border-white/5 flex justify-between items-center">
                <div>
                  <p className="text-sm font-bold">{item.item}</p>
                  <div className="flex gap-4 mt-1">
                    <p className="text-[10px] text-muted">Reported: <span className="text-foreground">{item.report}</span></p>
                    <p className="text-[10px] text-muted">Market Ref: <span className="text-foreground">{item.market}</span></p>
                  </div>
                </div>
                <div className={cn(
                  "px-3 py-1 rounded-full text-[10px] font-black uppercase tracking-widest",
                  item.status === "critical" ? "bg-red-500/20 text-red-500" : "bg-amber-500/20 text-amber-500"
                )}>
                  {item.diff} Inflated
                </div>
              </div>
            ))}
          </div>

          <div className="mt-6 pt-6 border-t border-white/10 space-y-4">
            <div className="bg-secondary/10 p-4 rounded-2xl border border-secondary/20">
              <p className="text-[10px] text-secondary font-black uppercase mb-2 tracking-widest">Local AI Audit Notice</p>
              <p className="text-[10px] font-medium leading-relaxed whitespace-pre-wrap max-h-32 overflow-y-auto">
                {auditResult?.audit_notice}
              </p>
            </div>
            
            <div className="flex justify-between items-center">
              <div>
                <p className="text-xs text-muted font-bold uppercase">Estimated Inflation</p>
                <p className="text-xl font-bold text-red-500">₹4.2 Lakhs</p>
              </div>
              <button 
                onClick={() => { setShowResults(false); setAuditResult(null); }}
                className="bg-white/10 hover:bg-white/20 px-4 py-2 rounded-xl text-xs font-bold transition-all"
              >
                Reset
              </button>
            </div>
            <button className="w-full py-4 bg-secondary text-white rounded-2xl font-bold glow-blue hover:opacity-90 transition-all flex items-center justify-center gap-2">
              <FileCheck className="w-5 h-5" />
              Flag for Audit Investigation
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
