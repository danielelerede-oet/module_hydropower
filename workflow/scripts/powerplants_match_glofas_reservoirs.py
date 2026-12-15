"""Write exact reservoir-outlet match diagnostics for the occupied LDD nodes."""

import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pandas as pd
import xarray as xr
from _glofas_ldd import read_glofas_static
from _glofas_reservoir_balance import match_reservoir_outlets

if TYPE_CHECKING:
    snakemake: Any


def write_matches(
    topology_file: Path,
    inventory_file: Path,
    ldd_file: Path,
    reservoirs_file: Path,
    output_file: Path,
    reservoir_technology: str,
) -> None:
    """Identify inlets without changing the existing plant or resource topology."""
    topology = pd.read_parquet(topology_file)
    inventory = pd.read_parquet(inventory_file, columns=["powerplant_id", "technology"])
    with (
        xr.open_dataset(ldd_file) as ldd,
        xr.open_dataset(reservoirs_file) as reservoirs,
    ):
        result = match_reservoir_outlets(
            topology,
            inventory,
            read_glofas_static(ldd, "ldd"),
            read_glofas_static(reservoirs, "res"),
            reservoir_technology,
        )
    result.to_parquet(output_file, index=False)


if __name__ == "__main__":
    sys.stderr = open(snakemake.log[0], "w", buffering=1)
    write_matches(
        snakemake.input.topology,
        snakemake.input.inventory,
        snakemake.input.ldd,
        snakemake.input.reservoirs,
        snakemake.output.matches,
        snakemake.params.reservoir_technology,
    )
