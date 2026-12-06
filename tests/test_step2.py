import numpy as np
import pandas as pd

from src.portfolios import (
    assign_deciles,
    delisting_adjusted_return,
    long_short_returns,
    permco_market_cap_panel,
    rank_weighted_long_short_returns,
)
from src.signal import patent_entry_month, trailing_signal


# ---------------------------------------------------------------------------
# Regression: a permco-month where every permno has missing prc/shrout must
# not crash (found running on real data: idxmax() on an all-NaN group raises)
# ---------------------------------------------------------------------------

def test_market_cap_panel_handles_missing_prc_shrout():
    msf = pd.DataFrame(
        {
            "permno": [1, 2, 3],
            "permco": [1, 2, 2],
            "date": [pd.Timestamp("2020-06-30")] * 3,
            "ret": [0.01, 0.02, 0.02],
            "retx": [0.01, 0.02, 0.02],
            "prc": [np.nan, 10.0, np.nan],
            "shrout": [100.0, 50.0, np.nan],
        }
    )
    log = {}
    panel = permco_market_cap_panel(msf, log=log)
    # permco 1 is entirely missing prc -> dropped, not crashed
    assert 1 not in panel["permco"].values
    # permco 2 has one usable permno -> kept, using that one
    row = panel[panel["permco"] == 2].iloc[0]
    assert row["primary_permno"] == 2
    assert np.isclose(row["market_cap"], 10.0 * 50.0)
    assert log["permco_market_cap_dropped_missing_or_zero_prc_shrout"] == 2


# ---------------------------------------------------------------------------
# a. A patent granted in March never enters the signal before end of April
# ---------------------------------------------------------------------------

def test_march_grant_enters_at_end_of_april():
    patents = pd.DataFrame({"issue_date": [pd.Timestamp("2020-03-15")]})
    out = patent_entry_month(patents)
    assert out.loc[0, "entry_month"] == pd.Timestamp("2020-04-30")


def test_patent_not_in_signal_before_its_entry_month():
    patents = pd.DataFrame(
        {
            "permco": [1],
            "issue_date": [pd.Timestamp("2020-03-15")],
            "value": [10.0],
        }
    )
    patents = patent_entry_month(patents)

    market_cap = pd.DataFrame(
        {
            "permco": [1, 1, 1],
            "month_end": [pd.Timestamp("2020-03-31"), pd.Timestamp("2020-04-30"), pd.Timestamp("2020-05-31")],
            "market_cap": [1000.0, 1000.0, 1000.0],
        }
    )
    month_ends = market_cap["month_end"].tolist()

    signal = trailing_signal(patents, market_cap, month_ends)

    # not yet entered at end of March (its grant month)
    assert signal[signal["month_end"] == pd.Timestamp("2020-03-31")].empty
    # entered by end of April (the month after the grant month)
    row = signal[signal["month_end"] == pd.Timestamp("2020-04-30")]
    assert len(row) == 1
    assert row.iloc[0]["numerator"] == 10.0
    # still in the trailing window in May
    row_may = signal[signal["month_end"] == pd.Timestamp("2020-05-31")]
    assert len(row_may) == 1
    assert row_may.iloc[0]["numerator"] == 10.0


# ---------------------------------------------------------------------------
# c. Firms with no patents are excluded from the signal (not zero-signal)
# ---------------------------------------------------------------------------

def test_firm_with_no_patents_is_excluded_not_zero():
    patents = pd.DataFrame(
        {
            "permco": [1],
            "issue_date": [pd.Timestamp("2020-01-10")],
            "value": [5.0],
        }
    )
    patents = patent_entry_month(patents)

    # permco 2 has market cap but never shows up in the patents table at all
    market_cap = pd.DataFrame(
        {
            "permco": [1, 2],
            "month_end": [pd.Timestamp("2020-06-30"), pd.Timestamp("2020-06-30")],
            "market_cap": [1000.0, 2000.0],
        }
    )

    signal = trailing_signal(patents, market_cap, [pd.Timestamp("2020-06-30")])

    assert set(signal["permco"]) == {1}
    assert 2 not in signal["permco"].values


# ---------------------------------------------------------------------------
# b. Delisting return combined correctly
# ---------------------------------------------------------------------------

def test_delisting_return_combined_with_known_delret():
    msf = pd.DataFrame(
        {"permno": [1], "date": [pd.Timestamp("2021-05-31")], "ret": [0.05], "permco": [1], "retx": [0.05], "prc": [10.0], "shrout": [100.0]}
    )
    delist = pd.DataFrame(
        {
            "permno": [1],
            "delistingdt": [pd.Timestamp("2021-05-15")],
            "delret": [-0.10],
            "delactiontype": ["GDR"],
        }
    )
    returns, flagged = delisting_adjusted_return(msf, delist)
    combined = returns.loc[returns["permno"] == 1, "return"].iloc[0]
    expected = (1 + 0.05) * (1 - 0.10) - 1
    assert np.isclose(combined, expected)
    assert flagged.empty


def test_delisting_missing_delret_gdr_uses_minus_30_percent():
    msf = pd.DataFrame(
        {"permno": [1], "date": [pd.Timestamp("2021-05-31")], "ret": [0.02], "permco": [1], "retx": [0.02], "prc": [10.0], "shrout": [100.0]}
    )
    delist = pd.DataFrame(
        {
            "permno": [1],
            "delistingdt": [pd.Timestamp("2021-05-15")],
            "delret": [np.nan],
            "delactiontype": ["GDR"],
        }
    )
    returns, flagged = delisting_adjusted_return(msf, delist)
    combined = returns.loc[returns["permno"] == 1, "return"].iloc[0]
    expected = (1 + 0.02) * (1 - 0.30) - 1
    assert np.isclose(combined, expected)
    assert flagged.empty


def test_delisting_missing_delret_non_gdr_uses_zero_keeps_regular_return():
    msf = pd.DataFrame(
        {"permno": [1], "date": [pd.Timestamp("2021-05-31")], "ret": [0.02], "permco": [1], "retx": [0.02], "prc": [10.0], "shrout": [100.0]}
    )
    delist = pd.DataFrame(
        {
            "permno": [1],
            "delistingdt": [pd.Timestamp("2021-05-15")],
            "delret": [np.nan],
            "delactiontype": ["MER"],
        }
    )
    returns, flagged = delisting_adjusted_return(msf, delist)
    combined = returns.loc[returns["permno"] == 1, "return"].iloc[0]
    assert np.isclose(combined, 0.02)  # delret treated as 0, regular return kept
    assert len(flagged) == 1  # still reported for visibility
    assert flagged.iloc[0]["delactiontype"] == "MER"


# ---------------------------------------------------------------------------
# d. Deciles assigned correctly
# ---------------------------------------------------------------------------

def test_deciles_assigned_correctly():
    n = 20
    signal_panel = pd.DataFrame(
        {
            "permco": range(1, n + 1),
            "month_end": [pd.Timestamp("2020-06-30")] * n,
            "signal": range(1, n + 1),  # permco i has signal i
        }
    )
    out = assign_deciles(signal_panel, min_firms=10)

    assert set(out["decile"].unique()) == set(range(1, 11))
    # 20 firms into 10 deciles -> 2 firms per decile
    assert (out["decile"].value_counts() == 2).all()
    # highest signal (permco 20) in decile 10; lowest (permco 1) in decile 1
    assert out.loc[out["permco"] == 20, "decile"].iloc[0] == 10
    assert out.loc[out["permco"] == 1, "decile"].iloc[0] == 1


def test_month_with_too_few_firms_is_skipped():
    signal_panel = pd.DataFrame(
        {
            "permco": range(1, 6),
            "month_end": [pd.Timestamp("2020-06-30")] * 5,
            "signal": range(1, 6),
        }
    )
    out = assign_deciles(signal_panel, min_firms=10)
    assert out.empty


# ---------------------------------------------------------------------------
# e. Long-short = top minus bottom
# ---------------------------------------------------------------------------

def test_long_short_is_top_minus_bottom():
    decile_returns = pd.DataFrame(
        {
            "month_end": [pd.Timestamp("2020-06-30")] * 3,
            "decile": [1, 5, 10],
            "return": [-0.02, 0.01, 0.05],
        }
    )
    ls = long_short_returns(decile_returns)
    assert len(ls) == 1
    assert np.isclose(ls.iloc[0]["return"], 0.05 - (-0.02))


# ---------------------------------------------------------------------------
# Exploratory: rank-weighted long-short (CLAUDE.md Step 2 item 10b)
# ---------------------------------------------------------------------------

def test_rank_weighted_long_short_scales_and_combines_correctly():
    month = pd.Timestamp("2020-06-30")
    eligible = pd.DataFrame(
        {
            "permco": [1, 2, 3, 4],
            "primary_permno": [1, 2, 3, 4],
            "month_end": [month] * 4,
            "signal": [10, 20, 30, 40],  # ranks 1,2,3,4 -> mean rank 2.5
        }
    )
    returns_by_permno = pd.DataFrame(
        {
            "permno": [1, 2, 3, 4],
            "month_end": [month + pd.offsets.MonthEnd(1)] * 4,
            "return": [0.01, 0.02, 0.03, 0.04],
        }
    )

    out = rank_weighted_long_short_returns(eligible, returns_by_permno)
    assert len(out) == 1

    # raw weights: -1.5, -0.5, 0.5, 1.5 -> scaled longs sum to +1, shorts to -1
    # portfolio return = -0.75*0.01 -0.25*0.02 +0.25*0.03 +0.75*0.04 = 0.025
    assert np.isclose(out.iloc[0]["return"], 0.025)


def test_rank_weighted_long_short_drops_missing_realized_return():
    month = pd.Timestamp("2020-06-30")
    eligible = pd.DataFrame(
        {
            "permco": [1, 2, 3, 4],
            "primary_permno": [1, 2, 3, 4],
            "month_end": [month] * 4,
            "signal": [10, 20, 30, 40],
        }
    )
    # permno 4's return at t+1 is simply absent from the returns panel
    returns_by_permno = pd.DataFrame(
        {
            "permno": [1, 2, 3],
            "month_end": [month + pd.offsets.MonthEnd(1)] * 3,
            "return": [0.01, 0.02, 0.03],
        }
    )
    log = {}
    out = rank_weighted_long_short_returns(eligible, returns_by_permno, log=log)
    assert log["rank_weighted_missing_realized_return"] == 1
    assert len(out) == 1  # the other 3 firms still produce a month
