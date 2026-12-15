"""Compare HydroBASINS resolutions against previously computed LDD topologies."""

import argparse
import sys
from pathlib import Path

import geopandas as gpd
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "workflow/scripts"))
from compare_hydro_topologies import compare_topologies  # noqa: E402
from powerplants_build_topology import hydrobasins_topology  # noqa: E402


def main():
    """Read one continent and resolution at a time; preserve earlier results."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case-dir", type=Path, required=True)
    parser.add_argument("--basins-root", type=Path, required=True)
    parser.add_argument(
        "--continent",
        required=True,
        choices=["af", "as", "ar", "au", "eu", "gr", "na", "sa", "si"],
    )
    parser.add_argument(
        "--levels",
        nargs="+",
        default=["08", "10", "12"],
        choices=[f"{level:02d}" for level in range(1, 13)],
    )
    args = parser.parse_args()
    plants = gpd.read_parquet(args.case_dir / "powerplants.parquet")
    selection = pd.read_csv(
        args.case_dir / "inventory_selection.csv", dtype={"powerplant_id": str}
    )
    names = selection.set_index("powerplant_id").Name
    topologies = {
        name: pd.read_parquet(args.case_dir / f"{filename}.parquet")
        for name, filename in [
            ("hydrobasins_06", "hydrobasins"),
            ("ldd_nearest", "ldd_nearest"),
            ("ldd_catchment_area", "ldd_catchment_area"),
        ]
    }
    output = args.case_dir / "basin_resolution"
    output.mkdir(exist_ok=True)
    for level in args.levels:
        path = (
            args.basins_root
            / f"hybas_{args.continent}_lev01-12_v1c"
            / f"hybas_{args.continent}_lev{level}_v1c.shp"
        )
        name = f"hydrobasins_{level}"
        # Retain the complete drainage graph, but read polygon geometry only
        # around the plant inventory. Do not truncate downstream river paths.
        graph = gpd.read_file(
            path, columns=["HYBAS_ID", "NEXT_DOWN"], ignore_geometry=True
        )
        local = gpd.read_file(
            path,
            columns=["HYBAS_ID", "NEXT_DOWN"],
            bbox=tuple(plants.to_crs(4326).total_bounds),
        )
        topology = hydrobasins_topology(plants, local, drainage_graph=graph)
        topology.attrs = {"topology_method": "hydrobasins", "pfafstetter_level": level}
        topologies[name] = topology
        topology.to_parquet(output / f"{name}.parquet", index=False)
        del local, graph
    comparison, summary, agreement = compare_topologies(plants, topologies)
    comparison.insert(1, "name", comparison.powerplant_id.map(names))
    comparison.to_csv(output / "plant_comparison.csv", index=False)
    summary.to_csv(output / "method_summary.csv", index=False)
    agreement.to_csv(output / "edge_agreement.csv", index=False)
    print(
        summary.pivot(
            index="method", columns="status", values="plant_count"
        ).to_string(),
        flush=True,
    )
    print(
        agreement[["method_a", "method_b", "common_edges", "jaccard"]].to_string(
            index=False
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
