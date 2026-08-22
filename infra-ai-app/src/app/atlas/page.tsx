"use client";

import { useEffect, useState } from "react";
import { AtlasAuth } from "@/components/AtlasAuth";
import { AtlasDashboard } from "@/components/AtlasDashboard";
import { getStoredUser, getAtlasToken, clearAtlasToken, atlasGetMe, type AtlasUser } from "@/lib/atlasApi";

export default function AtlasPage() {
  const [user, setUser] = useState<AtlasUser | null>(null);
  const [checking, setChecking] = useState(true);

  // On mount: attempt to restore session from localStorage
  useEffect(() => {
    const token = getAtlasToken();
    const stored = getStoredUser();

    if (!token) {
      setChecking(false);
      return;
    }

    if (stored) {
      // Fast path: use stored user while verifying token in background
      setUser(stored);
      setChecking(false);
      // Optionally verify token is still valid
      atlasGetMe()
        .then((fresh) => {
          setUser(fresh);
          localStorage.setItem("atlas_user", JSON.stringify(fresh));
        })
        .catch(() => {
          // Token expired — sign out
          clearAtlasToken();
          setUser(null);
        });
    } else {
      // Have token but no stored user — verify
      atlasGetMe()
        .then((u) => {
          setUser(u);
          localStorage.setItem("atlas_user", JSON.stringify(u));
        })
        .catch(() => {
          clearAtlasToken();
          setUser(null);
        })
        .finally(() => setChecking(false));
    }
  }, []);

  const handleAuthenticated = (u: AtlasUser) => {
    setUser(u);
  };

  const handleLogout = () => {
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
