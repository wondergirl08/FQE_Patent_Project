"""Step 2: universe construction, decile sorts, delisting-adjusted returns.

See CLAUDE.md ("Step 2: Signal and backtest") and PROTOCOL.md ("Sample" /
"Portfolios") for the rules implemented here. Do not change a rule without
updating PROTOCOL.md's Deviations section first.
"""
import pandas as pd

SHARE_CODES = {10, 11}
EXCHANGE_CODES = {1, 2, 3}
MIN_PRICE = 5.0
N_DECILES = 10


def permco_market_cap_panel(msf, log=None):
    """Permno-level market cap per month, summed to permco; also the
    "primary" permno per permco-month (largest market cap that month),
    used to represent price and exchange/share codes (PROTOCOL.md
    Deviations: permco market cap is a lower bound for firms with an
    unpatented sibling share class we never pulled).

    Rows with missing or zero prc/shrout are dropped before computing
    market cap (CLAUDE.md "Data cleaning rules"), logged by count.
    """
    m = msf.copy()
    m["date"] = pd.to_datetime(m["date"])
    m["month_end"] = m["date"] + pd.offsets.MonthEnd(0)

    n_before = len(m)
    m = m[m["prc"].notna() & m["shrout"].notna() & (m["prc"] != 0) & (m["shrout"] != 0)].copy()
    if log is not None:
        log["permco_market_cap_dropped_missing_or_zero_prc_shrout"] = n_before - len(m)

    m["market_cap"] = m["prc"].abs() * m["shrout"]

    agg = m.groupby(["permco", "month_end"])["market_cap"].sum().reset_index()

    idx = m.groupby(["permco", "month_end"])["market_cap"].idxmax()
    primary = m.loc[idx, ["permco", "month_end", "permno", "prc"]].rename(
        columns={"permno": "primary_permno", "prc": "primary_prc"}
    )

    return agg.merge(primary, on=["permco", "month_end"])


def point_in_time_codes(msenames, primary_panel):
    """Attach shrcd/exchcd for each permco-month's primary permno, using
    namedt <= month_end <= nameendt (point-in-time, not just the latest row).
    """
    names = msenames.copy()
    names["namedt"] = pd.to_datetime(names["namedt"])
    names["nameendt"] = pd.to_datetime(names["nameendt"])

    out = primary_panel.merge(names, left_on="primary_permno", right_on="permno", how="left")
    out = out[(out["namedt"] <= out["month_end"]) & (out["month_end"] <= out["nameendt"])]
    return out.drop(columns=["permno", "namedt", "nameendt"])


def apply_universe_filters(panel, log=None):
    """Keep permco-months where the primary permno's shrcd is 10/11, exchcd
    is 1/2/3, and primary permno's price is at least $5 (PROTOCOL.md Sample).
    """
    before = len(panel)
    out = panel[
        panel["shrcd"].isin(SHARE_CODES)
        & panel["exchcd"].isin(EXCHANGE_CODES)
        & (panel["primary_prc"].abs() >= MIN_PRICE)
    ].copy()

    if log is not None:
        log["universe_filter_dropped"] = before - len(out)
        log["universe_filter_kept"] = len(out)

    return out


def assign_deciles(signal_panel, min_firms=10, log=None):
    """Each month-end, rank eligible firms into deciles on the signal.

    Decile 10 = highest signal (the long leg), decile 1 = lowest (the short
    leg). Months with fewer than min_firms eligible firms are skipped — not
    specified by CLAUDE.md/PROTOCOL.md, flagged as a default in the notes.
    """
    def _decile(x):
        if len(x) < min_firms:
            return pd.Series([float("nan")] * len(x), index=x.index)
        return pd.qcut(x.rank(method="first"), N_DECILES, labels=False) + 1

    out = signal_panel.copy()
    out["decile"] = out.groupby("month_end")["signal"].transform(_decile)

    n_before = len(out)
    out = out[out["decile"].notna()].copy()
    out["decile"] = out["decile"].astype(int)

    if log is not None:
        log["assign_deciles_dropped_thin_months"] = n_before - len(out)

    return out


def delisting_adjusted_return(msf, delist_ciz, log=None):
    """Combine each permno's monthly return with its delisting return, in
    its delisting month: (1+ret)*(1+delret)-1, treating a missing ret as 0
    ONLY if a delisting return applies that month. If delret is missing AND
    delactiontype == "GDR" (the CIZ equivalent of the old performance-related
    500-599 codes), use -30% (PROTOCOL.md Deviations: delisting rule). If
    delret is missing and NOT GDR, use 0 — keep the stock at its regular
    return, on the reasoning that a non-performance-related delisting
    (merger, exchange move, liquidation) with no reported delisting return
    has no evidence of an extra price impact beyond the regular return
    already captured. These rows are still reported back (flagged_df) so
    they're visible, even though they no longer affect the return.

    Returns (returns_df, flagged_df): returns_df has permno, month_end,
    return; flagged_df lists the missing-delret, non-GDR rows that got the
    0-fill (for visibility, not because anything downstream needs them).
    """
    m = msf.copy()
    m["date"] = pd.to_datetime(m["date"])
    m["month_end"] = m["date"] + pd.offsets.MonthEnd(0)

    d = delist_ciz.copy()
    d["delistingdt"] = pd.to_datetime(d["delistingdt"])
    d["month_end"] = d["delistingdt"] + pd.offsets.MonthEnd(0)
    d = d[["permno", "month_end", "delret", "delactiontype"]]

    out = m.merge(d, on=["permno", "month_end"], how="left")

    delisted = out["delactiontype"].notna()
    missing_delret = delisted & out["delret"].isna()
    is_gdr = out["delactiontype"] == "GDR"
    flagged = missing_delret & ~is_gdr

    out.loc[missing_delret & is_gdr, "delret"] = -0.30
    out.loc[flagged, "delret"] = 0.0

    base_ret = out["ret"].copy()
    base_ret[delisted & base_ret.isna()] = 0.0

    out["return"] = out["ret"]
    out.loc[delisted, "return"] = (1 + base_ret[delisted]) * (1 + out.loc[delisted, "delret"]) - 1

    if log is not None:
        log["delisting_events_matched"] = int(delisted.sum())
        log["delisting_missing_delret_filled_minus30_gdr"] = int((missing_delret & is_gdr).sum())
        log["delisting_missing_delret_filled_zero_non_gdr"] = int(flagged.sum())

    return out[["permno", "month_end", "return"]], out.loc[flagged, ["permno", "month_end", "delactiontype"]]


def holding_returns(deciles_at_t, returns_by_permno, weighting="value", log=None):
    """Decile-level return for month t+1, using firms assigned at month t.

    weighting: "value" (market cap at t) or "equal".
    """
    assign = deciles_at_t[["permco", "primary_permno", "decile", "market_cap"]].copy()
    assign["t_plus_1"] = deciles_at_t["month_end"] + pd.offsets.MonthEnd(1)

    merged = assign.merge(
        returns_by_permno[["permno", "month_end", "return"]],
        left_on=["primary_permno", "t_plus_1"], right_on=["permno", "month_end"],
        how="left",
    )

    n_missing_return = int(merged["return"].isna().sum())
    merged = merged.dropna(subset=["return"])

    if weighting == "value":
        merged["weight"] = merged["market_cap"]
    elif weighting == "equal":
        merged["weight"] = 1.0
    else:
        raise ValueError(f"unknown weighting: {weighting}")

    decile_returns = (
        merged.groupby(["t_plus_1", "decile"])
        .apply(lambda g: (g["return"] * g["weight"]).sum() / g["weight"].sum(), include_groups=False)
        .rename("return")
        .reset_index()
        .rename(columns={"t_plus_1": "month_end"})
    )

    if log is not None:
        log[f"holding_returns_{weighting}_missing_realized_return"] = n_missing_return

    return decile_returns


def long_short_returns(decile_returns):
    """Decile 10 minus decile 1, each month (PROTOCOL.md Portfolios)."""
    top = decile_returns[decile_returns["decile"] == N_DECILES].set_index("month_end")["return"]
    bottom = decile_returns[decile_returns["decile"] == 1].set_index("month_end")["return"]
    return (top - bottom).dropna().rename("return").reset_index()


def rank_weighted_long_short_returns(eligible, returns_by_permno, log=None):
    """EXPLORATORY (CLAUDE.md Step 2 item 10b) -- not the frozen main test.

    Each month, rank eligible firms on the signal; weight = rank - average
    rank; scale so the positive (long) weights sum to +1 and the negative
    (short) weights sum to -1. Uses signal strength instead of a hard
    top/bottom-decile cutoff, without letting a few fat-tailed firms
    dominate -- deliberately NOT (value - mean) / mean weights, since
    patent values are fat-tailed and that would let a few firms dominate
    and short most of the universe (CLAUDE.md Step 2 item 10b note).

    `eligible` must be the same (permco, month_end, signal, market_cap,
    primary_permno) panel used for the main decile test -- same universe,
    filters, and dates. Returns one row per month: the realized return of
    this self-financing (net weight 0), dollar-neutral portfolio.
    """
    e = eligible.copy()
    e["rank"] = e.groupby("month_end")["signal"].rank(method="first")
    mean_rank = e.groupby("month_end")["rank"].transform("mean")
    raw_weight = e["rank"] - mean_rank

    pos = raw_weight > 0
    neg = raw_weight < 0
    pos_sum = raw_weight.where(pos).groupby(e["month_end"]).transform("sum")
    neg_sum = raw_weight.where(neg).groupby(e["month_end"]).transform("sum")

    e["weight"] = 0.0
    e.loc[pos, "weight"] = raw_weight[pos] / pos_sum[pos]
    e.loc[neg, "weight"] = raw_weight[neg] / (-neg_sum[neg])

    assign = e[["permco", "primary_permno", "month_end", "weight"]].copy()
    assign["t_plus_1"] = assign["month_end"] + pd.offsets.MonthEnd(1)

    merged = assign.merge(
        returns_by_permno[["permno", "month_end", "return"]],
        left_on=["primary_permno", "t_plus_1"], right_on=["permno", "month_end"],
        how="left",
    )

    n_missing_return = int(merged["return"].isna().sum())
    merged = merged.dropna(subset=["return"])

    portfolio_returns = (
        merged.assign(contribution=merged["weight"] * merged["return"])
        .groupby("t_plus_1")["contribution"]
        .sum()
        .rename("return")
        .reset_index()
        .rename(columns={"t_plus_1": "month_end"})
    )

    if log is not None:
        log["rank_weighted_missing_realized_return"] = n_missing_return

    return portfolio_returns
