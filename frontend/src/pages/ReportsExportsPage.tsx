import { useEffect, useState } from "react";
import { Download, FilePlus2 } from "lucide-react";
import { api } from "../api/client";
import { EmptyAoiState, PageHeader } from "../components/PagePrimitives";
import { useWorkspace } from "../context/WorkspaceContext";
import type { ReportItem } from "../types";

export function ReportsExportsPage() {
  const { activeAoiId } = useWorkspace();
  const [reports, setReports] = useState<ReportItem[]>([]);
  const [title, setTitle] = useState("TerraSignal Urban Heat & Adaptation Intelligence Brief");
  const [format, setFormat] = useState<"pdf" | "geojson" | "csv" | "json">("pdf");
  const [generating, setGenerating] = useState(false);

  useEffect(() => {
    if (!activeAoiId) return;
    api.listReports(activeAoiId).then(setReports);
  }, [activeAoiId]);

  const handleGenerate = async () => {
    if (!activeAoiId) return;
    setGenerating(true);
    try {
      const rep = await api.generateReport(activeAoiId, { title, report_format: format });
      setReports((prev) => [rep, ...prev]);
    } finally {
      setGenerating(false);
    }
  };

  if (!activeAoiId) {
    return <EmptyAoiState message="Select an AOI to generate scientific briefs and geospatial exports." />;
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Reports & Geospatial Exports"
        subtitle="Export reproducible PDF briefs, GeoJSON risk grids, CSV indicator tables, and JSON audit packages"
      />

      <div className="ts-card flex flex-wrap items-end gap-4 p-5">
        <div className="min-w-[260px] flex-1">
          <label className="mb-1 block text-xs font-medium text-slate-300">Report Title</label>
          <input className="ts-input" value={title} onChange={(e) => setTitle(e.target.value)} />
        </div>

        <div>
          <label className="mb-1 block text-xs font-medium text-slate-300">Export Format</label>
          <select
            className="ts-input w-44"
            value={format}
            onChange={(e) => setFormat(e.target.value as any)}
          >
            <option value="pdf">Executive Brief (PDF)</option>
            <option value="geojson">Spatial Risk Grid (GeoJSON)</option>
            <option value="csv">Indicator Table (CSV)</option>
            <option value="json">Full Audit Bundle (JSON)</option>
          </select>
        </div>

        <button
          type="button"
          onClick={handleGenerate}
          disabled={generating}
          className="ts-btn-primary"
        >
          <FilePlus2 className="h-4 w-4" />
          {generating ? "Generating..." : "Generate Export"}
        </button>
      </div>

      <div className="ts-card overflow-hidden">
        <div className="border-b border-slate-800 px-5 py-3">
          <h2 className="text-sm font-semibold text-white">Generated Artifacts ({reports.length})</h2>
        </div>
        <div className="divide-y divide-slate-800/80">
          {reports.length === 0 ? (
            <div className="p-6 text-center text-xs text-slate-500">
              No exports generated for this AOI yet.
            </div>
          ) : (
            reports.map((rep) => (
              <div
                key={rep.id}
                className="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5"
              >
                <div>
                  <div className="text-sm font-medium text-white">{rep.title}</div>
                  <div className="mt-0.5 font-mono text-[11px] text-slate-400">
                    Format: {rep.report_format.toUpperCase()} · Created:{" "}
                    {new Date(rep.created_at).toLocaleString()}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() =>
                    api.downloadReportBlob(rep.id, `terrasignal_${rep.id}.${rep.report_format}`)
                  }
                  className="ts-btn-secondary"
                >
                  <Download className="h-4 w-4 text-teal-400" />
                  Download
                </button>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
