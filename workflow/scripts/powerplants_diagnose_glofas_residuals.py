"""Evaluate signed GloFAS residuals on the same cells used by LDD topology."""

import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pandas as pd
from _glofas_reservoir_balance import prepare_glofas_routing
from _glofas_residuals import (
    signed_incremental_discharge,
    summarize_residuals,
    timestep_seconds,
)

if TYPE_CHECKING:
    snakemake: Any


def diagnose_residuals(
    topology: pd.DataFrame,
    discharge: pd.DataFrame,
    velocities_m_s: list[float],
    reservoir_matches: pd.DataFrame | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return signed daily rates and comparable-volume diagnostics by case.

    Shared plant cells are represented once. Unassigned plants cannot be
    resolved by this diagnostic. Use the common valid time support for each
    cell across sensitivity cases so warm-up truncation does not bias the
    volume comparison. The raw series preserve each case's missing warm-up.
    """
    inflow, discharge, downstream, cases, lags = prepare_glofas_routing(
        topology, discharge, velocities_m_s, reservoir_matches
    )
    seconds = timestep_seconds(discharge.index)
    results = {}
    for case in cases:
        results[case] = signed_incremental_discharge(
            discharge, downstream, lags[case], total_inflow=inflow
        )
    common = pd.DataFrame(True, index=discharge.index, columns=discharge.columns)
    for residual in results.values():
        common &= residual.notna()
    summaries = []
    for case, residual in results.items():
        summary = summarize_residuals(residual.where(common))
        summary["case"] = case
        summary["velocity_m_s"] = (
            float("nan") if cases[case] is None else float(cases[case])
        )
        summary["downstream_lag_days"] = pd.Series(lags[case], dtype="Int64")
        summary["case_missing_steps"] = residual.isna().sum()
        if reservoir_matches is not None:
            matched = reservoir_matches.set_index("drainage_node_id")
            summary["reservoir_match_status"] = matched.match_status
            summary["reservoir_id"] = matched.reservoir_id
            difference = ((inflow - discharge).where(common)).sum(min_count=1) * seconds
            summary["inlet_minus_outlet_volume_m3"] = difference.where(
                matched.match_status.eq("matched")
            )
        summary.index.name = "drainage_node_id"
        summaries.append(summary.reset_index())
    series = pd.concat(results, names=["case", "time"])
    series.columns = series.columns.astype(str)
    series.attrs = {
        "units": "m3/s",
        "glofas_version": "4.0",
        "diagnostic_only": True,
        "reservoir_aware": reservoir_matches is not None,
        "unassigned_powerplants": topology.loc[
            topology.drainage_node_id.isna(), "powerplant_id"
        ].tolist(),
    }
    summary = pd.concat(summaries, ignore_index=True)
    summary.attrs = {
        "diagnostic_only": True,
        "reservoir_aware": reservoir_matches is not None,
        "volume_comparison": "common valid days per node across cases",
    }
    return series, summary


def write_diagnostics(
    topology_file: Path,
    discharge_files: list[str],
    velocities: list[float],
    residual_file: Path,
    summary_file: Path,
    reservoir_matches_file: Path | None = None,
) -> None:
    """Combine yearly native discharge without resetting lags at year boundaries."""
    topology = pd.read_parquet(topology_file)
    discharge = pd.concat(
        [pd.read_parquet(path) for path in discharge_files]
    ).sort_index()
    matches = (
        pd.read_parquet(reservoir_matches_file)
        if reservoir_matches_file is not None
        else None
    )
    residual, summary = diagnose_residuals(topology, discharge, velocities, matches)
    residual.to_parquet(residual_file)
    summary.to_parquet(summary_file, index=False)


if __name__ == "__main__":
    sys.stderr = open(snakemake.log[0], "w", buffering=1)
    write_diagnostics(
        snakemake.input.topology,
        snakemake.input.discharge,
        snakemake.params.velocities,
        snakemake.output.residual,
        snakemake.output.summary,
        snakemake.input.reservoir_matches[0]
        if snakemake.input.reservoir_matches
        else None,
    )
