import numpy as np
import pandas as pd

from src.estimator import (
    DELTA_CONST,
    _event_window_dates,
    _run_pipeline,
    expected_value,
)


# ---------------------------------------------------------------------------
# a. Unit tests for equation 4 (expected_value)
# ---------------------------------------------------------------------------

def test_expected_value_always_positive():
    rng = np.random.default_rng(0)
    R = rng.normal(0, 0.05, size=2000)
    sigma_eps = rng.uniform(0.005, 0.05, size=2000)
    ev = expected_value(R, sigma_eps, DELTA_CONST)
    assert np.all(ev > 0)


def test_expected_value_increasing_in_R():
    sigma_eps = 0.02
    R_grid = np.linspace(-0.2, 0.2, 200)
    ev = expected_value(R_grid, sigma_eps, DELTA_CONST)
    assert np.all(np.diff(ev) > 0)


def test_expected_value_close_to_delta_R_for_large_R():
    sigma_eps = 0.02
    R_large = 50 * sigma_eps  # deep in the tail, hazard term should vanish
    ev = expected_value(np.array([R_large]), sigma_eps, DELTA_CONST)[0]
    expected = DELTA_CONST * R_large
    assert abs(ev - expected) / expected < 0.01


# ---------------------------------------------------------------------------
# c. Calendar / window tests
# ---------------------------------------------------------------------------

def test_window_is_day0_plus_next_two_trading_days():
    calendar = pd.bdate_range("2020-01-01", "2020-03-01").to_numpy()
    grant = np.array([np.datetime64("2020-01-13")])  # a Monday, a trading day
    day_minus1, day0, day1, day2 = _event_window_dates(grant, calendar)
    assert day0[0] == np.datetime64("2020-01-13")
    assert day1[0] == np.datetime64("2020-01-14")
    assert day2[0] == np.datetime64("2020-01-15")
    assert day_minus1[0] == np.datetime64("2020-01-10")  # the previous Friday


def test_day0_shifts_to_next_trading_day_when_grant_is_not_one():
    calendar = pd.bdate_range("2020-01-01", "2020-03-01").to_numpy()
    grant = np.array([np.datetime64("2020-01-11")])  # a Saturday
    day_minus1, day0, day1, day2 = _event_window_dates(grant, calendar)
    assert day0[0] == np.datetime64("2020-01-13")  # rolls to Monday
    assert day1[0] == np.datetime64("2020-01-14")
    assert day2[0] == np.datetime64("2020-01-15")


# ---------------------------------------------------------------------------
# b. Simulation test
# ---------------------------------------------------------------------------

def _build_simulation(n_firms=50, sigma_eps_true=0.03, sigma_v=0.05, seed=42):
    """~50 firms, 2 years of daily returns, known sigma_eps, true patent
    values drawn from a normal truncated at 0 on grant days.
    """
    rng = np.random.default_rng(seed)
    calendar = pd.bdate_range("2020-01-01", "2021-12-31").to_numpy()
    years = [2020, 2021]
    daily_vol = sigma_eps_true / np.sqrt(3)  # so 3-day noise ~= sigma_eps_true

    def grant_candidates(year):
        year_days = calendar[
            (calendar >= np.datetime64(f"{year}-01-01"))
            & (calendar <= np.datetime64(f"{year}-12-31"))
        ]
        return year_days[10:-10]  # stay away from the edges of the calendar

    events_rows = []
    daily_frames = []
    patent_num = 1

    for permno in range(1, n_firms + 1):
        rets = rng.normal(0, daily_vol, size=len(calendar))
        firm_daily = pd.DataFrame(
            {"permno": permno, "date": calendar, "ret": rets, "prc": 100.0, "shrout": 1000.0}
        )

        for year in years:
            candidates = grant_candidates(year)
            grant_date = candidates[rng.integers(0, len(candidates))]
            v_true = abs(rng.normal(0, sigma_v))  # normal truncated at 0

            idx = int(np.where(calendar == grant_date)[0][0])
            window_noise = firm_daily.loc[idx, "ret"]
            # R = v_true + window noise exactly, with the other 2 window days at 0
            firm_daily.loc[idx, "ret"] = v_true + window_noise
            firm_daily.loc[idx + 1, "ret"] = 0.0
            firm_daily.loc[idx + 2, "ret"] = 0.0

            events_rows.append(
                {
                    "patent_num": patent_num,
                    "permno": permno,
                    "issue_date": pd.Timestamp(grant_date),
                    "year": year,
                    "xi_nominal": np.nan,
                    "xi_real": np.nan,
                    "n_patents_same_day": 1,
                    "v_true": v_true,
                }
            )
            patent_num += 1

        daily_frames.append(firm_daily)

    events = pd.DataFrame(events_rows)
    daily = pd.concat(daily_frames, ignore_index=True)
    daily["vwretd"] = 0.0
    daily["mkt_adj_ret"] = daily["ret"] - daily["vwretd"]

    cpi_annual = pd.Series({2020: 100.0, 2021: 100.0})
    return events, daily, calendar, cpi_annual


def test_simulation_recovers_true_patent_values():
    events, daily, calendar, cpi_annual = _build_simulation()

    result = _run_pipeline(events.drop(columns=["v_true"]), daily, calendar, cpi_annual, log={})
    merged = result.merge(events[["patent_num", "v_true"]], on="patent_num")

    assert len(merged) > 0.9 * len(events)  # most events should survive the pipeline

    corr = merged["ev"].corr(merged["v_true"])
    assert corr > 0.7, f"correlation between estimated and true values too low: {corr}"


def test_simulation_unbiased_when_true_delta_matches_constant():
    """When the true signal-to-noise ratio equals DELTA_CONST, the estimator
    should be unbiased ON AVERAGE: mean(ev) should be close to mean(v_true),
    even though any single estimate is a noisy guess (see
    docs/step1_estimator_notes.md for why the correlation here is much
    lower than in test_simulation_recovers_true_patent_values above).
    """
    sigma_eps_true = 0.03
    sigma_v = sigma_eps_true * np.sqrt(DELTA_CONST / (1 - DELTA_CONST))
    true_delta = sigma_v**2 / (sigma_v**2 + sigma_eps_true**2)
    assert abs(true_delta - DELTA_CONST) < 1e-9

    # a bigger sample than the other simulation: the mean of a near-zero,
    # heavily-shrunk signal needs more draws to average out sampling noise
    events, daily, calendar, cpi_annual = _build_simulation(
        n_firms=1000, sigma_eps_true=sigma_eps_true, sigma_v=sigma_v, seed=42
    )

    result = _run_pipeline(events.drop(columns=["v_true"]), daily, calendar, cpi_annual, log={})
    merged = result.merge(events[["patent_num", "v_true"]], on="patent_num")

    mean_ratio = merged["ev"].mean() / merged["v_true"].mean()
    corr = merged["ev"].corr(merged["v_true"])
    print(f"\nmatched-delta simulation: mean_ratio={mean_ratio:.4f}, correlation={corr:.4f}")

    assert abs(mean_ratio - 1) < 0.05, f"mean estimate off by more than 5%: ratio={mean_ratio}"
