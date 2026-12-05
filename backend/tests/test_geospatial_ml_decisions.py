"""Geospatial CRS selection, UTM grid generation, vulnerability, ML validation, and optimizer tests."""

from datetime import date

import numpy as np
import pytest

from app.analytics.spatial import aggregate_bundle_to_dataframe, build_analysis_grid, select_utm_epsg
from app.analytics.vulnerability import (
    VulnerabilityWeights,
    compute_vulnerability_indices,
    run_weight_sensitivity_analysis,
)
from app.decisions.optimizer import InterventionCriteriaWeights, prioritize_interventions
from app.ingestion.base import ProviderRequest
from app.ingestion.pipeline import IngestionPipeline
from app.ml.engine import train_and_evaluate_model


MADRID_POLY = {
    "type": "Polygon",
    "coordinates": [
        [
            [-3.725, 40.375],
            [-3.675, 40.375],
            [-3.675, 40.415],
            [-3.725, 40.415],
            [-3.725, 40.375],
        ]
    ],
}


def test_utm_zone_selection():
    assert select_utm_epsg(-3.70, 40.40) == 32630
    assert select_utm_epsg(-112.07, 33.44) == 32612
    assert select_utm_epsg(151.20, -33.86) == 32756


def test_grid_generation_and_end_to_end_pipeline(test_settings):
    utm_epsg, area_km2, cells = build_analysis_grid(MADRID_POLY, resolution_m=750)
    assert utm_epsg == 32630
    assert 15.0 < area_km2 < 25.0
    assert len(cells) >= 16

    req = ProviderRequest(
        aoi_id="pilot-test",
        bbox_wgs84=(-3.725, 40.375, -3.675, 40.415),
        start_date=date(2024, 4, 1),
        end_date=date(2025, 8, 31),
        target_utm_epsg=utm_epsg,
        data_mode="sample_pilot",
    )
    bundle = IngestionPipeline(test_settings).run(req)
    assert len(bundle.landsat_scenes) >= 4
    assert len(bundle.sentinel2_scenes) >= 4

    df = aggregate_bundle_to_dataframe(bundle, cells, utm_epsg, data_origin="sample_pilot")
    assert not df.empty
    assert df["lst_celsius"].notna().sum() > 20
    assert df["ndvi_mean"].between(-1.0, 1.0).all()

    scored = compute_vulnerability_indices(df, VulnerabilityWeights(0.4, 0.35, 0.25))
    for col in (
        "heat_exposure_index",
        "population_vulnerability_index",
        "environmental_sensitivity_index",
        "adaptation_potential_index",
        "composite_vulnerability_index",
    ):
        assert scored[col].between(0.0, 1.0).all()

    sens = run_weight_sensitivity_analysis(scored)
    assert len(sens["scenarios"]) == 5

    # ML Engine validation
    ml_out = train_and_evaluate_model(
        df=scored,
        models_dir=test_settings.models_dir,
        model_id="test-rf",
        algorithm="random_forest",
        task_type="regression",
    )
    assert ml_out.artifact_path.exists()
    assert "rmse" in ml_out.metrics and "r2" in ml_out.metrics
    assert "ridge_linear_rmse" in ml_out.baseline_metrics
    assert len(ml_out.shap_summary) > 0
    assert ml_out.metrics["rmse"] < ml_out.baseline_metrics["mean_baseline_rmse"]

    # Adaptation optimizer
    opt = prioritize_interventions(
        df=scored,
        intervention_type="urban_tree_planting",
        weights=InterventionCriteriaWeights(),
        budget_limit=200000.0,
        unit_cost_assumption=40000.0,
        top_n=10,
    )
    assert len(opt["ranked_results"]) == 10
    assert opt["summary"]["allocated_cost"] <= 200000.0
