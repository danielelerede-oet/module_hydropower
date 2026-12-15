"""Export a conservative, node-level inflow and transfer representation."""

import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pandas as pd
from _glofas_balance import reconstruct_water_balance
from _glofas_reservoir_balance import prepare_glofas_routing

if TYPE_CHECKING:
    snakemake: Any


def reconstruct_glofas_balance(topology, discharge, velocities, reservoir_matches=None):
    """Build alternative lag cases on the same native cells as the topology.

    This produces a candidate effective water-balance representation, not a
    calibrated hydrological model or a per-plant allocation. Shared drainage
    nodes appear once. No global, country or plant bias factor is assumed.
    """
    inflow, outflow, downstream, cases, lag_cases = prepare_glofas_routing(
        topology, discharge, velocities, reservoir_matches
    )
    series, summaries = {}, []
    for case in cases:
        lags = lag_cases[case]
        quantities, summary = reconstruct_water_balance(
            outflow, downstream, lags, inflow
        )
        series[case] = pd.concat(quantities, names=["quantity", "time"])
        summary["case"] = case
        summary["downstream_node_id"] = summary.drainage_node_id.map(downstream).astype(
            "Int64"
        )
        summary["downstream_lag_days"] = summary.drainage_node_id.map(lags).astype(
            "Int64"
        )
        if reservoir_matches is not None:
            summary["reservoir_match_status"] = summary.drainage_node_id.map(
                reservoir_matches.set_index("drainage_node_id").match_status
            )
        else:
            summary["reservoir_match_status"] = "reservoir_matching_disabled"
        summaries.append(summary)
    result = pd.concat(series, names=["case", "quantity", "time"])
    result.columns = result.columns.astype(str)
    result.attrs = {
        "volume_units": "m3 per day",
        "delivery_fraction_units": "dimensionless",
        "topology_method": "glofas_ldd",
        "glofas_version": "4.0",
        "reservoir_aware": reservoir_matches is not None,
        "candidate_effective_balance": True,
        "independently_validated": False,
        "unassigned_powerplants": topology.loc[
            topology.drainage_node_id.isna(), "powerplant_id"
        ].tolist(),
        "transfer_convention": "Apply the receiving node delivery fraction to delayed upstream releases; do not also subtract reference removal.",
    }
    summary = pd.concat(summaries, ignore_index=True)
    summary.attrs = {
        "volume_comparison": "valid arrivals within each case; do not compare totals on different time support",
        "candidate_effective_balance": True,
    }
    return result, summary


def write_balance(
    topology_file: Path,
    discharge_files: list[str],
    velocities: list[float],
    balance_file: Path,
    summary_file: Path,
    reservoir_matches_file: Path | None = None,
):
    """Combine native discharge across years before computing travel delays."""
    topology = pd.read_parquet(topology_file)
    discharge = pd.concat(
        [pd.read_parquet(path) for path in discharge_files]
    ).sort_index()
    matches = (
        pd.read_parquet(reservoir_matches_file)
        if reservoir_matches_file is not None
        else None
    )
    balance, summary = reconstruct_glofas_balance(
        topology, discharge, velocities, matches
    )
    balance.to_parquet(balance_file)
    summary.to_parquet(summary_file, index=False)


if __name__ == "__main__":
    sys.stderr = open(snakemake.log[0], "w", buffering=1)
    write_balance(
        snakemake.input.topology,
        snakemake.input.discharge,
        snakemake.params.velocities,
        snakemake.output.balance,
        snakemake.output.summary,
        snakemake.input.reservoir_matches[0]
        if snakemake.input.reservoir_matches
        else None,
    )
