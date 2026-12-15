"""Small independent linear-program validation of the physical cascade interface."""

import numpy as np
import pandas as pd
from scipy.optimize import linprog
from scipy.sparse import lil_matrix


def solve_reference(
    resources,
    turbines,
    transfers,
    inflow,
    case,
    initial_storage,
    final_storage,
    release_history,
    prices,
):
    """Maximize electricity value with explicit finite-horizon water accounting.

    This is a validation LP, not a production energy-system model.
    Volumes are scaled to thousands of cubic metres for conditioning.
    Pre-horizon releases must be supplied for every delayed edge, and
    post-horizon releases in transit are reported rather than wrapped.
    """
    inflow = inflow.sort_index()
    r = resources.set_index("resource_id")
    p = turbines.set_index("powerplant_id")
    edges = transfers.loc[transfers.case.eq(case)]
    if not r.parameter_complete.all() or not edges.status.eq("resolved").all():
        raise ValueError("Unresolved cascade inputs")
    if set(initial_storage) != set(r.index) or set(final_storage) != set(r.index):
        raise ValueError(
            "Explicit initial and final storage required for all resources"
        )
    if not set(p.resource_id).issubset(r.index):
        raise ValueError("Unknown turbine resource")
    local = inflow.loc[(case, "local_inflow_m3")].loc[:, r.local_inflow_column].copy()
    delivery = (
        inflow.loc[(case, "delivery_fraction")].loc[:, r.local_inflow_column].copy()
    )
    local.columns = delivery.columns = r.index
    if (
        not np.isfinite(local.to_numpy()).all()
        or not np.isfinite(delivery.to_numpy()).all()
    ):
        raise ValueError("Missing inflow or delivery values; select a complete period")
    if not prices.index.equals(local.index) or not np.isfinite(prices).all():
        raise ValueError("Explicit price for every timestep required")
    times = local.index
    nt, nr, np_ = len(times), len(r), len(p)
    seconds = inflow.attrs["timestep_seconds"]
    scale = 1000.0
    ri = {key: i for i, key in enumerate(r.index)}
    pi = {key: i for i, key in enumerate(p.index)}
    members = {rid: list(p.index[p.resource_id.eq(rid)]) for rid in r.index}

    def storage(t, rid):
        return t * nr + ri[rid]

    def spill(t, rid):
        return nt * nr + t * nr + ri[rid]

    def turbine(t, pid):
        return 2 * nt * nr + t * np_ + pi[pid]

    nvars = nt * (2 * nr + np_)
    matrix = lil_matrix((nt * nr, nvars))
    rhs = np.zeros(nt * nr)
    objective = np.zeros(nvars)
    bounds = [(0.0, None)] * nvars
    for rid in r.index:
        cap = r.at[rid, "usable_volume_m3"]
        if not 0 <= initial_storage[rid] <= cap or not 0 <= final_storage[rid] <= cap:
            raise ValueError("Storage boundary exceeds usable volume")
        for t in range(nt):
            row = storage(t, rid)
            matrix[row, row] = 1.0
            matrix[row, spill(t, rid)] = 1.0
            rhs[row] = local.iloc[t][rid] / scale
            if t:
                matrix[row, storage(t - 1, rid)] = -1.0
            else:
                rhs[row] += initial_storage[rid] / scale
            for pid in members[rid]:
                matrix[row, turbine(t, pid)] = 1.0
            bounds[row] = (
                (0.0, cap / scale)
                if t != nt - 1
                else (final_storage[rid] / scale, final_storage[rid] / scale)
            )
    for edge in edges.itertuples(index=False):
        up, down, lag = (
            edge.upstream_resource_id,
            edge.downstream_resource_id,
            int(edge.lag_steps),
        )
        history = np.asarray(release_history.get(up, []), dtype=float)
        if len(history) != lag or not np.isfinite(history).all() or (history < 0).any():
            raise ValueError(f"Explicit {lag}-step release history required for {up}")
        for t in range(nt):
            row = storage(t, down)
            d = delivery.iloc[t][down]
            if t < lag:
                rhs[row] += d * history[t] / scale
            else:
                matrix[row, spill(t - lag, up)] -= d
                for pid in members[up]:
                    matrix[row, turbine(t - lag, pid)] -= d
    for t in range(nt):
        for pid in p.index:
            col = turbine(t, pid)
            objective[col] = -prices.iloc[t] * p.at[pid, "electric_mwh_per_m3"] * scale
            bounds[col] = (0.0, p.at[pid, "max_turbine_flow_m3_s"] * seconds / scale)
    result = linprog(
        objective, A_eq=matrix.tocsr(), b_eq=rhs, bounds=bounds, method="highs"
    )
    if not result.success:
        raise ValueError(f"Reference cascade LP failed: {result.message}")
    if not np.allclose(matrix @ result.x, rhs, rtol=1e-10, atol=1e-7):
        raise ValueError("Reference LP violates a resource water balance")
    x = result.x * scale
    stocks = pd.DataFrame(x[: nt * nr].reshape(nt, nr), index=times, columns=r.index)
    spills = pd.DataFrame(
        x[nt * nr : 2 * nt * nr].reshape(nt, nr), index=times, columns=r.index
    )
    flows = pd.DataFrame(
        x[2 * nt * nr :].reshape(nt, np_), index=times, columns=p.index
    )
    generation = flows.mul(p.electric_mwh_per_m3, axis=1)
    releases = spills + flows.T.groupby(p.resource_id).sum().T.reindex(
        columns=r.index, fill_value=0
    )
    arrivals = pd.DataFrame(0.0, index=times, columns=r.index)
    tails, initial_transit = 0.0, 0.0
    for edge in edges.itertuples(index=False):
        up, down, lag = (
            edge.upstream_resource_id,
            edge.downstream_resource_id,
            int(edge.lag_steps),
        )
        history = np.asarray(release_history.get(up, []), dtype=float)
        routed = np.concatenate([history, releases[up].to_numpy()])
        arrivals[down] += routed[:nt]
        tails += routed[nt:].sum()
        initial_transit += history.sum()
    removed = arrivals * (1 - delivery)
    terminal = list(set(r.index) - set(edges.upstream_resource_id))
    error = (
        sum(initial_storage.values())
        + initial_transit
        + local.to_numpy().sum()
        - stocks.iloc[-1].sum()
        - releases[terminal].to_numpy().sum()
        - tails
        - removed.to_numpy().sum()
    )
    if not np.isclose(error, 0, atol=1e-4, rtol=0):
        raise ValueError(f"Reference LP system water balance error: {error} m3")
    return {
        "storage": stocks,
        "spill": spills,
        "turbine_release": flows,
        "generation": generation,
        "release": releases,
        "arrival": arrivals,
        "removed": removed,
        "post_period_transit_m3": float(tails),
        "system_balance_error_m3": float(error),
        "objective": float(-result.fun),
    }
