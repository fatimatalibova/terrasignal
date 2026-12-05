"""End-to-end REST API integration tests (auth, project, AOI, ingest, ML, interventions, reports)."""

import json


def test_full_api_workflow(client):
    # 1. Health & System Status
    h = client.get("/health")
    assert h.status_code == 200
    assert h.json()["status"] == "ok"

    st = client.get("/api/v1/system/status")
    assert st.status_code == 200
    assert st.json()["data_mode"] == "sample_pilot"

    # 2. Register user & obtain JWT
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "researcher@example.org",
            "full_name": "Test Researcher",
            "password": "StrongPassword123!",
            "organization": "GeoLab",
        },
    )
    assert reg.status_code == 201
    token = reg.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 3. Create project
    proj = client.post(
        "/api/v1/projects",
        headers=headers,
        json={"name": "API Integration Project", "city_or_region": "Madrid", "description": "Test"},
    )
    assert proj.status_code == 201
    project_id = proj.json()["id"]

    # 4. Upload invalid AOI rejected
    bad_aoi = client.post(
        "/api/v1/aois",
        headers=headers,
        json={
            "project_id": project_id,
            "name": "Too Large",
            "grid_resolution_m": 500,
            "geometry_geojson": {
                "type": "Polygon",
                "coordinates": [[[-10, 30], [10, 30], [10, 45], [-10, 45], [-10, 30]]],
            },
        },
    )
    assert bad_aoi.status_code == 422

    # 5. Create valid pilot AOI
    aoi = client.post(
        "/api/v1/aois",
        headers=headers,
        json={
            "project_id": project_id,
            "name": "Pilot Grid",
            "grid_resolution_m": 800,
            "geometry_geojson": {
                "type": "Polygon",
                "coordinates": [
                    [
                        [-3.72, 40.38],
                        [-3.68, 40.38],
                        [-3.68, 40.42],
                        [-3.72, 40.42],
                        [-3.72, 40.38],
                    ]
                ],
            },
        },
    )
    assert aoi.status_code == 201
    aoi_id = aoi.json()["id"]

    # 6. Trigger ingestion (runs synchronously inside TestClient BackgroundTasks)
    ing = client.post(
        f"/api/v1/aois/{aoi_id}/ingest",
        headers=headers,
        json={
            "start_date": "2024-04-01",
            "end_date": "2025-08-31",
            "iso3_country": "ESP",
            "pop_year": 2020,
            "clustering_method": "kmeans",
            "n_clusters": 4,
        },
    )
    assert ing.status_code == 202

    # 7. Verify overview, map features, EDA, datasets
    ov = client.get(f"/api/v1/aois/{aoi_id}/overview", headers=headers)
    assert ov.status_code == 200
    assert ov.json()["has_data"] is True

    mf = client.get(f"/api/v1/aois/{aoi_id}/map-features", headers=headers)
    assert mf.status_code == 200
    assert len(mf.json()["features"]) > 0

    eda = client.get(f"/api/v1/aois/{aoi_id}/eda", headers=headers)
    assert eda.status_code == 200
    assert "correlation_analysis" in eda.json()

    ds = client.get(f"/api/v1/aois/{aoi_id}/datasets", headers=headers)
    assert ds.status_code == 200
    assert len(ds.json()) >= 5

    # 8. Vulnerability recompute
    vuln = client.post(
        f"/api/v1/aois/{aoi_id}/vulnerability/recompute",
        headers=headers,
        json={
            "heat_exposure": 0.5,
            "population_vulnerability": 0.3,
            "environmental_sensitivity": 0.2,
        },
    )
    assert vuln.status_code == 200

    # 9. Train ML model & read predictions
    ml = client.post(
        f"/api/v1/aois/{aoi_id}/ml/train",
        headers=headers,
        json={"algorithm": "random_forest", "task_type": "regression", "target_column": "lst_celsius"},
    )
    assert ml.status_code == 201
    model_id = ml.json()["id"]
    preds = client.get(f"/api/v1/ml/models/{model_id}/predictions", headers=headers)
    assert preds.status_code == 200
    assert len(preds.json()["predictions"]) > 0

    # 10. Intervention scenario & PDF/GeoJSON report export
    sc = client.post(
        f"/api/v1/aois/{aoi_id}/interventions/optimize",
        headers=headers,
        json={
            "name": "Cool Surface Plan",
            "intervention_type": "cool_surfaces",
            "budget_limit": 250000,
            "unit_cost_assumption": 50000,
            "top_n": 10,
        },
    )
    assert sc.status_code == 201
    assert len(sc.json()["ranked_results"]) == 10

    rep = client.post(
        f"/api/v1/aois/{aoi_id}/reports/generate",
        headers=headers,
        json={"title": "Test PDF", "report_format": "pdf"},
    )
    assert rep.status_code == 201
    dl = client.get(f"/api/v1/reports/{rep.json()['id']}/download", headers=headers)
    assert dl.status_code == 200
    assert dl.content[:4] == b"%PDF"
