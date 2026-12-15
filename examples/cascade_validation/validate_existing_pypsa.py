"""Compare cascade methods using existing PyPSA plant inventories and hydrology."""

import argparse
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import xarray as xr

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "workflow/scripts"))
from compare_hydro_topologies import compare_topologies  # noqa: E402
from powerplants_build_topology import (  # noqa: E402
    glofas_ldd_topology,
    hydrobasins_topology,
    read_glofas_static,
    reference_catchment_areas,
)
from powerplants_diagnose_glofas_residuals import diagnose_residuals  # noqa: E402
from powerplants_get_glofas_discharge import (  # noqa: E402
    sample_native_discharge,
    topology_cells,
)


def convert_inventory(path: Path, year: int) -> tuple[gpd.GeoDataFrame, pd.DataFrame]:
    """Preserve input identifiers and explicitly report excluded hydro records."""
    hydro = pd.read_csv(path).loc[lambda df: df.Fueltype.eq("Hydro")].copy()
    hydro["powerplant_id"] = hydro["Unnamed: 0"].astype(str)
    if not hydro.powerplant_id.is_unique:
        raise ValueError("Duplicate powerplant IDs")
    hydro["technology"] = hydro.Technology.map(
        {"Run-Of-River": "run of river", "Reservoir": "reservoir"}
    )
    reason = pd.Series("included", index=hydro.index)
    reason.loc[hydro.Technology.eq("Pumped Storage") | hydro.Set.eq("Storage")] = (
        "storage_or_pumped"
    )
    reason.loc[reason.eq("included") & hydro.technology.isna()] = "unknown_technology"
    dates = hydro[["DateIn", "DateOut"]].apply(pd.to_numeric, errors="coerce")
    reason.loc[reason.eq("included") & dates.isna().any(axis=1)] = (
        "unknown_operating_year"
    )
    reason.loc[
        reason.eq("included") & ~((dates.DateIn <= year) & (year < dates.DateOut))
    ] = "outside_operating_year"
    valid = (
        np.isfinite(hydro[["lat", "lon", "Capacity"]].to_numpy(dtype=float)).all(axis=1)
        & hydro.lat.between(-90, 90)
        & hydro.lon.between(-180, 180)
        & (hydro.Capacity > 0)
    )
    reason.loc[reason.eq("included") & ~valid] = "invalid_coordinates_or_capacity"
    hydro["selection"] = reason
    active = hydro.loc[reason.eq("included")].copy()
    if "hydraulic_resource_id" not in active:
        active["hydraulic_resource_id"] = pd.NA
    active = active.rename(
        columns={
            "Capacity": "output_capacity_mw",
            "DateIn": "start_year",
            "DateOut": "end_year",
        }
    )
    plants = gpd.GeoDataFrame(
        active, geometry=gpd.points_from_xy(active.lon, active.lat), crs=4326
    )
    return plants, hydro


def main():
    """Run three topology methods on one historical inventory without downloads."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plants", type=Path, required=True)
    parser.add_argument(
        "--basins",
        type=Path,
        required=True,
        help="Complete continent-level HydroBASINS shapefile",
    )
    parser.add_argument("--ldd", type=Path, required=True)
    parser.add_argument("--uparea", type=Path, required=True)
    parser.add_argument(
        "--discharge", type=Path, help="Optional raw native daily GloFAS cutout"
    )
    parser.add_argument("--year", type=int, default=2023)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    plants, selection = convert_inventory(args.plants, args.year)
    selection[
        ["powerplant_id", "Name", "Technology", "Set", "Capacity", "selection"]
    ].to_csv(args.output / "inventory_selection.csv", index=False)
    print(
        selection.groupby("selection").Capacity.agg(["count", "sum"]).to_string(),
        flush=True,
    )
    # Use the same unadjusted plant coordinates for every method, so coastal
    # exclusions and coordinate uncertainty are visible in the comparison.
    plants[
        [
            "powerplant_id",
            "output_capacity_mw",
            "technology",
            "start_year",
            "end_year",
            "geometry",
            "hydraulic_resource_id",
        ]
    ].to_parquet(args.output / "powerplants.parquet", index=False)
    basins = gpd.read_file(args.basins, columns=["HYBAS_ID", "NEXT_DOWN", "UP_AREA"])
    topologies = {"hydrobasins": hydrobasins_topology(plants, basins)}
    reference_areas = reference_catchment_areas(plants, basins)
    del basins
    with xr.open_dataset(args.ldd) as ldd, xr.open_dataset(args.uparea) as area:
        directions = read_glofas_static(ldd, "ldd").load()
        upstream = read_glofas_static(area, "uparea").load()
        topologies["ldd_nearest"] = glofas_ldd_topology(plants, directions)
        topologies["ldd_catchment_area"] = glofas_ldd_topology(
            plants,
            directions,
            upstream,
            {
                "method": "catchment_area",
                "search_radius_km": 15,
                "area_tolerance": 0.20,
                "on_unmatched": "nearest",
            },
            reference_areas=reference_areas,
        )
    del directions, upstream
    for name, topology in topologies.items():
        topology.attrs["topology_method"] = (
            "hydrobasins" if name == "hydrobasins" else "glofas_ldd"
        )
        if name != "hydrobasins":
            topology.attrs["glofas_version"] = "4.0"
        topology.to_parquet(args.output / f"{name}.parquet", index=False)
    comparison, summary, agreement = compare_topologies(plants, topologies)
    comparison.insert(
        1, "name", comparison.powerplant_id.map(plants.set_index("powerplant_id").Name)
    )
    for name, frame in zip(
        ("plant_comparison", "method_summary", "edge_agreement"),
        (comparison, summary, agreement),
        strict=True,
    ):
        frame.to_csv(args.output / f"{name}.csv", index=False)
    print(
        summary[["method", "status", "plant_count", "capacity_mw"]].to_string(
            index=False
        ),
        flush=True,
    )
    print(agreement.to_string(index=False), flush=True)
    if args.discharge is not None:
        for name in ("ldd_nearest", "ldd_catchment_area"):
            topology = topologies[name]
            try:
                with xr.open_dataset(args.discharge) as dataset:
                    discharge = sample_native_discharge(
                        dataset, topology_cells(topology)
                    )
                expected = pd.date_range(
                    f"{args.year}-01-01", f"{args.year}-12-31", freq="D"
                )
                if not discharge.index.equals(expected):
                    raise ValueError(
                        "Raw discharge does not cover the requested calendar year"
                    )
                residual, diagnostic = diagnose_residuals(
                    topology, discharge, [0.5, 1, 2]
                )
                residual.to_parquet(args.output / f"{name}_residuals.parquet")
                diagnostic.to_csv(
                    args.output / f"{name}_residual_summary.csv", index=False
                )
                print(f"{name} residual diagnostics:", flush=True)
                print(
                    diagnostic.groupby("case")[
                        [
                            "valid_steps",
                            "negative_steps",
                            "positive_volume_m3",
                            "negative_volume_m3",
                        ]
                    ]
                    .sum()
                    .to_string(),
                    flush=True,
                )
            except ValueError as exc:
                # Preserve the topology comparison even when an existing cutout
                # cannot support all selected cells; never fill missing water.
                print(f"{name}: discharge diagnostic unavailable: {exc}", flush=True)


if __name__ == "__main__":
    main()
