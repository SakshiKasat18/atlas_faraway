"use client";

import React, { useState, useEffect } from "react";
import { Shield, Upload, Loader2, AlertCircle, CheckCircle2, ChevronRight } from "lucide-react";
import { cn } from "@/lib/utils";

interface Step {
  step: string;
  message: string;
}

export function SiteGuard() {
  const [isUploading, setIsUploading] = useState(false);
  const [currentStep, setCurrentStep] = useState<number>(-1);
  const [log, setLog] = useState<Step[]>([]);
  const [result, setResult] = useState<any>(null);

  const [selectedFile, setSelectedFile] = useState<File | null>(null);

  const handleAnalysis = async (file: File) => {
    setIsUploading(true);
    setLog([]);
    setResult(null);
    setCurrentStep(0);

    const formData = new FormData();
    formData.append("file", file);

    try {
      const response = await fetch("http://localhost:8000/analyze-site", {
        method: "POST",
        body: formData,
      });
      const data = await response.json();

      // Show steps with realistic timing
      for (let i = 0; i < data.reasoning_log.length; i++) {
        await new Promise(r => setTimeout(r, 1000));
        setLog(prev => [...prev, data.reasoning_log[i]]);
        setCurrentStep(i);
      }

      setResult({
        contractor: "ABC Infra Ltd",
        violation: data.type,
        penalty: data.violation_detected ? "₹25,000" : "₹0",
        status: data.violation_detected ? "Notice Issued" : "Compliant",
        notice: data.legal_notice,
        image: `http://localhost:8000${data.output_image}`
      });
    } catch (error) {
      console.error("Analysis failed:", error);
      setLog(prev => [...prev, { step: "Error", message: "Connection to AI backend failed." }]);
    } finally {
      setIsUploading(false);
    }
  };

  return (
    <div className="glass rounded-3xl p-8 border border-white/5 h-full flex flex-col">
      <div className="flex items-center gap-3 mb-8">
        <div className="w-12 h-12 bg-primary/20 rounded-2xl flex items-center justify-center border border-primary/20">
          <Shield className="text-primary w-6 h-6" />
        </div>
        <div>
          <h3 className="text-xl font-bold">SiteGuard AI</h3>
          <p className="text-muted text-sm">Agentic Safety Inspection</p>
        </div>
      </div>

      {!isUploading && !result ? (
        <label className="flex-1 border-2 border-dashed border-white/10 rounded-2xl flex flex-col items-center justify-center cursor-pointer hover:border-primary/50 hover:bg-primary/5 transition-all group">
          <input 
            type="file" 
            className="hidden" 
            onChange={(e) => e.target.files?.[0] && handleAnalysis(e.target.files[0])} 
          />
          <div className="w-16 h-16 bg-white/5 rounded-full flex items-center justify-center mb-4 group-hover:scale-110 transition-transform">
            <Upload className="text-muted group-hover:text-primary" />
          </div>
          <p className="font-bold text-foreground/80">Drop site photo here</p>
          <p className="text-muted text-xs mt-1">PNG, JPG up to 10MB</p>
        </label>
      ) : (
        <div className="flex-1 flex flex-col">
          <div className="space-y-4 mb-8">
            {log.map((entry, i) => (
              <div 
                key={i} 
                className={cn(
                  "flex gap-3 animate-in fade-in slide-in-from-left-2 duration-500",
                  i === currentStep ? "opacity-100" : "opacity-60"
                )}
              >
                <div className="w-1 h-auto bg-primary/20 rounded-full shrink-0" />
                <div>
                  <p className="text-[10px] uppercase tracking-widest text-primary font-bold">{entry.step}</p>
                  <p className="text-sm font-medium">{entry.message}</p>
                </div>
              </div>
            ))}
            {isUploading && (
              <div className="flex items-center gap-2 text-muted animate-pulse">
                <Loader2 className="w-3 h-3 animate-spin" />
                <span className="text-xs">Agent is reasoning...</span>
              </div>
            )}
          </div>

          {result && (
            <div className="mt-auto bg-primary/5 border border-primary/20 rounded-2xl p-6 animate-in zoom-in-95 duration-500 overflow-hidden">
              <div className="flex justify-between items-start mb-4">
                <h4 className="font-bold text-primary">Inspection Result</h4>
                <div className="bg-primary/20 text-primary text-[10px] font-black px-2 py-1 rounded uppercase">Verified</div>
              </div>
              
              {result.image && (
                <div className="mb-4 rounded-xl overflow-hidden border border-white/10 aspect-video relative">
                  <img src={result.image} alt="Detection" className="object-cover w-full h-full" />
                </div>
              )}

              <div className="grid grid-cols-2 gap-4 mb-4">
                <div>
                  <p className="text-[10px] text-muted uppercase font-bold">Contractor</p>
                  <p className="text-sm font-bold">{result.contractor}</p>
                </div>
                <div>
                  <p className="text-[10px] text-muted uppercase font-bold">Penalty</p>
                  <p className="text-sm font-bold text-red-500">{result.penalty}</p>
                </div>
              </div>

              <div className="bg-black/20 p-3 rounded-xl mb-4 max-h-32 overflow-y-auto">
                <p className="text-[10px] text-muted uppercase font-bold mb-1">Generated Legal Notice</p>
                <p className="text-[10px] font-mono leading-tight whitespace-pre-wrap">{result.notice}</p>
              </div>

              <button 
                onClick={() => { setResult(null); setLog([]); }}
                className="w-full py-3 bg-primary text-white rounded-xl font-bold text-sm glow-emerald hover:opacity-90 transition-all"
              >
                Approve Notice & Update Score
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
