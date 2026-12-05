import React, { useEffect, useState } from "react";
import { CheckCircle2, FolderPlus, Play, Upload, XCircle } from "lucide-react";
import { api } from "../api/client";
import { PageHeader } from "../components/PagePrimitives";
import { useWorkspace } from "../context/WorkspaceContext";
import type { ProcessingJob } from "../types";

export function SettingsWorkspacePage() {
  const {
    projects,
    aois,
    activeProjectId,
    activeAoiId,
    setActiveProjectId,
    setActiveAoiId,
    systemStatus,
    refreshWorkspace,
  } = useWorkspace();

  const [projName, setProjName] = useState("");
  const [projCity, setProjCity] = useState("");
  const [projDesc, setProjDesc] = useState("");

  const [aoiName, setAoiName] = useState("Custom Urban Corridor");
  const [aoiResolution, setAoiResolution] = useState(500);
  const [geojsonText, setGeojsonText] = useState(
    JSON.stringify(
      {
        type: "Polygon",
        coordinates: [
          [
            [-3.72, 40.38],
            [-3.68, 40.38],
            [-3.68, 40.42],
            [-3.72, 40.42],
            [-3.72, 40.38],
          ],
        ],
      },
      null,
      2
    )
  );
  const [uploadFile, setUploadFile] = useState<File | null>(null);

  const [startDate, setStartDate] = useState("2024-04-01");
  const [endDate, setEndDate] = useState("2025-08-31");
  const [iso3, setIso3] = useState("ESP");
  const [jobs, setJobs] = useState<ProcessingJob[]>([]);
  const [feedback, setFeedback] = useState<string | null>(null);

  useEffect(() => {
    if (!activeAoiId) return;
    api.listJobs(activeAoiId).then(setJobs).catch(() => {});
  }, [activeAoiId]);

  // Poll queued/running jobs
  useEffect(() => {
    const active = jobs.some((j) => j.status === "queued" || j.status === "running");
    if (!active || !activeAoiId) return;
    const timer = setInterval(() => {
      api.listJobs(activeAoiId).then(setJobs).catch(() => {});
    }, 2000);
    return () => clearInterval(timer);
  }, [jobs, activeAoiId]);

  const handleCreateProject = async (e: React.FormEvent) => {
    e.preventDefault();
    setFeedback(null);
    const created = await api.createProject({
      name: projName,
      city_or_region: projCity,
      description: projDesc,
    });
    setProjName("");
    setProjCity("");
    setProjDesc("");
    await refreshWorkspace();
    setActiveProjectId(created.id);
    setFeedback(`Created project '${created.name}'.`);
  };

  const handleCreateAoi = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeProjectId) return;
    setFeedback(null);
    try {
      let created;
      if (uploadFile) {
        const fd = new FormData();
        fd.append("project_id", activeProjectId);
        fd.append("name", aoiName);
        fd.append("grid_resolution_m", String(aoiResolution));
        fd.append("file", uploadFile);
        created = await api.uploadAoiGeojson(fd);
      } else {
        created = await api.createAoi({
          project_id: activeProjectId,
          name: aoiName,
          geometry_geojson: JSON.parse(geojsonText),
          grid_resolution_m: aoiResolution,
        });
      }
      await refreshWorkspace();
      setActiveAoiId(created.id);
      setUploadFile(null);
      setFeedback(`Registered AOI '${created.name}' (EPSG:${created.utm_epsg}, ${created.area_km2} km²).`);
    } catch (err) {
      setFeedback(err instanceof Error ? err.message : "Failed to register AOI");
    }
  };

  const handleRunIngestion = async () => {
    if (!activeAoiId) return;
    setFeedback(null);
    try {
      const job = await api.triggerIngest(activeAoiId, {
        start_date: startDate,
        end_date: endDate,
        iso3_country: iso3.toUpperCase(),
        pop_year: 2020,
        clustering_method: "kmeans",
        n_clusters: 4,
      });
      setJobs((prev) => [job, ...prev]);
      setFeedback(`Dispatched ingestion job ${job.id.slice(0, 8)}...`);
    } catch (err) {
      setFeedback(err instanceof Error ? err.message : "Failed to start ingestion");
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Settings, Projects & Pipeline Workspace"
        subtitle="Manage projects, register polygon AOIs, dispatch ingestion jobs, and inspect external provider credentials"
      />

      {feedback && (
        <div className="rounded-lg border border-teal-500/40 bg-teal-500/10 p-3 text-xs text-teal-200">
          {feedback}
        </div>
      )}

      {/* Provider Status */}
      <div className="ts-card p-5">
        <h2 className="mb-3 text-sm font-semibold text-white">
          External Data Provider & Runtime Mode Status
        </h2>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
          {Object.entries(systemStatus?.providers || {}).map(([key, info]) => (
            <div key={key} className="rounded-lg border border-slate-800 bg-navy-950 p-3 text-xs">
              <div className="flex items-center justify-between">
                <span className="font-mono font-medium text-slate-200">{key}</span>
                {info.configured ? (
                  <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                ) : (
                  <XCircle className="h-4 w-4 text-amber-400" />
                )}
              </div>
              <div className="mt-1 text-[11px] text-slate-400">
                {info.configured ? "Credentials Ready" : "Requires .env key for live_api"}
              </div>
            </div>
          ))}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        {/* Create Project */}
        <form onSubmit={handleCreateProject} className="ts-card space-y-3 p-5 text-xs">
          <div className="flex items-center gap-2 text-sm font-semibold text-white">
            <FolderPlus className="h-4 w-4 text-teal-400" />
            Projects ({projects.length})
          </div>
          <div className="flex flex-wrap gap-2">
            {projects.map((p) => (
              <button
                key={p.id}
                type="button"
                onClick={() => setActiveProjectId(p.id)}
                className={`rounded-md border px-2.5 py-1 text-xs ${
                  activeProjectId === p.id
                    ? "border-teal-500 bg-teal-500/15 text-white"
                    : "border-slate-800 bg-navy-950 text-slate-400"
                }`}
              >
                {p.name}
              </button>
            ))}
          </div>

          <input
            required
            className="ts-input"
            placeholder="New Project Name"
            value={projName}
            onChange={(e) => setProjName(e.target.value)}
          />
          <input
            className="ts-input"
            placeholder="City / Region (e.g., Seville, Spain)"
            value={projCity}
            onChange={(e) => setProjCity(e.target.value)}
          />
          <input
            className="ts-input"
            placeholder="Research objective summary"
            value={projDesc}
            onChange={(e) => setProjDesc(e.target.value)}
          />
          <button type="submit" className="ts-btn-primary">
            Create Project
          </button>
        </form>

        {/* Register AOI */}
        <form onSubmit={handleCreateAoi} className="ts-card space-y-3 p-5 text-xs">
          <div className="flex items-center gap-2 text-sm font-semibold text-white">
            <Upload className="h-4 w-4 text-teal-400" />
            Register Area of Interest ({aois.length} total)
          </div>
          <div className="grid grid-cols-2 gap-2">
            <input
              required
              className="ts-input"
              value={aoiName}
              onChange={(e) => setAoiName(e.target.value)}
              placeholder="AOI Name"
            />
            <input
              type="number"
              min={100}
              max={2000}
              step={50}
              className="ts-input font-mono"
              value={aoiResolution}
              onChange={(e) => setAoiResolution(parseInt(e.target.value, 10) || 250)}
            />
          </div>
          <div>
            <label className="mb-1 block text-slate-400">
              Upload GeoJSON File (or edit polygon JSON below)
            </label>
            <input
              type="file"
              accept=".geojson,.json"
              onChange={(e) => setUploadFile(e.target.files?.[0] || null)}
              className="block w-full text-xs text-slate-300 file:mr-3 file:rounded-md file:border-0 file:bg-navy-800 file:px-3 file:py-1.5 file:text-xs file:text-teal-300"
            />
          </div>
          <textarea
            rows={4}
            className="ts-input font-mono text-[11px]"
            value={geojsonText}
            onChange={(e) => setGeojsonText(e.target.value)}
          />
          <button type="submit" disabled={!activeProjectId} className="ts-btn-primary">
            Create AOI & Build UTM Grid
          </button>
        </form>
      </div>

      {/* Run Ingestion Job */}
      <div className="ts-card space-y-4 p-5 text-xs">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="flex flex-wrap items-end gap-3">
            <div>
              <label className="mb-1 block text-slate-400">Start Date</label>
              <input
                type="date"
                className="ts-input"
                value={startDate}
                onChange={(e) => setStartDate(e.target.value)}
              />
            </div>
            <div>
              <label className="mb-1 block text-slate-400">End Date</label>
              <input
                type="date"
                className="ts-input"
                value={endDate}
                onChange={(e) => setEndDate(e.target.value)}
              />
            </div>
            <div>
              <label className="mb-1 block text-slate-400">WorldPop ISO3</label>
              <input
                maxLength={3}
                className="ts-input w-24 font-mono uppercase"
                value={iso3}
                onChange={(e) => setIso3(e.target.value)}
              />
            </div>
          </div>
          <button
            type="button"
            disabled={!activeAoiId}
            onClick={handleRunIngestion}
            className="ts-btn-primary"
          >
            <Play className="h-4 w-4" />
            Run Ingestion & Analytics Pipeline
          </button>
        </div>

        {/* Job History */}
        <div className="divide-y divide-slate-800/80 rounded-lg border border-slate-800 bg-navy-950">
          {jobs.length === 0 ? (
            <div className="p-4 text-slate-500">No background processing jobs recorded yet.</div>
          ) : (
            jobs.map((j) => (
              <div key={j.id} className="flex flex-wrap items-center justify-between gap-2 p-3">
                <div>
                  <span className="font-mono text-slate-200">{j.job_type}</span> ·{" "}
                  <span
                    className={`font-semibold ${
                      j.status === "completed"
                        ? "text-emerald-400"
                        : j.status === "failed"
                        ? "text-rose-400"
                        : "text-amber-300"
                    }`}
                  >
                    {j.status.toUpperCase()} ({j.progress_pct}%)
                  </span>
                  {j.error_message && (
                    <div className="mt-1 text-rose-300">{j.error_message}</div>
                  )}
                </div>
                <div className="font-mono text-[11px] text-slate-400">
                  {new Date(j.created_at).toLocaleString()}
                </div>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
