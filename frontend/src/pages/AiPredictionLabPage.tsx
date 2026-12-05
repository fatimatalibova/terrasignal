import { useEffect, useState } from "react";
import { Play } from "lucide-react";
import { api } from "../api/client";
import { EChartBox } from "../components/EChartBox";
import { EmptyAoiState, PageHeader, ScientificNotice } from "../components/PagePrimitives";
import { useWorkspace } from "../context/WorkspaceContext";
import type { ModelVersion } from "../types";

export function AiPredictionLabPage() {
  const { activeAoiId } = useWorkspace();
  const [models, setModels] = useState<ModelVersion[]>([]);
  const [selectedModel, setSelectedModel] = useState<ModelVersion | null>(null);
  const [predictions, setPredictions] = useState<Array<Record<string, any>>>([]);
  const [algorithm, setAlgorithm] = useState<"random_forest" | "lightgbm" | "xgboost">(
    "random_forest"
  );
  const [taskType, setTaskType] = useState<"regression" | "classification">("regression");
  const [training, setTraining] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadModels = async (aoiId: string) => {
    const list = await api.listModels(aoiId);
    setModels(list);
    if (list.length > 0) {
      setSelectedModel(list[0]);
      const res = await api.getModelPredictions(list[0].id);
      setPredictions(res.predictions);
    } else {
      setSelectedModel(null);
      setPredictions([]);
    }
  };

  useEffect(() => {
    if (!activeAoiId) return;
    loadModels(activeAoiId).catch((e) => setError(e.message));
  }, [activeAoiId]);

  const handleTrain = async () => {
    if (!activeAoiId) return;
    setTraining(true);
    setError(null);
    try {
      const mv = await api.trainModel(activeAoiId, {
        algorithm,
        task_type: taskType,
        target_column: "lst_celsius",
      });
      await loadModels(activeAoiId);
      setSelectedModel(mv);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Training failed");
    } finally {
      setTraining(false);
    }
  };

  const handleSelectModel = async (mv: ModelVersion) => {
    setSelectedModel(mv);
    const res = await api.getModelPredictions(mv.id);
    setPredictions(res.predictions);
  };

  if (!activeAoiId) {
    return <EmptyAoiState message="Select an AOI to train and validate spatial-temporal ML models." />;
  }

  const shapTop = (selectedModel?.shap_summary || []).slice(0, 10).reverse();
  const shapOption = {
    backgroundColor: "transparent",
    tooltip: { trigger: "axis" as const },
    grid: { left: 165, right: 25, top: 18, bottom: 32 },
    xAxis: {
      type: "value" as const,
      name: "Mean |SHAP| impact",
      nameTextStyle: { color: "#94a3b8" },
      axisLabel: { color: "#94a3b8" },
      splitLine: { lineStyle: { color: "#1e293b" } },
    },
    yAxis: {
      type: "category" as const,
      data: shapTop.map((s) => s.feature),
      axisLabel: { color: "#e2e8f0", fontSize: 11 },
    },
    series: [
      {
        type: "bar" as const,
        data: shapTop.map((s) => ({
          value: s.mean_abs_shap,
          itemStyle: { color: s.direction === "increases_heat" ? "#f59e0b" : "#14b8a6" },
        })),
      },
    ],
  };

  const predScatterOption = {
    backgroundColor: "transparent",
    tooltip: {
      trigger: "item" as const,
      formatter: (p: any) =>
        `${p.data[2]}<br/>Observed: ${p.data[0]}<br/>Predicted: ${p.data[1]}`,
    },
    grid: { left: 52, right: 20, top: 24, bottom: 40 },
    xAxis: {
      name: selectedModel?.task_type === "regression" ? "Observed LST (°C)" : "Actual High-Heat Class",
      nameLocation: "middle" as const,
      nameGap: 24,
      nameTextStyle: { color: "#94a3b8" },
      axisLabel: { color: "#94a3b8" },
      splitLine: { lineStyle: { color: "#1e293b" } },
    },
    yAxis: {
      name: selectedModel?.task_type === "regression" ? "Predicted LST (°C)" : "Predicted Prob.",
      nameTextStyle: { color: "#94a3b8" },
      axisLabel: { color: "#94a3b8" },
      splitLine: { lineStyle: { color: "#1e293b" } },
    },
    series: [
      {
        type: "scatter" as const,
        symbolSize: 8,
        data: predictions.map((p) => [p.observed_value, p.predicted_value, p.cell_code]),
        itemStyle: { color: "#2dd4bf", opacity: 0.8 },
      },
    ],
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="AI Prediction & Explainability Lab"
        subtitle="Spatial-block CV + chronological holdout · Benchmarked against Persistence & Ridge baselines"
      />

      {error && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-200">
          {error}
        </div>
      )}

      {/* Training Controls */}
      <div className="ts-card flex flex-wrap items-end gap-4 p-4">
        <div>
          <label className="mb-1 block text-xs font-medium text-slate-300">Algorithm</label>
          <select
            value={algorithm}
            onChange={(e) => setAlgorithm(e.target.value as any)}
            className="ts-input w-48"
          >
            <option value="random_forest">Random Forest</option>
            <option value="lightgbm">LightGBM</option>
            <option value="xgboost">XGBoost</option>
          </select>
        </div>

        <div>
          <label className="mb-1 block text-xs font-medium text-slate-300">Modeling Task</label>
          <select
            value={taskType}
            onChange={(e) => setTaskType(e.target.value as any)}
            className="ts-input w-56"
          >
            <option value="regression">LST Regression (°C)</option>
            <option value="classification">High-Heat P80 Classification</option>
          </select>
        </div>

        <button type="button" onClick={handleTrain} disabled={training} className="ts-btn-primary">
          <Play className="h-4 w-4" />
          {training ? "Training & Computing SHAP..." : "Train & Validate Model"}
        </button>
      </div>

      {selectedModel ? (
        <>
          <ScientificNotice
            title="Scope & Validation Integrity"
            variant="warning"
            body={selectedModel.limitations.join(" ")}
          />

          {/* Metrics Comparison */}
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <div className="ts-card p-5">
              <h2 className="text-sm font-semibold text-white">
                Model Performance ({selectedModel.algorithm} · {selectedModel.task_type})
              </h2>
              <p className="mt-0.5 text-xs text-slate-400">{selectedModel.validation_strategy}</p>
              <div className="mt-4 grid grid-cols-2 gap-3 font-mono text-xs">
                {Object.entries(selectedModel.metrics).map(([k, v]) => (
                  <div key={k} className="rounded-lg border border-slate-800 bg-navy-950 p-2.5">
                    <div className="text-[10px] uppercase text-slate-400">{k}</div>
                    <div className="mt-0.5 text-sm font-semibold text-teal-300">
                      {v !== null ? String(v) : "N/A"}
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div className="ts-card p-5">
              <h2 className="text-sm font-semibold text-white">Baseline Benchmarks (Holdout Set)</h2>
              <p className="mt-0.5 text-xs text-slate-400">
                Train rows: {selectedModel.training_rows} · Validation rows:{" "}
                {selectedModel.validation_rows}
              </p>
              <div className="mt-4 grid grid-cols-2 gap-3 font-mono text-xs">
                {Object.entries(selectedModel.baseline_metrics).map(([k, v]) => (
                  <div key={k} className="rounded-lg border border-slate-800 bg-navy-950 p-2.5">
                    <div className="text-[10px] uppercase text-slate-400">{k}</div>
                    <div className="mt-0.5 text-sm font-semibold text-slate-200">
                      {v !== null ? String(v) : "N/A"}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>

          {/* SHAP & Residual Plots */}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <div className="ts-card p-5">
              <h2 className="text-sm font-semibold text-white">
                SHAP Global Feature Attributions
              </h2>
              <p className="mb-2 text-xs text-slate-400">
                Amber = increases predicted heat; Teal = decreases predicted heat.
              </p>
              <EChartBox option={shapOption} height={320} />
            </div>

            <div className="ts-card p-5">
              <h2 className="text-sm font-semibold text-white">
                Holdout Observed vs. Predicted Values
              </h2>
              <p className="mb-2 text-xs text-slate-400">
                Evaluated strictly on held-out spatial/temporal slice (no training leakage).
              </p>
              <EChartBox option={predScatterOption} height={320} />
            </div>
          </div>

          {/* Saved Model Versions */}
          <div className="ts-card p-5">
            <h2 className="mb-3 text-sm font-semibold text-white">Model Registry</h2>
            <div className="flex flex-wrap gap-2">
              {models.map((m) => (
                <button
                  key={m.id}
                  type="button"
                  onClick={() => handleSelectModel(m)}
                  className={`rounded-lg border px-3 py-2 text-left text-xs transition ${
                    selectedModel.id === m.id
                      ? "border-teal-500 bg-teal-500/15 text-white"
                      : "border-slate-800 bg-navy-950 text-slate-400 hover:text-slate-200"
                  }`}
                >
                  <div className="font-mono font-semibold">
                    {m.algorithm} ({m.task_type})
                  </div>
                  <div className="text-[10px] opacity-80">
                    {new Date(m.created_at).toLocaleString()}
                  </div>
                </button>
              ))}
            </div>
          </div>
        </>
      ) : (
        <EmptyAoiState message="No trained models exist for this AOI yet. Select an algorithm above to train and benchmark." />
      )}
    </div>
  );
}
