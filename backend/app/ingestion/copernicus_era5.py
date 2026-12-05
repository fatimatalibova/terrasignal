"""Copernicus CDS ERA5-Land meteorological ingestion and thermodynamic derivations."""

from datetime import date
from pathlib import Path

import numpy as np
import xarray as xr

from app.core.config import Settings
from app.ingestion.base import (
    CredentialsRequiredError,
    DataProvenance,
    ProviderRequest,
    UpstreamUnavailableError,
    compute_sha256,
    validate_netcdf,
)


def compute_relative_humidity_magnus(temp_c: np.ndarray, dewpoint_c: np.ndarray) -> np.ndarray:
    """Derive relative humidity (%) from air & dewpoint temperature via Magnus-Tetens formula."""
    a = 17.625
    b = 243.04
    es = np.exp((a * temp_c) / (b + temp_c))
    e = np.exp((a * dewpoint_c) / (b + dewpoint_c))
    rh = 100.0 * (e / np.where(es > 1e-9, es, 1e-9))
    return np.clip(rh, 0.0, 100.0).astype(np.float32)


class CopernicusERA5Ingestor:
    """Ingests ERA5-Land meteorological variables (T2m, Td2m, wind, precipitation, solar radiation)."""

    PROVIDER = "Copernicus Climate Data Store (CDS)"
    URL = "https://cds.climate.copernicus.eu/"
    LICENSE = "Copernicus Products License (CC-BY 4.0 equivalent)"
    REQUIRED_RAW_VARS = ["t2m", "d2m", "u10", "v10", "tp", "ssrd"]

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def ingest(self, req: ProviderRequest) -> tuple[Path, DataProvenance]:
        raw_dir = self.settings.raw_dir / "era5_land" / req.aoi_id
        proc_dir = self.settings.processed_dir / "era5_land" / req.aoi_id
        raw_dir.mkdir(parents=True, exist_ok=True)
        proc_dir.mkdir(parents=True, exist_ok=True)

        raw_nc = raw_dir / f"era5_land_{req.start_date}_{req.end_date}.nc"
        if req.data_mode == "live_api":
            self._download_cds_era5(req, raw_nc)
            origin = "live_api"
        else:
            if not raw_nc.exists():
                raise UpstreamUnavailableError(
                    f"Sample pilot ERA5-Land NetCDF missing at {raw_nc}"
                )
            origin = "sample_pilot"

        raw_diag = validate_netcdf(raw_nc, self.REQUIRED_RAW_VARS)
        proc_nc = proc_dir / f"era5_land_{req.start_date}_{req.end_date}_normalized.nc"

        with xr.open_dataset(raw_nc) as ds:
            air_temp_c = (ds["t2m"] - 273.15).astype("float32")
            dewpoint_c = (ds["d2m"] - 273.15).astype("float32")
            wind_speed = np.sqrt(ds["u10"] ** 2 + ds["v10"] ** 2).astype("float32")
            precip_mm = (ds["tp"] * 1000.0).astype("float32")  # m -> mm
            ssrd_jm2 = ds["ssrd"].astype("float32")
            rh_pct = xr.DataArray(
                compute_relative_humidity_magnus(air_temp_c.values, dewpoint_c.values),
                dims=air_temp_c.dims,
                coords=air_temp_c.coords,
            )

            norm_ds = xr.Dataset(
                {
                    "air_temp_2m_celsius": air_temp_c,
                    "dewpoint_2m_celsius": dewpoint_c,
                    "relative_humidity_pct": rh_pct,
                    "wind_speed_10m_ms": wind_speed,
                    "precipitation_mm": precip_mm,
                    "solar_radiation_jm2": ssrd_jm2,
                }
            )
            norm_ds.attrs["crs"] = "EPSG:4326"
            norm_ds.attrs["source"] = self.PROVIDER
            norm_ds.to_netcdf(proc_nc)

        proc_diag = validate_netcdf(
            proc_nc,
            [
                "air_temp_2m_celsius",
                "dewpoint_2m_celsius",
                "relative_humidity_pct",
                "wind_speed_10m_ms",
                "precipitation_mm",
                "solar_radiation_jm2",
            ],
        )

        prov = DataProvenance(
            dataset_name=f"ERA5-Land Meteorology ({req.start_date} to {req.end_date})",
            provider=self.PROVIDER,
            source_key="copernicus_era5_land",
            original_url=self.URL,
            spatial_resolution="0.1° (~9 km)",
            temporal_start=req.start_date,
            temporal_end=req.end_date,
            crs="EPSG:4326",
            units="°C, %, m/s, mm, J/m^2",
            license_terms=self.LICENSE,
            data_origin=origin,  # type: ignore[arg-type]
            file_format="NetCDF4",
            raw_file_path=str(raw_nc),
            processed_file_path=str(proc_nc),
            checksum_sha256=compute_sha256(proc_nc),
            completeness_pct=proc_diag["completeness_pct"],
            missing_pixel_pct=proc_diag["missing_pct"],
            diagnostics={"raw": raw_diag, "processed": proc_diag},
        )
        prov.add_step(
            "unit_conversion",
            "Converted t2m/d2m Kelvin->°C, tp meters->mm, wind (u10,v10)->speed m/s.",
        )
        prov.add_step(
            "thermodynamic_derivation",
            "Derived relative_humidity_pct via Magnus-Tetens saturation vapor pressure equation.",
        )
        return proc_nc, prov

    def _download_cds_era5(self, req: ProviderRequest, out_nc: Path) -> None:
        if not self.settings.cdsapi_key:
            raise CredentialsRequiredError(
                provider="Copernicus Climate Data Store (CDS)",
                missing_vars=["CDSAPI_KEY"],
                instructions=(
                    "Create a free CDS account at https://cds.climate.copernicus.eu/, accept the "
                    "ERA5-Land license, set CDSAPI_KEY in .env, or use TERRASIGNAL_DATA_MODE=sample_pilot."
                ),
            )
        try:
            import cdsapi

            min_lon, min_lat, max_lon, max_lat = req.bbox_wgs84
            years = sorted({str(y) for y in range(req.start_date.year, req.end_date.year + 1)})
            months = sorted({f"{m:02d}" for m in range(1, 13)})
            client = cdsapi.Client(url=self.settings.cdsapi_url, key=self.settings.cdsapi_key)
            client.retrieve(
                "reanalysis-era5-land",
                {
                    "variable": [
                        "2m_temperature",
                        "2m_dewpoint_temperature",
                        "10m_u_component_of_wind",
                        "10m_v_component_of_wind",
                        "total_precipitation",
                        "surface_solar_radiation_downwards",
                    ],
                    "year": years,
                    "month": months,
                    "day": ["01", "15"],
                    "time": ["11:00"],
                    "area": [max_lat, min_lon, min_lat, max_lon],
                    "data_format": "netcdf",
                },
                str(out_nc),
            )
        except Exception as exc:
            raise UpstreamUnavailableError(f"CDS ERA5-Land retrieval failed: {exc}") from exc
