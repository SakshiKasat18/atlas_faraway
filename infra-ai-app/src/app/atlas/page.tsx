"use client";

import { useEffect, useRef, useState } from "react";
import { AtlasAuth } from "@/components/AtlasAuth";
import { AtlasDashboard } from "@/components/AtlasDashboard";
import { getAtlasToken, clearAtlasToken, atlasGetMe, type AtlasUser } from "@/lib/atlasApi";

export default function AtlasPage() {
  const [user, setUser] = useState<AtlasUser | null>(null);
  const [checking, setChecking] = useState(true);
  const sessionAbortRef = useRef<AbortController | null>(null);

  // On mount: attempt to restore session from localStorage
  useEffect(() => {
    const controller = new AbortController();
    sessionAbortRef.current = controller;
    void Promise.resolve().then(async () => {
      if (!getAtlasToken()) {
        setChecking(false);
        return;
      }
      try {
        const fresh = await atlasGetMe(controller.signal);
        setUser(fresh);
        localStorage.setItem("atlas_user", JSON.stringify(fresh));
      } catch (error: unknown) {
        if (!(error instanceof DOMException && error.name === "AbortError")) {
          clearAtlasToken();
          setUser(null);
        }
      } finally {
        if (!controller.signal.aborted) setChecking(false);
      }
    });
    return () => controller.abort();
  }, []);

  const handleAuthenticated = (u: AtlasUser) => {
    setUser(u);
  };

  const handleLogout = () => {
    sessionAbortRef.current?.abort();
    clearAtlasToken();
    setUser(null);
  };

  if (checking) {
    return (
      <div className="min-h-screen bg-[color:var(--surface)] flex items-center justify-center">
        <div className="flex flex-col items-center gap-3">
          <div className="w-8 h-8 rounded-full border-2 border-[color:var(--primary)] border-t-transparent animate-spin" />
          <p className="text-xs text-[color:var(--muted)]">Restoring session…</p>
        </div>
      </div>
    );
  }

  if (!user) {
    return <AtlasAuth onAuthenticated={handleAuthenticated} />;
  }

  return <AtlasDashboard user={user} onLogout={handleLogout} />;
}
