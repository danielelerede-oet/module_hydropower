"""Chronological holdout comparison of annual and monthly discharge scaling."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd


def read_daily(path: Path) -> pd.DataFrame:
    """Read daily mean discharge rates with station identifiers as columns."""
    data = pd.read_csv(path, parse_dates=["time"]).set_index("time")
    if (
        data.empty
        or not isinstance(data.index, pd.DatetimeIndex)
        or data.index.hasnans
        or not data.index.is_unique
        or not data.index.is_monotonic_increasing
        or not data.index.normalize().equals(data.index)
    ):
        raise ValueError(f"{path}: expected unique, increasing daily dates")
    data = data.apply(pd.to_numeric, errors="raise")
    return data.where(np.isfinite(data) & data.ge(0))


def fit_factors(pairs: pd.DataFrame, method: str) -> pd.Series:
    """Fit volume ratios using paired daily mean rates in the training period."""
    if method not in {"annual", "monthly"}:
        raise ValueError(f"Unknown correction method: {method}")
    if method == "annual":
        volumes = pairs.sum(min_count=1).to_frame().T
        volumes.index = pd.Index([0], name="month")
    else:
        volumes = pairs.groupby(pairs.index.month).sum(min_count=1)
        volumes = volumes.reindex(range(1, 13))
    factors = volumes.observed / volumes.simulated
    if not np.isfinite(factors).all() or factors.le(0).any():
        raise ValueError(
            "Scaling requires positive observed and simulated volumes in every group"
        )
    return factors


def metrics(observed: pd.Series, simulated: pd.Series) -> dict:
    """Calculate volume bias, mean-normalized RMSE and original KGE."""
    mean = observed.mean()
    if mean <= 0:
        raise ValueError("Positive observed holdout mean required")
    ratio = simulated.mean() / mean
    bias = 100 * (ratio - 1)
    nrmse = np.sqrt(((simulated - observed) ** 2).mean()) / mean
    corr = (
        simulated.corr(observed)
        if simulated.std() > 0 and observed.std() > 0
        else np.nan
    )
    variability = simulated.std() / observed.std() if observed.std() > 0 else np.nan
    kge = 1 - np.sqrt((corr - 1) ** 2 + (variability - 1) ** 2 + (ratio - 1) ** 2)
    return {
        "bias_pct": bias,
        "absolute_bias_pct": abs(bias),
        "NRMSE": nrmse,
        "KGE": kge,
        "pearson_r": corr,
    }


def validate_scaling(observed: pd.DataFrame, simulated: pd.DataFrame):
    """Compare methods on identical chronological holdouts at each station.

    A year is eligible only when every calendar month has at least 90%
    paired valid days. Require at least five training and three validation
    years. The oldest 70% of eligible years (rounded down, bounded by these
    minima) form training; the remaining years are held out. No station
    coefficients are transferred to other locations or hydrological quantities.
    """
    dates = pd.date_range(
        max(observed.index.min(), simulated.index.min()),
        min(observed.index.max(), simulated.index.max()),
        freq="D",
    )
    if dates.empty:
        raise ValueError("No overlapping observation and simulation dates")
    records, factors, coverage_records = [], [], []
    for station in observed.columns.intersection(simulated.columns):
        pairs = pd.DataFrame(
            {
                "observed": observed[station].reindex(dates),
                "simulated": simulated[station].reindex(dates),
            }
        )
        pairs = pairs.where(np.isfinite(pairs) & pairs.ge(0))
        paired = pairs.notna().all(axis=1)
        # Compare with actual calendar month lengths, including truncated
        # first and last months and missing dates.
        coverage = paired.resample("MS").sum()
        coverage = coverage / coverage.index.days_in_month
        counts = coverage.ge(0.9).groupby(coverage.index.year).sum()
        years = counts.index[counts.eq(12)].tolist()
        coverage_row = {"station_id": station, "eligible_years": len(years)}
        if len(years) < 8:
            coverage_records.append({**coverage_row, "status": "insufficient_years"})
            continue
        ntrain = max(5, min(int(0.7 * len(years)), len(years) - 3))
        train_years, test_years = years[:ntrain], years[ntrain:]
        train = pairs.loc[pairs.index.year.isin(train_years)].dropna()
        test = pairs.loc[pairs.index.year.isin(test_years)].dropna()
        try:
            annual, monthly = (
                fit_factors(train, method) for method in ("annual", "monthly")
            )
            predictions = {
                "none": test.simulated,
                "annual": test.simulated * annual.loc[0],
                "monthly": test.simulated * test.index.month.map(monthly).to_numpy(),
            }
            scores = {
                method: metrics(test.observed, prediction)
                for method, prediction in predictions.items()
            }
        except ValueError as exc:
            coverage_records.append({**coverage_row, "status": str(exc)})
            continue
        provenance = {
            "station_id": station,
            "training_years": ",".join(map(str, train_years)),
            "validation_years": ",".join(map(str, test_years)),
            "training_days": len(train),
            "validation_days": len(test),
        }
        records.extend(
            {**provenance, "method": method, **score}
            for method, score in scores.items()
        )
        for method, values in (("annual", annual), ("monthly", monthly)):
            factors.extend(
                {**provenance, "method": method, "month": int(month), "factor": factor}
                for month, factor in values.items()
            )
        coverage_records.append({**coverage_row, "status": "evaluated"})
    return pd.DataFrame(records), pd.DataFrame(factors), pd.DataFrame(coverage_records)


def main():
    """Run on already aligned daily mean discharge rates in matching units."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--observed", type=Path, required=True)
    parser.add_argument("--simulated", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    scores, factors, coverage = validate_scaling(
        read_daily(args.observed), read_daily(args.simulated)
    )
    args.output_dir.mkdir(parents=True, exist_ok=True)
    scores.to_csv(args.output_dir / "holdout_metrics.csv", index=False)
    factors.to_csv(args.output_dir / "training_factors.csv", index=False)
    coverage.to_csv(args.output_dir / "station_coverage.csv", index=False)
    print(coverage.status.value_counts().to_string())
    if not scores.empty:
        print(
            scores.groupby("method")[["absolute_bias_pct", "NRMSE", "KGE"]]
            .median()
            .to_string()
        )


if __name__ == "__main__":
    main()
