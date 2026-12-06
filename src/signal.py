"""Step 2: trailing 12-month firm-level patent-value signal.

See CLAUDE.md ("Step 2: Signal and backtest") and PROTOCOL.md ("Signal")
for the rules implemented here. Do not change a rule without updating
PROTOCOL.md's Deviations section first.
"""
import pandas as pd

WINDOW_MONTHS = 12


def load_patent_values(path, value_col="xi_own"):
    """Read Step 1's patent_values.csv, keep patent_num, permno, issue_date, value_col."""
    df = pd.read_csv(path, usecols=["patent_num", "permno", "issue_date", value_col])
    df["issue_date"] = pd.to_datetime(df["issue_date"])
    return df.rename(columns={value_col: "value"})


def attach_permco(patents, match_path, log=None):
    """Attach permco via Match_patent_permco_permno_2025.csv, matched on patent_num.

    Cross-checks the match file's permno against patent_values' own permno
    for the same patent_num and logs disagreements rather than silently
    resolving them (same convention Step 1 used for the KPSS/match-file
    check).
    """
    match = pd.read_csv(match_path, usecols=["patent_num", "permco", "permno"])
    merged = patents.merge(match, on="patent_num", how="left", suffixes=("", "_match"))

    n_missing_match = int(merged["permco"].isna().sum())
    n_disagree = int((merged["permno_match"].notna() & (merged["permno"] != merged["permno_match"])).sum())

    if log is not None:
        log["attach_permco_missing_from_match_file"] = n_missing_match
        log["attach_permco_permno_disagreements"] = n_disagree

    merged = merged[merged["permco"].notna()].copy()
    merged["permco"] = merged["permco"].astype(int)
    return merged[["patent_num", "permno", "permco", "issue_date", "value"]]


def patent_entry_month(patents):
    """entry_month = month-end of the month AFTER the grant month.

    E.g. a March grant enters at the end of April (CLAUDE.md Step 2 rule 1 /
    PROTOCOL.md Signal rule 1). No patent enters before it was public.
    """
    out = patents.copy()
    year = out["issue_date"].dt.year
    month = out["issue_date"].dt.month
    next_month = month % 12 + 1
    next_year = year + (month // 12)
    first_of_next = pd.to_datetime(
        {"year": next_year, "month": next_month, "day": 1}
    )
    out["entry_month"] = first_of_next + pd.offsets.MonthEnd(0)
    return out


def trailing_signal(patents_with_entry, market_cap_panel, month_ends, window_months=WINDOW_MONTHS, log=None):
    """Trailing 12-month firm-level signal at each month-end.

    For each (permco, t): numerator = sum of value for that permco's
    patents with entry_month in the window_months ending at t (inclusive);
    denominator = permco market cap at t (from market_cap_panel).
    Permco-months with zero patents in the window are dropped entirely —
    not zero-signal — per CLAUDE.md/PROTOCOL.md rule 3/5.
    """
    monthly = patents_with_entry.groupby(["permco", "entry_month"])["value"].sum().reset_index()

    all_months = pd.date_range(monthly["entry_month"].min(), max(monthly["entry_month"].max(), max(month_ends)), freq="ME")
    panel = monthly.pivot(index="entry_month", columns="permco", values="value").reindex(all_months).fillna(0.0)

    rolled = panel.rolling(window=window_months, min_periods=1).sum()

    numerator = rolled.reindex(month_ends).stack().rename("numerator").reset_index()
    numerator.columns = ["month_end", "permco", "numerator"]
    numerator = numerator[numerator["numerator"] > 0]

    signal = numerator.merge(market_cap_panel, on=["permco", "month_end"], how="inner")
    n_dropped_no_mktcap = len(numerator) - len(signal)
    signal["signal"] = signal["numerator"] / signal["market_cap"]

    if log is not None:
        log["trailing_signal_permco_months_with_patents"] = len(numerator)
        log["trailing_signal_dropped_missing_market_cap"] = int(n_dropped_no_mktcap)

    return signal
