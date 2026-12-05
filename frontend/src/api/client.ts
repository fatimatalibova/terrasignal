import type {
  AOI,
  DatasetProvenance,
  InterventionScenario,
  MapFeatureCollection,
  ModelVersion,
  OverviewResponse,
  ProcessingJob,
  Project,
  ReportItem,
  SystemStatus,
  User,
} from "../types";

const BASE_URL = import.meta.env.VITE_API_BASE_URL || "/api/v1";

export class ApiError extends Error {
  status: number;
  payload: unknown;
  constructor(status: number, message: string, payload?: unknown) {
    super(message);
    this.status = status;
    this.payload = payload;
  }
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = localStorage.getItem("terrasignal_token");
  const headers = new Headers(options.headers);
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (!(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const resp = await fetch(`${BASE_URL}${path}`, { ...options, headers });
  if (resp.status === 204) {
    return undefined as T;
  }
  const text = await resp.text();
  const data = text ? JSON.parse(text) : null;
  if (!resp.ok) {
    const detail = data?.detail || data?.instructions || data?.error || resp.statusText;
    throw new ApiError(resp.status, typeof detail === "string" ? detail : JSON.stringify(detail), data);
  }
  return data as T;
}

export const api = {
  getSystemStatus: () => request<SystemStatus>("/system/status"),
  login: (email: string, password: string) =>
    request<{ access_token: string; user: User }>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  register: (payload: { email: string; full_name: string; password: string; organization: string }) =>
    request<{ access_token: string; user: User }>("/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  me: () => request<User>("/auth/me"),

  listProjects: () => request<Project[]>("/projects"),
  createProject: (payload: { name: string; description: string; city_or_region: string }) =>
    request<Project>("/projects", { method: "POST", body: JSON.stringify(payload) }),
  deleteProject: (projectId: string) =>
    request<void>(`/projects/${projectId}`, { method: "DELETE" }),

  listAois: (projectId?: string) =>
    request<AOI[]>(projectId ? `/aois?project_id=${encodeURIComponent(projectId)}` : "/aois"),
  createAoi: (payload: {
    project_id: string;
    name: string;
    geometry_geojson: GeoJSON.Polygon | GeoJSON.MultiPolygon;
    grid_resolution_m: number;
  }) => request<AOI>("/aois", { method: "POST", body: JSON.stringify(payload) }),
  uploadAoiGeojson: (formData: FormData) =>
    request<AOI>("/aois/upload-geojson", { method: "POST", body: formData }),

  triggerIngest: (
    aoiId: string,
    payload: {
      start_date: string;
      end_date: string;
      iso3_country: string;
      pop_year: number;
      clustering_method: "kmeans" | "dbscan";
      n_clusters: number;
    }
  ) => request<ProcessingJob>(`/aois/${aoiId}/ingest`, { method: "POST", body: JSON.stringify(payload) }),
  listJobs: (aoiId: string) => request<ProcessingJob[]>(`/aois/${aoiId}/jobs`),
  getJob: (jobId: string) => request<ProcessingJob>(`/jobs/${jobId}`),
  listDatasets: (aoiId: string) => request<DatasetProvenance[]>(`/aois/${aoiId}/datasets`),

  getOverview: (aoiId: string) => request<OverviewResponse>(`/aois/${aoiId}/overview`),
  getMapFeatures: (aoiId: string, params?: { observation_date?: string; only_anomalies?: boolean }) => {
    const qs = new URLSearchParams();
    if (params?.observation_date) qs.set("observation_date", params.observation_date);
    if (params?.only_anomalies) qs.set("only_anomalies", "true");
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<MapFeatureCollection>(`/aois/${aoiId}/map-features${suffix}`);
  },
  getEda: (aoiId: string) => request<Record<string, any>>(`/aois/${aoiId}/eda`),

  recomputeVulnerability: (
    aoiId: string,
    weights: {
      heat_exposure: number;
      population_vulnerability: number;
      environmental_sensitivity: number;
    }
  ) =>
    request<{ applied_weights: Record<string, number>; sensitivity: Record<string, any> }>(
      `/aois/${aoiId}/vulnerability/recompute`,
      { method: "POST", body: JSON.stringify(weights) }
    ),
  getSensitivity: (aoiId: string) =>
    request<Record<string, any>>(`/aois/${aoiId}/vulnerability/sensitivity`),

  trainModel: (
    aoiId: string,
    payload: {
      algorithm: "random_forest" | "lightgbm" | "xgboost";
      task_type: "regression" | "classification";
      target_column: "lst_celsius";
    }
  ) => request<ModelVersion>(`/aois/${aoiId}/ml/train`, { method: "POST", body: JSON.stringify(payload) }),
  listModels: (aoiId: string) => request<ModelVersion[]>(`/aois/${aoiId}/ml/models`),
  getModelPredictions: (modelId: string) =>
    request<{ model: ModelVersion; predictions: Array<Record<string, any>> }>(
      `/ml/models/${modelId}/predictions`
    ),

  optimizeInterventions: (
    aoiId: string,
    payload: {
      name: string;
      intervention_type: string;
      heat_exposure_weight: number;
      population_exposure_weight: number;
      vegetation_deficit_weight: number;
      feasibility_weight: number;
      budget_limit?: number | null;
      unit_cost_assumption?: number | null;
      top_n: number;
    }
  ) =>
    request<InterventionScenario>(`/aois/${aoiId}/interventions/optimize`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listScenarios: (aoiId: string) =>
    request<InterventionScenario[]>(`/aois/${aoiId}/interventions/scenarios`),

  generateReport: (aoiId: string, payload: { title: string; report_format: string }) =>
    request<ReportItem>(`/aois/${aoiId}/reports/generate`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listReports: (aoiId: string) => request<ReportItem[]>(`/aois/${aoiId}/reports`),
  downloadReportBlob: async (reportId: string, filename: string) => {
    const token = localStorage.getItem("terrasignal_token");
    const resp = await fetch(`${BASE_URL}/reports/${reportId}/download`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!resp.ok) throw new Error("Failed to download report");
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  },
};
