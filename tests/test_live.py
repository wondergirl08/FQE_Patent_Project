from unittest.mock import patch

import numpy as np
import pandas as pd

from src.live import (
    attach_window_dates,
    fetch_grants_for_name,
    firm_noise_level,
    rank_and_recommend,
    split_valued_vs_too_recent,
    window_return,
)


def test_fetch_grants_shrinks_page_size_on_413_then_succeeds():
    """Regression: found running on real data -- the API returns 413
    depending on record content size, not a fixed page-size limit. The
    first call (limit=50) should get a 413 and retry at a smaller limit.
    """

    class FakeResponse:
        def __init__(self, status_code, payload=None):
            self.status_code = status_code
            self._payload = payload or {}
            self.text = str(payload)

        def json(self):
            return self._payload

        def raise_for_status(self):
            if self.status_code >= 400:
                raise RuntimeError(f"HTTP {self.status_code}")

    calls = []

    def fake_post(url, headers, json, timeout):
        calls.append(json["pagination"]["limit"])
        if json["pagination"]["limit"] == 50:
            return FakeResponse(413)
        return FakeResponse(
            200,
            {
                "count": 1,
                "patentFileWrapperDataBag": [
                    {
                        "applicationMetaData": {
                            "patentNumber": "12345",
                            "firstApplicantName": "Test Inc.",
                            "grantDate": "2026-01-01",
                        }
                    }
                ],
            },
        )

    with patch("src.live.requests.post", side_effect=fake_post):
        out = fetch_grants_for_name("Test Inc.", "2026-01-01", "2026-01-31", "fake_key")

    assert calls[0] == 50  # first attempt at the starting size
    assert calls[1] < 50  # shrank after the 413
    assert len(out) == 1
    assert out.iloc[0]["patent_num"] == "12345"


def _calendar(start, end):
    return pd.bdate_range(start, end).to_numpy()


def test_split_valued_vs_too_recent():
    calendar = _calendar("2026-10-01", "2026-12-04")  # last trading day = Dec 4
    grants = pd.DataFrame(
        {
            "ticker": ["AAA", "AAA"],
            "patent_num": [1, 2],
            "issue_date": [pd.Timestamp("2026-11-03"), pd.Timestamp("2026-12-04")],
        }
    )
    grants_w = attach_window_dates(grants, calendar)
    valued, too_recent = split_valued_vs_too_recent(grants_w)

    assert list(valued["patent_num"]) == [1]  # window closed well before the end of the calendar
    assert list(too_recent["patent_num"]) == [2]  # granted on the very last available day, window not closed


def test_window_return_compounds_and_fills_missing_with_zero():
    grants = pd.DataFrame(
        {
            "ticker": ["AAA"],
            "day0": [pd.Timestamp("2026-01-05")],
            "day1": [pd.Timestamp("2026-01-06")],
            "day2": [pd.Timestamp("2026-01-07")],
        }
    )
    mkt_adj = pd.DataFrame(
        {
            "ticker": ["AAA", "AAA"],
            "date": [pd.Timestamp("2026-01-05"), pd.Timestamp("2026-01-07")],
            "mkt_adj_ret": [0.02, -0.01],
            # day1 (01-06) has no row at all -> missing, should be filled with 0
        }
    )
    out = window_return(grants, mkt_adj)
    expected = (1 + 0.02) * (1 + 0.0) * (1 - 0.01) - 1
    assert np.isclose(out.loc[0, "R"], expected)


def test_firm_noise_level_excludes_window_days_and_respects_minimum():
    dates = pd.bdate_range("2026-01-01", "2026-01-31")  # 23 trading days
    rets = [0.01] * len(dates)
    mkt_adj = pd.DataFrame({"ticker": "AAA", "date": dates, "mkt_adj_ret": rets})

    # one grant window inside January -- those 3 days get excluded
    grants_w = pd.DataFrame(
        {
            "ticker": ["AAA"],
            "day0": [dates[5]],
            "day1": [dates[6]],
            "day2": [dates[7]],
        }
    )
    stats_ok = firm_noise_level(mkt_adj, grants_w, min_trading_days=15)
    assert stats_ok.loc[stats_ok["ticker"] == "AAA", "sigma_eps"].notna().all()

    stats_thin = firm_noise_level(mkt_adj, grants_w, min_trading_days=100)
    assert stats_thin.loc[stats_thin["ticker"] == "AAA", "sigma_eps"].isna().all()


def test_rank_and_recommend_top_bottom_quarter_and_no_signal():
    signal_df = pd.DataFrame(
        {
            "ticker": [f"T{i}" for i in range(1, 9)],  # 8 firms with a signal
            "n_new_patents": [1] * 8,
            "total_value_approx_usd": [1.0] * 8,
            "current_market_cap_approx_usd": [100.0] * 8,
            "signal": [8, 7, 6, 5, 4, 3, 2, 1],  # T1 highest, T8 lowest
        }
    )
    watchlist_tickers = [f"T{i}" for i in range(1, 11)]  # T9, T10 have no patents at all

    table = rank_and_recommend(watchlist_tickers, signal_df, top_frac=0.25)

    long_tickers = set(table.loc[table["action"] == "long", "ticker"])
    short_tickers = set(table.loc[table["action"] == "short", "ticker"])
    assert long_tickers == {"T1", "T2"}  # top quarter of 8 = 2
    assert short_tickers == {"T7", "T8"}  # bottom quarter of 8 = 2

    no_signal = table[table["action"] == "hold (no signal)"]
    assert set(no_signal["ticker"]) == {"T9", "T10"}
    assert no_signal["n_new_patents"].eq(0).all()
