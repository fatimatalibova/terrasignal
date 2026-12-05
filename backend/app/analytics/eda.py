"""Exploratory Data Analysis, spatial clustering, anomaly detection, and uncertainty reporting."""

from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import pearsonr, spearmanr
from sklearn.cluster import DBSCAN, KMeans
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler


CORE_NUMERIC_VARS = [
    "lst_celsius",
    "air_temp_2m_celsius",
    "relative_humidity_pct",
    "wind_speed_10m_ms",
    "ndvi_mean",
    "vegetation_coverage_pct",
    "population_density_km2",
    "building_footprint_ratio",
    "road_density_km_km2",
    "green_space_ratio",
    "impervious_proxy_ratio",
]


def compute_descriptive_statistics(df: pd.DataFrame) -> list[dict[str, Any]]:
    """Compute distribution metrics and missingness diagnostics for all core variables."""
    stats: list[dict[str, Any]] = []
    total_rows = len(df)
    for col in CORE_NUMERIC_VARS:
        if col not in df.columns:
            continue
        s = df[col].dropna()
        missing_pct = round((1.0 - len(s) / max(total_rows, 1)) * 100.0, 2)
        if s.empty:
            continue
        stats.append(
            {
                "variable": col,
                "count": int(len(s)),
                "missing_pct": missing_pct,
                "mean": round(float(s.mean()), 4),
                "std": round(float(s.std(ddof=1)) if len(s) > 1 else 0.0, 4),
                "min": round(float(s.min()), 4),
                "p25": round(float(s.quantile(0.25)), 4),
                "median": round(float(s.median()), 4),
                "p75": round(float(s.quantile(0.75)), 4),
                "p90": round(float(s.quantile(0.90)), 4),
                "max": round(float(s.max()), 4),
            }
        )
    return stats


def compute_temporal_trends(df: pd.DataFrame) -> list[dict[str, Any]]:
    """Aggregate seasonal and date-by-date thermal, vegetation, and meteorological trends."""
    if df.empty:
        return []
    grouped = (
        df.groupby(["observation_date", "season"], as_index=False)
        .agg(
            lst_mean_c=("lst_celsius", "mean"),
            lst_p90_c=("lst_celsius", lambda x: x.dropna().quantile(0.90) if len(x.dropna()) else np.nan),
            air_temp_mean_c=("air_temp_2m_celsius", "mean"),
            ndvi_mean=("ndvi_mean", "mean"),
            rh_mean_pct=("relative_humidity_pct", "mean"),
            lst_valid_ratio=("lst_valid_pixel_ratio", "mean"),
            cell_count=("cell_code", "count"),
        )
        .sort_values("observation_date")
    )
    records = []
    for _, r in grouped.iterrows():
        records.append(
            {
                "observation_date": str(r["observation_date"]),
                "season": str(r["season"]),
                "lst_mean_c": round(float(r["lst_mean_c"]), 2) if pd.notna(r["lst_mean_c"]) else None,
                "lst_p90_c": round(float(r["lst_p90_c"]), 2) if pd.notna(r["lst_p90_c"]) else None,
                "air_temp_mean_c": (
                    round(float(r["air_temp_mean_c"]), 2) if pd.notna(r["air_temp_mean_c"]) else None
                ),
                "ndvi_mean": round(float(r["ndvi_mean"]), 4) if pd.notna(r["ndvi_mean"]) else None,
                "rh_mean_pct": round(float(r["rh_mean_pct"]), 1) if pd.notna(r["rh_mean_pct"]) else None,
                "lst_valid_ratio": round(float(r["lst_valid_ratio"]), 4),
                "cell_count": int(r["cell_count"]),
            }
        )
    return records


def compute_correlation_analysis(df: pd.DataFrame) -> dict[str, Any]:
    """Compute Pearson & Spearman correlations against LST and surface drivers."""
    drivers = [
        "ndvi_mean",
        "impervious_proxy_ratio",
        "building_footprint_ratio",
        "road_density_km_km2",
        "green_space_ratio",
        "population_density_km2",
        "air_temp_2m_celsius",
    ]
    rows = []
    for col in drivers:
        if col not in df.columns:
            continue
        pair = df[["lst_celsius", col]].dropna()
        if len(pair) < 5 or pair[col].std() == 0 or pair["lst_celsius"].std() == 0:
            continue
        p_r, p_val = pearsonr(pair["lst_celsius"], pair[col])
        s_r, s_val = spearmanr(pair["lst_celsius"], pair[col])
        rows.append(
            {
                "driver": col,
                "sample_n": int(len(pair)),
                "pearson_r": round(float(p_r), 4),
                "pearson_p": round(float(p_val), 6),
                "spearman_rho": round(float(s_r), 4),
                "spearman_p": round(float(s_val), 6),
            }
        )
    return {
        "target": "lst_celsius",
        "correlations": rows,
        "scientific_caveat": (
            "Observed correlations reflect spatial/temporal co-variation in observational remote "
            "sensing data and MUST NOT be interpreted as direct causal effect sizes."
        ),
    }


def apply_descriptive_clustering_and_anomalies(
    df: pd.DataFrame,
    n_clusters: int = 4,
    clustering_method: str = "kmeans",
) -> pd.DataFrame:
    """Assign descriptive spatial clusters (K-Means or DBSCAN) and Isolation Forest anomalies."""
    out = df.copy()
    out["cluster_id"] = 0
    out["is_anomaly"] = False
    out["anomaly_score"] = 0.0

    features = [
        "lst_celsius",
        "ndvi_mean",
        "impervious_proxy_ratio",
        "building_footprint_ratio",
        "population_density_km2",
    ]
    valid_mask = out[features].notna().all(axis=1)
    if valid_mask.sum() < 10:
        return out

    X = out.loc[valid_mask, features].values
    X_scaled = StandardScaler().fit_transform(X)

    if clustering_method == "dbscan":
        labels = DBSCAN(eps=0.85, min_samples=5).fit_predict(X_scaled)
    else:
        k = min(n_clusters, max(2, int(valid_mask.sum() // 4)))
        labels = KMeans(n_clusters=k, n_init=10, random_state=42).fit_predict(X_scaled)
    out.loc[valid_mask, "cluster_id"] = labels.astype(int)

    iso = IsolationForest(contamination=0.06, random_state=42)
    preds = iso.fit_predict(X_scaled)
    scores = -iso.decision_function(X_scaled)  # higher = more anomalous
    out.loc[valid_mask, "is_anomaly"] = preds == -1
    out.loc[valid_mask, "anomaly_score"] = np.round(scores, 4)
    return out


def compute_population_exposure_summary(df: pd.DataFrame) -> dict[str, Any]:
    """Estimate population distribution across Heat Exposure bands on the latest date."""
    if df.empty:
        return {"latest_date": None, "total_population": 0.0, "bands": []}
    latest_date = df["observation_date"].max()
    latest = df[df["observation_date"] == latest_date].copy()
    total_pop = float(latest["population_count"].fillna(0.0).sum())

    bins = [(-0.01, 0.30, "Low"), (0.30, 0.55, "Moderate"), (0.55, 0.75, "High"), (0.75, 1.01, "Critical")]
    bands = []
    for lo, hi, label in bins:
        sub = latest[
            (latest["heat_exposure_index"].fillna(0.0) > lo)
            & (latest["heat_exposure_index"].fillna(0.0) <= hi)
        ]
        pop = float(sub["population_count"].fillna(0.0).sum())
        bands.append(
            {
                "risk_band": label,
                "cell_count": int(len(sub)),
                "population_exposed": round(pop, 0),
                "population_share_pct": round((pop / max(total_pop, 1.0)) * 100.0, 2),
                "mean_lst_c": (
                    round(float(sub["lst_celsius"].dropna().mean()), 2)
                    if sub["lst_celsius"].dropna().size > 0
                    else None
                ),
            }
        )
    return {
        "latest_date": str(latest_date),
        "total_population": round(total_pop, 0),
        "bands": bands,
    }


def build_full_eda_report(df: pd.DataFrame) -> dict[str, Any]:
    """Assemble comprehensive EDA, uncertainty, clustering, and exposure diagnostics."""
    valid_ratio_mean = (
        round(float(df["lst_valid_pixel_ratio"].dropna().mean()) * 100.0, 2)
        if not df.empty and "lst_valid_pixel_ratio" in df
        else 0.0
    )
    anomaly_count = int(df["is_anomaly"].sum()) if "is_anomaly" in df else 0

    return {
        "row_count": int(len(df)),
        "unique_cells": int(df["cell_code"].nunique()) if not df.empty else 0,
        "date_count": int(df["observation_date"].nunique()) if not df.empty else 0,
        "descriptive_statistics": compute_descriptive_statistics(df),
        "temporal_trends": compute_temporal_trends(df),
        "correlation_analysis": compute_correlation_analysis(df),
        "population_exposure": compute_population_exposure_summary(df),
        "uncertainty_and_coverage": {
            "mean_valid_lst_pixel_coverage_pct": valid_ratio_mean,
            "anomalous_cell_observations": anomaly_count,
            "known_uncertainties": [
                "Landsat TIRS measures radiometric Land Surface Temperature (skin temp), which typically diverges from 2m air temperature during midday solar heating.",
                "ERA5-Land has ~9 km native spatial resolution and does not resolve micro-scale street-canyon wind or shade.",
                "WorldPop 100m estimates disaggregate census counts using land-cover covariates and carry spatial uncertainty at block level.",
                "OpenStreetMap completeness varies by neighborhood; unmapped informal structures or courtyard trees may underestimate density or canopy.",
            ],
        },
    }
