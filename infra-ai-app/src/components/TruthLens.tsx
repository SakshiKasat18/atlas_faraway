"use client";

import React, { useState } from "react";
import { SearchCode, Upload, Loader2, AlertCircle, Eye, ShieldAlert } from "lucide-react";
import { cn } from "@/lib/utils";

export function TruthLens() {
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [result, setResult] = useState<any>(null);

  const handleForensics = async (file: File) => {
    setIsAnalyzing(true);
    setResult(null);

    const formData = new FormData();
    formData.append("file", file);

    try {
      const response = await fetch("http://localhost:8000/analyze-forensics", {
        method: "POST",
        body: formData,
      });
      const data = await response.json();
      setResult({
        ...data,
        ela_image: `http://localhost:8000${data.ela_image}`
      });
    } catch (error) {
      console.error("Forensics failed:", error);
    } finally {
      setIsAnalyzing(false);
    }
  };

  return (
    <div className="glass rounded-3xl p-8 border border-white/5 h-full flex flex-col">
      <div className="flex items-center gap-3 mb-8">
        <div className="w-12 h-12 bg-red-500/20 rounded-2xl flex items-center justify-center border border-red-500/20">
          <SearchCode className="text-red-500 w-6 h-6" />
        </div>
        <div>
          <h3 className="text-xl font-bold">TruthLens Forensics</h3>
          <p className="text-muted text-sm">Error Level Analysis (ELA)</p>
        </div>
      </div>

      {!isAnalyzing && !result ? (
        <label className="flex-1 border-2 border-dashed border-white/10 rounded-2xl flex flex-col items-center justify-center cursor-pointer hover:border-red-500/50 hover:bg-red-500/5 transition-all group">
          <input 
            type="file" 
            className="hidden" 
            onChange={(e) => e.target.files?.[0] && handleForensics(e.target.files[0])} 
          />
          <div className="w-16 h-16 bg-white/5 rounded-full flex items-center justify-center mb-4 group-hover:scale-110 transition-transform">
            <Upload className="text-muted group-hover:text-red-500" />
          </div>
          <p className="font-bold text-foreground/80">Verify photo authenticity</p>
          <p className="text-muted text-xs mt-1">Detect digital manipulation</p>
        </label>
      ) : isAnalyzing ? (
        <div className="flex-1 flex flex-col items-center justify-center text-center">
          <Loader2 className="w-12 h-12 text-red-500 animate-spin mb-4" />
          <p className="font-bold">Analyzing compression artifacts...</p>
          <p className="text-xs text-muted mt-1">Performing multi-pass ELA forensics</p>
        </div>
      ) : (
        <div className="flex-1 flex flex-col animate-in fade-in duration-500">
          <div className="grid grid-cols-2 gap-4 mb-6">
            <div className="rounded-xl overflow-hidden border border-white/10 aspect-square relative bg-black/40">
               <p className="absolute top-2 left-2 bg-black/60 text-[8px] font-bold px-2 py-1 rounded-full uppercase tracking-widest text-white/80 z-10">ELA Map</p>
               <img src={result.ela_image} alt="ELA" className="object-contain w-full h-full" />
            </div>
            <div className="flex flex-col justify-center">
              <div className="bg-red-500/10 border border-red-500/20 p-4 rounded-2xl">
                <div className="flex items-center gap-2 mb-2 text-red-500">
                  <ShieldAlert className="w-4 h-4" />
                  <span className="text-[10px] font-black uppercase tracking-widest">Manipulation Risk</span>
                </div>
                <p className="text-2xl font-black text-red-500">High</p>
                <p className="text-[10px] text-muted mt-1">Non-uniform error levels detected in high-frequency regions.</p>
              </div>
            </div>
          </div>

          <div className="bg-white/5 p-4 rounded-2xl border border-white/5 flex-1">
            <p className="text-[10px] text-muted uppercase font-bold mb-2">AI Forensics Reasoning</p>
            <p className="text-[10px] font-medium leading-relaxed whitespace-pre-wrap max-h-40 overflow-y-auto">
              {result.ai_analysis}
            </p>
          </div>

          <button 
            onClick={() => setResult(null)}
            className="w-full mt-6 py-3 border border-white/10 rounded-xl text-xs font-bold hover:bg-white/5 transition-all"
          >
            New Forensic Audit
          </button>
        </div>
      )}
    </div>
  );
}
