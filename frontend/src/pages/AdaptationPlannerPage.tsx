import { useEffect, useState } from "react";
import { TreePine } from "lucide-react";
import { api } from "../api/client";
import { EmptyAoiState, PageHeader, ScientificNotice } from "../components/PagePrimitives";
import { useWorkspace } from "../context/WorkspaceContext";
import type { InterventionScenario } from "../types";

export function AdaptationPlannerPage() {
  const { activeAoiId, systemStatus } = useWorkspace();
  const [scenarios, setScenarios] = useState<InterventionScenario[]>([]);
  const [activeScenario, setActiveScenario] = useState<InterventionScenario | null>(null);

  const [name, setName] = useState("Summer Priority Intervention");
  const [interventionType, setInterventionType] = useState("urban_tree_planting");
  const [wHeat, setWHeat] = useState(0.35);
  const [wPop, setWPop] = useState(0.3);
  const [wVeg, setWVeg] = useState(0.2);
  const [wFeas, setWFeas] = useState(0.15);
  const [budget, setBudget] = useState<string>("500000");
  const [unitCost, setUnitCost] = useState<string>("42000");
  const [running, setRunning] = useState(false);

  useEffect(() => {
    if (!activeAoiId) return;
    api.listScenarios(activeAoiId).then((list) => {
      setScenarios(list);
      setActiveScenario(list[0] ?? null);
    });
  }, [activeAoiId]);

  const handleRun = async () => {
    if (!activeAoiId) return;
    setRunning(true);
    try {
      const created = await api.optimizeInterventions(activeAoiId, {
        name,
        intervention_type: interventionType,
        heat_exposure_weight: wHeat,
        population_exposure_weight: wPop,
        vegetation_deficit_weight: wVeg,
        feasibility_weight: wFeas,
        budget_limit: budget ? parseFloat(budget) : null,
        unit_cost_assumption: unitCost ? parseFloat(unitCost) : null,
        top_n: 20,
      });
      setScenarios((prev) => [created, ...prev]);
      setActiveScenario(created);
    } finally {
      setRunning(false);
    }
  };

  if (!activeAoiId) {
    return <EmptyAoiState message="Select an AOI to plan and compare urban adaptation interventions." />;
  }

  const interventions = systemStatus?.intervention_types || {
    urban_tree_planting: { label: "Urban Tree Planting", feasibility_basis: "" },
    green_corridors: { label: "Green Corridors", feasibility_basis: "" },
    park_development: { label: "Park Development", feasibility_basis: "" },
    shaded_public_spaces: { label: "Shaded Public Spaces", feasibility_basis: "" },
    cool_surfaces: { label: "Cool-Surface Interventions", feasibility_basis: "" },
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Climate Adaptation Scenario Planner"
        subtitle="Multi-criteria spatial prioritization under configurable weights and budget constraints"
      />

      <ScientificNotice
        title="Decision Support & Causal Discipline"
        variant="warning"
        body="TerraSignal ranks candidate cells using observable exposure, population need, vegetation deficit, and physical feasibility. Exact °C cooling or financial savings are NOT claimed without validated post-intervention empirical studies."
      />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        {/* Configuration Form */}
        <div className="ts-card space-y-4 p-5">
          <div className="flex items-center gap-2 text-sm font-semibold text-white">
            <TreePine className="h-4 w-4 text-teal-400" />
            Configure Adaptation Scenario
          </div>

          <div className="space-y-3 text-xs">
            <div>
              <label className="mb-1 block text-slate-300">Scenario Name</label>
              <input className="ts-input" value={name} onChange={(e) => setName(e.target.value)} />
            </div>

            <div>
              <label className="mb-1 block text-slate-300">Intervention Type</label>
              <select
                className="ts-input"
                value={interventionType}
                onChange={(e) => setInterventionType(e.target.value)}
              >
                {Object.entries(interventions).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v.label}
                  </option>
                ))}
              </select>
            </div>

            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="mb-1 block text-slate-300">Budget Limit (optional)</label>
                <input
                  type="number"
                  className="ts-input"
                  value={budget}
                  onChange={(e) => setBudget(e.target.value)}
                />
              </div>
              <div>
                <label className="mb-1 block text-slate-300">Unit Cost / Cell</label>
                <input
                  type="number"
                  className="ts-input"
                  value={unitCost}
                  onChange={(e) => setUnitCost(e.target.value)}
                />
              </div>
            </div>

            <div className="grid grid-cols-2 gap-2">
              <WeightInput label="Heat Exp." val={wHeat} setVal={setWHeat} />
              <WeightInput label="Pop. Exp." val={wPop} setVal={setWPop} />
              <WeightInput label="Veg. Deficit" val={wVeg} setVal={setWVeg} />
              <WeightInput label="Feasibility" val={wFeas} setVal={setWFeas} />
            </div>

            <button
              type="button"
              onClick={handleRun}
              disabled={running}
              className="ts-btn-primary w-full"
            >
              {running ? "Optimizing..." : "Run Prioritization Scenario"}
            </button>
          </div>
        </div>

        {/* Saved Scenarios + Active Ranked Table */}
        <div className="space-y-4 lg:col-span-2">
          <div className="ts-card p-4">
            <div className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
              Saved Scenarios ({scenarios.length})
            </div>
            <div className="flex flex-wrap gap-2">
              {scenarios.map((s) => (
                <button
                  key={s.id}
                  type="button"
                  onClick={() => setActiveScenario(s)}
                  className={`rounded-lg border px-3 py-1.5 text-xs transition ${
                    activeScenario?.id === s.id
                      ? "border-teal-500 bg-teal-500/15 text-white"
                      : "border-slate-800 bg-navy-950 text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {s.name} ({s.intervention_type})
                </button>
              ))}
            </div>
          </div>

          {activeScenario && (
            <div className="ts-card overflow-hidden">
              <div className="border-b border-slate-800 px-5 py-3">
                <h2 className="text-sm font-semibold text-white">{activeScenario.name}</h2>
                <p className="mt-0.5 text-xs text-slate-400">{activeScenario.methodology_notes}</p>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-navy-950 text-[11px] uppercase text-slate-400">
                    <tr>
                      <th className="px-3 py-2.5">Rank</th>
                      <th className="px-3 py-2.5">Cell / District</th>
                      <th className="px-3 py-2.5">Priority</th>
                      <th className="px-3 py-2.5">Feasibility</th>
                      <th className="px-3 py-2.5">LST</th>
                      <th className="px-3 py-2.5">Budget Fit</th>
                      <th className="px-3 py-2.5">Priority Rationale</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    {activeScenario.ranked_results.map((r) => (
                      <tr key={r.cell_code} className="hover:bg-navy-800/40">
                        <td className="px-3 py-2 font-mono font-semibold text-teal-300">
                          #{r.rank}
                        </td>
                        <td className="px-3 py-2">
                          <div className="font-mono text-white">{r.cell_code}</div>
                          <div className="text-[11px] text-slate-400">{r.neighborhood_name}</div>
                        </td>
                        <td className="px-3 py-2 font-mono font-semibold text-amber-300">
                          {r.priority_score.toFixed(3)}
                        </td>
                        <td className="px-3 py-2 font-mono text-slate-300">
                          {r.feasibility_score.toFixed(3)}
                        </td>
                        <td className="px-3 py-2 font-mono text-slate-200">
                          {r.lst_celsius ?? "—"} °C
                        </td>
                        <td className="px-3 py-2">
                          <span
                            className={`rounded px-2 py-0.5 text-[10px] font-medium ${
                              r.selected_within_budget
                                ? "bg-emerald-500/15 text-emerald-300"
                                : "bg-slate-800 text-slate-400"
                            }`}
                          >
                            {r.selected_within_budget ? "Funded" : "Deferred"}
                          </span>
                        </td>
                        <td className="max-w-xs px-3 py-2 text-[11px] text-slate-300">
                          {r.explanation}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function WeightInput({
  label,
  val,
  setVal,
}: {
  label: string;
  val: number;
  setVal: (v: number) => void;
}) {
  return (
    <div>
      <label className="mb-1 block text-slate-400">{label}</label>
      <input
        type="number"
        step={0.05}
        min={0}
        max={1}
        className="ts-input font-mono"
        value={val}
        onChange={(e) => setVal(parseFloat(e.target.value) || 0)}
      />
    </div>
  );
}
