import { useEffect, useState } from "react";
import { api } from "../api/client";
import { EmptyAoiState, PageHeader } from "../components/PagePrimitives";
import { useWorkspace } from "../context/WorkspaceContext";
import type { DatasetProvenance } from "../types";

export function DataMethodologyPage() {
  const { activeAoiId } = useWorkspace();
  const [datasets, setDatasets] = useState<DatasetProvenance[]>([]);

  useEffect(() => {
    if (!activeAoiId) return;
    api.listDatasets(activeAoiId).then(setDatasets);
  }, [activeAoiId]);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Data Sources, Provenance & Methodology"
        subtitle="Full audit trail of authoritative providers, physical scaling equations, CRS lineage, and indicator definitions"
      />

      {/* Indicator Separation Matrix */}
      <div className="ts-card p-5">
        <h2 className="mb-3 text-sm font-semibold text-white">
          Core Conceptual & Physical Distinctions (Never Treated as Interchangeable)
        </h2>
        <div className="grid grid-cols-1 gap-3 text-xs md:grid-cols-2 xl:grid-cols-3">
          {[
            {
              term: "Land Surface Temperature (LST)",
              desc: "Radiometric skin temperature of urban roofs, roads, soil, and canopy derived from USGS Landsat C2 L2 ST_B10 via DN × 0.00341802 + 149.0 − 273.15 after QA_PIXEL cloud masking.",
            },
            {
              term: "Near-Surface Air Temperature (T2m)",
              desc: "2-meter atmospheric temperature from Copernicus CDS ERA5-Land (~9 km resolution). Consistently differs from midday surface skin temperatures.",
            },
            {
              term: "Heat Exposure Index",
              desc: "Normalized physical thermal hazard combining cell LST intensity, intra-scene thermal anomaly, and ERA5 meteorological air temperature stress.",
            },
            {
              term: "Population Vulnerability Index",
              desc: "Demographic exposure intensity from WorldPop 100m person counts combined with green cooling-space access deficit (flagged when census age/income data is absent).",
            },
            {
              term: "Environmental Sensitivity Index",
              desc: "Ecological lack of shading and evaporative cooling: Sentinel-2 NDVI deficit, conservative imperviousness proxy, and OSM building footprint ratio.",
            },
            {
              term: "Adaptation Potential Index",
              desc: "Co-occurrence of thermal/population need and physical room for intervention (unbuilt space for greening; roof/pavement surface for cool coatings).",
            },
          ].map((item) => (
            <div key={item.term} className="rounded-lg border border-slate-800 bg-navy-950 p-3.5">
              <div className="font-semibold text-teal-300">{item.term}</div>
              <p className="mt-1 leading-relaxed text-slate-300">{item.desc}</p>
            </div>
          ))}
        </div>
      </div>

      {/* Dataset Provenance Registry */}
      {!activeAoiId ? (
        <EmptyAoiState message="Select an AOI to inspect ingested dataset provenance records." />
      ) : (
        <div className="ts-card overflow-hidden">
          <div className="border-b border-slate-800 px-5 py-3">
            <h2 className="text-sm font-semibold text-white">
              Registered Dataset Provenance ({datasets.length})
            </h2>
          </div>
          <div className="divide-y divide-slate-800/80">
            {datasets.length === 0 ? (
              <div className="p-6 text-center text-xs text-slate-500">
                No datasets ingested for this AOI yet.
              </div>
            ) : (
              datasets.map((d) => (
                <div key={d.id} className="space-y-2 p-4 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="font-semibold text-white">{d.dataset_name}</div>
                    <div className="flex items-center gap-2">
                      <span
                        className={`rounded px-2 py-0.5 text-[10px] font-medium ${
                          d.data_origin === "live_api"
                            ? "bg-emerald-500/15 text-emerald-300"
                            : "bg-amber-500/15 text-amber-300"
                        }`}
                      >
                        {d.data_origin}
                      </span>
                      <span className="font-mono text-[11px] text-teal-300">
                        Completeness: {d.completeness_pct}%
                      </span>
                    </div>
                  </div>
                  <div className="grid grid-cols-1 gap-1 text-[11px] text-slate-400 sm:grid-cols-2 lg:grid-cols-4">
                    <div>Provider: {d.provider}</div>
                    <div>Resolution: {d.spatial_resolution}</div>
                    <div>
                      CRS: <span className="font-mono text-slate-300">{d.crs}</span>
                    </div>
                    <div>
                      Units: <span className="font-mono text-slate-300">{d.units}</span>
                    </div>
                  </div>
                  <div className="text-[11px] text-slate-400">
                    Temporal: {d.temporal_start} → {d.temporal_end} · License: {d.license_terms} ·
                    SHA-256:{" "}
                    <span className="font-mono text-slate-300">
                      {d.checksum_sha256.slice(0, 16)}…
                    </span>
                  </div>
                  <div className="rounded bg-navy-950 p-2 font-mono text-[10px] text-slate-400">
                    {d.processing_history.map((step, i) => (
                      <div key={i}>
                        [{step.step}] {step.details}
                      </div>
                    ))}
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
}
