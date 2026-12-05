import { useEffect, useState } from "react";
import { api } from "../api/client";
import { EChartBox } from "../components/EChartBox";
import { EmptyAoiState, KpiCard, PageHeader, ScientificNotice } from "../components/PagePrimitives";
import { useWorkspace } from "../context/WorkspaceContext";
import type { OverviewResponse } from "../types";

export function ExecutiveOverviewPage() {
  const { activeAoiId } = useWorkspace();
  const [data, setData] = useState<OverviewResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!activeAoiId) return;
    setLoading(true);
    setError(null);
    api
      .getOverview(activeAoiId)
      .then(setData)
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, [activeAoiId]);

  if (!activeAoiId) {
    return (
      <EmptyAoiState message="Create or select a Project and Area of Interest in Settings & Workspace to begin geospatial analysis." />
    );
  }
  if (loading) {
    return <div className="text-sm text-slate-400">Loading AOI executive telemetry...</div>;
  }
  if (error) {
    return <div className="text-sm text-rose-400">Error loading overview: {error}</div>;
  }
  if (!data || !data.has_data) {
    return (
      <EmptyAoiState message="This AOI has a spatial grid registered, but no datasets have been ingested yet. Open Settings & Workspace to run ingestion." />
    );
  }

  const { kpis, risk_distribution, temporal_trends, model_status } = data;

  const trendOption = {
    backgroundColor: "transparent",
    tooltip: { trigger: "axis" as const },
    legend: {
      data: ["Mean LST (°C)", "P90 Hotspots (°C)", "ERA5 2m Air Temp (°C)"],
      textStyle: { color: "#94a3b8", fontSize: 11 },
    },
    grid: { left: 45, right: 20, top: 38, bottom: 28 },
    xAxis: {
      type: "category" as const,
      data: temporal_trends.map((t) => `${t.observation_date} (${t.season})`),
      axisLabel: { color: "#94a3b8", fontSize: 10 },
      axisLine: { lineStyle: { color: "#334155" } },
    },
    yAxis: {
      type: "value" as const,
      name: "°C",
      nameTextStyle: { color: "#94a3b8" },
      axisLabel: { color: "#94a3b8" },
      splitLine: { lineStyle: { color: "#1e293b" } },
    },
    series: [
      {
        name: "Mean LST (°C)",
        type: "line" as const,
        smooth: true,
        data: temporal_trends.map((t) => t.lst_mean_c),
        itemStyle: { color: "#f59e0b" },
      },
      {
        name: "P90 Hotspots (°C)",
        type: "line" as const,
        smooth: true,
        data: temporal_trends.map((t) => t.lst_p90_c),
        itemStyle: { color: "#ef4444" },
      },
      {
        name: "ERA5 2m Air Temp (°C)",
        type: "line" as const,
        smooth: true,
        lineStyle: { type: "dashed" as const },
        data: temporal_trends.map((t) => t.air_temp_mean_c),
        itemStyle: { color: "#2dd4bf" },
      },
    ],
  };

  const riskOption = {
    backgroundColor: "transparent",
    tooltip: { trigger: "axis" as const },
    grid: { left: 65, right: 20, top: 20, bottom: 28 },
    xAxis: {
      type: "category" as const,
      data: risk_distribution.map((r) => r.risk_band),
      axisLabel: { color: "#94a3b8" },
    },
    yAxis: {
      type: "value" as const,
      name: "People",
      nameTextStyle: { color: "#94a3b8" },
      axisLabel: { color: "#94a3b8" },
      splitLine: { lineStyle: { color: "#1e293b" } },
    },
    series: [
      {
        name: "Exposed Population",
        type: "bar" as const,
        data: risk_distribution.map((r) => ({
          value: r.population_exposed,
          itemStyle: {
            color:
              r.risk_band === "Critical"
                ? "#ef4444"
                : r.risk_band === "High"
                ? "#f59e0b"
                : r.risk_band === "Moderate"
                ? "#14b8a6"
                : "#334155",
          },
        })),
        barWidth: "48%",
      },
    ],
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Executive Urban Heat Overview"
        subtitle={`${data.aoi.name} · Latest observation: ${data.latest_date} · Completeness: ${data.completeness_pct}%`}
        badge={`Origin: ${data.data_origins.join(", ")}`}
      />

      <ScientificNotice
        title="Physical Measurement Separation"
        body="Land Surface Temperature (Landsat radiometric skin temperature) and Near-Surface 2m Air Temperature (ERA5-Land atmospheric reanalysis) represent distinct physical quantities and are reported separately across TerraSignal."
      />

      {/* Primary KPI Grid */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <KpiCard
          label="Mean / Max Surface Temp (LST)"
          value={`${kpis.lst_mean_c ?? "—"} / ${kpis.lst_max_c ?? "—"}`}
          unit="°C"
          sublabel="USGS Landsat C2 L2 ST_B10 (QA-masked)"
          tone="amber"
        />
        <KpiCard
          label="Near-Surface Air Temp (T2m)"
          value={kpis.air_temp_mean_c ?? "—"}
          unit="°C"
          sublabel="Copernicus ERA5-Land (~9 km grid)"
          tone="teal"
        />
        <KpiCard
          label="Mean Vegetation (NDVI)"
          value={kpis.ndvi_mean ?? "—"}
          unit={`(${kpis.vegetation_coverage_pct ?? 0}% cover)`}
          sublabel="Sentinel-2 L2A (SCL cloud-masked)"
          tone="teal"
        />
        <KpiCard
          label="Population in AOI"
          value={(kpis.total_population ?? 0).toLocaleString()}
          unit="residents"
          sublabel={`Composite Vuln: ${kpis.mean_composite_vulnerability ?? "—"} · ${kpis.anomalous_cells_latest ?? 0} heat anomalies`}
          tone="rose"
        />
      </div>

      {/* Charts */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="ts-card p-5 lg:col-span-2">
          <div className="mb-2 flex items-center justify-between">
            <div>
              <h2 className="text-sm font-semibold text-white">
                Seasonal Surface Temperature vs. 2m Air Temperature
              </h2>
              <p className="text-xs text-slate-400">
                Source: USGS Landsat C2 L2 & Copernicus ERA5-Land ({data.available_dates.length} dates)
              </p>
            </div>
          </div>
          <EChartBox option={trendOption} height={310} />
        </div>

        <div className="ts-card p-5">
          <div className="mb-2">
            <h2 className="text-sm font-semibold text-white">Population by Heat Exposure Band</h2>
            <p className="text-xs text-slate-400">
              Source: WorldPop 100m summed over {data.latest_date} exposure grid
            </p>
          </div>
          <EChartBox option={riskOption} height={310} />
        </div>
      </div>

      {/* Active ML Model Status */}
      <div className="ts-card p-5">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="text-sm font-semibold text-white">
              Active Predictive Model & Validation Confidence
            </h2>
            {model_status ? (
              <p className="mt-1 text-xs text-slate-400">
                Algorithm: <span className="font-mono text-teal-300">{model_status.algorithm}</span>{" "}
                ({model_status.task_type}) · Validation:{" "}
                <span className="text-slate-200">{model_status.validation_strategy}</span>
              </p>
            ) : (
              <p className="mt-1 text-xs text-slate-400">
                No predictive model trained for this AOI yet. Visit AI Prediction Lab to train and benchmark.
              </p>
            )}
          </div>
          {model_status && (
            <div className="flex flex-wrap gap-3 font-mono text-xs">
              <div className="rounded-lg border border-slate-800 bg-navy-950 px-3 py-2">
                <div className="text-[10px] text-slate-400">HOLD-OUT RMSE</div>
                <div className="text-sm font-semibold text-white">
                  {model_status.metrics.rmse ?? "—"} °C
                </div>
              </div>
              <div className="rounded-lg border border-slate-800 bg-navy-950 px-3 py-2">
                <div className="text-[10px] text-slate-400">HOLD-OUT R²</div>
                <div className="text-sm font-semibold text-teal-300">
                  {model_status.metrics.r2 ?? "—"}
                </div>
              </div>
              <div className="rounded-lg border border-slate-800 bg-navy-950 px-3 py-2">
                <div className="text-[10px] text-slate-400">RIDGE BASELINE R²</div>
                <div className="text-sm font-semibold text-slate-300">
                  {model_status.baseline_metrics.ridge_linear_r2 ?? "—"}
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
