"""Step 3: live pipeline prototype (small, forward-looking, no backtest).

Reuses the Step 1 estimator (same delta, same approval adjustment) on a
~20-firm watchlist, with USPTO Open Data Portal grants and yfinance prices
standing in for CRSP. This is NOT the frozen Step 2 test and makes no
performance claims. See docs/step3_live_design.md for scope and limits, and
CLAUDE.md "Step 3" for the one-paragraph summary.
"""
import os
import time

import numpy as np
import pandas as pd
import requests
import yfinance as yf
from dotenv import load_dotenv

from src.estimator import APPROVAL_ADJ, DELTA_CONST, _event_window_dates, expected_value

USPTO_SEARCH_URL = "https://api.uspto.gov/api/v1/patent/applications/search"
USPTO_PAGE_SIZE = 50  # starting size; shrinks adaptively on 413 (see fetch_grants_for_name)
USPTO_MIN_PAGE_SIZE = 5
MIN_TRADING_DAYS = 20  # same default as Step 1 (CLAUDE.md OPEN item #3)
BENCHMARK = "^GSPC"

# Hand-made assignee-name-variant -> ticker table. Stands in for the general
# patent-to-firm matching problem; NOT verified beyond the single diagnostic
# check in docs/step3_live_design.md. JNJ's multi-name list is a known
# example of why one name per firm is not enough (see that doc).
WATCHLIST = {
    "AAPL": ["Apple Inc."],
    "MSFT": ["Microsoft Technology Licensing, LLC"],
    "GOOGL": ["Google LLC"],
    "IBM": ["International Business Machines Corporation"],
    "INTC": ["Intel Corporation"],
    "QCOM": ["Qualcomm Incorporated"],
    "MU": ["Micron Technology, Inc."],
    "AMZN": ["Amazon Technologies, Inc."],
    "META": ["Meta Platforms, Inc."],
    "NVDA": ["Nvidia Corporation"],
    "CSCO": ["Cisco Technology, Inc."],
    "ORCL": ["Oracle International Corporation"],
    "GE": ["General Electric Company"],
    "F": ["Ford Global Technologies, LLC"],
    "GM": ["GM Global Technology Operations LLC"],
    "BA": ["The Boeing Company"],
    "HON": ["Honeywell International Inc."],
    "MMM": ["3M Innovative Properties Company"],
    "JNJ": [
        "Johnson & Johnson",
        "Johnson & Johnson Vision Care, Inc.",
        "Janssen Pharmaceuticals",
        "Ethicon",
        "DePuy Synthes",
    ],
    "PFE": ["Pfizer Inc."],
}


def _get_api_key():
    load_dotenv()
    key = os.environ.get("USPTO_API_KEY")
    if not key:
        raise RuntimeError("USPTO_API_KEY not set -- copy .env.example to .env and add your key")
    return key


def fetch_grants_for_name(name, start_date, end_date, api_key, sleep=0.2):
    """Page through all granted utility patents for one assignee name, with
    grantDate in [start_date, end_date] (YYYY-MM-DD). Never logs api_key.

    The API returns 413 (Request Entity Too Large) depending on how much
    prosecution-history data the records in a given page happen to carry,
    not on a fixed page-size limit -- even page size 75 is sometimes too
    big. So the page size here is adaptive: on a 413, it halves (down to a
    floor of 5) and retries the same offset, then keeps using the smaller
    size for subsequent pages of this same name.
    """
    rows = []
    offset = 0
    limit = USPTO_PAGE_SIZE
    while True:
        body = {
            "q": f'applicationMetaData.firstApplicantName:"{name}"',
            "filters": [
                {"name": "applicationMetaData.applicationStatusDescriptionText", "value": ["Patented Case"]},
                {"name": "applicationMetaData.applicationTypeLabelName", "value": ["Utility"]},
            ],
            "rangeFilters": [
                {"field": "applicationMetaData.grantDate", "valueFrom": start_date, "valueTo": end_date}
            ],
            "pagination": {"offset": offset, "limit": limit},
        }
        resp = requests.post(
            USPTO_SEARCH_URL,
            headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
            json=body,
            timeout=30,
        )
        if resp.status_code == 413 and limit > USPTO_MIN_PAGE_SIZE:
            limit = max(USPTO_MIN_PAGE_SIZE, limit // 2)
            continue
        resp.raise_for_status()
        data = resp.json()
        total = data.get("count", 0)
        batch = data.get("patentFileWrapperDataBag", [])
        for rec in batch:
            meta = rec["applicationMetaData"]
            rows.append(
                {
                    "patent_num": meta.get("patentNumber"),
                    "assignee_name": meta.get("firstApplicantName"),
                    "issue_date": meta.get("grantDate"),
                }
            )
        offset += limit
        if offset >= total or not batch:
            break
        time.sleep(sleep)
    return pd.DataFrame(rows, columns=["patent_num", "assignee_name", "issue_date"])


def fetch_all_grants(watchlist, start_date, end_date, api_key, log=None):
    """Fetch grants for every ticker/name-variant, tag with ticker, dedupe
    by patent_num (a patent could in principle match more than one variant).
    """
    frames = []
    counts = {}
    for ticker, names in watchlist.items():
        ticker_frames = [fetch_grants_for_name(n, start_date, end_date, api_key) for n in names]
        ticker_frames = [f for f in ticker_frames if not f.empty]
        if ticker_frames:
            t_df = pd.concat(ticker_frames, ignore_index=True).drop_duplicates(subset="patent_num")
        else:
            t_df = pd.DataFrame(columns=["patent_num", "assignee_name", "issue_date"])
        t_df = t_df.copy()
        t_df["ticker"] = ticker
        counts[ticker] = len(t_df)
        frames.append(t_df)

    if log is not None:
        log["grants_fetched_by_ticker"] = counts
        log["grants_fetched_total"] = sum(counts.values())

    out = pd.concat(frames, ignore_index=True)
    out["issue_date"] = pd.to_datetime(out["issue_date"])
    out["n_patents_same_day"] = out.groupby(["ticker", "issue_date"])["patent_num"].transform("count")
    return out


def fetch_price_history(tickers, start_date, end_date):
    """Adjusted daily close for tickers + the benchmark, tidy: ticker, date, close."""
    all_tickers = list(tickers) + [BENCHMARK]
    raw = yf.download(all_tickers, start=start_date, end=end_date, auto_adjust=True, progress=False)
    close = raw["Close"]
    tidy = close.reset_index().melt(id_vars="Date", var_name="ticker", value_name="close")
    tidy = tidy.rename(columns={"Date": "date"}).dropna(subset=["close"])
    tidy["date"] = pd.to_datetime(tidy["date"]).dt.tz_localize(None)
    return tidy.sort_values(["ticker", "date"]).reset_index(drop=True)


def fetch_shares_outstanding(tickers):
    """Current shares outstanding per ticker (yfinance fast_info). Approximate:
    today's share count, not point-in-time, not CRSP.
    """
    shares = {}
    for t in tickers:
        try:
            shares[t] = yf.Ticker(t).fast_info.get("shares")
        except Exception:
            shares[t] = None
    return shares


def trading_calendar(prices):
    return np.sort(prices["date"].unique())


def market_adjusted_returns(prices):
    """ret - benchmark_ret, per ticker per day (OPEN item #1 default, same as Step 1)."""
    p = prices.copy()
    p["ret"] = p.groupby("ticker")["close"].pct_change()

    bench = p[p["ticker"] == BENCHMARK][["date", "ret"]].rename(columns={"ret": "bench_ret"})
    firms = p[p["ticker"] != BENCHMARK].merge(bench, on="date", how="left")
    firms["mkt_adj_ret"] = firms["ret"] - firms["bench_ret"]
    return firms[["ticker", "date", "close", "ret", "mkt_adj_ret"]]


def attach_window_dates(grants, calendar):
    """day_minus1/day0/day1/day2 via the same calendar logic as Step 1."""
    day_minus1, day0, day1, day2 = _event_window_dates(grants["issue_date"].to_numpy(), calendar)
    out = grants.copy()
    out["day_minus1"], out["day0"], out["day1"], out["day2"] = day_minus1, day0, day1, day2
    return out


def split_valued_vs_too_recent(grants_with_window):
    """A grant's 3-day window has closed once day2 falls inside the fetched
    price history. _event_window_dates already sets day1/day2 to NaT when
    they'd fall beyond that history -- that IS "too recent to value."
    """
    closed = grants_with_window["day0"].notna() & grants_with_window["day2"].notna()
    valued = grants_with_window[closed].reset_index(drop=True)
    too_recent = grants_with_window[~closed].reset_index(drop=True)
    return valued, too_recent


def firm_noise_level(mkt_adj_returns, grants_with_window, min_trading_days=MIN_TRADING_DAYS, log=None):
    """Per ticker: std(daily mkt_adj_ret over the fetched history, EXCLUDING
    grant-window days) * sqrt(3) -- same convention as Step 1's current
    default (CLAUDE.md "Resolved"/"OPEN" items #2/#3), applied once per
    ticker over the whole fetched window rather than per calendar year
    (there's no natural year boundary in a rolling live snapshot).
    """
    window_key = set(zip(grants_with_window["ticker"], grants_with_window["day0"]))
    window_key |= set(zip(grants_with_window["ticker"], grants_with_window["day1"]))
    window_key |= set(zip(grants_with_window["ticker"], grants_with_window["day2"]))

    d = mkt_adj_returns.copy()
    d["is_window"] = [pair in window_key for pair in zip(d["ticker"], d["date"])]
    usable = d[~d["is_window"] & d["mkt_adj_ret"].notna()]

    stats = usable.groupby("ticker")["mkt_adj_ret"].agg(n="count", std="std").reset_index()
    n_thin = int((stats["n"] < min_trading_days).sum())
    stats.loc[stats["n"] < min_trading_days, "std"] = np.nan
    stats["sigma_eps"] = stats["std"] * np.sqrt(3)

    if log is not None:
        log["noise_tickers_below_min_trading_days"] = n_thin

    return stats[["ticker", "sigma_eps"]]


def window_return(valued_grants, mkt_adj_returns, log=None):
    """Compounded 3-day window return, same convention as Step 1: a missing
    daily return inside the window is set to 0.
    """
    lookup = mkt_adj_returns.set_index(["ticker", "date"])["mkt_adj_ret"]
    lookup = lookup[~lookup.index.duplicated(keep="first")]

    def _get(ticker, date):
        idx = pd.MultiIndex.from_arrays([ticker, date])
        return pd.Series(lookup.reindex(idx).to_numpy(), index=ticker.index)

    r0 = _get(valued_grants["ticker"], valued_grants["day0"])
    r1 = _get(valued_grants["ticker"], valued_grants["day1"])
    r2 = _get(valued_grants["ticker"], valued_grants["day2"])

    n_missing = int(r0.isna().sum() + r1.isna().sum() + r2.isna().sum())
    r0f, r1f, r2f = r0.fillna(0.0), r1.fillna(0.0), r2.fillna(0.0)

    out = valued_grants.copy()
    out["R"] = (1 + r0f) * (1 + r1f) * (1 + r2f) - 1

    if log is not None:
        log["window_return_missing_daily_returns_set_zero"] = n_missing

    return out


def value_patents(valued_grants_with_R, prices, sigma_by_ticker, shares_outstanding, log=None):
    """Equation 4 (same delta as Step 1) x market cap, where market cap =
    closing price the day before day0 x CURRENT shares outstanding
    (approximate: today's share count stands in for a point-in-time count),
    divided by the approval adjustment and by patents the same ticker got
    that day.
    """
    out = valued_grants_with_R.merge(sigma_by_ticker, on="ticker", how="left")
    n_missing_sigma = int(out["sigma_eps"].isna().sum())
    out = out[out["sigma_eps"].notna()].reset_index(drop=True)

    out["delta"] = DELTA_CONST
    out["ev"] = expected_value(out["R"], out["sigma_eps"], DELTA_CONST)

    price_lookup = prices.set_index(["ticker", "date"])["close"]
    price_lookup = price_lookup[~price_lookup.index.duplicated(keep="first")]
    idx = pd.MultiIndex.from_arrays([out["ticker"], out["day_minus1"]])
    out["price_day_minus1"] = price_lookup.reindex(idx).to_numpy()
    out["shares"] = out["ticker"].map(shares_outstanding)

    n_missing_price_or_shares = int((out["price_day_minus1"].isna() | out["shares"].isna()).sum())
    out = out[out["price_day_minus1"].notna() & out["shares"].notna()].reset_index(drop=True)

    approx_market_cap = out["price_day_minus1"] * out["shares"]
    out["approx_value_dollars"] = out["ev"] * approx_market_cap / APPROVAL_ADJ / out["n_patents_same_day"]

    if log is not None:
        log["value_patents_dropped_missing_sigma"] = n_missing_sigma
        log["value_patents_dropped_missing_price_or_shares"] = n_missing_price_or_shares

    return out


def firm_signal(valued_patents, shares_outstanding, latest_price):
    """Sum of approx_value_dollars over the trailing 12-month window,
    divided by TODAY's market cap (current price x current shares) -- the
    ranking denominator, separate from each patent's own day-before-grant
    market cap used in value_patents. Both dollar figures are approximate
    (see docs/step3_live_design.md) -- labeled as such in their column
    names, not just in prose.
    """
    agg = (
        valued_patents.groupby("ticker")
        .agg(n_new_patents=("patent_num", "count"), total_value_approx_usd=("approx_value_dollars", "sum"))
        .reset_index()
    )
    agg["current_market_cap_approx_usd"] = agg["ticker"].map(
        lambda t: (latest_price.get(t, np.nan) or np.nan) * (shares_outstanding.get(t) or np.nan)
    )
    agg["signal"] = agg["total_value_approx_usd"] / agg["current_market_cap_approx_usd"]
    return agg


def rank_and_recommend(watchlist_tickers, signal_df, top_frac=0.25):
    """Rank tickers with a usable signal (>0 new patents in the window);
    top/bottom quarter -> long/short, the rest -> hold. Tickers with zero
    patents in the window get no rank and are reported as "hold (no
    signal)" -- the same "excluded from the sort, not the bottom" rule as
    Step 2. The long/short call is based on the signal RATIO (total value
    / market cap), the same basis Step 2 uses -- not on the raw dollar
    figures, which are kept in the table for reference but are approximate
    (see docs/step3_live_design.md).
    """
    ranked = signal_df.sort_values("signal", ascending=False).reset_index(drop=True)
    n = len(ranked)
    cut = max(1, round(n * top_frac))

    ranked["signal_rank"] = range(1, n + 1)
    ranked["action"] = "hold"
    if n >= 2 * cut:
        ranked.loc[ranked.index < cut, "action"] = "long"
        ranked.loc[ranked.index >= n - cut, "action"] = "short"

    missing = [t for t in watchlist_tickers if t not in set(ranked["ticker"])]
    no_signal = pd.DataFrame(
        {
            "ticker": missing,
            "n_new_patents": 0,
            "total_value_approx_usd": np.nan,
            "current_market_cap_approx_usd": np.nan,
            "signal": np.nan,
            "signal_rank": np.nan,
            "action": "hold (no signal)",
        }
    )

    cols = [
        "ticker",
        "n_new_patents",
        "total_value_approx_usd",
        "current_market_cap_approx_usd",
        "signal",
        "signal_rank",
        "action",
    ]
    return pd.concat([ranked[cols], no_signal[cols]], ignore_index=True)


def run_live_pipeline(out_path="reports/step3_live_example.csv", log=None):
    """End-to-end Step 3 prototype. Returns (table, too_recent, log)."""
    if log is None:
        log = {}

    api_key = _get_api_key()

    today = pd.Timestamp.today().normalize()
    grant_start = (today - pd.DateOffset(months=12)).strftime("%Y-%m-%d")
    grant_end = today.strftime("%Y-%m-%d")
    price_start = (today - pd.DateOffset(months=13)).strftime("%Y-%m-%d")
    price_end = (today + pd.Timedelta(days=1)).strftime("%Y-%m-%d")  # yfinance end is exclusive

    tickers = list(WATCHLIST.keys())

    grants = fetch_all_grants(WATCHLIST, grant_start, grant_end, api_key, log=log)
    prices = fetch_price_history(tickers, price_start, price_end)
    shares = fetch_shares_outstanding(tickers)
    calendar = trading_calendar(prices)

    mkt_adj = market_adjusted_returns(prices)
    grants_w = attach_window_dates(grants, calendar)
    valued_grants, too_recent = split_valued_vs_too_recent(grants_w)

    sigma = firm_noise_level(mkt_adj, grants_w, log=log)
    valued_grants = window_return(valued_grants, mkt_adj, log=log)
    valued = value_patents(valued_grants, prices, sigma, shares, log=log)

    latest_price = prices.sort_values("date").groupby("ticker")["close"].last().to_dict()
    signal_df = firm_signal(valued, shares, latest_price)
    table = rank_and_recommend(tickers, signal_df)

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    table.to_csv(out_path, index=False)

    log["final_valued_patents"] = len(valued)
    log["final_too_recent_patents"] = len(too_recent)

    return table, too_recent, log
