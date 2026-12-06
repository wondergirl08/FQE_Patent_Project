"""Step 2: Newey-West tests, FF5+momentum spanning regression, cumulative
return chart, and the end-to-end orchestrator. See PROTOCOL.md "Tests".
"""
import os
from io import StringIO

import numpy as np
import pandas as pd
import statsmodels.api as sm

from src.portfolios import (
    apply_universe_filters,
    assign_deciles,
    delisting_adjusted_return,
    holding_returns,
    long_short_returns,
    permco_market_cap_panel,
    point_in_time_codes,
)
from src.signal import attach_permco, load_patent_values, patent_entry_month, trailing_signal

FF5_FACTOR_COLS = ["Mkt-RF", "SMB", "HML", "RMW", "CMA"]
MISSING_CODES = {-99.99, -999.0}


def newey_west_mean(returns, lags=6):
    """Mean return and its Newey-West (HAC, lags) t-statistic."""
    y = np.asarray(returns, dtype=float)
    X = np.ones_like(y)
    model = sm.OLS(y, X).fit(cov_type="HAC", cov_kwds={"maxlags": lags})
    return {"mean": float(model.params[0]), "t_stat": float(model.tvalues[0]), "n": len(y)}


def _load_monthly_section(path, value_cols):
    """Ken French CSVs: a monthly section, then an 'Annual Factors' header,
    then an annual section. Returns only the monthly section, percent ->
    decimal, date (YYYYMM) -> month-end timestamp.
    """
    with open(path) as f:
        lines = f.readlines()

    header_idx = next(i for i, l in enumerate(lines) if l.startswith(","))
    end_idx = next((i for i, l in enumerate(lines) if "Annual" in l), len(lines))

    chunk = "".join(lines[header_idx:end_idx])
    df = pd.read_csv(StringIO(chunk))
    df.columns = ["date"] + value_cols
    df = df.dropna(subset=["date"])
    df = df[pd.to_numeric(df["date"], errors="coerce").notna()]

    df["month_end"] = pd.to_datetime(df["date"].astype(int).astype(str), format="%Y%m") + pd.offsets.MonthEnd(0)
    for c in value_cols:
        df[c] = pd.to_numeric(df[c], errors="coerce")
        df.loc[df[c].isin(MISSING_CODES), c] = np.nan
        df[c] = df[c] / 100.0

    return df[["month_end"] + value_cols]


def load_factors(ff5_path, momentum_path):
    """Monthly FF5 + momentum, merged on month_end, values in decimal."""
    ff5 = _load_monthly_section(ff5_path, FF5_FACTOR_COLS + ["RF"])
    mom = _load_monthly_section(momentum_path, ["Mom"])
    return ff5.merge(mom, on="month_end", how="inner")


def spanning_regression(long_short, factors, lags=6):
    """Regress long_short returns on Mkt-RF, SMB, HML, RMW, CMA, Mom.
    Reports alpha and its Newey-West t-stat, plus each factor loading/t-stat.
    """
    cols = FF5_FACTOR_COLS + ["Mom"]
    merged = long_short.merge(factors[["month_end"] + cols], on="month_end", how="inner").dropna()

    y = merged["return"].to_numpy(dtype=float)
    X = sm.add_constant(merged[cols].to_numpy(dtype=float))
    model = sm.OLS(y, X).fit(cov_type="HAC", cov_kwds={"maxlags": lags})

    names = ["alpha"] + cols
    return {
        "n": int(model.nobs),
        "params": dict(zip(names, model.params)),
        "t_stats": dict(zip(names, model.tvalues)),
    }


def cumulative_return_chart(long_short, outpath, title="Long-short cumulative return"):
    """Compounded cumulative return of the long-short series, saved as a
    line chart.
    """
    ls = long_short.sort_values("month_end").copy()
    ls["cumulative"] = (1 + ls["return"]).cumprod() - 1

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots()
    ax.plot(ls["month_end"], ls["cumulative"])
    ax.set_xlabel("Month")
    ax.set_ylabel("Cumulative return")
    ax.set_title(title)
    os.makedirs(os.path.dirname(outpath), exist_ok=True)
    fig.savefig(outpath, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return outpath


def run_backtest(
    patent_values_path,
    match_path,
    msf,
    msenames,
    delist_ciz,
    start="2018-01-31",
    end="2024-12-31",
    value_col="xi_own",
    weighting="value",
    log=None,
):
    """End-to-end Step 2 pipeline (signal -> universe -> deciles -> holding
    returns -> long-short). msf/msenames/delist_ciz are DataFrames (already
    loaded) so the same function works for real data and for tests on fake
    data. Returns (decile_returns, long_short, flagged_delistings).
    """
    if log is None:
        log = {}

    month_ends = pd.date_range(start, end, freq="ME")

    patents = load_patent_values(patent_values_path, value_col=value_col)
    patents = attach_permco(patents, match_path, log=log)
    patents = patent_entry_month(patents)

    mktcap = permco_market_cap_panel(msf, log=log)
    universe = point_in_time_codes(msenames, mktcap)
    universe = apply_universe_filters(universe, log=log)

    signal = trailing_signal(patents, mktcap[["permco", "month_end", "market_cap"]], month_ends, log=log)

    eligible = signal.merge(
        universe[["permco", "month_end", "primary_permno"]], on=["permco", "month_end"], how="inner"
    )
    n_dropped_not_in_universe = len(signal) - len(eligible)
    if log is not None:
        log["eligible_dropped_not_in_universe"] = n_dropped_not_in_universe

    deciles = assign_deciles(eligible, log=log)

    returns_by_permno, flagged = delisting_adjusted_return(msf, delist_ciz, log=log)

    decile_returns = holding_returns(deciles, returns_by_permno, weighting=weighting, log=log)
    long_short = long_short_returns(decile_returns)

    if log is not None:
        log["final_long_short_months"] = len(long_short)

    return decile_returns, long_short, flagged
