"""Tests for physical raster scaling, QA bitmasks, NDVI, NetCDF validation, and missing data."""

from datetime import date
from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_bounds

from app.ingestion.base import (
    CredentialsRequiredError,
    DataValidationError,
    ProviderRequest,
    validate_geotiff,
    validate_netcdf,
)
from app.ingestion.copernicus_era5 import compute_relative_humidity_magnus
from app.ingestion.landsat import (
    KELVIN_TO_CELSIUS,
    LST_ADD_OFFSET_K,
    LST_SCALE_FACTOR,
    LandsatC2L2Ingestor,
    build_qa_clear_mask,
    scale_landsat_lst_celsius,
)
from app.ingestion.sentinel2 import compute_sentinel2_ndvi


def test_landsat_lst_scaling_and_qa_masking():
    # Physical temperature 35.0°C -> 308.15 K -> DN = round((308.15 - 149.0) / 0.00341802) = 46562
    expected_dn = int(round((35.0 + KELVIN_TO_CELSIUS - LST_ADD_OFFSET_K) / LST_SCALE_FACTOR))
    st_dn = np.array([[expected_dn, expected_dn], [0, expected_dn]], dtype=np.uint16)
    qa = np.array(
        [
            [21824, 21824 | (1 << 3)],  # clear, cloud
            [21824, 21824 | (1 << 4)],  # nodata, cloud shadow
        ],
        dtype=np.uint16,
    )
    clear = build_qa_clear_mask(qa)
    assert clear[0, 0] and not clear[0, 1] and not clear[1, 1]

    lst = scale_landsat_lst_celsius(st_dn, qa)
    assert np.isclose(lst[0, 0], 35.0, atol=0.05)
    assert np.isnan(lst[0, 1])
    assert np.isnan(lst[1, 0])
    assert np.isnan(lst[1, 1])


def test_sentinel2_ndvi_scl_masking():
    b04 = np.array([[1000, 1000], [2000, 0]], dtype=np.uint16)
    b08 = np.array([[3000, 3000], [2000, 3000]], dtype=np.uint16)
    scl = np.array([[4, 9], [5, 4]], dtype=np.uint8)  # 9 = high cloud prob
    ndvi = compute_sentinel2_ndvi(b04, b08, scl)
    assert np.isclose(ndvi[0, 0], 0.5, atol=1e-4)
    assert np.isnan(ndvi[0, 1])  # cloud masked
    assert np.isclose(ndvi[1, 0], 0.0, atol=1e-4)
    assert np.isnan(ndvi[1, 1])  # B04=0 nodata


def test_magnus_relative_humidity_bounds():
    rh = compute_relative_humidity_magnus(np.array([30.0, 20.0]), np.array([30.0, 10.0]))
    assert np.isclose(rh[0], 100.0, atol=0.1)
    assert 45.0 < rh[1] < 58.0


def test_validate_geotiff_rejects_missing_crs(tmp_path: Path):
    bad_tif = tmp_path / "no_crs.tif"
    with rasterio.open(
        bad_tif,
        "w",
        driver="GTiff",
        height=4,
        width=4,
        count=1,
        dtype="float32",
        transform=from_bounds(0, 0, 1, 1, 4, 4),
    ) as dst:
        dst.write(np.ones((4, 4), dtype=np.float32), 1)
    with pytest.raises(DataValidationError):
        validate_geotiff(bad_tif)


def test_validate_netcdf_rejects_missing_file(tmp_path: Path):
    with pytest.raises(DataValidationError):
        validate_netcdf(tmp_path / "missing.nc", ["t2m"])


def test_live_mode_requires_credentials(test_settings):
    ingestor = LandsatC2L2Ingestor(test_settings)
    req = ProviderRequest(
        aoi_id="aoi-1",
        bbox_wgs84=(-3.72, 40.38, -3.68, 40.42),
        start_date=date(2024, 7, 1),
        end_date=date(2024, 7, 30),
        target_utm_epsg=32630,
        data_mode="live_api",
    )
    with pytest.raises(CredentialsRequiredError):
        ingestor.ingest(req, [date(2024, 7, 18)])
