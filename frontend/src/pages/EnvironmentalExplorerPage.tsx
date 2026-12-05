import { useEffect, useState } from "react";
import { api } from "../api/client";
import { EChartBox } from "../components/EChartBox";
import { EmptyAoiState, PageHeader, ScientificNotice } from "../components/PagePrimitives";
import { useWorkspace } from "../context/WorkspaceContext";
import type { MapFeatureCollection } from "../types";

export function EnvironmentalExplorerPage() {
  const { activeAoiId } = useWorkspace();
  const [eda, setEda] = useState<Record<string, any> | null>(null);
  const [features, setFeatures] = useState<MapFeatureCollection | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!activeAoiId) return;
    setError(null);
    Promise.all([api.getEda(activeAoiId), api.getMapFeatures(activeAoiId)])
      .then(([edaRes, mapRes]) => {
        setEda(edaRes);
        setFeatures(mapRes);
      })
      .catch((e) => setError(e.message));
  }, [activeAoiId]);

  if (!activeAoiId) {
    return <EmptyAoiState message="Select an AOI to explore environmental indicators and correlations." />;
  }
  if (error) {
    return <EmptyAoiState message={error} />;
  }
  if (!eda) {
    return <div className="text-sm text-slate-400">Running exploratory diagnostics...</div>;
  }

  const correlations: Array<Record<string, any>> = eda.correlation_analysis?.correlations || [];
  const statsRows: Array<Record<string, any>> = eda.descriptive_statistics || [];
  const trends: Array<Record<string, any>> = eda.temporal_trends || [];

  const scatterPoints = (features?.features || [])
    .filter((f) => f.properties.ndvi_mean !== null && f.properties.lst_celsius !== null)
    .map((f) => [
      f.properties.ndvi_mean,
      f.properties.lst_celsius,
      f.properties.impervious_proxy_ratio,
      f.properties.cell_code,
    ]);

  const scatterOption = {
    backgroundColor: "transparent",
    tooltip: {
      trigger: "item" as const,
      formatter: (p: any) =>
        `${p.data[3]}<br/>NDVI: ${p.data[0]}<br/>LST: ${p.data[1]} °C<br/>Impervious Proxy: ${p.data[2]}`,
    },
    grid: { left: 52, right: 20, top: 24, bottom: 42 },
    xAxis: {
      name: "Sentinel-2 NDVI",
      nameLocation: "middle" as const,
      nameGap: 26,
      nameTextStyle: { color: "#94a3b8" },
      axisLabel: { color: "#94a3b8" },
      splitLine: { lineStyle: { color: "#1e293b" } },
    },
    yAxis: {
      name: "Landsat LST (°C)",
      nameTextStyle: { color: "#94a3b8" },
      axisLabel: { color: "#94a3b8" },
      splitLine: { lineStyle: { color: "#1e293b" } },
    },
    series: [
      {
        type: "scatter" as const,
        symbolSize: 8,
        data: scatterPoints,
        itemStyle: { color: "#2dd4bf", opacity: 0.78 },
      },
    ],
  };

  const corrOption = {
    backgroundColor: "transparent",
    tooltip: { trigger: "axis" as const },
    grid: { left: 155, right: 25, top: 18, bottom: 30 },
    xAxis: {
      type: "value" as const,
      min: -1,
      max: 1,
      axisLabel: { color: "#94a3b8" },
      splitLine: { lineStyle: { color: "#1e293b" } },
    },
    yAxis: {
      type: "category" as const,
      data: correlations.map((c) => c.driver),
      axisLabel: { color: "#cbd5e1", fontSize: 11 },
    },
    series: [
      {
        name: "Spearman rho",
        type: "bar" as const,
        data: correlations.map((c) => ({
          value: c.spearman_rho,
          itemStyle: { color: c.spearman_rho >= 0 ? "#f59e0b" : "#14b8a6" },
        })),
      },
    ],
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Environmental Data Explorer"
        subtitle={`Observations: ${eda.row_count} cell-dates across ${eda.unique_cells} grid units & ${eda.date_count} dates`}
      />

      <ScientificNotice
        title="Correlation vs. Causation Warning"
        variant="warning"
        body={eda.correlation_analysis?.scientific_caveat || "Correlations are observational only."}
      />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <div className="ts-card p-5">
          <h2 className="text-sm font-semibold text-white">
            Vegetation (NDVI) vs. Surface Temperature (LST)
          </h2>
          <p className="mb-2 text-xs text-slate-400">
            Latest snapshot ({features?.observation_date}) · Landsat ST_B10 & Sentinel-2 L2A
          </p>
          <EChartBox option={scatterOption} height={310} />
        </div>

        <div className="ts-card p-5">
          <h2 className="text-sm font-semibold text-white">
            Spearman Rank Correlation with Surface Temperature (LST)
          </h2>
          <p className="mb-2 text-xs text-slate-400">
            Positive values indicate co-heating surfaces; negative values indicate cooling cover.
          </p>
          <EChartBox option={corrOption} height={310} />
        </div>
      </div>

      {/* Descriptive Statistics Table */}
      <div className="ts-card overflow-hidden">
        <div className="border-b border-slate-800 px-5 py-3">
          <h2 className="text-sm font-semibold text-white">
            Descriptive Statistics & Missingness Diagnostics
          </h2>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-navy-950 text-[11px] uppercase text-slate-400">
              <tr>
                <th className="px-4 py-2.5">Variable</th>
                <th className="px-4 py-2.5">N</th>
                <th className="px-4 py-2.5">Missing %</th>
                <th className="px-4 py-2.5">Mean</th>
                <th className="px-4 py-2.5">Std</th>
                <th className="px-4 py-2.5">Median</th>
                <th className="px-4 py-2.5">P90</th>
                <th className="px-4 py-2.5">Min / Max</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70 font-mono">
              {statsRows.map((s) => (
                <tr key={s.variable} className="hover:bg-navy-800/40">
                  <td className="px-4 py-2 font-sans font-medium text-slate-200">{s.variable}</td>
                  <td className="px-4 py-2 text-slate-300">{s.count}</td>
                  <td className="px-4 py-2 text-amber-300">{s.missing_pct}%</td>
                  <td className="px-4 py-2 text-slate-200">{s.mean}</td>
                  <td className="px-4 py-2 text-slate-400">{s.std}</td>
                  <td className="px-4 py-2 text-slate-200">{s.median}</td>
                  <td className="px-4 py-2 text-teal-300">{s.p90}</td>
                  <td className="px-4 py-2 text-slate-400">
                    {s.min} / {s.max}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Coverage & Uncertainties */}
      <div className="ts-card p-5">
        <h2 className="text-sm font-semibold text-white">
          Data Coverage & Known Measurement Uncertainties
        </h2>
        <div className="mt-2 text-xs text-teal-300">
          Mean Valid QA-Cleared Landsat Pixel Coverage:{" "}
          <span className="font-mono font-semibold">
            {eda.uncertainty_and_coverage?.mean_valid_lst_pixel_coverage_pct}%
          </span>{" "}
          (Temporal scenes: {trends.length})
        </div>
        <ul className="mt-3 list-disc space-y-1.5 pl-5 text-xs text-slate-300">
          {(eda.uncertainty_and_coverage?.known_uncertainties || []).map((u: string, i: number) => (
            <li key={i}>{u}</li>
          ))}
        </ul>
      </div>
    </div>
  );
}
