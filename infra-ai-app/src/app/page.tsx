import React from "react";
import { Sidebar } from "@/components/Sidebar";
import { StatsCard } from "@/components/StatsCard";
import { SiteGuard } from "@/components/SiteGuard";
import { DPRValidator } from "@/components/DPRValidator";
import { TruthLens } from "@/components/TruthLens";
import { motion, AnimatePresence } from "framer-motion";
import { 
  Activity, 
  AlertTriangle, 
  CheckCircle2, 
  TrendingUp, 
  MapPin,
  Clock
} from "lucide-react";
import { cn } from "@/lib/utils";

const activities = [
  { id: 1, type: "violation", title: "Safety Violation: No Helmet", contractor: "ABC Infra", location: "Mumbai Metro Line 3", time: "2 mins ago", severity: "critical" },
  { id: 2, type: "dpr", title: "DPR Verified: 15% Progress", contractor: "Global Builders", location: "Pune Bypass Road", time: "15 mins ago", severity: "low" },
  { id: 3, type: "risk", title: "High Risk Detected: Supply Chain", contractor: "Metro Corp", location: "Delhi Expressway", time: "1 hour ago", severity: "medium" },
];

export default function Home() {
  return (
    <div className="flex bg-background min-h-screen text-foreground overflow-hidden">
      <Sidebar />
      
      <main className="flex-1 ml-64 p-8 overflow-y-auto">
        <header className="flex justify-between items-center mb-10">
          <div>
            <h2 className="text-3xl font-bold tracking-tight">Executive Command</h2>
            <p className="text-muted mt-1">Real-time infrastructure governance & oversight</p>
          </div>
          <div className="flex gap-4">
            <div className="glass px-4 py-2 rounded-xl flex items-center gap-2">
              <div className="w-2 h-2 rounded-full bg-primary animate-pulse" />
              <span className="text-sm font-medium">System Live</span>
            </div>
            <button className="bg-primary text-white px-6 py-2 rounded-xl font-bold glow-emerald hover:opacity-90 transition-all">
              Generate Report
            </button>
          </div>
        </header>

        {/* Stats Grid */}
        <motion.div 
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.6 }}
          className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6 mb-10"
        >
          <StatsCard 
            label="Active Projects" 
            value="142" 
            trend="+12%" 
            trendUp 
            icon={Activity} 
            color="blue"
          />
          <StatsCard 
            label="Total Compliance" 
            value="94.2%" 
            trend="+2.4%" 
            trendUp 
            icon={CheckCircle2} 
            color="emerald"
          />
          <StatsCard 
            label="Safety Violations" 
            value="28" 
            trend="-5%" 
            trendUp 
            icon={AlertTriangle} 
            color="red"
          />
          <StatsCard 
            label="Project Delays" 
            value="14" 
            trend="+8%" 
            icon={Clock} 
            color="amber"
          />
        </motion.div>

        {/* Smart Audit Suite */}
        <motion.div 
          initial={{ opacity: 0, scale: 0.95 }}
          animate={{ opacity: 1, scale: 1 }}
          transition={{ duration: 0.6, delay: 0.2 }}
          className="mb-10"
        >
          <div className="flex items-center justify-between mb-6">
            <h3 className="font-bold text-xl">Autonomous AI Core</h3>
            <div className="flex gap-2">
              <span className="glass px-3 py-1 rounded-full text-[10px] font-bold border-white/10 uppercase tracking-widest text-primary">3 Modules Active</span>
            </div>
          </div>
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">
            <SiteGuard />
            <DPRValidator />
            <TruthLens />
          </div>
        </motion.div>

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">
          {/* Main Map Hub */}
          <motion.div 
            initial={{ opacity: 0, x: -20 }}
            animate={{ opacity: 1, x: 0 }}
            transition={{ duration: 0.6, delay: 0.4 }}
            className="lg:col-span-2 space-y-6"
          >
            <div className="glass rounded-3xl h-[600px] relative overflow-hidden group">
              <div className="absolute inset-0 bg-[url('https://api.mapbox.com/styles/v1/mapbox/dark-v11/static/72.8777,19.0760,11,0/1000x600?access_token=MOCKED')] bg-cover bg-center" />
              <div className="absolute inset-0 bg-gradient-to-t from-background via-transparent to-transparent opacity-60" />
              <div className="absolute top-6 left-6 flex gap-2">
                <span className="glass px-3 py-1 rounded-full text-xs font-bold border-white/10 uppercase tracking-widest">GIS Active</span>
                <span className="bg-primary/20 text-primary border border-primary/20 px-3 py-1 rounded-full text-xs font-bold uppercase tracking-widest">Live Monitoring</span>
              </div>
              
              {/* Floating Map Controls */}
              <div className="absolute right-6 top-6 flex flex-col gap-2">
                <button className="glass w-10 h-10 rounded-xl flex items-center justify-center hover:bg-white/10 transition-all">+</button>
                <button className="glass w-10 h-10 rounded-xl flex items-center justify-center hover:bg-white/10 transition-all">-</button>
              </div>
            </div>
          </motion.div>

          <div className="glass p-6 rounded-3xl border border-white/5 h-full">
            <h3 className="font-bold text-lg mb-6">Contractor Trust Index</h3>
            <div className="space-y-6">
              {[
                { name: "Global Builders", score: 98, status: "stable" },
                { name: "ABC Infra Ltd", score: 72, status: "warning" },
                { name: "Metro Corp", score: 85, status: "stable" },
              ].map((c) => (
                <div key={c.name} className="space-y-2">
                  <div className="flex justify-between text-sm">
                    <span className="font-bold">{c.name}</span>
                    <span className={cn(
                      "font-bold",
                      c.status === "warning" ? "text-red-500" : "text-primary"
                    )}>{c.score}/100</span>
                  </div>
                  <div className="w-full h-1.5 bg-white/5 rounded-full overflow-hidden">
                    <div 
                      className={cn(
                        "h-full transition-all duration-1000",
                        c.status === "warning" ? "bg-red-500" : "bg-primary"
                      )}
                      style={{ width: `${c.score}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
            <div className="mt-8 pt-8 border-t border-white/5">
              <p className="text-[10px] text-muted uppercase font-bold mb-4">Risk Prediction (BlackSwan)</p>
              <div className="bg-red-500/10 border border-red-500/20 p-4 rounded-xl">
                <p className="text-xs font-medium text-red-400">High Alert: ABC Infra Ltd</p>
                <p className="text-[10px] text-muted mt-1">82% probability of project delay detected by Survival Analysis.</p>
              </div>
            </div>
          </div>
        </div>

        {/* Intelligence Feed & Contractor Rep */}
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-8 mt-8 pb-12">
          <div className="lg:col-span-2 space-y-6">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-xl">Intelligence Feed</h3>
              <button className="text-primary text-sm font-bold hover:underline">View All Notifications</button>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {activities.map((activity) => (
                <div key={activity.id} className="glass p-4 rounded-2xl border border-white/5 hover:border-white/10 transition-all cursor-pointer group">
                  <div className="flex gap-4">
                    <div className={cn(
                      "w-12 h-12 rounded-xl flex items-center justify-center shrink-0",
                      activity.severity === "critical" ? "bg-red-500/10 text-red-500" :
                      activity.severity === "medium" ? "bg-amber-500/10 text-amber-500" : "bg-emerald-500/10 text-emerald-500"
                    )}>
                      {activity.type === "violation" ? <AlertTriangle className="w-6 h-6" /> :
                       activity.type === "dpr" ? <CheckCircle2 className="w-6 h-6" /> : <TrendingUp className="w-6 h-6" />}
                    </div>
                    <div className="flex-1 min-w-0">
                      <h4 className="font-bold text-sm truncate group-hover:text-primary transition-colors">{activity.title}</h4>
                      <div className="flex items-center gap-2 text-xs text-muted mt-1">
                        <span className="font-medium text-foreground/80">{activity.contractor}</span>
                        <span>•</span>
                        <span>{activity.time}</span>
                      </div>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="glass p-6 rounded-3xl border border-white/5">
            <h3 className="font-bold text-lg mb-6">Contractor Trust Index</h3>
            <div className="space-y-6">
              {[
                { name: "Global Builders", score: 98, status: "stable" },
                { name: "ABC Infra Ltd", score: 72, status: "warning" },
                { name: "Metro Corp", score: 85, status: "stable" },
              ].map((c) => (
                <div key={c.name} className="space-y-2">
                  <div className="flex justify-between text-sm">
                    <span className="font-bold">{c.name}</span>
                    <span className={cn(
                      "font-bold",
                      c.status === "warning" ? "text-red-500" : "text-primary"
                    )}>{c.score}/100</span>
                  </div>
                  <div className="w-full h-1.5 bg-white/5 rounded-full overflow-hidden">
                    <div 
                      className={cn(
                        "h-full transition-all duration-1000",
                        c.status === "warning" ? "bg-red-500" : "bg-primary"
                      )}
                      style={{ width: `${c.score}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
            <button className="w-full mt-8 py-3 border border-white/10 rounded-xl text-sm font-bold hover:bg-white/5 transition-all">
              Full Reputation Audit
            </button>
          </div>
        </div>

      </main>
    </div>
  );
}

