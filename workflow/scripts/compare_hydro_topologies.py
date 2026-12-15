"""Compare candidate cascade topologies without treating a method as ground truth."""

import argparse
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd

STATUSES = {
    "connected",
    "no_downstream_plant",
    "ambiguous_source",
    "ambiguous_downstream",
    "unassigned_node",
}


def compare_topologies(
    inventory: pd.DataFrame, topologies: dict[str, pd.DataFrame]
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Report plant-level coverage, capacity, and pairwise edge agreement.

    Compare identical inventories, without rewarding methods for silently
    dropping plants. Capacity is a coverage indicator, not evidence that a
    connection is correct. Ambiguous and unassigned records are never counted
    as resolved edges. Neither topology is considered observational truth.
    """
    if len(topologies) < 2:
        raise ValueError("At least two topologies are required")
    if (
        inventory.powerplant_id.isna().any()
        or inventory.powerplant_id.duplicated().any()
    ):
        raise ValueError("Inventory plant identifiers must be unique and non-null")
    plants = inventory.set_index("powerplant_id")[["output_capacity_mw"]].copy()
    plants.index = plants.index.astype(str)
    plants = plants.sort_index()
    capacity = plants.output_capacity_mw.astype(float)
    if not np.isfinite(capacity).all() or (capacity < 0).any():
        raise ValueError("Inventory capacities must be finite and non-negative")
    summary, edges = [], {}
    for name, topology in topologies.items():
        if (
            topology.powerplant_id.isna().any()
            or topology.powerplant_id.duplicated().any()
        ):
            raise ValueError(f"{name}: duplicate or missing plant identifiers")
        frame = topology.set_index("powerplant_id").copy()
        frame.index = frame.index.astype(str)
        if set(frame.index) != set(plants.index):
            raise ValueError(
                f"{name}: topology and inventory must contain the same plant IDs"
            )
        if not frame.status.isin(STATUSES).all():
            raise ValueError(f"{name}: unknown topology resolution status")
        connected = frame.status.eq("connected")
        targets = frame.downstream_powerplant_id
        if (
            targets[connected].isna().any()
            or targets[~connected].notna().any()
            or not set(targets[connected].astype(str)).issubset(frame.index)
        ):
            raise ValueError(f"{name}: inconsistent resolved edge records")
        edges[name] = set(
            zip(frame.index[connected], targets[connected].astype(str), strict=True)
        )
        for field in [
            "status",
            "downstream_powerplant_id",
            "snap_distance_km",
            "snapping_status",
            "reference_area_km2",
            "reference_pfafstetter_level",
            "pre_reservoir_node_id",
            "reservoir_outlet_status",
            "upstream_area_m2",
            "downstream_distance_km",
            "merit_upstream_area_km2",
            "merit_snap_distance_km",
            "upstream_area_ratio",
        ]:
            if field in frame:
                plants[f"{name}__{field}"] = frame[field]
        for status in sorted(STATUSES):
            selected = frame.status.eq(status).reindex(plants.index)
            summary.append(
                {
                    "method": name,
                    "status": status,
                    "plant_count": int(selected.sum()),
                    "capacity_mw": float(capacity[selected].sum()),
                    "capacity_fraction": float(
                        capacity[selected].sum() / capacity.sum()
                    )
                    if capacity.sum() > 0
                    else np.nan,
                }
            )
    agreement = []
    for a, b in combinations(topologies, 2):
        common = edges[a] & edges[b]
        union = edges[a] | edges[b]
        agreement.append(
            {
                "method_a": a,
                "method_b": b,
                "edges_a": len(edges[a]),
                "edges_b": len(edges[b]),
                "common_edges": len(common),
                "only_a": len(edges[a] - edges[b]),
                "only_b": len(edges[b] - edges[a]),
                "jaccard": len(common) / len(union) if union else np.nan,
                "same_status_plants": int(
                    plants[f"{a}__status"].eq(plants[f"{b}__status"]).sum()
                ),
            }
        )
    return plants.reset_index(), pd.DataFrame(summary), pd.DataFrame(agreement)


def main():
    """Write portable CSV diagnostics from existing model outputs."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--inventory",
        type=Path,
        required=True,
        help="Parquet inventory matching the compared topology outputs",
    )
    parser.add_argument(
        "--topology",
        action="append",
        required=True,
        metavar="NAME=PATH",
        help="Named topology Parquet; repeat for each scenario",
    )
    parser.add_argument(
        "--technology",
        action="append",
        help="Optional explicit technology filter; repeat for each conventional hydro label",
    )
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    columns = ["powerplant_id", "output_capacity_mw"]
    if args.technology:
        columns.append("technology")
    inventory = pd.read_parquet(args.inventory, columns=columns)
    if args.technology:
        inventory = inventory[inventory.technology.isin(args.technology)]
    topologies = {}
    for spec in args.topology:
        name, sep, path = spec.partition("=")
        if not sep or not name or not path or name in topologies:
            parser.error("Provide unique topology NAME=PATH arguments")
        topologies[name] = pd.read_parquet(path)
    tables = compare_topologies(inventory, topologies)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for name, table in zip(
        ("plant_comparison", "method_summary", "edge_agreement"), tables, strict=True
    ):
        table.to_csv(args.output_dir / f"{name}.csv", index=False)


if __name__ == "__main__":
    main()
