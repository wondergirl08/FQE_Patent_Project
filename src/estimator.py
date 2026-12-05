"""Step 1: KPSS patent-value estimator.

See CLAUDE.md ("Resolved items" / "OPEN items") for the formulas and
defaults used here. Do not change a constant without updating CLAUDE.md.
"""
import os

import numpy as np
import pandas as pd
from scipy.stats import norm

DATA_DIR = "data/FQE_Patent_Project"
KPSS_PATHS = [
    "data/KPSS_2025.csv",
    "data/raw/kpss/unzipped/KPSS_2025.csv",
    os.path.join(DATA_DIR, "KPSS_2025.csv"),
]

DELTA_CONST = 1 - np.exp(-0.0146289)  # CLAUDE.md "Resolved items" #3, ~0.0145
APPROVAL_ADJ = 0.45  # CLAUDE.md "Resolved items" #4
MIN_TRADING_DAYS = 20  # CLAUDE.md "OPEN items" #3, labeled default


def _resolve_path(candidates):
    for p in candidates:
        if os.path.exists(p):
            return p
    raise FileNotFoundError(f"None of these paths exist: {candidates}")


def load_events(kpss_path=None, year_start=2017, year_end=2024, log=None):
    """Load KPSS patents granted in [year_start, year_end] with a usable permno.

    Returns one row per patent: patent_num, permno, issue_date, year,
    xi_nominal, xi_real, n_patents_same_day (count of patents the same
    permno received on the same issue_date).
    """
    if kpss_path is None:
        kpss_path = _resolve_path(KPSS_PATHS)

    usecols = ["patent_num", "permno", "issue_date", "xi_nominal", "xi_real"]
    df = pd.read_csv(kpss_path, usecols=usecols)
    n_total = len(df)

    df["issue_date"] = pd.to_datetime(df["issue_date"], format="%Y%m%d", errors="coerce")
    n_bad_date = int(df["issue_date"].isna().sum())
    df = df[df["issue_date"].notna()]

    n_missing_permno = int(df["permno"].isna().sum())
    df = df[df["permno"].notna()].copy()
    df["permno"] = df["permno"].astype(int)

    n_dupe_patent = int(df["patent_num"].duplicated().sum())

    df["year"] = df["issue_date"].dt.year
    df = df[(df["year"] >= year_start) & (df["year"] <= year_end)].copy()

    df["n_patents_same_day"] = df.groupby(["permno", "issue_date"])["patent_num"].transform("count")

    if log is not None:
        log["load_events_total_rows_in_file"] = n_total
        log["load_events_dropped_bad_issue_date"] = n_bad_date
        log["load_events_dropped_missing_permno"] = n_missing_permno
        log["load_events_duplicate_patent_num_found"] = n_dupe_patent
        log["load_events_kept_rows"] = len(df)

    return df.reset_index(drop=True)


def trading_calendar(dsi_paths):
    """Sorted unique array of trading dates (datetime64) from the dsi file(s)."""
    if isinstance(dsi_paths, (str, os.PathLike)):
        dsi_paths = [dsi_paths]
    dates = []
    for p in dsi_paths:
        d = pd.read_csv(p, usecols=["date"])
        dates.append(pd.to_datetime(d["date"]))
    cal = pd.concat(dates).drop_duplicates().sort_values().to_numpy()
    return cal


def _event_window_dates(issue_dates, calendar):
    """Resolve day_minus1, day0, day1, day2 (trading dates) for each issue_date.

    day0 = issue_date if it is a trading day, else the next trading day.
    day_minus1 is the trading day immediately before day0. Events that fall
    off either end of the calendar get NaT and are dropped by the caller.
    """
    cal = np.asarray(calendar)
    n = len(issue_dates)
    idx0 = np.searchsorted(cal, issue_dates, side="left")

    nat = np.datetime64("NaT")
    day_minus1 = np.full(n, nat, dtype="datetime64[ns]")
    day0 = np.full(n, nat, dtype="datetime64[ns]")
    day1 = np.full(n, nat, dtype="datetime64[ns]")
    day2 = np.full(n, nat, dtype="datetime64[ns]")

    valid0 = idx0 < len(cal)
    day0[valid0] = cal[idx0[valid0]]

    valid1 = idx0 + 1 < len(cal)
    day1[valid1] = cal[idx0[valid1] + 1]

    valid2 = idx0 + 2 < len(cal)
    day2[valid2] = cal[idx0[valid2] + 2]

    validm1 = idx0 >= 1
    day_minus1[validm1] = cal[idx0[validm1] - 1]

    return day_minus1, day0, day1, day2


def market_adjusted_returns(dsf_paths, dsi_path, permnos=None):
    """Load dsf_*.csv file(s), merge with the market index, compute mkt_adj_ret.

    mkt_adj_ret = ret - vwretd (OPEN item #1 default, paper footnote 8).
    A missing ret stays missing here (never filled) — filling only happens
    inside the 3-day event window, in window_return.
    """
    if isinstance(dsf_paths, (str, os.PathLike)):
        dsf_paths = [dsf_paths]

    frames = []
    for p in dsf_paths:
        d = pd.read_csv(p)
        d["date"] = pd.to_datetime(d["date"])
        if permnos is not None:
            d = d[d["permno"].isin(permnos)]
        frames.append(d)
    daily = pd.concat(frames, ignore_index=True)

    dsi = pd.read_csv(dsi_path, usecols=["date", "vwretd"])
    dsi["date"] = pd.to_datetime(dsi["date"])

    daily = daily.merge(dsi, on="date", how="left")
    daily["mkt_adj_ret"] = daily["ret"] - daily["vwretd"]
    return daily.sort_values(["permno", "date"]).reset_index(drop=True)


def window_return(events, daily, calendar, log=None):
    """Compute the compounded 3-day window return R for each event.

    R = (1+r0)(1+r1)(1+r2) - 1, using mkt_adj_ret. A missing daily return
    INSIDE the window is set to 0 (CLAUDE.md "Resolved items" #1). Also
    attaches day_minus1/day0/day1/day2 to the output for later steps.
    """
    issue_dates = events["issue_date"].to_numpy()
    day_minus1, day0, day1, day2 = _event_window_dates(issue_dates, calendar)

    out = events.copy()
    out["day_minus1"] = day_minus1
    out["day0"] = day0
    out["day1"] = day1
    out["day2"] = day2

    n_no_day0 = int(out["day0"].isna().sum())
    out = out[out["day0"].notna()].reset_index(drop=True)

    lookup = daily.set_index(["permno", "date"])["mkt_adj_ret"]
    lookup = lookup[~lookup.index.duplicated(keep="first")]

    def _get(permno, date):
        idx = pd.MultiIndex.from_arrays([permno, date])
        return pd.Series(lookup.reindex(idx).to_numpy(), index=permno.index)

    r0 = _get(out["permno"], out["day0"])
    r1 = _get(out["permno"], out["day1"])
    r2 = _get(out["permno"], out["day2"])

    n_missing_r0 = int(r0.isna().sum())
    n_missing_r1 = int(r1.isna().sum())
    n_missing_r2 = int(r2.isna().sum())

    r0f, r1f, r2f = r0.fillna(0.0), r1.fillna(0.0), r2.fillna(0.0)
    out["R"] = (1 + r0f) * (1 + r1f) * (1 + r2f) - 1

    if log is not None:
        log["window_return_dropped_no_trading_day_for_grant"] = n_no_day0
        log["window_return_missing_r0_set_zero"] = n_missing_r0
        log["window_return_missing_r1_set_zero"] = n_missing_r1
        log["window_return_missing_r2_set_zero"] = n_missing_r2

    return out


def firm_year_sigma_eps(daily, events, min_trading_days=MIN_TRADING_DAYS, log=None):
    """Per permno-year noise level.

    sigma_eps = std(daily mkt_adj_ret, EXCLUDING grant-window days) * sqrt(3)
    (CLAUDE.md "Resolved items" #2 for the sqrt(3) scaling; "OPEN items"
    #2/#3). Grant-window days are excluded (a patent's own 3-day move is
    slightly elevated variance from the signal itself, which otherwise
    inflates sigma_eps and biases the value estimate up); min_trading_days
    is kept low (20, not 100) so this exclusion doesn't wipe out firms with
    near-weekly grants. See docs/step1_estimator_notes.md for the 2018
    comparison that led to this choice.
    Firm-years with fewer than min_trading_days observations get NaN.
    """
    d = daily.copy()
    d["year"] = d["date"].dt.year

    window_key = set(zip(events["permno"], events["day0"]))
    window_key |= set(zip(events["permno"], events["day1"]))
    window_key |= set(zip(events["permno"], events["day2"]))

    d["is_window"] = [pair in window_key for pair in zip(d["permno"], d["date"])]
    usable = d[~d["is_window"] & d["mkt_adj_ret"].notna()]

    stats = usable.groupby(["permno", "year"])["mkt_adj_ret"].agg(n="count", std="std").reset_index()

    n_thin = int((stats["n"] < min_trading_days).sum())
    stats.loc[stats["n"] < min_trading_days, "std"] = np.nan
    stats["sigma_eps"] = stats["std"] * np.sqrt(3)

    if log is not None:
        log["sigma_eps_firm_years_total"] = len(stats)
        log["sigma_eps_firm_years_below_min_trading_days"] = n_thin

    return stats[["permno", "year", "sigma_eps"]]


def expected_value(R, sigma_eps, delta=DELTA_CONST):
    """Equation 4: E[v|R] given R, sigma_eps, and the signal-to-noise ratio delta.

    E[v|R] = delta*R + sqrt(delta)*sigma_eps * phi(z) / (1 - Phi(z)),
    z = -sqrt(delta)*R/sigma_eps. Uses norm.pdf/norm.sf for numerical
    stability (CLAUDE.md "Key equations").
    """
    R = np.asarray(R, dtype=float)
    sigma_eps = np.asarray(sigma_eps, dtype=float)
    z = -np.sqrt(delta) * R / sigma_eps
    hazard = norm.pdf(z) / norm.sf(z)
    return delta * R + np.sqrt(delta) * sigma_eps * hazard


def dollar_value(events, ev, daily, log=None):
    """Nominal dollar value per patent, plus xi_own_nominal (same amount, millions).

    nominal $ = ev * market_cap_day_minus1 / 0.45 (approval adjustment)
                / n_patents_same_day
    market_cap_day_minus1 = abs(prc) * shrout * 1000, at the close of the
    trading day before day0 (CLAUDE.md "Resolved items" #4 and #6).
    xi_own_nominal is that amount expressed in millions, before CPI —
    the counterpart to KPSS's own xi_nominal column.
    """
    out = events.copy()
    out["ev"] = np.asarray(ev)

    lookup = daily.set_index(["permno", "date"])[["prc", "shrout"]]
    lookup = lookup[~lookup.index.duplicated(keep="first")]
    idx = pd.MultiIndex.from_arrays([out["permno"], out["day_minus1"]])
    prev = lookup.reindex(idx)

    mktcap = prev["prc"].to_numpy()
    mktcap = np.abs(mktcap) * prev["shrout"].to_numpy() * 1000

    n_missing_mktcap = int(pd.isna(mktcap).sum())

    nominal_dollars = out["ev"].to_numpy() * mktcap / APPROVAL_ADJ / out["n_patents_same_day"].to_numpy()
    out["xi_own_nominal"] = nominal_dollars / 1e6

    out = out[~pd.isna(mktcap)].reset_index(drop=True)

    if log is not None:
        log["dollar_value_dropped_missing_prev_day_mktcap"] = n_missing_mktcap

    return out


def load_cpi_annual(cpi_path):
    """CPIAUCSL.csv has one row per year; returns a Series indexed by year."""
    df = pd.read_csv(cpi_path)
    df["year"] = pd.to_datetime(df["observation_date"]).dt.year
    return df.set_index("year")["CPIAUCSL"]


def deflate_to_real(events, cpi_annual, log=None):
    """xi_own (millions, real) = xi_own_nominal * 100 / CPI[grant_year].

    CPI base is 1982-84 = 100 (CLAUDE.md "Resolved items" #5).
    """
    out = events.copy()
    cpi = out["year"].map(cpi_annual)
    n_missing_cpi = int(cpi.isna().sum())
    out["xi_own"] = out["xi_own_nominal"] * 100 / cpi
    out = out[cpi.notna()].reset_index(drop=True)

    if log is not None:
        log["deflate_dropped_missing_cpi_for_year"] = n_missing_cpi

    return out


def validate_against_xi_real(df, outdir="reports"):
    """Compare our estimates with KPSS's published values, two ways:

    (a) xi_own_nominal vs xi_nominal — isolates estimator-math issues from
        CPI/deflator issues.
    (b) xi_own vs xi_real — the final real-dollar comparison.

    For each: log correlation, Spearman correlation, median ratio, a scatter
    plot saved under outdir, and the 20 biggest mismatches.
    """
    os.makedirs(outdir, exist_ok=True)
    results = {}
    pairs = [("nominal", "xi_own_nominal", "xi_nominal"), ("real", "xi_own", "xi_real")]

    for label, own_col, real_col in pairs:
        d = df[[own_col, real_col, "patent_num"]].dropna()
        d = d[(d[own_col] > 0) & (d[real_col] > 0)]

        log_own = np.log(d[own_col])
        log_real = np.log(d[real_col])

        log_corr = float(log_own.corr(log_real))
        spearman = float(d[own_col].corr(d[real_col], method="spearman"))
        median_ratio = float((d[own_col] / d[real_col]).median())

        mismatch = d.assign(abs_log_ratio=(log_own - log_real).abs())
        biggest = mismatch.sort_values("abs_log_ratio", ascending=False).head(20)

        fig_path = os.path.join(outdir, f"xi_{label}_scatter.png")
        try:
            import matplotlib
            matplotlib.use("Agg")
            import matplotlib.pyplot as plt

            fig, ax = plt.subplots()
            ax.scatter(log_real, log_own, s=5, alpha=0.4)
            lo = min(log_real.min(), log_own.min())
            hi = max(log_real.max(), log_own.max())
            ax.plot([lo, hi], [lo, hi], "r--", linewidth=1)
            ax.set_xlabel(f"log({real_col})")
            ax.set_ylabel(f"log({own_col})")
            ax.set_title(f"{label}: ours vs KPSS")
            fig.savefig(fig_path, dpi=150, bbox_inches="tight")
            plt.close(fig)
        except Exception:
            fig_path = None

        results[label] = {
            "n": len(d),
            "log_correlation": log_corr,
            "spearman_correlation": spearman,
            "median_ratio": median_ratio,
            "scatter_path": fig_path,
            "biggest_mismatches": biggest,
        }

    return results


def gamma_check(daily, events):
    """Diagnostic only: re-estimate gamma via the volatility regression

    log(R_fd^2) = gamma*I_fd + firm-year fixed effects + day-of-week + u_fd

    and report gamma / the implied delta next to the constant DELTA_CONST
    (CLAUDE.md "Resolved items" #3). Does not feed back into the pipeline.
    """
    import statsmodels.api as sm

    d = daily.copy()
    d["year"] = d["date"].dt.year
    d = d[d["mkt_adj_ret"].notna() & (d["mkt_adj_ret"] != 0)].copy()
    d["log_r2"] = np.log(d["mkt_adj_ret"] ** 2)
    d["dow"] = d["date"].dt.dayofweek

    window_key = set(zip(events["permno"], events["day0"]))
    window_key |= set(zip(events["permno"], events["day1"]))
    window_key |= set(zip(events["permno"], events["day2"]))
    d["I_grant"] = [1.0 if pair in window_key else 0.0 for pair in zip(d["permno"], d["date"])]

    dow_dummies = pd.get_dummies(d["dow"], prefix="dow", drop_first=True).astype(float)
    X = pd.concat([d[["I_grant"]].reset_index(drop=True), dow_dummies.reset_index(drop=True)], axis=1)
    y = d["log_r2"].reset_index(drop=True)
    group = pd.Series(list(zip(d["permno"], d["year"])), name="fy").reset_index(drop=True)

    # within (fixed-effects) transform: demean by firm-year instead of
    # building one dummy column per firm-year
    X_dm = X.groupby(group).transform(lambda s: s - s.mean())
    y_dm = y.groupby(group).transform(lambda s: s - s.mean())

    model = sm.OLS(y_dm, X_dm).fit()
    gamma_hat = float(model.params["I_grant"])
    delta_hat = 1 - np.exp(-gamma_hat)

    return {"gamma_hat": gamma_hat, "delta_from_gamma": delta_hat, "delta_constant": DELTA_CONST}


def _run_pipeline(events, daily, calendar, cpi_annual, log=None):
    """Shared core: window return -> sigma_eps -> equation 4 -> dollar value
    -> deflate. Used by run_estimator (real files) and by tests (fake data).
    """
    events = window_return(events, daily, calendar, log=log)

    sigma = firm_year_sigma_eps(daily, events, log=log)
    events = events.merge(sigma, on=["permno", "year"], how="left")

    n_missing_sigma = int((events["sigma_eps"].isna() | (events["sigma_eps"] <= 0)).sum())
    events = events[events["sigma_eps"].notna() & (events["sigma_eps"] > 0)].reset_index(drop=True)
    if log is not None:
        log["dropped_missing_or_nonpositive_sigma_eps"] = n_missing_sigma

    events["delta"] = DELTA_CONST
    events["ev"] = expected_value(events["R"], events["sigma_eps"], DELTA_CONST)

    events = dollar_value(events, events["ev"], daily, log=log)
    events = deflate_to_real(events, cpi_annual, log=log)

    return events


def run_estimator(year_start=2017, year_end=2024, data_dir=DATA_DIR, out_path=None, log=None, dsi_filename=None):
    """End-to-end Step 1 pipeline, reading from data_dir and optionally
    writing patent_values.csv to out_path. Returns (result_df, log_dict).

    dsi_filename picks which market-index file to read; defaults to
    "dsi_2017_2024.csv" for year_start >= 2017, else "dsi_2005.csv" (for the
    2005 original-sample check) — pass it explicitly to override.
    """
    if log is None:
        log = {}

    events = load_events(year_start=year_start, year_end=year_end, log=log)

    if dsi_filename is None:
        dsi_filename = "dsi_2017_2024.csv" if year_start >= 2017 else "dsi_2005.csv"
    dsi_path = os.path.join(data_dir, dsi_filename)
    calendar = trading_calendar(dsi_path)

    permnos = events["permno"].unique().tolist()
    # load one extra year beyond year_end too: a late-December grant's 3-day
    # window (and its day-before-day0 price) can spill into next January.
    dsf_years = list(range(year_start, year_end + 2))
    dsf_paths = [os.path.join(data_dir, f"dsf_{y}.csv") for y in dsf_years]
    n_missing_dsf_years = sum(1 for p in dsf_paths if not os.path.exists(p))
    dsf_paths = [p for p in dsf_paths if os.path.exists(p)]
    if log is not None:
        log["run_estimator_dsf_years_requested"] = dsf_years
        log["run_estimator_dsf_years_missing"] = n_missing_dsf_years
    daily = market_adjusted_returns(dsf_paths, dsi_path, permnos=permnos)

    cpi_annual = load_cpi_annual(os.path.join(data_dir, "CPIAUCSL.csv"))

    events = _run_pipeline(events, daily, calendar, cpi_annual, log=log)

    cols = [
        "patent_num", "permno", "issue_date", "R", "sigma_eps", "delta", "ev",
        "xi_own_nominal", "xi_own", "xi_nominal", "xi_real",
    ]
    result = events[cols].reset_index(drop=True)

    if out_path:
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        result.to_csv(out_path, index=False)

    if log is not None:
        log["final_rows"] = len(result)

    return result, log
