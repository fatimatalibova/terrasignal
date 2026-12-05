import React, { useState } from "react";
import { NavLink } from "react-router-dom";
import {
  Activity,
  BarChart3,
  BrainCircuit,
  Compass,
  Database,
  FileText,
  Layers,
  LogOut,
  Map as MapIcon,
  Menu,
  Settings,
  ShieldAlert,
  TreePine,
  X,
} from "lucide-react";
import { useWorkspace } from "../context/WorkspaceContext";

const NAV_ITEMS = [
  { to: "/", label: "Executive Overview", icon: Activity },
  { to: "/map", label: "Interactive Risk Map", icon: MapIcon },
  { to: "/explorer", label: "Environmental Explorer", icon: BarChart3 },
  { to: "/vulnerability", label: "Heat Vulnerability", icon: ShieldAlert },
  { to: "/ml-lab", label: "AI Prediction Lab", icon: BrainCircuit },
  { to: "/adaptation", label: "Adaptation Planner", icon: TreePine },
  { to: "/reports", label: "Reports & Exports", icon: FileText },
  { to: "/methodology", label: "Data & Methodology", icon: Database },
  { to: "/settings", label: "Settings & Workspace", icon: Settings },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const { user, systemStatus, aois, activeAoiId, setActiveAoiId, activeAoi, logout } =
    useWorkspace();
  const [mobileOpen, setMobileOpen] = useState(false);

  return (
    <div className="flex min-h-screen bg-navy-950 text-slate-100">
      {/* Sidebar */}
      <aside
        className={`fixed inset-y-0 left-0 z-40 flex w-64 flex-col border-r border-slate-800/80 bg-navy-900 transition-transform lg:static lg:translate-x-0 ${
          mobileOpen ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        <div className="flex items-center justify-between border-b border-slate-800/80 px-5 py-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-teal-500/15 text-teal-400 ring-1 ring-teal-500/40">
              <Compass className="h-4 w-4" />
            </div>
            <div>
              <div className="text-sm font-semibold tracking-wide text-white">TERRASIGNAL</div>
              <div className="text-[10px] uppercase tracking-widest text-teal-400/90">
                GeoAI Heat Intelligence
              </div>
            </div>
          </div>
          <button
            className="text-slate-400 lg:hidden"
            onClick={() => setMobileOpen(false)}
            aria-label="Close navigation"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <nav className="flex-1 space-y-1 overflow-y-auto px-3 py-4">
          {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === "/"}
              onClick={() => setMobileOpen(false)}
              className={({ isActive }) =>
                `flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition ${
                  isActive
                    ? "bg-teal-500/15 text-teal-300 ring-1 ring-teal-500/30"
                    : "text-slate-400 hover:bg-navy-800 hover:text-slate-100"
                }`
              }
            >
              <Icon className="h-4 w-4 shrink-0" />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>

        <div className="border-t border-slate-800/80 p-4">
          <div className="mb-3 rounded-lg border border-slate-800 bg-navy-950/70 p-2.5 text-xs">
            <div className="font-medium text-slate-200">{user?.full_name}</div>
            <div className="truncate text-slate-400">{user?.organization}</div>
          </div>
          <button
            onClick={logout}
            className="flex w-full items-center justify-center gap-2 rounded-lg border border-slate-800 px-3 py-1.5 text-xs font-medium text-slate-400 transition hover:border-rose-500/40 hover:text-rose-300"
          >
            <LogOut className="h-3.5 w-3.5" />
            Sign Out
          </button>
        </div>
      </aside>

      {/* Main content */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex flex-wrap items-center justify-between gap-3 border-b border-slate-800/80 bg-navy-900/90 px-4 py-3 backdrop-blur-md lg:px-6">
          <div className="flex items-center gap-3">
            <button
              className="rounded-md border border-slate-700 p-1.5 text-slate-300 lg:hidden"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation"
            >
              <Menu className="h-4 w-4" />
            </button>
            <div className="flex items-center gap-2">
              <Layers className="h-4 w-4 text-teal-400" />
              <span className="text-xs font-medium uppercase tracking-wider text-slate-400">
                Active AOI
              </span>
              <select
                value={activeAoiId || ""}
                onChange={(e) => setActiveAoiId(e.target.value)}
                className="rounded-md border border-slate-700 bg-navy-950 px-2.5 py-1 text-xs font-medium text-slate-100 focus:border-teal-500 focus:outline-none"
              >
                {aois.length === 0 ? (
                  <option value="">No AOI configured</option>
                ) : (
                  aois.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.name} ({a.area_km2.toFixed(1)} km²)
                    </option>
                  ))
                )}
              </select>
            </div>
            {activeAoi && (
              <span className="hidden rounded-md bg-navy-800 px-2 py-0.5 font-mono text-[11px] text-slate-300 md:inline-block">
                EPSG:{activeAoi.utm_epsg} · {activeAoi.grid_resolution_m}m grid
              </span>
            )}
          </div>

          <div className="flex items-center gap-2">
            {systemStatus && (
              <span
                className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-medium ${
                  systemStatus.data_mode === "live_api"
                    ? "bg-emerald-500/15 text-emerald-300 ring-1 ring-emerald-500/30"
                    : "bg-amber-500/15 text-amber-300 ring-1 ring-amber-500/30"
                }`}
              >
                <span className="h-1.5 w-1.5 rounded-full bg-current" />
                {systemStatus.data_mode === "live_api"
                  ? "Live Satellite & CDS Mode"
                  : "Sample Pilot Data Mode"}
              </span>
            )}
          </div>
        </header>

        <main className="flex-1 p-4 lg:p-6">{children}</main>
      </div>
    </div>
  );
}
