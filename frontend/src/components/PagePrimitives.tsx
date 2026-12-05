import React from "react";
import { AlertTriangle, Info } from "lucide-react";

export function PageHeader({
  title,
  subtitle,
  badge,
  actions,
}: {
  title: string;
  subtitle: string;
  badge?: string;
  actions?: React.ReactNode;
}) {
  return (
    <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
      <div>
        <div className="flex items-center gap-2.5">
          <h1 className="text-xl font-semibold tracking-tight text-white lg:text-2xl">{title}</h1>
          {badge && (
            <span className="rounded-md bg-teal-500/15 px-2 py-0.5 text-xs font-medium text-teal-300 ring-1 ring-teal-500/30">
              {badge}
            </span>
          )}
        </div>
        <p className="mt-1 text-sm text-slate-400">{subtitle}</p>
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function KpiCard({
  label,
  value,
  unit,
  sublabel,
  tone = "default",
}: {
  label: string;
  value: string | number;
  unit?: string;
  sublabel?: string;
  tone?: "default" | "teal" | "amber" | "rose";
}) {
  const toneRing = {
    default: "border-slate-800",
    teal: "border-teal-500/30",
    amber: "border-amber-500/30",
    rose: "border-rose-500/30",
  }[tone];

  return (
    <div className={`ts-card border ${toneRing} p-4`}>
      <div className="text-xs font-medium uppercase tracking-wider text-slate-400">{label}</div>
      <div className="mt-2 flex items-baseline gap-1.5">
        <span className="font-mono text-2xl font-semibold text-white">{value}</span>
        {unit && <span className="text-xs font-medium text-slate-400">{unit}</span>}
      </div>
      {sublabel && <div className="mt-1.5 text-xs text-slate-400">{sublabel}</div>}
    </div>
  );
}

export function ScientificNotice({
  title,
  body,
  variant = "info",
}: {
  title: string;
  body: string;
  variant?: "info" | "warning";
}) {
  const isWarn = variant === "warning";
  return (
    <div
      className={`flex items-start gap-3 rounded-xl border p-3.5 text-xs ${
        isWarn
          ? "border-amber-500/30 bg-amber-500/10 text-amber-200"
          : "border-teal-500/25 bg-teal-500/10 text-teal-100"
      }`}
    >
      {isWarn ? (
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
      ) : (
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-teal-400" />
      )}
      <div>
        <div className="font-semibold">{title}</div>
        <div className="mt-0.5 leading-relaxed opacity-90">{body}</div>
      </div>
    </div>
  );
}

export function EmptyAoiState({ message }: { message: string }) {
  return (
    <div className="ts-card flex flex-col items-center justify-center p-12 text-center">
      <div className="text-base font-medium text-slate-200">No Processed Spatial Data Yet</div>
      <p className="mt-2 max-w-md text-sm text-slate-400">{message}</p>
    </div>
  );
}
