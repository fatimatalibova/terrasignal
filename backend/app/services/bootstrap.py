"""Pilot workspace bootstrapper for sample_pilot development mode."""

from app.core.config import Settings
from app.core.logging import get_logger
from app.core.security import hash_password
from app.db.models import AreaOfInterest, ProcessingJob, Project, User
from app.decisions.optimizer import InterventionCriteriaWeights
from app.services.orchestrator import (
    create_aoi_with_grid,
    create_intervention_scenario,
    execute_ingestion_and_analytics_job,
    train_aoi_model_and_persist,
)
from sqlalchemy.orm import Session

logger = get_logger(__name__)

PILOT_AOI_POLYGON = {
    "type": "Polygon",
    "coordinates": [
        [
            [-3.725, 40.375],
            [-3.665, 40.375],
            [-3.665, 40.425],
            [-3.725, 40.425],
            [-3.725, 40.375],
        ]
    ],
}


def bootstrap_sample_pilot_workspace(db: Session, settings: Settings) -> None:
    """Populate initial pilot project and run real ingestion/ML pipeline if DB has no projects."""
    if settings.terrasignal_data_mode != "sample_pilot":
        return

    if db.query(User).count() > 0:
        return

    logger.info("Bootstrapping TerraSignal sample_pilot workspace (Madrid Centro-Sur Pilot)...")
    demo_user = User(
        email="analyst@terrasignal.org",
        full_name="Elena Vance (Pilot Analyst)",
        hashed_password=hash_password("TerraSignal2026!"),
        role="lead_analyst",
        organization="TerraSignal Climate Intelligence Pilot",
    )
    db.add(demo_user)
    db.flush()

    project = Project(
        owner_id=demo_user.id,
        name="Madrid Centro-Sur Urban Heat Pilot",
        description=(
            "Pilot geospatial heat vulnerability and adaptation analysis across dense urban "
            "neighborhoods, logistics corridors, and the Manzanares green corridor."
        ),
        city_or_region="Madrid, Spain (Pilot Zone)",
    )
    db.add(project)
    db.commit()
    db.refresh(project)

    aoi = create_aoi_with_grid(
        db=db,
        project_id=project.id,
        name="Madrid Centro-Sur 6x5.5 km Grid",
        geometry_geojson=PILOT_AOI_POLYGON,
        grid_resolution_m=500,
    )

    job = ProcessingJob(
        aoi_id=aoi.id,
        job_type="full_ingestion_and_analytics",
        status="queued",
        parameters={
            "start_date": "2024-04-01",
            "end_date": "2025-08-31",
            "iso3_country": "ESP",
            "pop_year": 2020,
            "clustering_method": "kmeans",
            "n_clusters": 4,
        },
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    execute_ingestion_and_analytics_job(db, settings, job.id, aoi.id, job.parameters)

    # Train initial Random Forest baseline-benchmarked model
    train_aoi_model_and_persist(
        db=db,
        settings=settings,
        aoi_id=aoi.id,
        algorithm="random_forest",
        task_type="regression",
        target_column="lst_celsius",
    )

    # Generate initial Urban Tree Planting adaptation scenario
    create_intervention_scenario(
        db=db,
        aoi_id=aoi.id,
        name="Urban Canopy Expansion — Pilot Baseline",
        intervention_type="urban_tree_planting",
        weights=InterventionCriteriaWeights(),
        budget_limit=500000.0,
        unit_cost_assumption=42000.0,
        top_n=25,
    )
    logger.info("Sample pilot bootstrap complete for AOI %s", aoi.id)
