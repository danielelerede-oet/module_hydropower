"""Validate conservative incremental ERA5 routing against cached GloFAS diagnostics."""

import argparse
import sys
from pathlib import Path

import atlite
import geopandas as gpd
import numpy as np
import pandas as pd
import xarray as xr

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "workflow/scripts"))
from _era5_routing import route_subbasin_runoff  # noqa: E402
from _glofas_reservoir_balance import (  # noqa: E402
    sampling_cells,
    separate_inflow_outflow,
)
from powerplants_get_glofas_discharge import (  # noqa: E402
    sample_native_discharge,
    topology_cells,
)
from powerplants_get_local_runoff_m3_era5 import local_runoff_m3  # noqa: E402


def main():
    """Compare local runoff using only fully covered incremental catchments."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case-dir", type=Path, required=True)
    parser.add_argument("--subbasins", type=Path, required=True)
    parser.add_argument("--cutout", type=Path, required=True)
    parser.add_argument("--discharge", type=Path, required=True)
    parser.add_argument("--hydrobasins-topology", type=Path, required=True)
    args = parser.parse_args()
    sub = gpd.read_parquet(args.subbasins)
    invalid = ~sub.geometry.is_valid
    if invalid.any():
        print(f"Repairing invalid subbasins: {sub.loc[invalid, 'HYBAS_ID'].tolist()}")
        sub.loc[invalid, "geometry"] = sub.loc[invalid].geometry.buffer(0)
    cutout = atlite.Cutout(args.cutout)
    catchments = sub[["drainage_node_id", "geometry"]].dissolve(
        by="drainage_node_id", as_index=False
    )
    original = local_runoff_m3(cutout, catchments)
    vol = local_runoff_m3(
        cutout,
        sub[["HYBAS_ID", "geometry"]].rename(columns={"HYBAS_ID": "drainage_node_id"}),
    )
    cases, summaries = {}, []
    for label, speed in [
        ("zero_lag", None),
        ("velocity_0.5", 0.5),
        ("velocity_1", 1),
        ("velocity_2", 2),
    ]:
        result, summary = route_subbasin_runoff(vol, sub, speed)
        cases[label] = result
        summaries.append(summary.assign(case=label))
        if speed is None:
            np.testing.assert_allclose(
                result[original.columns], original, rtol=1e-6, atol=0.01
            )
    summary = pd.concat(summaries, ignore_index=True)
    out = args.case_dir / "era5"
    out.mkdir(exist_ok=True)
    pd.concat(cases, names=["case", "time"]).to_parquet(
        out / "kafue_routed_runoff.parquet"
    )
    summary.to_csv(out / "routing_volume_balance.csv", index=False)
    print(summary.to_string(index=False), flush=True)

    topology = pd.read_parquet(
        args.case_dir / "ldd_catchment_area_reservoir_aware.parquet"
    )
    matches = pd.read_parquet(
        args.case_dir / "ldd_catchment_area_reservoir_matches.parquet"
    )
    cells = topology_cells(topology)
    with xr.open_dataset(args.discharge) as native:
        discharge = sample_native_discharge(
            native, sampling_cells(cells, topology, matches)
        )
    inflow, outflow = separate_inflow_outflow(discharge, cells.index, matches)
    hydro = pd.read_parquet(args.hydrobasins_topology)
    ldd = topology.set_index("powerplant_id").drainage_node_id
    rows = []
    for receiver in original.columns:
        plants = hydro.loc[hydro.drainage_node_id.eq(int(receiver)), "powerplant_id"]
        if len(plants) != 1:
            raise ValueError(f"Expected a single plant at validation node {receiver}")
        pid = plants.iloc[0]
        node = int(ldd[pid])
        upstream = cells.index[cells.downstream_node_id.eq(node)]
        # Zero-lag signed GloFAS residual is a diagnostic proxy, not an
        # independent observation of the incremental surface runoff.
        reference = (inflow[node] - outflow[list(upstream)].sum(axis=1)) * 86400
        days = {
            case: frame[receiver].resample("D").sum(min_count=24)
            for case, frame in cases.items()
        }
        joined = pd.DataFrame({"glofas": reference, **days}).dropna()
        for case in cases:
            rows.append(
                {
                    "plant_id": pid,
                    "case": case,
                    "days": len(joined),
                    "era5_km3": joined[case].sum() / 1e9,
                    "glofas_signed_km3": joined.glofas.sum() / 1e9,
                    "pearson_r": joined[case].corr(joined.glofas),
                }
            )
    comparison = pd.DataFrame(rows)
    comparison.to_csv(out / "daily_common_period_comparison.csv", index=False)
    print(comparison.to_string(index=False), flush=True)


if __name__ == "__main__":
    main()
