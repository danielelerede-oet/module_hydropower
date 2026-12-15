"""Integrate ERA5 runoff depth over disjoint incremental catchments."""

import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

import _inflow_m3
import geopandas as gpd
from _inflow_m3 import local_runoff_m3

if TYPE_CHECKING:
    snakemake: Any


def powerplants_get_local_runoff_m3_era5(
    catchments_file: Path, cutout_files: list[str], runoff_file: Path
) -> None:
    """Write incremental catchment runoff with explicit drainage-node IDs."""
    catchments = gpd.read_parquet(catchments_file)
    cutout = _inflow_m3.open_cutout(cutout_files)
    local_runoff_m3(cutout, catchments).to_parquet(runoff_file)


if __name__ == "__main__":
    sys.stderr = open(snakemake.log[0], "w", buffering=1)
    powerplants_get_local_runoff_m3_era5(
        catchments_file=snakemake.input.catchments,
        cutout_files=snakemake.input.cutouts,
        runoff_file=snakemake.output.runoff,
    )
