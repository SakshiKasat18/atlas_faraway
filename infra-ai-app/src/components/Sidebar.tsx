"use client";

import React from "react";
import { 
  LayoutDashboard, 
  FileText, 
  ShieldAlert, 
  Users, 
  Map as MapIcon, 
  Settings,
  LogOut
} from "lucide-react";
import { cn } from "@/lib/utils";

const navItems = [
  { icon: LayoutDashboard, label: "Overview", active: true },
  { icon: FileText, label: "DPR Validation" },
  { icon: ShieldAlert, label: "Violation Feed" },
  { icon: Users, label: "Contractor Rep" },
  { icon: MapIcon, label: "GIS Hotspots" },
];

export function Sidebar() {
  return (
    <div className="w-64 h-screen glass border-r border-white/5 flex flex-col p-6 fixed left-0 top-0">
      <div className="flex items-center gap-3 mb-12">
        <div className="w-10 h-10 bg-primary rounded-xl flex items-center justify-center glow-emerald">
          <ShieldAlert className="text-white w-6 h-6" />
        </div>
        <h1 className="text-xl font-bold tracking-tight">InfraAI</h1>
      </div>

      <nav className="flex-1 space-y-2">
        {navItems.map((item) => (
          <button
            key={item.label}
            className={cn(
              "w-full flex items-center gap-3 px-4 py-3 rounded-xl transition-all duration-200",
              item.active 
                ? "bg-primary/10 text-primary border border-primary/20" 
                : "text-muted hover:bg-white/5 hover:text-foreground"
            )}
          >
            <item.icon className="w-5 h-5" />
            <span className="font-medium">{item.label}</span>
          </button>
        ))}
      </nav>

      <div className="mt-auto pt-6 border-t border-white/5 space-y-2">
        <button className="w-full flex items-center gap-3 px-4 py-3 rounded-xl text-muted hover:bg-white/5 transition-all">
          <Settings className="w-5 h-5" />
          <span className="font-medium">Settings</span>
        </button>
        <button className="w-full flex items-center gap-3 px-4 py-3 rounded-xl text-danger/80 hover:bg-danger/10 transition-all">
          <LogOut className="w-5 h-5" />
          <span className="font-medium">Logout</span>
        </button>
      </div>
    </div>
  );
}
