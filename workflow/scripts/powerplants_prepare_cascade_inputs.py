"""Model-independent hydraulic resource, turbine and transfer inputs."""

import sys
from typing import TYPE_CHECKING, Any

import numpy as np
import pandas as pd

if __package__:
    from ._glofas_residuals import routing_cases, travel_time_lags
    from ._hydraulic_attributes import read_hydraulic_attributes
    from ._hydro_topology import next_occupied_nodes
else:
    from _glofas_residuals import routing_cases, travel_time_lags
    from _hydraulic_attributes import read_hydraulic_attributes
    from _hydro_topology import next_occupied_nodes

if TYPE_CHECKING:
    snakemake: Any


def prepare_cascade_inputs(
    topology,
    resources,
    members,
    attributes,
    inflow,
    velocities,
    reservoir_technology,
    ror_technology,
    basin_distances=None,
):
    """Expose physical inputs without silently resolving missing information.

    A resource has one storage volume and one local source at its drainage
    node. Each member has an independent electrical conversion and flow
    limit. Both turbine discharge and spill follow the same outgoing edge.
    The existing common inflow file supplies receiving-node delivery factors.
    No reservoir initial state, cyclic boundary or electrical bus is inferred.
    """
    if any(
        not frame[key].is_unique or frame[key].isna().any()
        for frame, key in [
            (topology, "powerplant_id"),
            (resources, "resource_id"),
            (members, "powerplant_id"),
            (attributes, "powerplant_id"),
        ]
    ):
        raise ValueError("Unique non-null plant and resource identifiers required")
    if set(members.powerplant_id) != set(topology.powerplant_id):
        raise ValueError("Resource membership must cover the topology inventory")
    if not set(members.resource_id).issubset(resources.resource_id):
        raise ValueError("Unknown hydraulic resource member")
    params = [
        "net_head_m",
        "turbine_efficiency",
        "usable_volume_m3",
        "hydraulic_parameter_source",
        "reservoir_id",
    ]
    attributes = attributes.copy()
    physical = ["net_head_m", "turbine_efficiency", "usable_volume_m3"]
    for column in physical:
        # Backward compatibility with reviewed-parameter tables lacking the
        # new per-quantity provenance fields.
        if column + "_quality" not in attributes:
            attributes[column + "_quality"] = np.where(
                attributes[column].notna(), "reviewed", "missing"
            )
        if column + "_source" not in attributes:
            attributes[column + "_source"] = (
                attributes.hydraulic_parameter_source.where(attributes[column].notna())
            )
    provenance_columns = [
        column + suffix for column in physical for suffix in ("_quality", "_source")
    ]
    turbines = members.merge(
        attributes[["powerplant_id", *params, *provenance_columns]],
        on="powerplant_id",
        how="left",
        validate="one_to_one",
    )
    turbines["electric_mwh_per_m3"] = (
        1000 * 9.80665 / 3.6e9 * turbines.net_head_m * turbines.turbine_efficiency
    )
    documented = (
        turbines.hydraulic_parameter_source.fillna("").astype(str).str.strip().ne("")
    )
    valid = (
        np.isfinite(turbines.output_capacity_mw)
        & turbines.output_capacity_mw.gt(0)
        & np.isfinite(turbines.net_head_m)
        & turbines.net_head_m.gt(0)
        & np.isfinite(turbines.turbine_efficiency)
        & turbines.turbine_efficiency.gt(0)
        & turbines.turbine_efficiency.le(1)
        & documented
    )
    turbines["parameter_status"] = np.where(
        valid, "complete", "missing_or_invalid_conversion"
    )
    turbines["electric_mwh_per_m3"] = turbines.electric_mwh_per_m3.where(valid)
    turbines["max_turbine_flow_m3_s"] = (
        turbines.output_capacity_mw / turbines.electric_mwh_per_m3 / 3600
    ).where(valid)
    resources = resources.copy()
    resources["usable_volume_m3"] = np.nan
    resources["storage_status"] = "missing_storage"
    resources["storage_quality"] = "missing"
    resources["storage_source"] = pd.Series(
        pd.NA, index=resources.index, dtype="string"
    )
    resources["conversion_complete"] = False
    resources["reported_reservoir_conflict"] = False
    # The source reservoir ID is informative, not permission to create
    # separate storage volumes for multiple resources at the same reservoir.
    reported = (
        turbines.dropna(subset=["reservoir_id"]).groupby("reservoir_id").resource_id
    )
    conflicting = set(reported.nunique().loc[lambda x: x.gt(1)].index)
    for idx, resource in resources.iterrows():
        group = turbines.loc[turbines.resource_id.eq(resource.resource_id)]
        resources.at[idx, "conversion_complete"] = bool(
            len(group) and group.parameter_status.eq("complete").all()
        )
        resources.at[idx, "reported_reservoir_conflict"] = group.reservoir_id.isin(
            conflicting
        ).any()
        supplied = group.usable_volume_m3.dropna()
        reviewed = supplied.loc[
            group.loc[supplied.index, "usable_volume_m3_quality"].eq("reviewed")
        ]
        # Shared storage is a resource parameter. A reviewed value on any
        # member takes precedence over estimated values on other members.
        if not reviewed.empty:
            supplied = reviewed
        # A reviewed volume on one or several parallel members describes
        # the same resource. Never sum repeated storage capacities.
        if len(supplied) and (
            not np.isfinite(supplied).all()
            or supplied.lt(0).any()
            or not documented.loc[supplied.index].all()
        ):
            status = "invalid_storage"
        elif len(supplied) and not np.allclose(
            supplied, supplied.iloc[0], rtol=1e-9, atol=1e-6
        ):
            status = "conflicting_shared_storage"
        elif group.technology.eq(reservoir_technology).all() and len(group):
            status = (
                "reviewed"
                if len(supplied) and supplied.iloc[0] > 0
                else "missing_storage"
            )
        elif group.technology.eq(ror_technology).all() and len(group):
            status = "reviewed" if len(supplied) else "run_of_river_zero_storage"
        else:
            status = "unresolved_technology"
        resources.at[idx, "storage_status"] = status
        if status == "reviewed":
            resources.at[idx, "usable_volume_m3"] = float(supplied.iloc[0])
            quality = "reviewed" if not reviewed.empty else "estimated"
            resources.at[idx, "storage_status"] = quality
            resources.at[idx, "storage_quality"] = quality
            resources.at[idx, "storage_source"] = "; ".join(
                group.loc[supplied.index, "usable_volume_m3_source"]
                .dropna()
                .astype(str)
                .unique()
            )
        elif status == "run_of_river_zero_storage":
            resources.at[idx, "usable_volume_m3"] = 0.0
            resources.at[idx, "storage_quality"] = "assumed_zero_ror"
            resources.at[idx, "storage_source"] = (
                "Run-of-river without specified pondage"
            )

    nodes = topology.dropna(subset=["drainage_node_id"])[
        ["drainage_node_id", "downstream_node_id"]
    ].drop_duplicates()
    if nodes.drainage_node_id.duplicated().any():
        raise ValueError("Inconsistent downstream assignments")
    downstream = {
        int(n): None if pd.isna(d) else int(d)
        for n, d in nodes.itertuples(index=False, name=None)
    }
    next_occupied_nodes(downstream, downstream)
    by_node = (
        resources.dropna(subset=["drainage_node_id"])
        .groupby("drainage_node_id")
        .resource_id.agg(list)
    )
    unique = {int(n): ids[0] for n, ids in by_node.items() if len(ids) == 1}
    valid_resource = resources.status.isin(["connected", "no_downstream_resource"])
    unique = {
        n: rid
        for n, rid in unique.items()
        if rid in set(resources.loc[valid_resource, "resource_id"])
    }
    resources["local_inflow_column"] = resources.drainage_node_id.astype(
        "string"
    ).where(resources.resource_id.isin(unique.values()))
    resources["parameter_complete"] = (
        valid_resource
        & resources.conversion_complete
        & resources.storage_status.isin(
            ["reviewed", "estimated", "run_of_river_zero_storage"]
        )
        & ~resources.reported_reservoir_conflict
    )
    source = inflow.attrs.get("source")
    seconds = inflow.attrs.get("timestep_seconds")
    if (source, seconds) not in {("era5", 3600), ("glofas", 86400)}:
        raise ValueError("Unexpected local inflow source or native timestep")
    local = inflow.xs("local_inflow_m3", level="quantity")
    delivery = inflow.xs("delivery_fraction", level="quantity")
    if (
        not local.index.equals(delivery.index)
        or not local.columns.equals(delivery.columns)
        or set(local.columns) != set(map(str, downstream))
        or not local.index.is_unique
        or not local.columns.is_unique
    ):
        raise ValueError("Local inputs do not match the occupied graph")
    if np.isinf(local.to_numpy()).any() or local.lt(0).any().any():
        raise ValueError(
            "Local source must be non-negative and finite on valid intervals"
        )
    if not (delivery.isna() | (delivery.ge(0) & delivery.le(1))).all().all():
        raise ValueError("Invalid receiving-node delivery fraction")
    cases = routing_cases(velocities)
    if set(cases) != set(local.index.get_level_values("case")):
        raise ValueError("Routing cases do not match the local inflow")
    connected = {n: d for n, d in downstream.items() if d is not None}
    if source == "glofas":
        distance_frame = topology.dropna(subset=["drainage_node_id"])[
            ["drainage_node_id", "downstream_distance_km"]
        ].drop_duplicates()
        if distance_frame.drainage_node_id.duplicated().any():
            raise ValueError("Inconsistent LDD path distances")
        distance = distance_frame.set_index(
            "drainage_node_id"
        ).downstream_distance_km.to_dict()
    else:
        if basin_distances is None or not basin_distances.index.is_unique:
            raise ValueError(
                "ERA5 inter-resource routing requires unique HydroBASINS distances"
            )
        distance = {
            n: basin_distances.get(n, np.nan) - basin_distances.get(d, np.nan)
            for n, d in connected.items()
        }
    distance = {n: float(distance.get(n, np.nan)) for n in connected}
    records, checks = [], []
    for case, speed in cases.items():
        # Missing or non-positive path lengths cannot define a positive-speed
        # delay. Retain the unresolved edge rather than invent a travel time.
        valid_edges = {
            n: d
            for n, d in connected.items()
            if np.isfinite(distance[n]) and distance[n] > 0
        }
        lag = travel_time_lags(
            {n: downstream[n] if n in valid_edges else None for n in downstream},
            {n: distance[n] for n in valid_edges},
            speed,
            seconds,
        )
        for n, d in connected.items():
            steps = 0 if speed is None else lag.get(n)
            records.append(
                {
                    "case": case,
                    "upstream_node_id": n,
                    "downstream_node_id": d,
                    "upstream_resource_id": unique.get(n),
                    "downstream_resource_id": unique.get(d),
                    "distance_km": distance[n],
                    "lag_steps": steps,
                    "lag_hours": steps * seconds / 3600
                    if steps is not None
                    else np.nan,
                    "delivery_fraction_column": str(d),
                    "status": "resolved"
                    if n in unique and d in unique and steps is not None
                    else "unresolved",
                }
            )
        case_local, case_delivery = local.loc[case], delivery.loc[case]
        times = pd.DatetimeIndex(case_local.index)
        if (
            len(times) < 2
            or not ((times[1:] - times[:-1]).total_seconds() == seconds).all()
        ):
            raise ValueError("Local inflow requires a regular native time axis")
        complete = (case_local.notna() & case_delivery.notna()).all(axis=1)
        unresolved = sum(
            n not in unique or d not in unique or (speed is not None and n not in lag)
            for n, d in connected.items()
        )
        missing_plants = int(topology.drainage_node_id.isna().sum())
        checks.append(
            {
                "case": case,
                "native_timestep_seconds": seconds,
                "steps": len(case_local),
                "complete_steps": int(complete.sum()),
                "first_complete_time": complete.index[complete][0]
                if complete.any()
                else pd.NaT,
                "unassigned_plants": missing_plants,
                "unresolved_edges": unresolved,
                "incomplete_resources": int((~resources.parameter_complete).sum()),
                "estimated_storage_resources": int(
                    resources.storage_quality.eq("estimated").sum()
                ),
                "estimated_conversion_turbines": int(
                    turbines[["net_head_m_quality", "turbine_efficiency_quality"]]
                    .eq("estimated")
                    .any(axis=1)
                    .sum()
                ),
                "unmapped_nodes": len(set(downstream) - set(unique)),
                "requires_release_history": any(v > 0 for v in lag.values()),
                "full_period_inputs_complete": bool(
                    complete.all()
                    and not missing_plants
                    and not unresolved
                    and resources.parameter_complete.all()
                    and set(unique) == set(downstream)
                ),
            }
        )
    transfers = pd.DataFrame(
        records,
        columns=[
            "case",
            "upstream_node_id",
            "downstream_node_id",
            "upstream_resource_id",
            "downstream_resource_id",
            "distance_km",
            "lag_steps",
            "lag_hours",
            "delivery_fraction_column",
            "status",
        ],
    )
    transfers["lag_steps"] = transfers.lag_steps.astype("Int64")
    turbines = turbines.drop(
        columns=[
            "usable_volume_m3",
            "usable_volume_m3_quality",
            "usable_volume_m3_source",
        ]
    )
    metadata = {
        "source": source,
        "topology_id": inflow.attrs.get("topology_id"),
        "native_timestep_seconds": seconds,
        "local_profile": "cascade_local_inflow",
        "boundary_conditions": "consumer must specify initial storage and transit history",
        "independently_validated": False,
    }
    summary = pd.DataFrame(checks)
    for frame in (resources, turbines, transfers, summary):
        frame.attrs = metadata
    return resources, turbines, transfers, summary


def write_cascade_inputs(
    topology,
    resources,
    members,
    powerplants,
    inflow,
    outputs,
    velocities,
    technology_mapping,
    basins=None,
    overrides=None,
):
    """Write all candidate interface tables and readiness diagnostics."""
    distances = None
    if basins is not None:
        distances = (
            pd.read_parquet(basins, columns=["HYBAS_ID", "DIST_MAIN"])
            .set_index("HYBAS_ID")
            .DIST_MAIN
        )
    tables = prepare_cascade_inputs(
        pd.read_parquet(topology),
        pd.read_parquet(resources),
        pd.read_parquet(members),
        read_hydraulic_attributes(powerplants, technology_mapping, overrides),
        pd.read_parquet(inflow),
        velocities,
        technology_mapping["reservoir"],
        technology_mapping["run_of_river"],
        distances,
    )
    for table, path in zip(tables, outputs, strict=True):
        table.to_parquet(path, index=False)


if __name__ == "__main__":
    sys.stderr = open(snakemake.log[0], "w", buffering=1)
    write_cascade_inputs(
        snakemake.input.topology,
        snakemake.input.resources,
        snakemake.input.members,
        snakemake.input.powerplants,
        snakemake.input.inflow,
        [
            snakemake.output.resources,
            snakemake.output.turbines,
            snakemake.output.transfers,
            snakemake.output.summary,
        ],
        snakemake.params.velocities,
        snakemake.params.technology_mapping,
        snakemake.input.basins[0] if snakemake.input.basins else None,
        snakemake.input.overrides[0] if snakemake.input.overrides else None,
    )
