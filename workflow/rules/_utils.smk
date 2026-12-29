"""Utility functions for the module."""

from snakemake.io import apply_wildcards


def prefer_existing(file_path):
    """Prevents re-downloads even in forced cases.

    Useful for protecting invariable files.
    """

    def resolve_output(wildcards):
        path = apply_wildcards(str(file_path), wildcards)
        return before_update(path) if exists(path) else path

    return resolve_output


def validate_year_config():
    for name, scenario in config["scenarios"].items():
        start = scenario["years"]["start"]
        end = scenario["years"]["end"]
        if not start < end:
            raise ValueError(
                f"Scenario '{name}': start year must be less than end year. "
                f"Found: '{start},{end}'. Remember: end year data is not included!"
            )


def get_scenario(wildcards) -> dict:
    """Configuration of the requested scenario."""
    return config["scenarios"][wildcards.scenario]


def get_basins_file(wildcards) -> str:
    """Global basins file at the Pfafstetter level of the scenario."""
    level = get_scenario(wildcards)["pfafstetter_level"]
    return f"<resources>/automatic/hydrobasins/global_{level}.parquet"


def get_yearly_cutout_files(inflow_source: str):
    """Yearly cutouts of an inflow source covering the years of the scenario."""

    def yearly_cutout_files(wildcards) -> list[str]:
        years = get_scenario(wildcards)["years"]
        return [
            f"<resources>/automatic/shapes/{wildcards.shapes}/cutout/{inflow_source}/{year}.nc"
            for year in range(years["start"], years["end"])
        ]

    return yearly_cutout_files


def get_generation_adjustement_file(wildcards) -> str:
    """Identify which generation adjustment file to use."""
    source = get_scenario(wildcards)["powerplants"]["generation_adjustement"]
    match source:
        case "EIA":
            return "<statistics_eia>"
        case "user":
            return "<statistics_user>"
        case _:
            raise ValueError(f"Invalid generation adjustment option {source}")


def get_local_era5_cutout_files(wildcards) -> list[str]:
    """ERA5 cutouts covering the full incremental catchments of a scenario."""
    scenario = get_scenario(wildcards)
    if scenario["inflow"]["source"] != "era5":
        raise ValueError("Local runoff currently requires inflow.source: era5")
    if (
        scenario.get("cascading", {}).get("topology_method", "hydrobasins")
        != "hydrobasins"
    ):
        raise ValueError("Local runoff currently requires hydrobasins topology")
    years = scenario["years"]
    return [
        f"<resources>/automatic/shapes/{wildcards.shapes}/{wildcards.scenario}/local_catchment_cutout/era5/{year}.nc"
        for year in range(years["start"], years["end"])
    ]


def get_topology_data_file(wildcards) -> str:
    """Select the drainage data required by the configured topology method."""
    method = (
        get_scenario(wildcards)
        .get("cascading", {})
        .get("topology_method", "hydrobasins")
    )
    if method == "hydrobasins":
        return get_basins_file(wildcards)
    if method == "glofas_ldd":
        return "<resources>/automatic/glofas/ldd_v4.nc"
    raise ValueError(f"Unsupported topology method: {method}")


def get_snapping_upstream_area(wildcards) -> list[str]:
    """Retrieve upstream area only when the LDD snapping method requires it."""
    cascading = get_scenario(wildcards).get("cascading", {})
    snapping = cascading.get("river_snapping", {}).get("method", "nearest")
    if snapping in {"catchment_area", "merit_hydro"} or cascading.get(
        "reservoir_aware_diagnostic", False
    ):
        if cascading.get("topology_method", "hydrobasins") != "glofas_ldd":
            raise ValueError(
                "GloFAS upstream-area snapping requires glofas_ldd topology"
            )
        return ["<resources>/automatic/glofas/uparea_v4.nc"]
    return []


def uses_ldd_topology(wildcards):
    return (
        get_scenario(wildcards).get("cascading", {}).get("topology_method")
        == "glofas_ldd"
    )


def get_glofas_diagnostic_discharge(wildcards) -> list[str]:
    """Native daily node discharge for an LDD/GloFAS diagnostic scenario."""
    scenario = get_scenario(wildcards)
    if (
        scenario["inflow"]["source"] != "glofas"
        or scenario.get("cascading", {}).get("topology_method", "hydrobasins")
        != "glofas_ldd"
    ):
        raise ValueError(
            "GloFAS residual diagnostics require glofas inflow and glofas_ldd topology"
        )
    years = scenario["years"]
    return [
        f"<resources>/automatic/shapes/{wildcards.shapes}/{wildcards.scenario}/glofas_native_discharge/{year}.parquet"
        for year in range(years["start"], years["end"])
    ]


def get_merit_tiles(wildcards) -> list[str]:
    """Require licensed, extracted MERIT Hydro data only for its snapping method."""
    snapping = (
        get_scenario(wildcards)
        .get("cascading", {})
        .get("river_snapping", {})
        .get("method", "nearest")
    )
    return ["<merit_hydro_tiles>"] if snapping == "merit_hydro" else []


def get_hydraulic_overrides(wildcards) -> list[str]:
    """Require the optional reviewed hydraulic-parameter table when enabled."""
    settings = get_scenario(wildcards).get("hydraulic_attributes", {})
    return (
        ["<hydraulic_parameters_user>"]
        if settings.get("use_user_parameters", False)
        else []
    )


def get_glofas_reservoir_matches(wildcards) -> list[str]:
    """Request exact outlet matches only for the optional reservoir diagnostic."""
    scenario = get_scenario(wildcards)
    cascading = scenario.get("cascading", {})
    if not cascading.get("reservoir_aware_diagnostic", False):
        return []
    if (
        cascading.get("topology_method", "hydrobasins") != "glofas_ldd"
        or scenario["inflow"]["source"] != "glofas"
    ):
        raise ValueError(
            "Reservoir-aware diagnostics require LDD topology and GloFAS inflow"
        )
    return [
        "<resources>/automatic/shapes/{shapes}/{scenario}/cascade/glofas_reservoir_matches.parquet"
    ]


def get_snapping_reference_basins(wildcards) -> list[str]:
    """Use existing continental archives for adaptive reference-area matching."""
    cascading = get_scenario(wildcards).get("cascading", {})
    if cascading.get("river_snapping", {}).get("method") != "catchment_area":
        return []
    if cascading.get("topology_method", "hydrobasins") != "glofas_ldd":
        raise ValueError("Catchment-area snapping requires glofas_ldd topology")
    return expand(
        "<resources>/automatic/hydrobasins/{continent}.zip",
        continent=internal["continent_codes"],
    )


def get_topology_reservoir_map(wildcards) -> list[str]:
    """Match reservoir outlets before tracing the reservoir-aware topology."""
    return (
        ["<resources>/automatic/glofas/reservoirs_v4.nc"]
        if get_glofas_reservoir_matches(wildcards)
        else []
    )


def get_native_local_inflow(wildcards):
    """Choose the native routed local source according to the scenario."""
    return (
        "<resources>/automatic/shapes/{shapes}/{scenario}/cascade/era5_routed_runoff.parquet"
        if get_scenario(wildcards)["inflow"]["source"] == "era5"
        else "<resources>/automatic/shapes/{shapes}/{scenario}/cascade/glofas_water_balance.parquet"
    )


def get_local_inflow_factors(wildcards):
    """Request reviewed factors only when correction is enabled."""
    return (
        ["<local_inflow_factors>"]
        if get_scenario(wildcards).get("cascading", {}).get("bias_correction", "none")
        != "none"
        else []
    )


def get_cascade_distance_basins(wildcards):
    """HydroBASINS outlet distances are needed only for ERA5 transfers."""
    return (
        [get_basins_file(wildcards)]
        if get_scenario(wildcards)["inflow"]["source"] == "era5"
        else []
    )
