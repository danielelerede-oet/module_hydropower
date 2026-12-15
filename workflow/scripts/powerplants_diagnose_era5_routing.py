"""Conservative incremental runoff routing diagnostics on HydroBASINS."""

import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

import _inflow_m3
import geopandas as gpd
import numpy as np
import pandas as pd
from _era5_routing import route_lagged_runoff, subbasin_distances, travel_lag_hours
from _glofas_residuals import routing_cases
from _hydro_topology import incremental_subbasins
from _inflow_m3 import local_runoff_m3

if TYPE_CHECKING:
    snakemake: Any


def diagnose_era5_routing(cutout, subbasins, baseline, velocities):
    """Route groups of equal travel time, one receiving catchment at a time.

    The raw catchment runoff provides an independent aggregation check.
    No full time-by-subbasin matrix is needed. This is diagnostic only;
    warm-up gaps and water arriving beyond the requested period are retained
    in the volume accounting, not filled or wrapped.
    """
    distances = subbasin_distances(subbasins)
    cases = routing_cases(velocities)
    baseline = baseline.copy()
    baseline.columns = baseline.columns.astype(str)
    if set(baseline.columns) != set(subbasins.drainage_node_id.astype(str)):
        raise ValueError("Baseline runoff and receiving nodes differ")
    results, summaries = {}, []
    for case, speed in cases.items():
        lags = travel_lag_hours(distances, speed)
        assigned = subbasins.assign(lag=subbasins.HYBAS_ID.map(lags))
        columns = []
        for receiver, group in assigned.groupby("drainage_node_id"):
            # Dissolve only equal-lag subbasins inside this receiving catchment.
            grouped = group[["lag", "geometry"]].dissolve(by="lag", as_index=False)
            grouped = grouped.rename(columns={"lag": "drainage_node_id"})
            runoff = local_runoff_m3(cutout, grouped)
            if not runoff.index.equals(baseline.index):
                raise ValueError("Baseline and routing timestamps differ")
            if not np.allclose(
                runoff.sum(axis=1), baseline[str(receiver)], rtol=1e-6, atol=0.01
            ):
                raise ValueError(
                    f"Incremental runoff aggregation imbalance for node {receiver}"
                )
            metadata = pd.DataFrame(
                {
                    "drainage_node_id": receiver,
                    "lag": grouped.drainage_node_id.to_numpy(),
                },
                index=pd.Index(grouped.drainage_node_id.to_numpy(), name="lag_group"),
            )
            routed, summary = route_lagged_runoff(runoff, metadata, speed)
            columns.append(routed)
            summaries.append(summary.assign(case=case))
        results[case] = pd.concat(columns, axis=1)
    series = pd.concat(results, names=["case", "time"])
    series.attrs = {
        "units": "m3 per hour",
        "diagnostic_only": True,
        "topology_method": "hydrobasins",
    }
    summary = pd.concat(summaries, ignore_index=True)
    summary.attrs = {"diagnostic_only": True}
    return series, summary


def write_diagnostics(
    basins_file: Path,
    topology_file: Path,
    baseline_file: Path,
    cutout_files: list[str],
    velocities: list[float],
    routed_file: Path,
    summary_file: Path,
):
    """Write routed runoff sensitivity and volume accounting."""
    topology = pd.read_parquet(topology_file)
    if topology.attrs.get("topology_method") != "hydrobasins":
        raise ValueError("ERA5 routing requires HydroBASINS topology")
    subbasins = incremental_subbasins(gpd.read_parquet(basins_file), topology)
    baseline = pd.read_parquet(baseline_file)
    cutout = _inflow_m3.open_cutout(cutout_files)
    try:
        series, summary = diagnose_era5_routing(cutout, subbasins, baseline, velocities)
        series.to_parquet(routed_file)
        summary.to_parquet(summary_file, index=False)
    finally:
        cutout.data.close()


if __name__ == "__main__":
    sys.stderr = open(snakemake.log[0], "w", buffering=1)
    write_diagnostics(
        snakemake.input.basins,
        snakemake.input.topology,
        snakemake.input.baseline,
        snakemake.input.cutouts,
        snakemake.params.velocities,
        snakemake.output.routed,
        snakemake.output.summary,
    )
