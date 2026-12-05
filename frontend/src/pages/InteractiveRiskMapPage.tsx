import { useEffect, useMemo, useRef, useState } from "react";
import maplibregl from "maplibre-gl";
import { Crosshair, Filter, Layers, Search } from "lucide-react";
import { api } from "../api/client";
import { EmptyAoiState, PageHeader } from "../components/PagePrimitives";
import { useWorkspace } from "../context/WorkspaceContext";
import type { CellProperties, MapFeatureCollection } from "../types";

type LayerMetricKey =
  | "lst_celsius"
  | "air_temp_2m_celsius"
  | "ndvi_mean"
  | "heat_exposure_index"
  | "population_vulnerability_index"
  | "environmental_sensitivity_index"
  | "adaptation_potential_index"
  | "composite_vulnerability_index"
  | "cluster_id";

const LAYER_CONFIG: Record<
  LayerMetricKey,
  { label: string; unit: string; source: string; stops: Array<[number, string]> }
> = {
  lst_celsius: {
    label: "Land Surface Temperature (LST)",
    unit: "°C",
    source: "USGS Landsat C2 L2",
    stops: [
      [15, "#1e3a8a"],
      [28, "#0d9488"],
      [36, "#f59e0b"],
      [44, "#dc2626"],
      [52, "#7f1d1d"],
    ],
  },
  air_temp_2m_celsius: {
    label: "Near-Surface 2m Air Temp",
    unit: "°C",
    source: "Copernicus ERA5-Land",
    stops: [
      [8, "#1e3a8a"],
      [18, "#0d9488"],
      [27, "#f59e0b"],
      [35, "#dc2626"],
    ],
  },
  ndvi_mean: {
    label: "Vegetation Index (NDVI)",
    unit: "index (-1 to +1)",
    source: "Sentinel-2 L2A",
    stops: [
      [0.05, "#7f1d1d"],
      [0.2, "#f59e0b"],
      [0.35, "#0d9488"],
      [0.55, "#10b981"],
    ],
  },
  heat_exposure_index: {
    label: "Heat Exposure Index",
    unit: "0–1 normalized",
    source: "TerraSignal Composite",
    stops: [
      [0.15, "#0f172a"],
      [0.4, "#0d9488"],
      [0.65, "#f59e0b"],
      [0.85, "#ef4444"],
    ],
  },
  population_vulnerability_index: {
    label: "Population Vulnerability Index",
    unit: "0–1 normalized",
    source: "WorldPop + OSM",
    stops: [
      [0.15, "#0f172a"],
      [0.4, "#0284c7"],
      [0.65, "#f59e0b"],
      [0.85, "#ef4444"],
    ],
  },
  environmental_sensitivity_index: {
    label: "Environmental Sensitivity Index",
    unit: "0–1 normalized",
    source: "Sentinel-2 + OSM",
    stops: [
      [0.15, "#064e3b"],
      [0.4, "#0d9488"],
      [0.65, "#f59e0b"],
      [0.85, "#dc2626"],
    ],
  },
  adaptation_potential_index: {
    label: "Adaptation Potential Index",
    unit: "0–1 normalized",
    source: "TerraSignal MCDA Basis",
    stops: [
      [0.2, "#1e293b"],
      [0.45, "#0d9488"],
      [0.65, "#2dd4bf"],
      [0.85, "#f59e0b"],
    ],
  },
  composite_vulnerability_index: {
    label: "Composite Heat Vulnerability",
    unit: "0–1 weighted",
    source: "TerraSignal Configurable",
    stops: [
      [0.2, "#0f172a"],
      [0.45, "#0d9488"],
      [0.65, "#f59e0b"],
      [0.82, "#ef4444"],
    ],
  },
  cluster_id: {
    label: "Spatial Regime Cluster",
    unit: "cluster ID",
    source: "K-Means / DBSCAN",
    stops: [
      [0, "#14b8a6"],
      [1, "#3b82f6"],
      [2, "#f59e0b"],
      [3, "#ef4444"],
    ],
  },
};

export function InteractiveRiskMapPage() {
  const { activeAoiId, activeAoi, activeProjectId, refreshWorkspace } = useWorkspace();
  const mapContainerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);

  const [availableDates, setAvailableDates] = useState<string[]>([]);
  const [selectedDate, setSelectedDate] = useState<string>("");
  const [layer, setLayer] = useState<LayerMetricKey>("lst_celsius");
  const [onlyAnomalies, setOnlyAnomalies] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [geoJson, setGeoJson] = useState<MapFeatureCollection | null>(null);
  const [selectedCell, setSelectedCell] = useState<CellProperties | null>(null);
  const [bboxDrawMode, setBboxDrawMode] = useState(false);
  const [newAoiStatus, setNewAoiStatus] = useState<string | null>(null);

  useEffect(() => {
    if (!activeAoiId) return;
    api.getOverview(activeAoiId).then((ov) => {
      setAvailableDates(ov.available_dates || []);
      if (ov.latest_date) setSelectedDate(ov.latest_date);
    });
  }, [activeAoiId]);

  useEffect(() => {
    if (!activeAoiId) return;
    api
      .getMapFeatures(activeAoiId, {
        observation_date: selectedDate || undefined,
        only_anomalies: onlyAnomalies,
      })
      .then((fc) => {
        setGeoJson(fc);
        if (fc.features.length > 0 && !selectedCell) {
          setSelectedCell(fc.features[0].properties);
        }
      });
  }, [activeAoiId, selectedDate, onlyAnomalies]);

  // Initialize MapLibre GL JS instance
  useEffect(() => {
    if (!mapContainerRef.current || !activeAoi) return;
    const centerLon = (activeAoi.min_lon + activeAoi.max_lon) / 2;
    const centerLat = (activeAoi.min_lat + activeAoi.max_lat) / 2;

    const map = new maplibregl.Map({
      container: mapContainerRef.current,
      style: {
        version: 8,
        sources: {
          "carto-dark": {
            type: "raster",
            tiles: ["https://a.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}.png"],
            tileSize: 256,
            attribution: "© OpenStreetMap contributors © CARTO",
          },
        },
        layers: [
          {
            id: "carto-dark-layer",
            type: "raster",
            source: "carto-dark",
            minzoom: 0,
            maxzoom: 19,
          },
        ],
      },
      center: [centerLon, centerLat],
      zoom: 12.2,
    });

    map.addControl(new maplibregl.NavigationControl(), "top-right");
    mapRef.current = map;

    return () => {
      map.remove();
      mapRef.current = null;
    };
  }, [activeAoi?.id]);

  // Update GeoJSON choropleth source & fill-color expression
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !geoJson) return;

    const cfg = LAYER_CONFIG[layer];
    const colorExpr: any = ["interpolate", ["linear"], ["coalesce", ["get", layer], 0]];
    cfg.stops.forEach(([val, col]) => {
      colorExpr.push(val, col);
    });

    const applyLayers = () => {
      if (map.getSource("risk-cells")) {
        (map.getSource("risk-cells") as maplibregl.GeoJSONSource).setData(geoJson as any);
        map.setPaintProperty("risk-fill", "fill-color", colorExpr);
      } else {
        map.addSource("risk-cells", { type: "geojson", data: geoJson as any });
        map.addLayer({
          id: "risk-fill",
          type: "fill",
          source: "risk-cells",
          paint: {
            "fill-color": colorExpr,
            "fill-opacity": 0.72,
          },
        });
        map.addLayer({
          id: "risk-outline",
          type: "line",
          source: "risk-cells",
          paint: {
            "line-color": [
              "case",
              ["boolean", ["get", "is_anomaly"], false],
              "#f43f5e",
              "#1e293b",
            ],
            "line-width": ["case", ["boolean", ["get", "is_anomaly"], false], 1.8, 0.7],
          },
        });

        map.on("click", "risk-fill", (e) => {
          const feat = e.features?.[0];
          if (feat?.properties) {
            setSelectedCell(feat.properties as unknown as CellProperties);
          }
        });
        map.on("mouseenter", "risk-fill", () => {
          map.getCanvas().style.cursor = "pointer";
        });
        map.on("mouseleave", "risk-fill", () => {
          map.getCanvas().style.cursor = "";
        });
      }
    };

    if (map.isStyleLoaded()) {
      applyLayers();
    } else {
      map.once("load", applyLayers);
    }
  }, [geoJson, layer]);

  const handleCellOrLocationSearch = async () => {
    const q = searchQuery.trim().toLowerCase();
    if (!q || !geoJson) return;
    const match = geoJson.features.find(
      (f) =>
        f.properties.cell_code.toLowerCase().includes(q) ||
        f.properties.neighborhood_name.toLowerCase().includes(q)
    );
    if (match) {
      setSelectedCell(match.properties);
      mapRef.current?.flyTo({
        center: [match.properties.centroid_lon, match.properties.centroid_lat],
        zoom: 14,
      });
      return;
    }
    // Geographic search via Nominatim if not matching local cell code
    try {
      const res = await fetch(
        `https://nominatim.openstreetmap.org/search?format=json&limit=1&q=${encodeURIComponent(
          searchQuery
        )}`
      );
      const items = await res.json();
      if (items?.[0]) {
        mapRef.current?.flyTo({
          center: [parseFloat(items[0].lon), parseFloat(items[0].lat)],
          zoom: 12.5,
        });
      }
    } catch {
      // ignore offline geocoding error
    }
  };

  const handleCreateViewportAoi = async () => {
    if (!mapRef.current || !activeProjectId) return;
    const bounds = mapRef.current.getBounds();
    const w = bounds.getWest();
    const s = bounds.getSouth();
    const e = bounds.getEast();
    const n = bounds.getNorth();
    try {
      setNewAoiStatus("Creating grid from current map extent...");
      await api.createAoi({
        project_id: activeProjectId,
        name: `Map Selection (${s.toFixed(3)}, ${w.toFixed(3)})`,
        grid_resolution_m: 500,
        geometry_geojson: {
          type: "Polygon",
          coordinates: [
            [
              [w, s],
              [e, s],
              [e, n],
              [w, n],
              [w, s],
            ],
          ],
        },
      });
      await refreshWorkspace();
      setNewAoiStatus("AOI created. Trigger ingestion in Settings & Workspace.");
      setBboxDrawMode(false);
    } catch (err) {
      setNewAoiStatus(err instanceof Error ? err.message : "Failed to create AOI");
    }
  };

  const currentCfg = useMemo(() => LAYER_CONFIG[layer], [layer]);

  if (!activeAoiId) {
    return <EmptyAoiState message="Select an Area of Interest to launch the interactive risk map." />;
  }

  return (
    <div className="space-y-4">
      <PageHeader
        title="Interactive Geospatial Risk Map"
        subtitle={`Layer: ${currentCfg.label} (${currentCfg.unit}) · Source: ${currentCfg.source} · Date: ${selectedDate || "Latest"}`}
        actions={
          <button
            type="button"
            onClick={() => setBboxDrawMode((v) => !v)}
            className="ts-btn-secondary"
          >
            <Crosshair className="h-4 w-4 text-teal-400" />
            {bboxDrawMode ? "Cancel Extent Selection" : "Create AOI from Viewport"}
          </button>
        }
      />

      {bboxDrawMode && (
        <div className="ts-card flex flex-wrap items-center justify-between gap-3 border-teal-500/40 p-3 text-xs">
          <span className="text-slate-200">
            Pan and zoom the map to frame your target urban polygon (max 1.0° x 1.0°), then capture.
          </span>
          <div className="flex items-center gap-2">
            {newAoiStatus && <span className="text-teal-300">{newAoiStatus}</span>}
            <button type="button" onClick={handleCreateViewportAoi} className="ts-btn-primary">
              Capture Current Bounding Polygon
            </button>
          </div>
        </div>
      )}

      {/* Map Controls */}
      <div className="ts-card flex flex-wrap items-center gap-3 p-3">
        <div className="flex items-center gap-2">
          <Layers className="h-4 w-4 text-teal-400" />
          <select
            value={layer}
            onChange={(e) => setLayer(e.target.value as LayerMetricKey)}
            className="rounded-md border border-slate-700 bg-navy-950 px-2.5 py-1.5 text-xs text-slate-100"
          >
            {Object.entries(LAYER_CONFIG).map(([k, v]) => (
              <option key={k} value={k}>
                {v.label}
              </option>
            ))}
          </select>
        </div>

        <div className="flex items-center gap-2">
          <Filter className="h-4 w-4 text-slate-400" />
          <select
            value={selectedDate}
            onChange={(e) => setSelectedDate(e.target.value)}
            className="rounded-md border border-slate-700 bg-navy-950 px-2.5 py-1.5 text-xs text-slate-100"
          >
            {availableDates.map((d) => (
              <option key={d} value={d}>
                {d}
              </option>
            ))}
          </select>
        </div>

        <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-300">
          <input
            type="checkbox"
            checked={onlyAnomalies}
            onChange={(e) => setOnlyAnomalies(e.target.checked)}
            className="rounded border-slate-700 bg-navy-950 text-teal-500"
          />
          Highlight Isolation Forest Anomalies Only
        </label>

        <div className="ml-auto flex items-center gap-2">
          <input
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && handleCellOrLocationSearch()}
            placeholder="Search cell (R04_C05), district, or city..."
            className="w-56 rounded-md border border-slate-700 bg-navy-950 px-2.5 py-1.5 text-xs text-slate-100 placeholder-slate-500 focus:border-teal-500 focus:outline-none"
          />
          <button type="button" onClick={handleCellOrLocationSearch} className="ts-btn-secondary py-1.5">
            <Search className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {/* Map + Feature Inspector */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <div className="relative overflow-hidden rounded-xl border border-slate-800 bg-navy-900 lg:col-span-2">
          <div ref={mapContainerRef} className="h-[540px] w-full" />
          {/* Legend */}
          <div className="absolute bottom-4 left-4 rounded-lg border border-slate-700/80 bg-navy-950/90 p-3 text-xs backdrop-blur-md">
            <div className="font-semibold text-white">{currentCfg.label}</div>
            <div className="mb-2 text-[10px] text-slate-400">
              Units: {currentCfg.unit} · {currentCfg.source}
            </div>
            <div className="flex items-center gap-1.5">
              {currentCfg.stops.map(([val, col]) => (
                <div key={val} className="flex flex-col items-center">
                  <span className="h-2.5 w-7 rounded-sm" style={{ backgroundColor: col }} />
                  <span className="mt-1 font-mono text-[10px] text-slate-300">{val}</span>
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* Location Details Panel */}
        <div className="ts-card flex flex-col p-4">
          <h2 className="text-sm font-semibold text-white">Spatial Cell Telemetry</h2>
          <p className="mt-0.5 text-xs text-slate-400">
            Click any grid cell on the map to inspect physical and vulnerability drivers.
          </p>

          {selectedCell ? (
            <div className="mt-4 space-y-3 text-xs">
              <div className="rounded-lg border border-slate-800 bg-navy-950 p-3">
                <div className="flex items-center justify-between">
                  <span className="font-mono text-sm font-semibold text-teal-300">
                    {selectedCell.cell_code}
                  </span>
                  {selectedCell.is_anomaly && (
                    <span className="rounded bg-rose-500/20 px-2 py-0.5 text-[10px] font-medium text-rose-300">
                      Thermal Anomaly
                    </span>
                  )}
                </div>
                <div className="mt-1 text-slate-300">{selectedCell.neighborhood_name}</div>
                <div className="mt-1 font-mono text-[11px] text-slate-500">
                  {selectedCell.centroid_lat.toFixed(4)}°N, {selectedCell.centroid_lon.toFixed(4)}°E ·{" "}
                  {selectedCell.observation_date}
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2">
                <MetricRow label="LST (Skin)" value={`${selectedCell.lst_celsius ?? "—"} °C`} />
                <MetricRow
                  label="2m Air Temp"
                  value={`${selectedCell.air_temp_2m_celsius ?? "—"} °C`}
                />
                <MetricRow label="NDVI" value={`${selectedCell.ndvi_mean ?? "—"}`} />
                <MetricRow
                  label="Population"
                  value={`${Math.round(selectedCell.population_count ?? 0).toLocaleString()}`}
                />
                <MetricRow
                  label="Building Ratio"
                  value={`${((selectedCell.building_footprint_ratio ?? 0) * 100).toFixed(1)}%`}
                />
                <MetricRow
                  label="Green Space"
                  value={`${((selectedCell.green_space_ratio ?? 0) * 100).toFixed(1)}%`}
                />
              </div>

              <div className="border-t border-slate-800 pt-3">
                <div className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                  Decomposed Risk Indices (0–1)
                </div>
                <IndexBar label="Heat Exposure" val={selectedCell.heat_exposure_index ?? 0} color="bg-amber-500" />
                <IndexBar
                  label="Population Vulnerability"
                  val={selectedCell.population_vulnerability_index ?? 0}
                  color="bg-rose-500"
                />
                <IndexBar
                  label="Environmental Sensitivity"
                  val={selectedCell.environmental_sensitivity_index ?? 0}
                  color="bg-teal-500"
                />
                <IndexBar
                  label="Adaptation Potential"
                  val={selectedCell.adaptation_potential_index ?? 0}
                  color="bg-cyan-400"
                />
              </div>
            </div>
          ) : (
            <div className="mt-8 text-center text-xs text-slate-500">No cell selected</div>
          )}
        </div>
      </div>
    </div>
  );
}

function MetricRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg border border-slate-800/80 bg-navy-950/60 p-2">
      <div className="text-[10px] text-slate-400">{label}</div>
      <div className="mt-0.5 font-mono text-xs font-semibold text-white">{value}</div>
    </div>
  );
}

function IndexBar({ label, val, color }: { label: string; val: number; color: string }) {
  const pct = Math.round(Math.max(0, Math.min(1, val)) * 100);
  return (
    <div className="mb-2">
      <div className="flex justify-between text-[11px]">
        <span className="text-slate-300">{label}</span>
        <span className="font-mono text-slate-200">{val.toFixed(3)}</span>
      </div>
      <div className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
        <div className={`h-full ${color}`} style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}
