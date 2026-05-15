import React from "react";
import { LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";

interface StatsCardProps {
  label: string;
  value: string;
  trend: string;
  trendUp?: boolean;
  icon: LucideIcon;
  color?: "emerald" | "blue" | "amber" | "red";
}

export function StatsCard({ 
  label, 
  value, 
  trend, 
  trendUp, 
  icon: Icon,
  color = "blue"
}: StatsCardProps) {
  const colorMap = {
    emerald: "text-primary bg-primary/10 border-primary/20",
    blue: "text-secondary bg-secondary/10 border-secondary/20",
    amber: "text-accent bg-accent/10 border-accent/20",
    red: "text-danger bg-danger/10 border-danger/20",
  };

  return (
    <div className="glass p-6 rounded-2xl border border-white/5 space-y-4">
      <div className="flex justify-between items-start">
        <div className={cn("p-3 rounded-xl border", colorMap[color])}>
          <Icon className="w-6 h-6" />
        </div>
        <div className={cn(
          "text-xs font-medium px-2 py-1 rounded-full",
          trendUp ? "bg-primary/10 text-primary" : "bg-danger/10 text-danger"
        )}>
          {trend}
        </div>
      </div>
      <div>
        <p className="text-muted text-sm font-medium">{label}</p>
        <p className="text-2xl font-bold mt-1">{value}</p>
      </div>
    </div>
  );
}
