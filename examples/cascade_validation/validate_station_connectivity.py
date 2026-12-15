"""Audit previously sampled gauge cells against a GloFAS LDD plant topology."""

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import xarray as xr

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "workflow/scripts"))
from _glofas_ldd import containing_cell, great_circle_km, trace_drainage  # noqa: E402
from _glofas_reservoir_balance import aligned_static_map  # noqa: E402
from powerplants_build_topology import read_glofas_static  # noqa: E402


def trace_relationship(graph, source, target, lat, lon, reservoirs):
    """Return grid-path length and mapped reservoirs before the target."""
    node = source
    steps = 0
    distance = 0.0
    intervening = set()
    while node is not None:
        if node == target:
            return steps, distance, intervening
        value = reservoirs.flat[node]
        if np.isfinite(value) and value > 0:
            intervening.add(int(value))
        nxt = graph[node]
        if nxt is not None:
            a, b = divmod(node, len(lon))
            c, d = divmod(nxt, len(lon))
            distance += float(great_circle_km(lat[a], lon[b], lat[c], lon[d]))
        node = nxt
        steps += 1
    return None


def audit_connectivity(
    topology, matches, sampled_cells, eligible, ldd, area, reservoirs, names
):
    """Report exact-cell and connected pairs; do not infer correction factors."""
    spacing = topology.attrs["grid_spacing_degrees"]
    lat = topology.attrs["first_latitude"] - spacing * np.arange(ldd.shape[0])
    lon = topology.attrs["first_longitude"] + spacing * np.arange(ldd.shape[1])
    stations = {}
    for station, locations in sampled_cells.items():
        if len(locations) != 1:
            raise ValueError(f"Unresolved sampling coordinates for station {station}")
        cell = containing_cell(lat, lon, *locations[0])
        if cell is None:
            raise ValueError(
                f"Sampling coordinates outside the grid for station {station}"
            )
        stations[station] = cell
    nodes = set(topology.drainage_node_id.dropna().astype(int))
    graph = trace_drainage(
        ldd,
        set(stations.values()) | nodes,
        periodic_longitude=bool(np.isclose(spacing * len(lon), 360.0)),
    )
    matches = matches.set_index("drainage_node_id")
    rows = []
    for station, cell in stations.items():
        for node in sorted(nodes):
            up = trace_relationship(graph, cell, node, lat, lon, reservoirs)
            down = (
                None
                if up is not None
                else trace_relationship(graph, node, cell, lat, lon, reservoirs)
            )
            if up is None and down is None:
                continue
            steps, distance, intervening = up if up is not None else down
            members = topology.loc[topology.drainage_node_id.eq(node), "powerplant_id"]
            station_area, plant_area = area.flat[cell], area.flat[node]
            ratio = (
                station_area / plant_area
                if np.isfinite(plant_area) and plant_area > 0
                else np.nan
            )
            rows.append(
                {
                    "station_id": station,
                    "holdout_eligible": station in eligible,
                    "station_node_id": cell,
                    "plant_node_id": node,
                    "plants": "; ".join(members.map(names)),
                    "relation": "same_cell"
                    if cell == node
                    else "station_upstream"
                    if up is not None
                    else "station_downstream",
                    "path_cells": steps,
                    "path_km": distance,
                    "station_area_km2": station_area / 1e6,
                    "plant_area_km2": plant_area / 1e6,
                    "area_ratio": ratio,
                    "reservoirs_on_path": ";".join(map(str, sorted(intervening))),
                    "reservoir_match_status": matches.loc[node, "match_status"],
                }
            )
    return pd.DataFrame(rows)


def verify_station_metadata(sampled, stations, matching):
    """Check original GRDC areas and matching provenance against recovered cells."""
    if not stations.station_id.is_unique or not matching.station_id.is_unique:
        raise ValueError("Station metadata and matching IDs must be unique")
    metadata = stations.merge(
        matching,
        on="station_id",
        suffixes=("_grdc", "_matching"),
        validate="one_to_one",
    ).set_index("station_id")
    metadata = metadata.loc[list(sampled)].copy()
    coordinates = np.array([sampled[station][0] for station in metadata.index])
    if not np.allclose(
        coordinates, metadata[["grid_lat", "grid_lon"]], rtol=0, atol=1e-6
    ):
        raise ValueError("Recovered sampling cells disagree with the original matching")
    if not np.allclose(metadata.catchment_km2, metadata.GRDC_km2, rtol=0, atol=1e-6):
        raise ValueError("GRDC reference area differs between metadata and matching")
    metadata["station_area_error_pct"] = (
        metadata.matched_km2
        / metadata.catchment_km2.where(metadata.catchment_km2.gt(0))
        - 1
    ) * 100
    metadata["station_area_verified"] = (
        metadata.status.eq("matched")
        & metadata.station_area_error_pct.abs().le(20 + 1e-6)
        & metadata.distance_km.le(15 + 1e-6)
    )
    return metadata[
        [
            "station_grdc",
            "river_grdc",
            "catchment_km2",
            "distance_km",
            "station_area_error_pct",
            "station_area_verified",
        ]
    ].reset_index()


def main():
    """Use recovered native cell centres, not approximate gauge coordinates."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case-dir", type=Path, required=True)
    parser.add_argument("--sampled-cells", type=Path, required=True)
    parser.add_argument("--ldd", type=Path, required=True)
    parser.add_argument("--uparea", type=Path, required=True)
    parser.add_argument("--reservoirs", type=Path, required=True)
    parser.add_argument("--station-metadata", type=Path)
    parser.add_argument("--station-matching", type=Path)
    args = parser.parse_args()
    base = args.case_dir
    topology = pd.read_parquet(base / "ldd_catchment_area_reservoir_aware.parquet")
    matches = pd.read_parquet(base / "ldd_catchment_area_reservoir_matches.parquet")
    names = (
        pd.read_csv(base / "inventory_selection.csv", dtype={"powerplant_id": str})
        .set_index("powerplant_id")
        .Name
    )
    eligible = set(
        pd.read_csv(
            base / "discharge_bias/holdout_metrics.csv", dtype={"station_id": str}
        ).station_id
    )
    sampled = json.loads(args.sampled_cells.read_text())
    with (
        xr.open_dataset(args.ldd) as d,
        xr.open_dataset(args.uparea) as a,
        xr.open_dataset(args.reservoirs) as r,
    ):
        result = audit_connectivity(
            topology,
            matches,
            sampled,
            eligible,
            aligned_static_map(read_glofas_static(d, "ldd"), topology),
            aligned_static_map(read_glofas_static(a, "uparea"), topology),
            aligned_static_map(read_glofas_static(r, "res"), topology),
            names,
        )
    if bool(args.station_metadata) != bool(args.station_matching):
        parser.error("Provide both station metadata and original matching, or neither")
    if args.station_metadata is not None:
        verified = verify_station_metadata(
            sampled,
            pd.read_csv(args.station_metadata, dtype={"station_id": str}),
            pd.read_csv(args.station_matching, dtype={"station_id": str}),
        )
        result = result.merge(verified, on="station_id", validate="many_to_one")
        result["observed_area_to_plant_ratio"] = (
            result.catchment_km2 / result.plant_area_km2
        )
        print(
            "Verified original area matches:",
            int(verified.station_area_verified.sum()),
            "of",
            len(verified),
        )
    result.to_csv(base / "discharge_bias/station_plant_connectivity.csv", index=False)
    print("Connected pairs:", len(result))
    print("Exact sampling-cell matches:")
    print(result.loc[result.relation.eq("same_cell")].to_string(index=False))
    print(
        "Eligible upstream candidates within 20% area difference, no mapped intermediate reservoir:"
    )
    print(
        result.loc[
            result.holdout_eligible
            & result.relation.eq("station_upstream")
            & result.area_ratio.between(0.8, 1.2)
            & result.reservoirs_on_path.eq("")
        ].to_string(index=False)
    )


if __name__ == "__main__":
    main()
