"""Multi-Criteria Decision Analysis (MCDA) engine for urban heat adaptation planning."""

from dataclasses import dataclass
from typing import Any, Literal

import numpy as np
import pandas as pd


InterventionType = Literal[
    "urban_tree_planting",
    "green_corridors",
    "park_development",
    "shaded_public_spaces",
    "cool_surfaces",
]

INTERVENTION_METADATA: dict[str, dict[str, str]] = {
    "urban_tree_planting": {
        "label": "Urban Tree Planting",
        "feasibility_basis": "Unbuilt street/open-lot availability + moderate building footprint (<0.55) + vegetation deficit.",
    },
    "green_corridors": {
        "label": "Green Corridors",
        "feasibility_basis": "Road density for linear street-tree/bioswale retrofit + high heat exposure + connectivity.",
    },
    "park_development": {
        "label": "Park Development",
        "feasibility_basis": "Low existing green_space_ratio (<0.15) + low building coverage (<0.35) + high population exposure.",
    },
    "shaded_public_spaces": {
        "label": "Shaded Public Spaces",
        "feasibility_basis": "High population density + high midday heat exposure + dense built core where tree pits are limited.",
    },
    "cool_surfaces": {
        "label": "Cool-Surface Interventions",
        "feasibility_basis": "High building_footprint_ratio + high impervious_proxy_ratio (reflective roofs & pavements).",
    },
}


@dataclass(frozen=True)
class InterventionCriteriaWeights:
    heat_exposure: float = 0.35
    population_exposure: float = 0.30
    vegetation_deficit: float = 0.20
    feasibility: float = 0.15

    def normalized(self) -> "InterventionCriteriaWeights":
        total = (
            self.heat_exposure
            + self.population_exposure
            + self.vegetation_deficit
            + self.feasibility
        )
        if total <= 0:
            return InterventionCriteriaWeights()
        return InterventionCriteriaWeights(
            heat_exposure=self.heat_exposure / total,
            population_exposure=self.population_exposure / total,
            vegetation_deficit=self.vegetation_deficit / total,
            feasibility=self.feasibility / total,
        )


def compute_feasibility_score(df: pd.DataFrame, intervention_type: InterventionType) -> pd.Series:
    """Compute physical/spatial feasibility [0, 1] specific to each intervention class."""
    bld = df["building_footprint_ratio"].fillna(0.25).clip(0.0, 1.0)
    green = df["green_space_ratio"].fillna(0.05).clip(0.0, 1.0)
    imp = df["impervious_proxy_ratio"].fillna(0.50).clip(0.0, 1.0)
    road_norm = (df["road_density_km_km2"].fillna(5.0) / 25.0).clip(0.0, 1.0)
    pop_norm = (np.log1p(df["population_density_km2"].fillna(0.0)) / 10.0).clip(0.0, 1.0)

    if intervention_type == "urban_tree_planting":
        # Needs unbuilt plantable space alongside low current green cover
        return (0.65 * (1.0 - bld) + 0.35 * (1.0 - green)).clip(0.0, 1.0)
    if intervention_type == "green_corridors":
        # Targets dense street corridors that currently lack green space
        return (0.55 * road_norm + 0.45 * (1.0 - green)).clip(0.0, 1.0)
    if intervention_type == "park_development":
        # Requires substantial unbuilt footprint and existing park deficit
        unbuilt = (1.0 - bld * 1.4).clip(0.0, 1.0)
        return (0.60 * unbuilt + 0.40 * (1.0 - green)).clip(0.0, 1.0)
    if intervention_type == "shaded_public_spaces":
        # Ideal in dense pedestrian/populated hubs where full parks are infeasible
        return (0.55 * pop_norm + 0.45 * imp).clip(0.0, 1.0)
    # cool_surfaces: directly targets high rooftop + impervious surface fractions
    return (0.55 * bld + 0.45 * imp).clip(0.0, 1.0)


def prioritize_interventions(
    df: pd.DataFrame,
    intervention_type: InterventionType,
    weights: InterventionCriteriaWeights | None = None,
    budget_limit: float | None = None,
    unit_cost_assumption: float | None = None,
    top_n: int = 25,
) -> dict[str, Any]:
    """Rank candidate spatial units for adaptation under multi-criteria weights and optional budget."""
    if df.empty:
        return {"ranked_results": [], "summary": {}}

    w = (weights or InterventionCriteriaWeights()).normalized()
    latest_date = df["observation_date"].max()
    latest = df[df["observation_date"] == latest_date].copy()

    heat = latest["heat_exposure_index"].fillna(0.5).clip(0.0, 1.0)
    pop = latest["population_vulnerability_index"].fillna(0.5).clip(0.0, 1.0)
    veg_def = (1.0 - ((latest["ndvi_mean"].fillna(0.2) + 0.1) / 0.8).clip(0.0, 1.0))
    feas = compute_feasibility_score(latest, intervention_type)

    priority_score = (
        w.heat_exposure * heat
        + w.population_exposure * pop
        + w.vegetation_deficit * veg_def
        + w.feasibility * feas
    ).round(4)

    latest["feasibility_score"] = feas.round(4)
    latest["vegetation_deficit_score"] = veg_def.round(4)
    latest["priority_score"] = priority_score

    # Cost calculation ONLY when user explicitly provides unit_cost_assumption (> 0)
    has_cost_model = unit_cost_assumption is not None and unit_cost_assumption > 0
    if has_cost_model:
        # Scale cost proportionally to cell area (e.g. per-hectare / per-cell assumption)
        latest["estimated_cost"] = (
            float(unit_cost_assumption) * (latest["area_km2"] / 0.0625).clip(lower=0.5, upper=2.5)
        ).round(2)
        latest["cost_effectiveness_ratio"] = (
            latest["priority_score"] / latest["estimated_cost"].clip(lower=1.0)
        ).round(6)
    else:
        latest["estimated_cost"] = None
        latest["cost_effectiveness_ratio"] = None

    ranked = latest.sort_values("priority_score", ascending=False).reset_index(drop=True)

    running_cost = 0.0
    results: list[dict[str, Any]] = []
    selected_count = 0
    selected_pop = 0.0

    for rank_idx, row in ranked.head(top_n).iterrows():
        est_cost = float(row["estimated_cost"]) if pd.notna(row["estimated_cost"]) else None
        within_budget = True
        if budget_limit is not None and has_cost_model and est_cost is not None:
            if running_cost + est_cost <= budget_limit:
                running_cost += est_cost
                within_budget = True
            else:
                within_budget = False
        if within_budget:
            selected_count += 1
            selected_pop += float(row.get("population_count") or 0.0)

        reasons = _explain_priority(row, intervention_type)
        results.append(
            {
                "rank": int(rank_idx + 1),
                "cell_code": str(row["cell_code"]),
                "neighborhood_name": str(row.get("neighborhood_name", "")),
                "centroid_lon": float(row["centroid_lon"]),
                "centroid_lat": float(row["centroid_lat"]),
                "priority_score": float(row["priority_score"]),
                "heat_exposure_index": round(float(row["heat_exposure_index"]), 4),
                "population_vulnerability_index": round(float(row["population_vulnerability_index"]), 4),
                "vegetation_deficit_score": float(row["vegetation_deficit_score"]),
                "feasibility_score": float(row["feasibility_score"]),
                "lst_celsius": round(float(row["lst_celsius"]), 2) if pd.notna(row["lst_celsius"]) else None,
                "population_count": round(float(row.get("population_count") or 0.0), 0),
                "estimated_cost": est_cost,
                "selected_within_budget": within_budget,
                "explanation": reasons,
            }
        )

    return {
        "reference_date": str(latest_date),
        "intervention_type": intervention_type,
        "intervention_label": INTERVENTION_METADATA[intervention_type]["label"],
        "feasibility_basis": INTERVENTION_METADATA[intervention_type]["feasibility_basis"],
        "cost_model_active": has_cost_model,
        "ranked_results": results,
        "summary": {
            "evaluated_cells": int(len(latest)),
            "selected_cells_within_budget": selected_count,
            "population_reached_estimate": round(selected_pop, 0),
            "allocated_cost": round(running_cost, 2) if has_cost_model else None,
            "budget_limit": budget_limit if has_cost_model else None,
        },
        "scientific_disclaimer": (
            "Priority scores rank relative need and physical suitability under user-configured weights. "
            "TerraSignal does NOT assert unvalidated °C temperature reductions or financial savings "
            "without empirical post-intervention monitoring data."
        ),
    }


def _explain_priority(row: pd.Series, intervention_type: str) -> str:
    drivers = []
    if float(row.get("heat_exposure_index") or 0) >= 0.65:
        drivers.append(f"elevated surface heat exposure ({row.get('lst_celsius', 'N/A')} °C LST)")
    if float(row.get("population_vulnerability_index") or 0) >= 0.60:
        drivers.append(f"high resident concentration (~{int(row.get('population_count') or 0)} people)")
    if float(row.get("vegetation_deficit_score") or 0) >= 0.60:
        drivers.append("pronounced vegetation/canopy deficit")
    if float(row.get("feasibility_score") or 0) >= 0.60:
        drivers.append(f"favorable physical suitability for {INTERVENTION_METADATA[intervention_type]['label'].lower()}")
    if not drivers:
        drivers.append("balanced moderate exposure and physical feasibility across criteria")
    return "Prioritized due to " + ", ".join(drivers) + "."
