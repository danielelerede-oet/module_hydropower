"""Compare ordinary and exact-outlet reservoir-aware residuals using cached data."""

import argparse
import sys
from contextlib import ExitStack
from pathlib import Path

import geopandas as gpd
import pandas as pd
import xarray as xr

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "workflow/scripts"))
from _glofas_reservoir_balance import (  # noqa: E402
    match_reservoir_outlets,
    sampling_cells,
)
from powerplants_build_topology import read_glofas_static  # noqa: E402
from powerplants_diagnose_glofas_residuals import diagnose_residuals  # noqa: E402
from powerplants_get_glofas_discharge import (  # noqa: E402
    sample_native_discharge,
    topology_cells,
)


def main():
    """Compare both diagnostics at identical occupied nodes and time support."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case-dir", type=Path, required=True)
    parser.add_argument("--ldd", type=Path, required=True)
    parser.add_argument("--reservoirs", type=Path, required=True)
    parser.add_argument("--discharge", type=Path)
    parser.add_argument(
        "--methods",
        nargs="+",
        default=["ldd_nearest", "ldd_catchment_area"],
        help="Previously computed topology filenames without the .parquet suffix",
    )
    args = parser.parse_args()
    inventory = gpd.read_parquet(args.case_dir / "powerplants.parquet")
    selection = pd.read_csv(
        args.case_dir / "inventory_selection.csv", dtype={"powerplant_id": str}
    )
    names = selection.set_index("powerplant_id").Name
    output = args.case_dir / "reservoir_aware"
    output.mkdir(exist_ok=True)
    with ExitStack() as stack:
        ldd_file = stack.enter_context(xr.open_dataset(args.ldd))
        reservoir_file = stack.enter_context(xr.open_dataset(args.reservoirs))
        native = (
            stack.enter_context(xr.open_dataset(args.discharge))
            if args.discharge
            else None
        )
        ldd = read_glofas_static(ldd_file, "ldd").load()
        reservoirs = read_glofas_static(reservoir_file, "res").load()
        topologies = {
            method: pd.read_parquet(args.case_dir / f"{method}.parquet")
            for method in args.methods
        }
        for method, topology in topologies.items():
            matches = match_reservoir_outlets(topology, inventory, ldd, reservoirs)
            node_names = (
                topology.dropna(subset=["drainage_node_id"])
                .groupby("drainage_node_id")
                .powerplant_id.agg(lambda ids: ", ".join(names[pid] for pid in ids))
            )
            matches["plants"] = matches.drainage_node_id.map(node_names)
            matches.to_parquet(output / f"{method}_matches.parquet", index=False)
            print(f"\n{method}", flush=True)
            print(
                matches[
                    ["plants", "reservoir_id", "match_status", "inlet_node_ids"]
                ].to_string(index=False),
                flush=True,
            )
            if native is None:
                continue
            cells = topology_cells(topology)
            all_cells = sampling_cells(cells, topology, matches)
            discharge = sample_native_discharge(native, all_cells)
            baseline, ordinary = diagnose_residuals(
                topology, discharge[cells.index], [0.5, 1, 2]
            )
            aware, corrected = diagnose_residuals(
                topology, discharge, [0.5, 1, 2], matches
            )
            if not ordinary[["case", "drainage_node_id", "valid_steps"]].equals(
                corrected[["case", "drainage_node_id", "valid_steps"]]
            ):
                raise ValueError(
                    "Ordinary and reservoir-aware diagnostics have different temporal support"
                )
            baseline.to_parquet(output / f"{method}_ordinary.parquet")
            aware.to_parquet(output / f"{method}_aware.parquet")
            comparison = (
                ordinary[["case", "drainage_node_id", "negative_volume_m3"]]
                .rename(columns={"negative_volume_m3": "ordinary_negative_volume_m3"})
                .merge(
                    corrected.rename(
                        columns={"negative_volume_m3": "aware_negative_volume_m3"}
                    ),
                    on=["case", "drainage_node_id"],
                    validate="one_to_one",
                )
            )
            comparison["plants"] = comparison.drainage_node_id.map(node_names)
            comparison.to_csv(output / f"{method}_comparison.csv", index=False)
            print(
                comparison.groupby("case")[
                    ["ordinary_negative_volume_m3", "aware_negative_volume_m3"]
                ]
                .sum()
                .div(1e9)
                .rename(
                    columns={
                        "ordinary_negative_volume_m3": "ordinary_negative_volume_km3",
                        "aware_negative_volume_m3": "aware_negative_volume_km3",
                    }
                )
                .to_string(),
                flush=True,
            )
            print(
                comparison.loc[
                    comparison.reservoir_match_status.eq("matched"),
                    [
                        "plants",
                        "case",
                        "ordinary_negative_volume_m3",
                        "aware_negative_volume_m3",
                        "inlet_minus_outlet_volume_m3",
                    ],
                ].to_string(index=False),
                flush=True,
            )


if __name__ == "__main__":
    main()
