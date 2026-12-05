export interface User {
  id: string;
  email: string;
  full_name: string;
  role: string;
  organization: string;
  created_at: string;
}

export interface Project {
  id: string;
  name: string;
  description: string;
  city_or_region: string;
  created_at: string;
  updated_at: string;
}

export interface AOI {
  id: string;
  project_id: string;
  name: string;
  geometry_geojson: GeoJSON.Polygon | GeoJSON.MultiPolygon;
  min_lon: number;
  min_lat: number;
  max_lon: number;
  max_lat: number;
  utm_epsg: number;
  grid_resolution_m: number;
  area_km2: number;
  created_at: string;
}

export interface SystemStatus {
  app_name: string;
  environment: string;
  data_mode: "live_api" | "sample_pilot";
  database_backend: string;
  providers: Record<string, { configured: boolean; docs_url: string }>;
  intervention_types: Record<string, { label: string; feasibility_basis: string }>;
}

export interface RiskBand {
  risk_band: string;
  cell_count: number;
  population_exposed: number;
  population_share_pct: number;
  mean_lst_c: number | null;
}

export interface TemporalTrendPoint {
  observation_date: string;
  season: string;
  lst_mean_c: number | null;
  lst_p90_c: number | null;
  air_temp_mean_c: number | null;
  ndvi_mean: number | null;
  rh_mean_pct: number | null;
  lst_valid_ratio: number;
  cell_count: number;
}

export interface OverviewResponse {
  aoi: AOI;
  has_data: boolean;
  latest_date: string | null;
  available_dates: string[];
  data_origins: string[];
  completeness_pct: number;
  kpis: {
    lst_mean_c?: number;
    lst_max_c?: number;
    air_temp_mean_c?: number;
    ndvi_mean?: number;
    vegetation_coverage_pct?: number;
    total_population?: number;
    mean_heat_exposure_index?: number;
    mean_composite_vulnerability?: number;
    anomalous_cells_latest?: number;
  };
  risk_distribution: RiskBand[];
  temporal_trends: TemporalTrendPoint[];
  model_status: {
    id: string;
    algorithm: string;
    task_type: string;
    validation_strategy: string;
    metrics: Record<string, number | null>;
    baseline_metrics: Record<string, number | null>;
    created_at: string;
  } | null;
}

export interface CellProperties {
  spatial_unit_id: string;
  cell_code: string;
  neighborhood_name: string;
  centroid_lon: number;
  centroid_lat: number;
  area_km2: number;
  observation_date: string;
  season: string;
  data_origin: string;
  lst_celsius: number | null;
  lst_valid_pixel_ratio: number | null;
  air_temp_2m_celsius: number | null;
  relative_humidity_pct: number | null;
  wind_speed_10m_ms: number | null;
  ndvi_mean: number | null;
  vegetation_coverage_pct: number | null;
  population_count: number | null;
  population_density_km2: number | null;
  building_footprint_ratio: number | null;
  road_density_km_km2: number | null;
  green_space_ratio: number | null;
  impervious_proxy_ratio: number | null;
  heat_exposure_index: number | null;
  population_vulnerability_index: number | null;
  environmental_sensitivity_index: number | null;
  adaptation_potential_index: number | null;
  composite_vulnerability_index: number | null;
  cluster_id: number | null;
  is_anomaly: boolean;
  anomaly_score: number | null;
}

export interface MapFeatureCollection {
  type: "FeatureCollection";
  observation_date: string | null;
  total: number;
  features: Array<{
    type: "Feature";
    properties: CellProperties;
    geometry: GeoJSON.Polygon;
  }>;
}

export interface DatasetProvenance {
  id: string;
  aoi_id: string;
  dataset_name: string;
  provider: string;
  source_key: string;
  original_url: string;
  retrieval_timestamp: string;
  spatial_resolution: string;
  temporal_start: string;
  temporal_end: string;
  crs: string;
  units: string;
  license_terms: string;
  data_origin: string;
  file_format: string;
  checksum_sha256: string;
  completeness_pct: number;
  missing_pixel_pct: number;
  processing_history: Array<{ timestamp: string; step: string; details: string }>;
  diagnostics: Record<string, unknown>;
}

export interface ModelVersion {
  id: string;
  aoi_id: string;
  algorithm: string;
  task_type: string;
  target_column: string;
  feature_columns: string[];
  validation_strategy: string;
  metrics: Record<string, number | null>;
  baseline_metrics: Record<string, number | null>;
  shap_summary: Array<{
    feature: string;
    mean_abs_shap: number;
    mean_signed_shap: number;
    direction: string;
  }>;
  limitations: string[];
  training_rows: number;
  validation_rows: number;
  is_active: boolean;
  created_at: string;
}

export interface InterventionScenario {
  id: string;
  aoi_id: string;
  name: string;
  intervention_type: string;
  budget_limit: number | null;
  unit_cost_assumption: number | null;
  weights: Record<string, number>;
  ranked_results: Array<{
    rank: number;
    cell_code: string;
    neighborhood_name: string;
    centroid_lon: number;
    centroid_lat: number;
    priority_score: number;
    heat_exposure_index: number;
    population_vulnerability_index: number;
    vegetation_deficit_score: number;
    feasibility_score: number;
    lst_celsius: number | null;
    population_count: number;
    estimated_cost: number | null;
    selected_within_budget: boolean;
    explanation: string;
  }>;
  methodology_notes: string;
  created_at: string;
}

export interface ProcessingJob {
  id: string;
  aoi_id: string;
  job_type: string;
  status: string;
  progress_pct: number;
  parameters: Record<string, unknown>;
  result_summary: Record<string, unknown>;
  error_message: string;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
}

export interface ReportItem {
  id: string;
  aoi_id: string;
  title: string;
  report_format: string;
  summary_metadata: Record<string, unknown>;
  created_at: string;
}
